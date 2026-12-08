"""Authenticated loopback-only HTTP API for ULTRON Desktop."""
from __future__ import annotations

import hmac
import json
import queue
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit
from pathlib import Path

import sessao

_RAIZ = Path(__file__).resolve().parent
_PACOTE = _RAIZ / "electron" / "package.json"


def _obter_versao() -> str:
    try:
        dados = json.loads(_PACOTE.read_text(encoding="utf-8"))
        versao = str(dados.get("version") or "").strip()
        if versao:
            return versao
    except (OSError, ValueError, AttributeError):
        pass
    return "3.5.0"



def _redigir_erro(msg: str) -> str:
    try:
        import seguranca
        return seguranca.redigir(str(msg or ""))
    except Exception:
        return str(msg or "")


_PREFIX = "/api/v1/"
_MAX_BODY = 8192
_MAX_COMMAND = 4000
_FLUXO_ID = re.compile(r"^[a-z0-9][a-z0-9._-]{0,39}$")
_TAREFA_ID = re.compile(r"^[a-f0-9]{12}$")
_MAX_BUSCA = 300
_GET_ROUTES = {
    _PREFIX + "health",
    _PREFIX + "unlock",
    _PREFIX + "status",
    _PREFIX + "events",
    _PREFIX + "stream",
    _PREFIX + "microphones",
    _PREFIX + "voz",
    _PREFIX + "cofre",
    _PREFIX + "fatos",
    _PREFIX + "fluxos",
    _PREFIX + "lembretes",
    _PREFIX + "agenda",
    _PREFIX + "personalidade",
    _PREFIX + "personalidade/previa",
    _PREFIX + "synthesis",
    _PREFIX + "skills",
    _PREFIX + "tarefas",
    _PREFIX + "telemetria",
    _PREFIX + "update",
    _PREFIX + "update/check",
    _PREFIX + "undo",
    _PREFIX + "conversation",
    _PREFIX + "bloco1",
    _PREFIX + "bloco2",
    _PREFIX + "mobile/pairing",
    _PREFIX + "mobile/pairing/qr",
    _PREFIX + "mobile/telemetry",
    _PREFIX + "audio/mixer",
    _PREFIX + "media/lyrics",
    _PREFIX + "skills/graph",
    _PREFIX + "onboarding",
    _PREFIX + "diagnostics",
}

_PREAUTH_GET_ROUTES = frozenset({
    _PREFIX + "health",
    _PREFIX + "unlock",
    _PREFIX + "status",
    _PREFIX + "events",
    _PREFIX + "stream",
    _PREFIX + "microphones",
    _PREFIX + "onboarding",
    _PREFIX + "diagnostics",
})
_SETUP_ONLY_GET_ROUTES = frozenset({
    _PREFIX + "cofre",
})
_PREAUTH_POST_ROUTES = frozenset({
    _PREFIX + "unlock",
    _PREFIX + "lock",
    _PREFIX + "shutdown",
    _PREFIX + "emergency-stop",
    _PREFIX + "confirmations",
})
_SETUP_ONLY_POST_ROUTES = frozenset({
    _PREFIX + "onboarding/provider",
    _PREFIX + "onboarding/test-ai",
    _PREFIX + "onboarding/pin",
    _PREFIX + "onboarding/complete",
    _PREFIX + "microphone/device",
    _PREFIX + "microfone/testar",
    _PREFIX + "voz/testar",
})


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, *args, **kwargs):
        self._stream_stop = threading.Event()
        super().__init__(*args, **kwargs)

    def shutdown(self):
        self._stream_stop.set()
        super().shutdown()

    def server_close(self):
        self._stream_stop.set()
        super().server_close()


# Porta preferida: o launcher (ULTRON.exe) usa esta porta para saber quando o painel
# está pronto. Continua sendo só loopback; se estiver ocupada, uma porta livre é usada.
PREFERRED_PORT = 3900


def create_server(runtime, token: str, host: str = "127.0.0.1", port: int = PREFERRED_PORT):
    if host != "127.0.0.1":
        raise ValueError("A API do ULTRON só pode usar 127.0.0.1.")
    if not isinstance(token, str) or len(token) < 32:
        raise ValueError("O token da API deve ser aleatório e ter pelo menos 32 caracteres.")

    class Handler(BaseHTTPRequestHandler):
        server_version = f"ULTRONDesktop/{_obter_versao()}"
        sys_version = ""

        def log_message(self, _format, *_args):
            # The standard access log can include local identifiers and is not needed here.
            return

        def _drenar_corpo(self, limite: int = 16 * 1024, espera: float = 0.2):
            """Descarta o resto do corpo antes de fechar a conexão.

            Sem isso o Windows devolve RST ao cliente (há bytes da requisição que
            ninguém leu) e a resposta de recusa — 401, 403, 413 — pode se perder
            no caminho. O limite evita ficar lendo um corpo enorme de propósito.
            """
            if getattr(self, "_corpo_lido", False):
                return
            self._corpo_lido = True
            try:
                restante = int(self.headers.get("Content-Length", "") or 0)
            except ValueError:
                return
            restante = max(0, min(restante, limite))
            if not restante:
                return
            try:
                self.connection.settimeout(espera)
                while restante > 0:
                    pedaco = self.rfile.read(min(8192, restante))
                    if not pedaco:
                        break
                    restante -= len(pedaco)
            except OSError:
                pass
            finally:
                try:
                    self.connection.settimeout(None)
                except OSError:
                    pass

        def _send(self, status: int, data: dict):
            self._drenar_corpo()
            payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(payload)

        def _authorized(self) -> bool:
            expected_host = f"127.0.0.1:{self.server.server_port}"
            if self.headers.get("Host", "") != expected_host:
                self._send(403, {"error": "local_host_required"})
                return False
            origin = self.headers.get("Origin")
            expected_origin = f"http://{expected_host}"
            if origin is not None and origin != expected_origin:
                self._send(403, {"error": "local_origin_required"})
                return False
            provided = self.headers.get("X-ULTRON-Token", "")
            if not hmac.compare_digest(provided, token):
                self._send(401, {"error": "unauthorized"})
                return False
            return True

        def _path(self):
            parsed = urlsplit(self.path)
            if parsed.query or parsed.fragment:
                return None
            return parsed.path

        def _read_json(self):
            content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
            if content_type != "application/json":
                self._send(415, {"error": "application_json_required"})
                return None
            try:
                length = int(self.headers.get("Content-Length", ""))
            except (TypeError, ValueError):
                self._send(400, {"error": "invalid_content_length"})
                return None
            if length < 0:
                self._send(400, {"error": "invalid_content_length"})
                return None
            if length > _MAX_BODY:
                self._send(413, {"error": "request_too_large"})
                return None
            try:
                value = json.loads(self.rfile.read(length).decode("utf-8"))
                self._corpo_lido = True
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._corpo_lido = True
                self._send(400, {"error": "invalid_json"})
                return None
            if not isinstance(value, dict):
                self._send(400, {"error": "json_object_required"})
                return None
            return value

        @staticmethod
        def _cancelar_payload_valido(body) -> bool:
            if not isinstance(body, dict) or not set(body) <= {"numero", "trecho"}:
                return False
            numero = body.get("numero")
            trecho = body.get("trecho")
            if numero is not None and (type(numero) is not int or numero < 1):
                return False
            if trecho is not None and not isinstance(trecho, str):
                return False
            return numero is not None or bool(str(trecho or "").strip())

        def _write_sse_frame(self, event_name: str, data: dict, event_id: int | str | None = None):
            payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
            lines = []
            if event_id is not None:
                lines.append(f"id: {event_id}")
            if event_name:
                lines.append(f"event: {event_name}")
            lines.append(f"data: {payload}")
            chunk = ("\n".join(lines) + "\n\n").encode("utf-8")
            self.wfile.write(chunk)
            self.wfile.flush()

        def _handle_sse_stream(self):
            subscribe_fn = getattr(runtime, "subscribe_stream", None)
            unsubscribe_fn = getattr(runtime, "unsubscribe_stream", None)
            if not callable(subscribe_fn) or not callable(unsubscribe_fn):
                self._send(501, {"error": "stream_unavailable"})
                return
            self._drenar_corpo()
            q = subscribe_fn()
            try:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("X-Accel-Buffering", "no")
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(b": connected\n\n")
                self.wfile.flush()

                snap = runtime.get_snapshot()
                self._write_sse_frame("system_status", snap)
                fullscreen = bool(snap.get("fullscreen_active"))
                lifecycle_state = "hidden_fullscreen" if fullscreen else "compact"
                self._write_sse_frame(
                    "island:lifecycle",
                    {
                        "state": lifecycle_state,
                        "fullscreen": fullscreen,
                        "reason": "stream_init",
                    },
                )
                live_fn = getattr(runtime, "_coletar_live_activity", None)
                if callable(live_fn):
                    self._write_sse_frame("island:live_activity", live_fn())

                is_stopping = getattr(runtime, "is_stopping", None)
                stop_ev = getattr(runtime, "_stop", None)
                last_write = time.monotonic()
                while not self.server._stream_stop.is_set():
                    if callable(is_stopping) and is_stopping():
                        break
                    if stop_ev is not None and getattr(stop_ev, "is_set", lambda: False)():
                        break
                    try:
                        ev = q.get(timeout=0.5)
                    except queue.Empty:
                        now = time.monotonic()
                        if (now - last_write) >= 15.0:
                            self.wfile.write(b": ping\n\n")
                            self.wfile.flush()
                            last_write = now
                        continue
                    if not isinstance(ev, dict):
                        continue
                    self._write_sse_frame(
                        str(ev.get("event") or "message"),
                        ev.get("data") if isinstance(ev.get("data"), dict) else {},
                        ev.get("id"),
                    )
                    last_write = time.monotonic()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                pass
            finally:
                unsubscribe_fn(q)

        def _check_session_gate(self, path: str, *, method: str = "GET") -> bool:
            if sessao.esta_desbloqueada():
                return True
            setup_aberta = False
            fn_setup = getattr(runtime, "onboarding_open_for_setup", None)
            if callable(fn_setup):
                try:
                    setup_aberta = bool(fn_setup())
                except Exception:
                    setup_aberta = False
            if method == "GET":
                if path in _PREAUTH_GET_ROUTES:
                    return True
                if path in _SETUP_ONLY_GET_ROUTES and setup_aberta:
                    return True
            else:
                if path in _PREAUTH_POST_ROUTES:
                    return True
                if path in _SETUP_ONLY_POST_ROUTES and setup_aberta:
                    return True
            self._send(403, {
                "error": "session_locked",
                "message": "Sessão bloqueada. Desbloqueie com Windows Hello ou PIN para continuar.",
            })
            return False

        def do_GET(self):
            if not self._authorized():
                return
            parsed = urlsplit(self.path)
            if parsed.fragment:
                self._send(400, {"error": "fragment_not_supported"})
                return
            path = parsed.path
            if path not in _GET_ROUTES:
                self._send(404, {"error": "not_found"})
                return
            if not self._check_session_gate(path, method="GET"):
                return
            if parsed.query:
                if path != _PREFIX + "fatos":
                    self._send(400, {"error": "query_not_supported"})
                    return
                try:
                    params = parse_qs(parsed.query, keep_blank_values=True, errors="replace")
                except Exception:
                    self._send(400, {"error": "invalid_query"})
                    return
                if set(params.keys()) - {"busca"}:
                    self._send(400, {"error": "invalid_query"})
                    return
                valores = params.get("busca", [])
                if len(valores) > 1:
                    self._send(400, {"error": "invalid_query"})
                    return
                termo = valores[0] if valores else ""
                if len(termo) > _MAX_BUSCA:
                    self._send(400, {"error": "query_too_long"})
                    return
                if "\x00" in termo:
                    self._send(400, {"error": "invalid_query"})
                    return
                busca_limpa = termo.strip()
                try:
                    if busca_limpa:
                        self._send(200, runtime.fatos_listar(busca=busca_limpa))
                    else:
                        self._send(200, runtime.fatos_listar())
                except TypeError:
                    self._send(200, runtime.fatos_listar())
                return
            try:
                if path == _PREFIX + "health":
                    self._send(200, {"ok": True, "version": _obter_versao()})
                elif path == _PREFIX + "unlock":
                    self._send(200, runtime.unlock_info())
                elif path == _PREFIX + "status":
                    self._send(200, runtime.get_snapshot())
                elif path == _PREFIX + "events":
                    self._send(200, {"events": runtime.poll_events()})
                elif path == _PREFIX + "stream":
                    self._handle_sse_stream()
                elif path == _PREFIX + "microphones":
                    self._send(200, runtime.list_microphones())
                elif path == _PREFIX + "voz":
                    self._send(200, runtime.voz_info())
                elif path == _PREFIX + "cofre":
                    self._send(200, runtime.cofre_status())
                elif path == _PREFIX + "fatos":
                    self._send(200, runtime.fatos_listar())
                elif path == _PREFIX + "fluxos":
                    self._send(200, runtime.fluxos_listar())
                elif path == _PREFIX + "lembretes":
                    self._send(200, runtime.lembretes_listar())
                elif path == _PREFIX + "agenda":
                    self._send(200, runtime.agenda_listar())
                elif path == _PREFIX + "personalidade":
                    self._send(200, runtime.personalidade_info())
                elif path == _PREFIX + "personalidade/previa":
                    self._send(200, runtime.personalidade_previa())
                elif path == _PREFIX + "synthesis":
                    self._send(200, runtime.synthesis_info())
                elif path == _PREFIX + "skills":
                    self._send(200, runtime.skills_listar())
                elif path == _PREFIX + "tarefas":
                    self._send(200, runtime.tarefas_listar())
                elif path == _PREFIX + "telemetria":
                    self._send(200, runtime.telemetria_resumo())
                elif path == _PREFIX + "update":
                    self._send(200, runtime.update_info())
                elif path == _PREFIX + "update/check":
                    self._send(200, runtime.check_update())
                elif path == _PREFIX + "undo":
                    self._send(200, runtime.undo_list())
                elif path == _PREFIX + "conversation":
                    # Bate-papo: turnos da sessão (texto já redigido pelo runtime).
                    self._send(200, {"turns": runtime.conversation_turns()})
                elif path == _PREFIX + "bloco1":
                    self._send(200, runtime.obter_estado_bloco1())
                elif path == _PREFIX + "bloco2":
                    self._send(200, runtime.obter_estado_bloco2())
                elif path == _PREFIX + "mobile/pairing":
                    self._send(200, runtime.mobile_pairing_status())
                elif path == _PREFIX + "mobile/pairing/qr":
                    try:
                        self._send(200, runtime.mobile_pairing_qr())
                    except ValueError as erro:
                        self._send(409, {"error": "no_reachable_ip", "message": str(erro)})
                elif path == _PREFIX + "mobile/telemetry":
                    self._send(200, runtime.mobile_telemetry_info())
                elif path == _PREFIX + "audio/mixer":
                    fn = getattr(runtime, "audio_mixer_status", None)
                    if not callable(fn):
                        self._send(501, {"error": "audio_mixer_unavailable"})
                    else:
                        self._send(200, fn())
                elif path == _PREFIX + "media/lyrics":
                    fn = getattr(runtime, "media_lyrics", None)
                    if not callable(fn):
                        self._send(501, {"error": "media_lyrics_unavailable"})
                    else:
                        self._send(200, fn())
                elif path == _PREFIX + "skills/graph":
                    fn = getattr(runtime, "get_skills_graph", None)
                    if not callable(fn):
                        self._send(501, {"error": "skills_graph_unavailable"})
                    else:
                        self._send(200, fn())
                elif path == _PREFIX + "onboarding":
                    fn = getattr(runtime, "onboarding_status", None)
                    if not callable(fn):
                        self._send(501, {"error": "onboarding_unavailable"})
                    else:
                        self._send(200, fn())
                elif path == _PREFIX + "diagnostics":
                    fn = getattr(runtime, "diagnostics_report", None)
                    if not callable(fn):
                        self._send(501, {"error": "diagnostics_unavailable"})
                    else:
                        self._send(200, fn())
                else:
                    self._send(404, {"error": "not_found"})
            except PermissionError as exc:
                payload = {"error": "action_denied", "message": _redigir_erro(str(exc))}
                motivo = getattr(exc, "motivo", None)
                if motivo:
                    payload["reason"] = str(motivo)
                self._send(403, payload)
            except Exception:
                self._send(500, {"error": "internal_error"})

        def do_POST(self):
            if not self._authorized():
                return
            path = self._path()
            if path is None:
                self._send(400, {"error": "query_not_supported"})
                return
            if not self._check_session_gate(path, method="POST"):
                return
            body = self._read_json()
            if body is None:
                return
            try:
                if path == _PREFIX + "unlock":
                    metodo = body.get("method")
                    if metodo == "hello" and set(body) == {"method"}:
                        self._send(200, runtime.unlock_hello())
                    elif (metodo == "pin" and set(body) == {"method", "pin"}
                          and isinstance(body["pin"], str) and 1 <= len(body["pin"]) <= 64):
                        self._send(200, runtime.unlock_pin(body["pin"]))
                    else:
                        self._send(400, {"error": "invalid_unlock_payload"})
                elif path == _PREFIX + "lock":
                    if body:
                        self._send(400, {"error": "empty_payload_required"})
                        return
                    self._send(200, runtime.lock())
                elif path == _PREFIX + "commands":
                    if set(body) != {"text"}:
                        self._send(400, {"error": "invalid_command_payload"})
                        return
                    text = body["text"]
                    if not isinstance(text, str) or not text.strip() or len(text) > _MAX_COMMAND:
                        self._send(400, {"error": "invalid_command_text"})
                        return
                    operation_id = runtime.submit_command(text)
                    self._send(202, {"operation_id": operation_id})
                elif path == _PREFIX + "fluxos/executar":
                    if set(body) != {"id"} or not isinstance(body.get("id"), str) or not _FLUXO_ID.fullmatch(body["id"]):
                        self._send(400, {"error": "invalid_workflow_payload"})
                        return
                    try:
                        operation_id = runtime.submit_fluxo(body["id"])
                    except LookupError:
                        self._send(404, {"error": "workflow_not_found"})
                        return
                    self._send(202, {"operation_id": operation_id})
                elif path == _PREFIX + "microphone":
                    if set(body) != {"paused"} or type(body["paused"]) is not bool:
                        self._send(400, {"error": "invalid_microphone_payload"})
                        return
                    paused = body["paused"]
                    if not runtime.set_microphone_paused(paused):
                        self._send(409, {"error": "microphone_state_not_confirmed"})
                        return
                    self._send(200, {"paused": paused})
                elif path == _PREFIX + "microphone/device":
                    if set(body) != {"device_id"} or (body["device_id"] is not None and not isinstance(body["device_id"], str)):
                        self._send(400, {"error": "invalid_microphone_device_payload"})
                        return
                    try:
                        self._send(200, runtime.select_microphone(body["device_id"]))
                    except LookupError:
                        self._send(409, {"error": "microphone_device_unavailable"})
                elif path == _PREFIX + "confirmations":
                    allowed = {"request_id", "approved", "pin", "operation_digest"}
                    if not {"request_id", "approved"}.issubset(body) or set(body) - allowed:
                        self._send(400, {"error": "invalid_confirmation_payload"})
                        return
                    if not isinstance(body["request_id"], str) or type(body["approved"]) is not bool:
                        self._send(400, {"error": "invalid_confirmation_payload"})
                        return
                    pin = body.get("pin")
                    if pin is not None and (not isinstance(pin, str) or len(pin) > 64):
                        self._send(400, {"error": "invalid_confirmation_payload"})
                        return
                    op_digest = body.get("operation_digest")
                    if op_digest is not None and not isinstance(op_digest, str):
                        self._send(400, {"error": "invalid_confirmation_payload"})
                        return
                    try:
                        accepted = runtime.answer_confirmation(
                            body["request_id"],
                            body["approved"],
                            pin,
                            operation_digest=op_digest,
                        )
                    except TypeError:
                        accepted = runtime.answer_confirmation(body["request_id"], body["approved"], pin)
                    if not accepted:
                        self._send(404, {"error": "confirmation_not_pending"})
                        return
                    self._send(200, {"accepted": True})
                elif path == _PREFIX + "emergency-stop":
                    if body:
                        self._send(400, {"error": "empty_payload_required"})
                        return
                    import seguranca
                    seguranca.parar_tudo()
                    self._send(200, {"stopped": True})
                elif path == _PREFIX + "autostart":
                    if set(body) != {"enabled"} or type(body["enabled"]) is not bool:
                        self._send(400, {"error": "invalid_autostart_payload"})
                        return
                    self._send(200, runtime.set_autostart(body["enabled"]))
                elif path == _PREFIX + "palco/fechar":
                    if body:
                        self._send(400, {"error": "empty_payload_required"})
                        return
                    self._send(200, runtime.fechar_palco())
                elif path == _PREFIX + "voz":
                    if set(body) - {"voz", "pitch", "rate", "modo", "barge_in_livre", "vozes_nuvem"}:
                        self._send(400, {"error": "invalid_voz_payload"})
                        return
                    if "modo" in body and (not isinstance(body["modo"], str) or body["modo"].strip().lower() not in {"auto", "live", "classico"}):
                        self._send(400, {"error": "invalid_voz_payload"})
                        return
                    if "barge_in_livre" in body and type(body["barge_in_livre"]) is not bool:
                        self._send(400, {"error": "invalid_voz_payload"})
                        return
                    if "vozes_nuvem" in body:
                        nuvem = body["vozes_nuvem"]
                        if (
                            not isinstance(nuvem, dict)
                            or set(nuvem) - {"ultron", "jarvis", "visao"}
                            or any(not isinstance(v, str) or len(v) > 128 or any(c.isspace() for c in v.strip()) for v in nuvem.values())
                        ):
                            self._send(400, {"error": "invalid_voz_payload"})
                            return
                    try:
                        self._send(200, runtime.voz_salvar(body))
                    except ValueError:
                        self._send(400, {"error": "invalid_voz_payload"})
                elif path == _PREFIX + "tarefas/cancelar":
                    if set(body) != {"id"} or not isinstance(body.get("id"), str) or not _TAREFA_ID.fullmatch(body["id"]):
                        self._send(400, {"error": "invalid_task_payload"})
                        return
                    try:
                        self._send(200, runtime.tarefa_cancelar(body["id"]))
                    except LookupError:
                        self._send(404, {"error": "task_not_found"})
                elif path == _PREFIX + "tarefas/aprovar":
                    if (
                        set(body) != {"id", "aprovada"}
                        or not isinstance(body.get("id"), str)
                        or not _TAREFA_ID.fullmatch(body["id"])
                        or type(body.get("aprovada")) is not bool
                    ):
                        self._send(400, {"error": "invalid_task_approval_payload"})
                        return
                    try:
                        self._send(200, runtime.tarefa_aprovar(body["id"], body["aprovada"]))
                    except PermissionError as exc:
                        if getattr(exc, "motivo", None):
                            raise
                        self._send(403, {"error": "session_locked"})
                    except LookupError:
                        self._send(404, {"error": "task_not_found"})
                    except RuntimeError:
                        self._send(409, {"error": "task_not_awaiting_approval"})
                elif path == _PREFIX + "voz/restaurar":
                    if body:
                        self._send(400, {"error": "empty_payload_required"})
                        return
                    self._send(200, runtime.voz_restaurar())
                elif path == _PREFIX + "voz/testar":
                    if set(body) - {"texto"}:
                        self._send(400, {"error": "invalid_voz_test_payload"})
                        return
                    self._send(200, runtime.voz_testar(str(body.get("texto") or "")))
                elif path == _PREFIX + "microfone/testar":
                    if body:
                        self._send(400, {"error": "empty_payload_required"})
                        return
                    self._send(200, runtime.microfone_testar())
                elif path == _PREFIX + "fluxos":
                    self._send(200, runtime.fluxos_listar())
                elif path == _PREFIX + "lembretes":
                    self._send(200, runtime.lembretes_listar())
                elif path == _PREFIX + "lembretes/cancelar":
                    if not self._cancelar_payload_valido(body):
                        self._send(400, {"error": "invalid_lembrete_payload"})
                        return
                    self._send(200, runtime.lembrete_cancelar(body.get("numero"), body.get("trecho")))
                elif path == _PREFIX + "agenda/cancelar":
                    if not self._cancelar_payload_valido(body):
                        self._send(400, {"error": "invalid_agenda_payload"})
                        return
                    self._send(200, runtime.agenda_cancelar(body.get("numero"), body.get("trecho")))
                elif path == _PREFIX + "agenda":
                    permitido = {"texto", "quando", "repetir"}
                    if (not set(body) <= permitido
                            or not isinstance(body.get("texto"), str)
                            or not 1 <= len(body["texto"].strip()) <= 300
                            or not isinstance(body.get("quando"), str)
                            or not body["quando"].strip()
                            or ("repetir" in body and not isinstance(body["repetir"], str))):
                        self._send(400, {"error": "invalid_agenda_payload"})
                        return
                    try:
                        self._send(200, runtime.agenda_criar(
                            body["texto"].strip(), body["quando"].strip(), body.get("repetir") or ""))
                    except ValueError:
                        self._send(400, {"error": "invalid_agenda_payload"})
                elif path == _PREFIX + "fatos":
                    permitido = {"id", "texto", "trecho"}
                    if not set(body) <= permitido or not ({"id"} & set(body)):
                        self._send(400, {"error": "invalid_fato_payload"})
                        return
                    if "texto" in body:
                        self._send(200, runtime.fatos_corrigir(body["id"], str(body["texto"])[:300]))
                    else:
                        self._send(200, runtime.fatos_apagar(body.get("id")))
                elif path == _PREFIX + "personalidade":
                    permitido = {"perfil", "tom", "ton", "tamanho", "tratamento", "tratamentos",
                                 "extras", "jeito", "jeitos", "perfis", "usuario", "saudacao"}
                    if set(body) - permitido:
                        self._send(400, {"error": "invalid_personalidade_payload"})
                        return
                    if "usuario" in body and not isinstance(body["usuario"], dict):
                        self._send(400, {"error": "invalid_personalidade_payload"})
                        return
                    if "saudacao" in body and type(body["saudacao"]) is not bool:
                        self._send(400, {"error": "invalid_personalidade_payload"})
                        return
                    if "jeito" in body and not isinstance(body["jeito"], str):
                        self._send(400, {"error": "invalid_personalidade_payload"})
                        return
                    self._send(200, runtime.personalidade_salvar(body))
                elif path == _PREFIX + "personalidade/restaurar":
                    if body:
                        self._send(400, {"error": "empty_payload_required"})
                        return
                    self._send(200, runtime.personalidade_restaurar())
                elif path == _PREFIX + "synthesis":
                    permitido_sync = {"unlock", "activeProfile", "activate", "sync", "reset_provoke", "konami_fusion"}
                    if set(body) - permitido_sync:
                        self._send(400, {"error": "invalid_synthesis_payload"})
                        return
                    if "konami_fusion" in body and type(body["konami_fusion"]) is not bool:
                        self._send(400, {"error": "invalid_synthesis_payload"})
                        return
                    if "unlock" in body and (not isinstance(body["unlock"], str) or body["unlock"].strip().lower() not in {"jarvis", "visao"}):
                        self._send(400, {"error": "invalid_synthesis_payload"})
                        return
                    if "activeProfile" in body and (not isinstance(body["activeProfile"], str) or body["activeProfile"].strip().lower() not in {"ultron", "jarvis", "visao"}):
                        self._send(400, {"error": "invalid_synthesis_payload"})
                        return
                    if "activate" in body and type(body["activate"]) is not bool:
                        self._send(400, {"error": "invalid_synthesis_payload"})
                        return
                    if "reset_provoke" in body and type(body["reset_provoke"]) is not bool:
                        self._send(400, {"error": "invalid_synthesis_payload"})
                        return
                    if "sync" in body and not isinstance(body["sync"], dict):
                        self._send(400, {"error": "invalid_synthesis_payload"})
                        return
                    self._send(200, runtime.synthesis_update(body))
                elif path == _PREFIX + "synthesis/provoke":
                    if set(body) != {"text"} or not isinstance(body.get("text"), str) or len(body["text"]) > _MAX_COMMAND:
                        self._send(400, {"error": "invalid_synthesis_payload"})
                        return
                    self._send(200, runtime.synthesis_provoke(body["text"]))
                elif path == _PREFIX + "skills/approve":
                    if set(body) != {"nome"} or not isinstance(body.get("nome"), str):
                        self._send(400, {"error": "invalid_skills_payload"})
                        return
                    try:
                        self._send(200, runtime.skills_aprovar(body["nome"]))
                    except ValueError as e:
                        self._send(409, {"error": "conflict", "detail": str(e)})
                elif path == _PREFIX + "skills/discard":
                    if set(body) != {"nome"} or not isinstance(body.get("nome"), str):
                        self._send(400, {"error": "invalid_skills_payload"})
                        return
                    self._send(200, runtime.skills_descartar(body["nome"]))
                elif path == _PREFIX + "update/apply":
                    if set(body) - {"restart_after"} or ("restart_after" in body and type(body["restart_after"]) is not bool):
                        self._send(400, {"error": "invalid_update_payload"})
                        return
                    self._send(202, runtime.update_and_restart())
                elif path == _PREFIX + "update/launch":
                    if body:
                        self._send(400, {"error": "empty_payload_required"})
                        return
                    if not runtime.launch_update():
                        self._send(409, {"error": "update_not_prepared"})
                        return
                    self._send(200, {"launched": True})
                elif path == _PREFIX + "update/rollback":
                    if body:
                        self._send(400, {"error": "empty_payload_required"})
                        return
                    if not runtime.rollback_update():
                        self._send(409, {"error": "no_backup_available"})
                        return
                    self._send(200, {"rolled_back": True})
                elif path == _PREFIX + "cofre":
                    import cofre
                    if set(body) != {"nome", "valor"}:
                        self._send(400, {"error": "invalid_cofre_payload"})
                        return
                    nome, valor = body["nome"], body["valor"]
                    if (not isinstance(nome, str) or not isinstance(valor, str)
                            or nome not in cofre.CREDENCIAIS or not 1 <= len(valor) <= 400):
                        self._send(400, {"error": "invalid_cofre_payload"})
                        return
                    self._send(200, runtime.cofre_guardar(nome, valor))
                elif path == _PREFIX + "cofre/remover":
                    import cofre
                    if set(body) != {"nome"} or body["nome"] not in cofre.CREDENCIAIS:
                        self._send(400, {"error": "invalid_cofre_payload"})
                        return
                    self._send(200, runtime.cofre_remover(body["nome"]))
                elif path == _PREFIX + "cofre/testar":
                    import cofre
                    if set(body) != {"nome"} or body["nome"] not in cofre.PROVEDORES:
                        self._send(400, {"error": "not_testable"})
                        return
                    self._send(200, runtime.cofre_testar(body["nome"]))
                elif path == _PREFIX + "conversation/clear":
                    if body:
                        self._send(400, {"error": "empty_payload_required"})
                        return
                    self._send(200, {"cleared": runtime.limpar_conversa()})
                elif path == _PREFIX + "bloco1":
                    if not isinstance(body, dict):
                        self._send(400, {"error": "invalid_bloco1_payload"})
                        return
                    self._send(200, runtime.atualizar_config_bloco1(body))
                elif path == _PREFIX + "bloco1/executar":
                    if not isinstance(body, dict) or not isinstance(body.get("acao"), str):
                        self._send(400, {"error": "invalid_bloco1_executar_payload"})
                        return
                    self._send(200, runtime.executar_acao_bloco1(body["acao"], body.get("params") or {}))
                elif path == _PREFIX + "bloco2":
                    if not isinstance(body, dict):
                        self._send(400, {"error": "invalid_bloco2_payload"})
                        return
                    self._send(200, runtime.atualizar_config_bloco2(body))
                elif path == _PREFIX + "bloco2/executar":
                    if not isinstance(body, dict) or not isinstance(body.get("acao"), str):
                        self._send(400, {"error": "invalid_bloco2_executar_payload"})
                        return
                    self._send(200, runtime.executar_acao_bloco2(body["acao"], body.get("params") or {}))
                elif path == _PREFIX + "mobile/pairing/rotate":
                    allowed = {"device_id", "killswitch_separado"}
                    if set(body) - allowed:
                        self._send(400, {"error": "invalid_mobile_pairing_payload"})
                        return
                    device_id = body.get("device_id")
                    if device_id is not None and not isinstance(device_id, str):
                        self._send(400, {"error": "invalid_mobile_pairing_payload"})
                        return
                    ks_sep = body.get("killswitch_separado", False)
                    if type(ks_sep) is not bool:
                        self._send(400, {"error": "invalid_mobile_pairing_payload"})
                        return
                    try:
                        self._send(200, runtime.mobile_pairing_rotate(device_id=device_id, killswitch_separado=ks_sep))
                    except ValueError as erro:
                        self._send(409, {"error": "no_reachable_ip", "message": str(erro)})
                elif path == _PREFIX + "mobile/pairing/revoke":
                    if set(body) - {"device_id"}:
                        self._send(400, {"error": "invalid_mobile_pairing_payload"})
                        return
                    device_id = body.get("device_id")
                    if device_id is not None and not isinstance(device_id, str):
                        self._send(400, {"error": "invalid_mobile_pairing_payload"})
                        return
                    self._send(200, runtime.mobile_pairing_revoke(device_id=device_id))
                elif path == _PREFIX + "mobile/firewall":
                    if body:
                        self._send(400, {"error": "empty_payload_required"})
                        return
                    fn = getattr(runtime, "mobile_firewall_configurar", None)
                    if not callable(fn):
                        self._send(501, {"error": "mobile_firewall_unavailable"})
                    else:
                        self._send(200, fn())
                elif path == _PREFIX + "mobile/telemetry/subscribe":
                    allowed = {"action", "device_id", "intervalMs", "reason"}
                    if set(body) - allowed or body.get("action") not in {"subscribe", "unsubscribe"}:
                        self._send(400, {"error": "invalid_telemetry_subscribe_payload"})
                        return
                    self._send(
                        200,
                        runtime.mobile_telemetry_subscribe(
                            body["action"],
                            device_id=body.get("device_id"),
                            interval_ms=int(body.get("intervalMs") or 1000),
                            reason=str(body.get("reason") or "manual"),
                        ),
                    )
                elif path == _PREFIX + "mobile/island":
                    self._send(200, runtime.mobile_island_push(body))
                elif path == _PREFIX + "mobile/md_sync":
                    self._send(200, runtime.mobile_md_sync(body))
                elif path == _PREFIX + "island/visibility":
                    allowed = {"visible", "expanded", "main_visible", "client_pid"}
                    if set(body) - allowed or type(body.get("visible")) is not bool:
                        self._send(400, {"error": "invalid_visibility_payload"})
                        return
                    if "expanded" in body and type(body["expanded"]) is not bool:
                        self._send(400, {"error": "invalid_visibility_payload"})
                        return
                    if "main_visible" in body and type(body["main_visible"]) is not bool:
                        self._send(400, {"error": "invalid_visibility_payload"})
                        return
                    if "client_pid" in body and (type(body["client_pid"]) is not int or body["client_pid"] <= 0):
                        self._send(400, {"error": "invalid_visibility_payload"})
                        return
                    fn = getattr(runtime, "set_island_visibility", None)
                    if callable(fn):
                        res = fn(
                            body["visible"],
                            expanded=body.get("expanded", False),
                            main_visible=body.get("main_visible"),
                            client_pid=body.get("client_pid"),
                        )
                        self._send(200, res)
                    else:
                        self._send(200, {"visible": body["visible"], "fallback": True})
                elif path == _PREFIX + "audio/mixer":
                    allowed = {"target", "volume", "muted"}
                    if set(body) - allowed or not isinstance(body.get("target"), str) or not body["target"].strip() or len(body["target"]) > 120:
                        self._send(400, {"error": "invalid_mixer_payload"})
                        return
                    if "volume" in body and body["volume"] is not None and (type(body["volume"]) is not int or not 0 <= body["volume"] <= 100):
                        self._send(400, {"error": "invalid_mixer_payload"})
                        return
                    if "muted" in body and body["muted"] is not None and type(body["muted"]) is not bool:
                        self._send(400, {"error": "invalid_mixer_payload"})
                        return
                    if body.get("volume") is None and body.get("muted") is None:
                        self._send(400, {"error": "invalid_mixer_payload"})
                        return
                    fn = getattr(runtime, "audio_mixer_set", None)
                    if not callable(fn):
                        self._send(501, {"error": "audio_mixer_unavailable"})
                    else:
                        self._send(200, fn(body))
                elif path == _PREFIX + "media/control":
                    if set(body) != {"action"} or body.get("action") not in {"play_pause", "next", "previous"}:
                        self._send(400, {"error": "invalid_media_control_payload"})
                        return
                    fn = getattr(runtime, "media_control", None)
                    if not callable(fn):
                        self._send(501, {"error": "media_control_unavailable"})
                    else:
                        self._send(200, fn(body["action"]))
                elif path == _PREFIX + "system/keep-awake":
                    if set(body) != {"enabled"} or type(body.get("enabled")) is not bool:
                        self._send(400, {"error": "invalid_keep_awake_payload"})
                        return
                    fn = getattr(runtime, "set_keep_awake", None)
                    if not callable(fn):
                        self._send(501, {"error": "keep_awake_unavailable"})
                    else:
                        self._send(200, fn(body["enabled"]))
                elif path == _PREFIX + "island/shelf":
                    if set(body) != {"action", "paths"} or body.get("action") not in {"analyze", "obsidian", "mobile"}:
                        self._send(400, {"error": "invalid_shelf_payload"})
                        return
                    paths = body.get("paths")
                    if not isinstance(paths, list) or not paths or len(paths) > 5 or not all(isinstance(p, str) and p.strip() for p in paths):
                        self._send(400, {"error": "invalid_shelf_paths"})
                        return
                    fn = getattr(runtime, "processar_shelf_drop", None)
                    if not callable(fn):
                        self._send(501, {"error": "shelf_unavailable"})
                    else:
                        self._send(200, fn(body["action"], paths))
                elif path == _PREFIX + "onboarding/provider":
                    allowed = {"provider", "api_key", "make_primary"}
                    if set(body) - allowed or not isinstance(body.get("provider"), str):
                        self._send(400, {"error": "invalid_onboarding_provider_payload"})
                        return
                    if "api_key" in body and not isinstance(body["api_key"], str):
                        self._send(400, {"error": "invalid_onboarding_provider_payload"})
                        return
                    if "make_primary" in body and type(body["make_primary"]) is not bool:
                        self._send(400, {"error": "invalid_onboarding_provider_payload"})
                        return
                    self._send(200, runtime.onboarding_set_provider(
                        body["provider"],
                        body.get("api_key", ""),
                        make_primary=body.get("make_primary", True),
                    ))
                elif path == _PREFIX + "onboarding/test-ai":
                    if set(body) - {"provider"} or ("provider" in body and body["provider"] is not None and not isinstance(body["provider"], str)):
                        self._send(400, {"error": "invalid_onboarding_test_payload"})
                        return
                    self._send(200, runtime.onboarding_test_ai(body.get("provider")))
                elif path == _PREFIX + "onboarding/pin":
                    allowed = {"pin", "current_pin"}
                    if set(body) - allowed or not isinstance(body.get("pin"), str):
                        self._send(400, {"error": "invalid_onboarding_pin_payload"})
                        return
                    if "current_pin" in body and body["current_pin"] is not None and not isinstance(body["current_pin"], str):
                        self._send(400, {"error": "invalid_onboarding_pin_payload"})
                        return
                    self._send(200, runtime.onboarding_set_pin(body["pin"], current_pin=body.get("current_pin")))
                elif path == _PREFIX + "onboarding/complete":
                    allowed = {"diagnostic_mode", "skipped_steps"}
                    if set(body) - allowed:
                        self._send(400, {"error": "invalid_onboarding_complete_payload"})
                        return
                    if "diagnostic_mode" in body and type(body["diagnostic_mode"]) is not bool:
                        self._send(400, {"error": "invalid_onboarding_complete_payload"})
                        return
                    if "skipped_steps" in body and not isinstance(body["skipped_steps"], list):
                        self._send(400, {"error": "invalid_onboarding_complete_payload"})
                        return
                    self._send(200, runtime.onboarding_complete(
                        diagnostic_mode=body.get("diagnostic_mode", False),
                        skipped_steps=body.get("skipped_steps"),
                    ))
                elif path == _PREFIX + "onboarding/reopen":
                    if body:
                        self._send(400, {"error": "empty_payload_required"})
                        return
                    self._send(200, runtime.onboarding_reopen())
                elif path == _PREFIX + "shutdown":
                    if body:
                        self._send(400, {"error": "empty_payload_required"})
                        return
                    try:
                        import seguranca
                        seguranca.log_seg("desktop", "shutdown", "-", "ALLOW", "user_requested")
                    except Exception:
                        pass
                    runtime.request_shutdown()
                    self._send(202, {"shutdown_requested": True})
                else:
                    self._send(404, {"error": "not_found"})
            except PermissionError as exc:
                payload = {"error": "action_denied", "message": _redigir_erro(str(exc))}
                motivo = getattr(exc, "motivo", None)
                if motivo:
                    payload["reason"] = str(motivo)
                self._send(403, payload)
            except ValueError as exc:
                self._send(400, {"error": "invalid_request", "message": _redigir_erro(str(exc))})
            except RuntimeError:
                self._send(409, {"error": "operation_unavailable"})
            except Exception:
                self._send(500, {"error": "internal_error"})

        def _method_not_allowed(self):
            if not self._authorized():
                return
            self._send(405, {"error": "method_not_allowed"})

        do_PUT = _method_not_allowed
        do_DELETE = _method_not_allowed
        do_OPTIONS = _method_not_allowed

    try:
        server = _Server((host, port), Handler)
    except OSError:
        if port == 0:
            raise
        # Porta preferida ocupada: qualquer porta livre do loopback serve.
        server = _Server((host, 0), Handler)
    actual_host, actual_port = server.server_address[:2]
    return server, f"http://{actual_host}:{actual_port}"
