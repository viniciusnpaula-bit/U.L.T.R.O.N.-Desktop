"""Servidor HTTP LAN + WebSocket RPC (bridge_protocol.json) autenticado por HMAC-SHA256 para U.L.T.R.O.N. Mobile."""
from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import math
import re
import secrets
import socket
import struct
import threading
import time
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import psutil

import config
import desktop_api
import mobile_bridge
import mobile_pairing
import obsidian
import personalidade
import seguranca
import unlocks_state
from mobile_bridge import MobileBridgeError, MobileReverseBridge
from mobile_commands import CommandError, MobileCommandDispatcher

_MAX_BODY = 64 * 1024
_MAX_WS_FRAME_BYTES = 1024 * 1024
_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
NONCE_RE = re.compile(r"^[0-9a-fA-F]{32}$")
_HEX64_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_KS_SIG_RE = re.compile(r"^sha256=([0-9a-fA-F]{64})$", re.IGNORECASE)
_PROMPT_BOUNDARY_KEYS = frozenset({
    "system_prompt", "systemprompt", "prompts", "tool_registry",
    "toolregistry", "tools_schema", "llm_messages", "inference_pipeline",
})


def canonical_payload_json(payload: dict) -> str:
    """JSON compacto canônico (chaves ordenadas) usado na assinatura bridge_protocol.json."""
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def verify_ws_envelope_signature(
    shared_secret: str,
    timestamp: str,
    nonce: str,
    payload: dict,
    signature: str,
) -> bool:
    """Valida assinatura `sha256=<hex>` sobre `${timestamp}.${nonce}.${canonicalPayloadJson}`."""
    match = _KS_SIG_RE.fullmatch(str(signature or "").strip())
    if not match:
        return False
    provided = match.group(1).lower()
    canonical = canonical_payload_json(payload)
    expected_canonical = compute_command_signature(shared_secret, timestamp, nonce, canonical)
    if hmac.compare_digest(provided, expected_canonical):
        return True
    compact = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    expected_compact = compute_command_signature(shared_secret, timestamp, nonce, compact)
    return hmac.compare_digest(provided, expected_compact)


def build_ws_envelope(
    shared_secret: str,
    device_id: str,
    method: str,
    payload: dict,
    *,
    msg_type: str = "request",
    msg_id: str | None = None,
    ok: bool | None = None,
    error: dict | None = None,
    now_fn=None,
) -> dict:
    """Constrói envelope `ultron-bridge/2.0` assinado com HMAC-SHA256."""
    agora = now_fn() if now_fn is not None else time.time()
    ts_str = str(int(agora * 1000))
    nonce = secrets.token_hex(16)
    body_payload = payload if isinstance(payload, dict) else {}
    sig = compute_command_signature(shared_secret, ts_str, nonce, canonical_payload_json(body_payload))
    env: dict = {
        "protocol": mobile_bridge.BRIDGE_PROTOCOL,
        "type": msg_type,
        "id": msg_id or uuid.uuid4().hex[:24],
        "method": method,
        "device_id": device_id,
        "timestamp": ts_str,
        "nonce": nonce,
        "signature": f"sha256={sig}",
        "payload": body_payload,
    }
    if ok is not None:
        env["ok"] = bool(ok)
    if error is not None:
        env["error"] = error
    return env


def _ws_recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise EOFError("ws_eof")
        buf.extend(chunk)
    return bytes(buf)


def _ws_read_frame(sock: socket.socket, max_bytes: int = _MAX_WS_FRAME_BYTES) -> tuple[bool, int, bytes]:
    hdr = _ws_recv_exact(sock, 2)
    b1, b2 = hdr[0], hdr[1]
    fin = bool(b1 & 0x80)
    opcode = b1 & 0x0F
    masked = bool(b2 & 0x80)
    length = b2 & 0x7F
    if length == 126:
        (length,) = struct.unpack("!H", _ws_recv_exact(sock, 2))
    elif length == 127:
        (length,) = struct.unpack("!Q", _ws_recv_exact(sock, 8))
    if length > max_bytes:
        raise ValueError("ws_payload_too_large")
    mask_key = _ws_recv_exact(sock, 4) if masked else b""
    data = _ws_recv_exact(sock, length) if length else b""
    if masked and data:
        data = bytes(b ^ mask_key[i & 3] for i, b in enumerate(data))
    return fin, opcode, data


def _ws_write_frame(sock: socket.socket, opcode: int, payload: bytes = b"") -> None:
    n = len(payload)
    header = bytearray([0x80 | (opcode & 0x0F)])
    if n < 126:
        header.append(n)
    elif n < 65536:
        header.append(126)
        header.extend(struct.pack("!H", n))
    else:
        header.append(127)
        header.extend(struct.pack("!Q", n))
    sock.sendall(bytes(header) + payload)


def _collect_telemetry_sample(subscription_id: str, now_ms: int) -> dict:
    mem = psutil.virtual_memory()
    try:
        cpu = round(float(psutil.cpu_percent(interval=0.0)), 1)
    except Exception:
        cpu = None
    try:
        bat = psutil.sensors_battery()
    except Exception:
        bat = None
    bat_level = int(max(0, min(100, round(float(bat.percent))))) if bat is not None else 100
    is_charging = bool(bat.power_plugged) if bat is not None else True
    try:
        uptime_ms = max(0, int((time.time() - psutil.boot_time()) * 1000))
    except Exception:
        uptime_ms = 0
    return {
        "subscriptionId": subscription_id,
        "sampledAtMs": int(now_ms),
        "batteryLevel": bat_level,
        "isCharging": is_charging,
        "batteryTempC": None,
        "ramUsedMb": int(mem.used // (1024 * 1024)),
        "ramTotalMb": int(mem.total // (1024 * 1024)),
        "ramFreeMb": int(mem.available // (1024 * 1024)),
        "cpuLoadPct": cpu,
        "wifiConnected": True,
        "cellularConnected": False,
        "networkType": "wifi",
        "torchOn": False,
        "volumePercent": 50,
        "ringerMode": "normal",
        "activeProfile": personalidade.perfil_ativo_id(),
        "discreetMode": False,
        "uptimeMs": uptime_ms,
    }


def compute_command_signature(shared_secret: str, timestamp: str, nonce: str, raw_body: str) -> str:
    """HMAC-SHA256 hex lowercase sobre f'{timestamp}.{nonce}.{raw_body}'."""
    mensagem = f"{timestamp}.{nonce}.{raw_body}".encode("utf-8")
    return hmac.new(shared_secret.encode("utf-8"), mensagem, hashlib.sha256).hexdigest().lower()


def compute_raw_signature(secret: str, raw_body: str) -> str:
    """HMAC-SHA256 hex lowercase sobre o raw_body UTF-8."""
    return hmac.new(secret.encode("utf-8"), raw_body.encode("utf-8"), hashlib.sha256).hexdigest().lower()


def sign_response(
    shared_secret: str,
    raw_body: str,
    now_fn=None,
    *,
    resp_ts: str | None = None,
    resp_nonce: str | None = None,
) -> dict[str, str]:
    """Gera cabeçalhos HMAC de resposta compatíveis com DesktopPairingService.verifyResponseSignature."""
    if resp_ts is None:
        agora = now_fn() if now_fn is not None else time.time()
        resp_ts = str(int(agora * 1000))
    if resp_nonce is None:
        resp_nonce = secrets.token_hex(16)
    sig = compute_command_signature(shared_secret, resp_ts, resp_nonce, raw_body)
    return {
        "X-Ultron-Signature": f"sha256={sig}",
        "X-Ultron-Timestamp": resp_ts,
        "X-Ultron-Nonce": resp_nonce,
    }


def is_private_client_ip(addr: str) -> bool:
    """Aceita IPs privados RFC1918/ULA, Tailscale (100.64.0.0/10) ou loopback; rejeita públicos, 0.0.0.0 e link-local."""
    limpo = str(addr or "").strip()
    if limpo.startswith("[") and limpo.endswith("]"):
        limpo = limpo[1:-1]
    if "%" in limpo:
        limpo = limpo.split("%", 1)[0]
    try:
        ip = ipaddress.ip_address(limpo)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if ip.is_link_local or ip.is_unspecified or ip.is_multicast:
        return False
    return bool(ip.is_private or ip.is_loopback or mobile_pairing.is_tailscale_ip(str(ip)))


def _parse_iso8601_utc(texto: str) -> float | None:
    if not isinstance(texto, str):
        return None
    limpo = texto.strip()
    if not limpo or len(limpo) > 64:
        return None
    if limpo.endswith("Z") or limpo.endswith("z"):
        limpo = limpo[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(limpo)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return None
    return dt.timestamp()


class NonceStore:
    """Cache em memória com TTL e teto de capacidade para bloqueio anti-replay."""

    def __init__(self, ttl_s: float = 120.0, max_entries: int = 10000):
        self._ttl_s = max(1.0, float(ttl_s))
        self._max_entries = max(100, int(max_entries))
        self._entries: dict[str, float] = {}
        self._lock = threading.Lock()

    def check_and_mark(self, key: str, now: float | None = None) -> bool:
        """Retorna True se o nonce for inédito e válido; False em caso de replay."""
        agora = float(time.time() if now is None else now)
        with self._lock:
            expiradas = [k for k, exp in self._entries.items() if exp <= agora]
            for k in expiradas:
                self._entries.pop(k, None)
            if key in self._entries:
                return False
            if len(self._entries) >= self._max_entries:
                excesso = len(self._entries) - self._max_entries + 1
                mais_antigos = sorted(self._entries.items(), key=lambda item: item[1])[:excesso]
                for k, _ in mais_antigos:
                    self._entries.pop(k, None)
            self._entries[key] = agora + self._ttl_s
            return True


class _MobileServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    mobile_bridge: MobileReverseBridge | None = None

    def shutdown(self):
        bridge = getattr(self, "mobile_bridge", None)
        if bridge is not None:
            bridge.close()
        super().shutdown()


def detectar_conflito_porta_loopback(port: int, bind_host: str = "0.0.0.0") -> dict | None:
    """Detecta se outro processo já escuta em 127.0.0.1:<port> quando o bind será wildcard."""
    if port <= 0 or bind_host not in {"0.0.0.0", "::"}:
        return None
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.15):
            pass
    except OSError:
        return None
    return {
        "port": port,
        "loopback_occupied": True,
        "env_override": "ULTRON_MOBILE_PORT",
        "message": (
            f"Outro processo já ocupa 127.0.0.1:{port}; tráfego LAN continua ativo, "
            "mas chamadas loopback podem colidir. Configure ULTRON_MOBILE_PORT para usar outra porta."
        ),
    }


def _validate_bind_host(bind_host: str, allow_non_private: bool) -> str:
    """Garante que a ponte Mobile nunca exponha bind em IP/domínio público sem proteção."""
    limpo = str(bind_host or "").strip() or "0.0.0.0"
    if allow_non_private:
        return limpo
    if limpo in {"0.0.0.0", "::", "127.0.0.1", "::1", "localhost"}:
        return limpo
    if is_private_client_ip(limpo) or mobile_pairing.is_reachable_mobile_host(limpo):
        return limpo
    raise ValueError(f"Bind em endereço público não permitido para a ponte Mobile: {limpo}")


def create_mobile_server(
    runtime=None,
    host: str | None = None,
    port: int | None = None,
    *,
    clock_skew_s: int | None = None,
    allow_non_private: bool | None = None,
    now_fn=None,
    dispatcher: MobileCommandDispatcher | None = None,
    pairing_module=None,
    bridge: MobileReverseBridge | None = None,
    ws_heartbeat_timeout_s: float = 15.0,
    ws_telemetry_interval_scale: float = 1.0,
):
    """Cria o servidor HTTP LAN autenticado para o U.L.T.R.O.N. Mobile."""
    bind_host = str(config.MOBILE_HOST if host is None else host).strip() or "0.0.0.0"
    bind_port = int(config.MOBILE_PORT if port is None else port)
    skew_s = int(config.MOBILE_CLOCK_SKEW_S if clock_skew_s is None else clock_skew_s)
    permitir_externo = bool(
        config.MOBILE_ALLOW_NON_PRIVATE if allow_non_private is None else allow_non_private
    )
    bind_host = _validate_bind_host(bind_host, permitir_externo)
    port_conflict = detectar_conflito_porta_loopback(bind_port, bind_host) if bind_port > 0 else None
    if port_conflict:
        seguranca.log.warning("Conflito na porta loopback 127.0.0.1:%d ao subir ponte Mobile.", bind_port)
        seguranca.log_seg("mobile", "network", seguranca.MEDIO, "WARN", "loopback_port_conflict", {"port": bind_port})
    relogio = now_fn or time.time
    pairing = pairing_module or mobile_pairing
    active_dispatcher = dispatcher or MobileCommandDispatcher(runtime=runtime)
    active_bridge = bridge if bridge is not None else mobile_bridge.get_bridge()
    active_bridge.reopen()
    nonce_store = NonceStore(ttl_s=max(120, skew_s * 2))

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = f"ULTRONMobileBridge/{desktop_api._obter_versao()}"
        sys_version = ""

        def log_message(self, _format, *_args):
            return

        def _drenar_corpo(self, limite: int = 64 * 1024, espera: float = 0.2):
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

        def _send(
            self,
            status: int,
            data: dict,
            *,
            sign_secret: str | None = None,
            killswitch_mode: bool = False,
            resp_ts: str | None = None,
            resp_nonce: str | None = None,
        ):
            self._drenar_corpo()
            raw_str = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
            payload = raw_str.encode("utf-8")
            try:
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(payload)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "close")
                if sign_secret:
                    if killswitch_mode:
                        sig = compute_raw_signature(sign_secret, raw_str)
                        self.send_header("X-Ultron-Signature", f"sha256={sig}")
                        self.send_header(
                            "X-Ultron-Timestamp",
                            datetime.fromtimestamp(relogio(), tz=timezone.utc).isoformat(),
                        )
                    else:
                        headers_sig = sign_response(
                            sign_secret,
                            raw_str,
                            now_fn=relogio,
                            resp_ts=resp_ts,
                            resp_nonce=resp_nonce,
                        )
                        for header_k, header_v in headers_sig.items():
                            self.send_header(header_k, header_v)
                self.end_headers()
                self.wfile.write(payload)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                pass

        def _send_no_content(self):
            self._drenar_corpo()
            try:
                self.send_response(204)
                self.send_header("Content-Length", "0")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "close")
                self.end_headers()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                pass

        def _check_client_ip(self) -> bool:
            if permitir_externo:
                return True
            client_ip = self.client_address[0] if self.client_address else ""
            if not is_private_client_ip(client_ip):
                seguranca.log_seg(
                    "mobile", "network", seguranca.ALTO, seguranca.DENY,
                    "non_private_client_ip", usuario=client_ip,
                )
                self._send(403, {"ok": False, "error": "lan_client_required"})
                return False
            return True

        def _read_raw_body(self) -> str | None:
            content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
            if content_type != "application/json":
                self._send(415, {"ok": False, "error": "application_json_required"})
                return None
            try:
                length = int(self.headers.get("Content-Length", ""))
            except (TypeError, ValueError):
                self._send(400, {"ok": False, "error": "invalid_content_length"})
                return None
            if length <= 0:
                self._send(400, {"ok": False, "error": "empty_body" if length == 0 else "invalid_content_length"})
                return None
            if length > _MAX_BODY:
                self._send(413, {"ok": False, "error": "request_too_large"})
                return None
            raw_bytes = self.rfile.read(length)
            self._corpo_lido = True
            if len(raw_bytes) != length:
                self._send(400, {"ok": False, "error": "incomplete_body"})
                return None
            try:
                return raw_bytes.decode("utf-8")
            except UnicodeDecodeError:
                self._send(400, {"ok": False, "error": "invalid_utf8"})
                return None

        def _authenticate_headers(self, raw_body: str) -> tuple[str, str, str, str] | None:
            if not pairing.tem_pareamento_ativo():
                seguranca.log_seg(
                    "mobile", "auth", seguranca.ALTO, seguranca.DENY,
                    "pairing_not_configured",
                )
                self._send(503, {"ok": False, "error": "pairing_not_configured"})
                return None

            h_device = (self.headers.get("X-Ultron-Device") or "").strip()
            h_ts = (self.headers.get("X-Ultron-Timestamp") or "").strip()
            h_nonce = (self.headers.get("X-Ultron-Nonce") or "").strip()
            h_sig = (self.headers.get("X-Ultron-Signature") or "").strip()
            if not all((h_device, h_ts, h_nonce, h_sig)):
                seguranca.log_seg(
                    "mobile", "auth", seguranca.ALTO, seguranca.DENY,
                    "missing_auth_headers", usuario=h_device or "unknown",
                )
                self._send(401, {"ok": False, "error": "missing_auth_headers"})
                return None

            if not NONCE_RE.fullmatch(h_nonce):
                seguranca.log_seg(
                    "mobile", "auth", seguranca.ALTO, seguranca.DENY,
                    "invalid_nonce", usuario=h_device,
                )
                self._send(401, {"ok": False, "error": "invalid_nonce"})
                return None

            if not (h_ts.isascii() and h_ts.isdigit()):
                seguranca.log_seg(
                    "mobile", "auth", seguranca.ALTO, seguranca.DENY,
                    "invalid_timestamp", usuario=h_device,
                )
                self._send(401, {"ok": False, "error": "timestamp_expired"})
                return None
            ts_ms = int(h_ts)
            now_ms = int(relogio() * 1000)
            if abs(now_ms - ts_ms) > skew_s * 1000:
                seguranca.log_seg(
                    "mobile", "auth", seguranca.ALTO, seguranca.DENY,
                    "timestamp_expired", usuario=h_device,
                )
                self._send(401, {"ok": False, "error": "timestamp_expired"})
                return None

            shared_secret = pairing.obter_segredo_dispositivo(h_device)
            if not shared_secret:
                seguranca.log_seg(
                    "mobile", "auth", seguranca.ALTO, seguranca.DENY,
                    "device_not_paired", usuario=h_device,
                )
                self._send(401, {"ok": False, "error": "unauthorized_device"})
                return None

            provided_sig = re.sub(r"^sha256=", "", h_sig, flags=re.IGNORECASE).lower()
            if not _HEX64_RE.fullmatch(provided_sig):
                seguranca.log_seg(
                    "mobile", "auth", seguranca.ALTO, seguranca.DENY,
                    "invalid_signature", usuario=h_device,
                )
                self._send(401, {"ok": False, "error": "invalid_signature"})
                return None
            expected_sig = compute_command_signature(shared_secret, h_ts, h_nonce, raw_body)
            if not hmac.compare_digest(provided_sig, expected_sig):
                seguranca.log_seg(
                    "mobile", "auth", seguranca.ALTO, seguranca.DENY,
                    "invalid_signature", usuario=h_device,
                )
                self._send(401, {"ok": False, "error": "invalid_signature"})
                return None

            return h_device, h_ts, h_nonce, shared_secret

        def _parse_signed_json(self, raw_body: str, h_device: str, h_ts: str, h_nonce: str, shared_secret: str) -> dict | None:
            try:
                body = json.loads(raw_body)
            except ValueError:
                self._send(400, {"ok": False, "error": "invalid_json"}, sign_secret=shared_secret)
                return None
            if not isinstance(body, dict):
                self._send(400, {"ok": False, "error": "json_object_required"}, sign_secret=shared_secret)
                return None

            if body.get("device_id") != h_device:
                seguranca.log_seg(
                    "mobile", "auth", seguranca.ALTO, seguranca.DENY,
                    "device_mismatch", usuario=h_device,
                )
                self._send(403, {"ok": False, "error": "device_mismatch"}, sign_secret=shared_secret)
                return None

            body_ts = body.get("timestamp")
            if body_ts is None or str(body_ts) != h_ts:
                self._send(400, {"ok": False, "error": "timestamp_mismatch"}, sign_secret=shared_secret)
                return None

            if body.get("nonce") != h_nonce:
                self._send(400, {"ok": False, "error": "nonce_mismatch"}, sign_secret=shared_secret)
                return None
            return body

        def _handle_command(self):
            raw_body = self._read_raw_body()
            if raw_body is None:
                return
            auth = self._authenticate_headers(raw_body)
            if auth is None:
                return
            h_device, h_ts, h_nonce, shared_secret = auth
            body = self._parse_signed_json(raw_body, h_device, h_ts, h_nonce, shared_secret)
            if body is None:
                return

            command = body.get("command")
            if not isinstance(command, str) or not command.strip():
                self._send(400, {"ok": False, "error": "invalid_command"}, sign_secret=shared_secret)
                return

            args = body.get("args", {})
            if not isinstance(args, dict):
                self._send(400, {"ok": False, "error": "invalid_args"}, sign_secret=shared_secret)
                return

            if not nonce_store.check_and_mark(f"dev:{h_device}:{h_nonce}", now=relogio()):
                seguranca.log_seg(
                    "mobile", "auth", seguranca.ALTO, seguranca.DENY,
                    "nonce_replay", usuario=h_device,
                )
                self._send(401, {"ok": False, "error": "nonce_replay"}, sign_secret=shared_secret)
                return

            client_ip = self.client_address[0] if self.client_address else ""
            local_ip = ""
            try:
                sockname = self.connection.getsockname()
                if sockname:
                    local_ip = str(sockname[0] or "")
            except Exception:
                local_ip = ""
            cmd_norm = command.strip().upper()
            active_bridge.record_activity(
                h_device,
                kind="ping" if cmd_norm == "PING" else "command",
                client_ip=client_ip,
            )

            try:
                try:
                    resultado = active_dispatcher.dispatch(
                        h_device,
                        command,
                        args,
                        client_ip=client_ip,
                        local_ip=local_ip,
                    )
                except TypeError:
                    resultado = active_dispatcher.dispatch(h_device, command, args)
                self._send(200, resultado, sign_secret=shared_secret)
            except CommandError as err:
                self._send(
                    err.status_code,
                    {"ok": False, "error": err.error_code, "message": err.message},
                    sign_secret=shared_secret,
                )
            except Exception as exc:
                seguranca.log.warning("Falha interna ao executar comando mobile (%s).", type(exc).__name__)
                self._send(500, {"ok": False, "error": "internal_error"}, sign_secret=shared_secret)

        def _handle_poll(self, query: str):
            qs = parse_qs(query, keep_blank_values=True)
            wait_s = mobile_bridge.POLL_WAIT_DEFAULT_S
            if "wait_s" in qs:
                raw_wait = (qs["wait_s"][0] or "").strip()
                try:
                    num_wait = float(raw_wait)
                    if not math.isfinite(num_wait):
                        raise ValueError("non_finite")
                    parsed_wait = int(num_wait)
                except ValueError:
                    seguranca.log_seg(
                        "mobile", "poll", seguranca.MEDIO, seguranca.DENY,
                        "invalid_wait_s",
                    )
                    self._send(400, {"ok": False, "error": "invalid_wait_s"})
                    return
                wait_s = min(max(parsed_wait, mobile_bridge.POLL_WAIT_MIN_S), mobile_bridge.POLL_WAIT_MAX_S)

            auth = self._authenticate_headers("")
            if auth is None:
                return
            h_device, _h_ts, h_nonce, shared_secret = auth

            if not nonce_store.check_and_mark(f"dev:{h_device}:{h_nonce}", now=relogio()):
                seguranca.log_seg(
                    "mobile", "auth", seguranca.ALTO, seguranca.DENY,
                    "nonce_replay", usuario=h_device,
                )
                self._send(401, {"ok": False, "error": "nonce_replay"}, sign_secret=shared_secret)
                return

            client_ip = self.client_address[0] if self.client_address else ""
            if active_bridge.record_poll(h_device, client_ip=client_ip):
                seguranca.log_seg(
                    "mobile", "poll", seguranca.BAIXO, seguranca.ALLOW,
                    "connected", usuario=h_device,
                )

            cmd = active_bridge.poll_next(h_device, wait_s=wait_s)
            if cmd is None:
                self._send_no_content()
                return

            seguranca.log_seg(
                "mobile", "poll_dispatch", seguranca.BAIXO, seguranca.ALLOW,
                cmd["command"], args=cmd["args"], usuario=h_device,
            )
            resp_ts = str(int(relogio() * 1000))
            resp_nonce = secrets.token_hex(16)
            payload = {
                "command_id": cmd["command_id"],
                "device_id": cmd["device_id"],
                "command": cmd["command"],
                "args": cmd["args"],
                "timestamp": resp_ts,
                "nonce": resp_nonce,
            }
            self._send(
                200,
                payload,
                sign_secret=shared_secret,
                resp_ts=resp_ts,
                resp_nonce=resp_nonce,
            )

        def _handle_result(self):
            raw_body = self._read_raw_body()
            if raw_body is None:
                return
            auth = self._authenticate_headers(raw_body)
            if auth is None:
                return
            h_device, h_ts, h_nonce, shared_secret = auth
            body = self._parse_signed_json(raw_body, h_device, h_ts, h_nonce, shared_secret)
            if body is None:
                return

            command_id = body.get("command_id")
            if not isinstance(command_id, str) or not command_id.strip():
                self._send(400, {"ok": False, "error": "invalid_command_id"}, sign_secret=shared_secret)
                return
            if not isinstance(body.get("ok"), bool):
                self._send(400, {"ok": False, "error": "invalid_ok_flag"}, sign_secret=shared_secret)
                return

            if not nonce_store.check_and_mark(f"dev:{h_device}:{h_nonce}", now=relogio()):
                seguranca.log_seg(
                    "mobile", "auth", seguranca.ALTO, seguranca.DENY,
                    "nonce_replay", usuario=h_device,
                )
                self._send(401, {"ok": False, "error": "nonce_replay"}, sign_secret=shared_secret)
                return

            client_ip = self.client_address[0] if self.client_address else ""
            active_bridge.record_activity(h_device, kind="result", client_ip=client_ip)
            accepted, reason = active_bridge.submit_result(h_device, body)
            if not accepted:
                status = 403 if reason == "device_mismatch" else (409 if reason == "duplicate_result" else 404)
                seguranca.log_seg(
                    "mobile", "result", seguranca.MEDIO, seguranca.DENY,
                    reason, usuario=h_device,
                )
                self._send(status, {"ok": False, "error": reason}, sign_secret=shared_secret)
                return

            seguranca.log_seg(
                "mobile",
                "result",
                seguranca.BAIXO,
                seguranca.ALLOW,
                reason,
                args={"command": str(body.get("command") or ""), "ok": body.get("ok")},
                usuario=h_device,
            )
            self._send(
                200,
                {"ok": True, "accepted": True, "command_id": command_id.strip()},
                sign_secret=shared_secret,
            )

        def _handle_killswitch(self):
            raw_body = self._read_raw_body()
            if raw_body is None:
                return
            candidates = pairing.obter_segredos_killswitch()
            if not candidates:
                seguranca.log_seg(
                    "mobile", "killswitch", seguranca.CRITICO, seguranca.DENY,
                    "killswitch_not_configured",
                )
                self._send(503, {"ok": False, "error": "killswitch_not_configured"})
                return

            h_sig = (self.headers.get("X-Ultron-Signature") or "").strip()
            h_ts = (self.headers.get("X-Ultron-Timestamp") or "").strip()
            sig_match = _KS_SIG_RE.fullmatch(h_sig)
            if not sig_match or not h_ts:
                seguranca.log_seg(
                    "mobile", "killswitch", seguranca.CRITICO, seguranca.DENY,
                    "invalid_signature_header",
                )
                self._send(401, {"ok": False, "error": "invalid_signature_header"})
                return
            provided_hex = sig_match.group(1).lower()

            ts_epoch = _parse_iso8601_utc(h_ts)
            if ts_epoch is None or abs(relogio() - ts_epoch) > skew_s:
                seguranca.log_seg(
                    "mobile", "killswitch", seguranca.CRITICO, seguranca.DENY,
                    "timestamp_expired",
                )
                self._send(401, {"ok": False, "error": "timestamp_expired"})
                return

            matched_label = None
            matched_secret = None
            for label, secret in candidates:
                expected = compute_raw_signature(secret, raw_body)
                if hmac.compare_digest(provided_hex, expected) and matched_secret is None:
                    matched_label = label
                    matched_secret = secret

            if not matched_secret or matched_label is None:
                seguranca.log_seg(
                    "mobile", "killswitch", seguranca.CRITICO, seguranca.DENY,
                    "invalid_signature",
                )
                self._send(401, {"ok": False, "error": "invalid_signature"})
                return

            try:
                body = json.loads(raw_body)
            except ValueError:
                self._send(400, {"ok": False, "error": "invalid_json"}, sign_secret=matched_secret, killswitch_mode=True)
                return
            if not isinstance(body, dict):
                self._send(400, {"ok": False, "error": "json_object_required"}, sign_secret=matched_secret, killswitch_mode=True)
                return

            if body.get("command") != "LOCK_WORKSTATION":
                self._send(400, {"ok": False, "error": "invalid_killswitch_command"}, sign_secret=matched_secret, killswitch_mode=True)
                return

            if body.get("source") != "ULTRON_MOBILE":
                self._send(403, {"ok": False, "error": "invalid_killswitch_source"}, sign_secret=matched_secret, killswitch_mode=True)
                return

            if body.get("timestamp") != h_ts:
                self._send(400, {"ok": False, "error": "timestamp_mismatch"}, sign_secret=matched_secret, killswitch_mode=True)
                return

            replay_key = "ks:" + hashlib.sha256(f"{h_ts}.{provided_hex}".encode("utf-8")).hexdigest()
            if not nonce_store.check_and_mark(replay_key, now=relogio()):
                seguranca.log_seg(
                    "mobile", "killswitch", seguranca.CRITICO, seguranca.DENY,
                    "replay_detected", usuario=matched_label,
                )
                self._send(401, {"ok": False, "error": "replay_detected"}, sign_secret=matched_secret, killswitch_mode=True)
                return

            try:
                res = active_dispatcher.execute_killswitch(
                    body.get("reason", "manual"),
                    body["source"],
                    matched_label,
                )
                self._send(200, res, sign_secret=matched_secret, killswitch_mode=True)
            except Exception as exc:
                seguranca.log.warning("Falha ao executar killswitch (%s).", type(exc).__name__)
                self._send(
                    500,
                    {"ok": False, "error": "killswitch_failed"},
                    sign_secret=matched_secret,
                    killswitch_mode=True,
                )

        def do_POST(self):
            if not self._check_client_ip():
                return
            parsed = urlsplit(self.path)
            if parsed.query or parsed.fragment:
                self._send(400, {"ok": False, "error": "query_not_supported"})
                return
            if parsed.path == "/api/mobile/command":
                self._handle_command()
            elif parsed.path == "/api/mobile/result":
                self._handle_result()
            elif parsed.path == "/killswitch":
                self._handle_killswitch()
            elif parsed.path == "/api/mobile/poll":
                self._method_not_allowed()
            else:
                self._send(404, {"ok": False, "error": "not_found"})

        def _handle_websocket_bridge(self):
            upgrade = (self.headers.get("Upgrade") or "").strip().lower()
            ws_key = (self.headers.get("Sec-WebSocket-Key") or "").strip()
            if upgrade != "websocket" or not ws_key:
                self._send(400, {"ok": False, "error": "websocket_upgrade_required"})
                return

            auth = self._authenticate_headers("")
            if auth is None:
                return
            h_device, _h_ts, h_nonce, shared_secret = auth
            if not nonce_store.check_and_mark(f"ws:hs:{h_device}:{h_nonce}", now=relogio()):
                seguranca.log_seg(
                    "mobile", "auth", seguranca.ALTO, seguranca.DENY,
                    "nonce_replay", usuario=h_device,
                )
                self._send(401, {"ok": False, "error": "nonce_replay"}, sign_secret=shared_secret)
                return

            accept = base64.b64encode(
                hashlib.sha1((ws_key + _WS_GUID).encode("ascii")).digest()
            ).decode("ascii")

            sock: socket.socket = self.connection
            self._drenar_corpo()
            handshake_resp = (
                "HTTP/1.1 101 Switching Protocols\r\n"
                "Upgrade: websocket\r\n"
                "Connection: Upgrade\r\n"
                f"Sec-WebSocket-Accept: {accept}\r\n"
                "Cache-Control: no-store\r\n\r\n"
            ).encode("ascii")
            try:
                sock.sendall(handshake_resp)
            except OSError:
                return

            client_ip = self.client_address[0] if self.client_address else ""
            local_ip = ""
            try:
                sockname = sock.getsockname()
                if sockname:
                    local_ip = str(sockname[0] or "")
            except Exception:
                local_ip = ""

            send_lock = threading.Lock()
            ws_closed = threading.Event()
            hb_timeout_s = max(0.05, float(ws_heartbeat_timeout_s))
            interval_scale = max(0.01, float(ws_telemetry_interval_scale))

            sub_lock = threading.Lock()
            sub_cond = threading.Condition(sub_lock)
            sub_state = {
                "active": False,
                "subscriptionId": "",
                "intervalMs": 1000,
                "last_heartbeat": float(relogio()),
            }

            def _send_ws_raw(opcode: int, data: bytes = b"") -> None:
                if ws_closed.is_set():
                    raise OSError("ws_closed")
                with send_lock:
                    _ws_write_frame(sock, opcode, data)

            def _send_envelope(
                method: str,
                payload: dict,
                *,
                msg_type: str = "request",
                msg_id: str | None = None,
                ok: bool | None = None,
                error: dict | None = None,
            ) -> None:
                env = build_ws_envelope(
                    shared_secret,
                    h_device,
                    method,
                    payload,
                    msg_type=msg_type,
                    msg_id=msg_id,
                    ok=ok,
                    error=error,
                    now_fn=relogio,
                )
                raw_txt = json.dumps(env, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
                _send_ws_raw(0x1, raw_txt)

            def _close_ws() -> None:
                if not ws_closed.is_set():
                    ws_closed.set()
                    with sub_cond:
                        sub_state["active"] = False
                        sub_cond.notify_all()
                    try:
                        with send_lock:
                            _ws_write_frame(sock, 0x8, b"")
                    except OSError:
                        pass
                    try:
                        sock.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass

            def _telemetry_loop() -> None:
                while not ws_closed.is_set():
                    with sub_cond:
                        while not sub_state["active"] and not ws_closed.is_set():
                            sub_cond.wait(timeout=0.5)
                        if ws_closed.is_set():
                            return
                        sub_id = sub_state["subscriptionId"]
                        interval_s = (max(1000, int(sub_state["intervalMs"])) / 1000.0) * interval_scale
                        elapsed_hb = float(relogio()) - float(sub_state["last_heartbeat"])
                        if elapsed_hb > hb_timeout_s:
                            sub_state["active"] = False
                            sub_cond.notify_all()
                            continue
                    sample = _collect_telemetry_sample(sub_id, int(relogio() * 1000))
                    try:
                        _send_envelope("telemetry_sample", sample, msg_type="event")
                    except OSError:
                        ws_closed.set()
                        return
                    with sub_cond:
                        if not sub_state["active"] or ws_closed.is_set():
                            continue
                        sub_cond.wait(timeout=interval_s)

            telemetry_thread = threading.Thread(
                target=_telemetry_loop,
                name=f"ultron-ws-telemetry-{h_device[:12]}",
                daemon=True,
            )
            telemetry_thread.start()

            active_bridge.register_ws_peer(h_device, _send_envelope, _close_ws, client_ip=client_ip)
            seguranca.log_seg("mobile", "ws_connect", seguranca.BAIXO, seguranca.ALLOW, "connected", usuario=h_device)

            def _send_err(msg_id: str, method: str, code: str, message: str) -> None:
                _send_envelope(
                    method or "ping",
                    {},
                    msg_type="error",
                    msg_id=msg_id or uuid.uuid4().hex[:24],
                    ok=False,
                    error={"code": code, "message": message},
                )

            def _dispatch_ws_request(env: dict) -> None:
                msg_id = str(env.get("id") or "")
                method = str(env.get("method") or "")
                payload = env.get("payload")
                if not isinstance(payload, dict):
                    _send_err(msg_id, method, "invalid_payload", "Payload deve ser um objeto JSON.")
                    return

                if method == "ping":
                    _send_envelope(
                        "ping",
                        {"status": "online", "timestampMs": int(relogio() * 1000)},
                        msg_type="response",
                        msg_id=msg_id,
                        ok=True,
                    )
                    return

                if method == "unlocks_sync":
                    state_raw = payload.get("state")
                    if not isinstance(state_raw, dict):
                        _send_err(msg_id, method, "invalid_payload", "Campo 'state' inválido.")
                        return
                    try:
                        merged = unlocks_state.merge_unlocks_or(state_raw)
                    except ValueError as exc:
                        _send_err(msg_id, method, "invalid_payload", str(exc))
                        return
                    if runtime is not None and hasattr(runtime, "_events"):
                        try:
                            runtime._events.put({
                                "type": "synthesis_state",
                                "state": merged["state"],
                                "newly_unlocked": merged["newly_unlocked"],
                            })
                        except Exception:
                            pass
                    _send_envelope(
                        "unlocks_sync",
                        {"state": merged["state"], "newly_unlocked": merged["newly_unlocked"]},
                        msg_type="response",
                        msg_id=msg_id,
                        ok=True,
                    )
                    return

                if method == "md_delta_sync":
                    try:
                        res = obsidian.md_delta_sync(payload)
                    except obsidian.VaultIsolationError as exc:
                        _send_err(msg_id, method, "vault_isolation_violation", str(exc))
                        return
                    except (ValueError, obsidian.NotaInvalida) as exc:
                        _send_err(msg_id, method, "invalid_payload", str(exc))
                        return
                    _send_envelope("md_delta_sync", res, msg_type="response", msg_id=msg_id, ok=True)
                    return

                if method == "telemetry_subscribe":
                    action = str(payload.get("action") or "").strip().lower()
                    if action not in {"subscribe", "unsubscribe"}:
                        _send_err(msg_id, method, "invalid_payload", "Ação de telemetria inválida.")
                        return
                    sub_id = str(payload.get("subscriptionId") or f"sub-{uuid.uuid4().hex[:12]}")[:64]
                    raw_int = payload.get("intervalMs", 1000)
                    try:
                        interval_ms = max(1000, min(5000, int(raw_int)))
                    except (TypeError, ValueError):
                        _send_err(msg_id, method, "invalid_payload", "intervalMs inválido.")
                        return
                    with sub_cond:
                        sub_state["last_heartbeat"] = float(relogio())
                        if action == "subscribe":
                            sub_state["active"] = True
                            sub_state["subscriptionId"] = sub_id
                            sub_state["intervalMs"] = interval_ms
                        else:
                            sub_state["active"] = False
                        sub_cond.notify_all()
                    _send_envelope(
                        "telemetry_subscribe",
                        {
                            "subscribed": action == "subscribe",
                            "subscriptionId": sub_id,
                            "intervalMs": interval_ms,
                        },
                        msg_type="response",
                        msg_id=msg_id,
                        ok=True,
                    )
                    return

                if method == "telemetry_sample":
                    try:
                        active_bridge.record_telemetry_sample(h_device, payload)
                    except ValueError as exc:
                        _send_err(msg_id, method, "invalid_payload", str(exc))
                        return
                    if runtime is not None and hasattr(runtime, "_events"):
                        try:
                            runtime._events.put({
                                "type": "mobile_telemetry",
                                "device_id": h_device,
                                "sample": payload,
                            })
                        except Exception:
                            pass
                    return

                if method == "desktop_remote_action":
                    cmd_id = payload.get("command_id")
                    cmd_name = payload.get("command")
                    cmd_args = payload.get("args", {})
                    if not isinstance(cmd_id, str) or len(cmd_id.strip()) < 4 or not isinstance(cmd_name, str) or len(cmd_name.strip()) < 2 or not isinstance(cmd_args, dict):
                        _send_err(msg_id, method, "invalid_payload", "Campos command_id/command/args inválidos.")
                        return
                    lower_keys = {str(k).lower() for k in cmd_args}
                    if lower_keys & _PROMPT_BOUNDARY_KEYS or str(cmd_name).strip().lower() in _PROMPT_BOUNDARY_KEYS:
                        _send_err(msg_id, method, "command_not_allowlisted", "Compartilhamento cognitivo entre dispositivos é proibido.")
                        return
                    try:
                        try:
                            res = active_dispatcher.dispatch(
                                h_device,
                                cmd_name,
                                cmd_args,
                                client_ip=client_ip,
                                local_ip=local_ip,
                            )
                        except TypeError:
                            res = active_dispatcher.dispatch(h_device, cmd_name, cmd_args)
                        _send_envelope(
                            "desktop_remote_action",
                            {
                                "command_id": cmd_id.strip(),
                                "command": cmd_name.strip().upper(),
                                "ok": bool(res.get("ok", True)),
                                "status": "executed" if res.get("ok", True) else "failed",
                                "message": str(res.get("message") or "ok"),
                                "data": res.get("data") if isinstance(res.get("data"), dict) else res,
                            },
                            msg_type="response",
                            msg_id=msg_id,
                            ok=True,
                        )
                    except CommandError as err:
                        err_code = "command_not_allowlisted" if err.error_code == "command_not_allowed" else err.error_code
                        _send_envelope(
                            "desktop_remote_action",
                            {
                                "command_id": cmd_id.strip(),
                                "command": cmd_name.strip().upper(),
                                "ok": False,
                                "status": "denied" if err.status_code == 403 else "failed",
                                "message": err.message,
                                "data": {"error": err_code},
                            },
                            msg_type="response",
                            msg_id=msg_id,
                            ok=False,
                            error={"code": err_code, "message": err.message},
                        )
                    return

                if method == "mobile_island_push":
                    try:
                        limpo = mobile_bridge.validate_island_push_payload(payload)
                    except MobileBridgeError as exc:
                        _send_err(msg_id, method, exc.error_code, exc.message)
                        return
                    except ValueError as exc:
                        _send_err(msg_id, method, "invalid_payload", str(exc))
                        return
                    if runtime is not None and hasattr(runtime, "_events"):
                        try:
                            runtime._events.put({"type": "mobile_island_push", "device_id": h_device, **limpo})
                        except Exception:
                            pass
                    if runtime is not None:
                        pub_notice = getattr(runtime, "publish_mobile_notice", None)
                        if callable(pub_notice):
                            try:
                                pub_notice(h_device, limpo)
                            except Exception:
                                pass
                    _send_envelope(
                        "mobile_island_push",
                        {"delivered": True, "suppressedByDiscreetMode": False},
                        msg_type="response",
                        msg_id=msg_id,
                        ok=True,
                    )
                    return

                _send_err(msg_id, method, "command_not_allowlisted", f"Método desconhecido: {method}")

            try:
                sock.settimeout(0.5)
                fragments: list[bytes] = []
                while not ws_closed.is_set():
                    with sub_cond:
                        if sub_state["active"] and (float(relogio()) - float(sub_state["last_heartbeat"])) > hb_timeout_s:
                            sub_state["active"] = False
                            sub_cond.notify_all()
                    try:
                        fin, opcode, data = _ws_read_frame(sock)
                    except socket.timeout:
                        continue
                    except (EOFError, OSError):
                        break
                    except ValueError:
                        _send_err("", "ping", "invalid_payload", "Frame WebSocket excede o limite permitido.")
                        break

                    with sub_cond:
                        sub_state["last_heartbeat"] = float(relogio())

                    if opcode == 0x8:  # Close
                        try:
                            with send_lock:
                                _ws_write_frame(sock, 0x8, b"")
                        except OSError:
                            pass
                        break
                    if opcode == 0x9:  # Ping -> Pong
                        try:
                            _send_ws_raw(0xA, data)
                        except OSError:
                            break
                        continue
                    if opcode == 0xA:  # Pong
                        active_bridge.record_activity(h_device, kind="ws_pong", client_ip=client_ip)
                        continue
                    if opcode in (0x1, 0x0):
                        fragments.append(data)
                        if not fin:
                            continue
                        raw_msg = b"".join(fragments).decode("utf-8", errors="replace")
                        fragments.clear()
                    else:
                        continue

                    try:
                        env = json.loads(raw_msg)
                    except ValueError:
                        _send_err("", "ping", "invalid_payload", "JSON inválido no frame WebSocket.")
                        continue
                    if not isinstance(env, dict):
                        _send_err("", "ping", "invalid_payload", "Envelope deve ser um objeto JSON.")
                        continue

                    msg_id = str(env.get("id") or "")
                    method = str(env.get("method") or "")
                    if env.get("protocol") != mobile_bridge.BRIDGE_PROTOCOL:
                        _send_err(msg_id, method, "invalid_payload", "Protocolo inválido.")
                        continue
                    if env.get("type") not in {"request", "response", "event", "error"}:
                        _send_err(msg_id, method, "invalid_payload", "Tipo de envelope inválido.")
                        continue
                    if not (8 <= len(msg_id) <= 64):
                        _send_err(msg_id, method, "invalid_payload", "Campo 'id' inválido.")
                        continue
                    if method not in mobile_bridge.ALLOWED_WS_METHODS:
                        _send_err(msg_id, method, "command_not_allowlisted", "Método RPC não permitido.")
                        continue
                    if env.get("device_id") != h_device:
                        _send_err(msg_id, method, "device_mismatch", "device_id divergente do handshake.")
                        continue
                    env_ts = str(env.get("timestamp") or "")
                    if not (env_ts.isascii() and env_ts.isdigit() and 10 <= len(env_ts) <= 16):
                        _send_err(msg_id, method, "timestamp_expired", "Timestamp inválido.")
                        continue
                    if abs(int(relogio() * 1000) - int(env_ts)) > skew_s * 1000:
                        _send_err(msg_id, method, "timestamp_expired", "Timestamp expirado.")
                        continue
                    env_nonce = str(env.get("nonce") or "")
                    if not NONCE_RE.fullmatch(env_nonce):
                        _send_err(msg_id, method, "invalid_nonce", "Nonce inválido.")
                        continue
                    env_payload = env.get("payload")
                    if not isinstance(env_payload, dict):
                        _send_err(msg_id, method, "invalid_payload", "Payload deve ser objeto.")
                        continue
                    if not verify_ws_envelope_signature(
                        shared_secret, env_ts, env_nonce, env_payload, str(env.get("signature") or "")
                    ):
                        _send_err(msg_id, method, "invalid_signature", "Assinatura HMAC inválida.")
                        continue
                    if not nonce_store.check_and_mark(f"ws:msg:{h_device}:{env_nonce}", now=relogio()):
                        _send_err(msg_id, method, "nonce_replay", "Replay de nonce detectado.")
                        continue

                    active_bridge.record_activity(h_device, kind=f"ws:{method}", client_ip=client_ip)

                    if env.get("type") in {"response", "error"}:
                        active_bridge.handle_ws_response(h_device, env)
                        continue
                    _dispatch_ws_request(env)
            finally:
                ws_closed.set()
                with sub_cond:
                    sub_state["active"] = False
                    sub_cond.notify_all()
                active_bridge.unregister_ws_peer(h_device, send_fn=_send_envelope)
                telemetry_thread.join(timeout=1.0)

        def do_GET(self):
            if not self._check_client_ip():
                return
            parsed = urlsplit(self.path)
            if parsed.fragment:
                self._send(400, {"ok": False, "error": "fragment_not_supported"})
                return
            if parsed.path == "/ws/mobile/bridge":
                self._handle_websocket_bridge()
            elif parsed.path == "/api/mobile/poll":
                self._handle_poll(parsed.query)
            elif parsed.path in {"/api/mobile/command", "/api/mobile/result", "/killswitch"}:
                self._method_not_allowed()
            else:
                self._send(404, {"ok": False, "error": "not_found"})

        def _method_not_allowed(self):
            if not self._check_client_ip():
                return
            self._send(405, {"ok": False, "error": "method_not_allowed"})

        do_PUT = _method_not_allowed
        do_DELETE = _method_not_allowed
        do_OPTIONS = _method_not_allowed

    server = _MobileServer((bind_host, bind_port), Handler)
    server.mobile_bridge = active_bridge
    server.port_conflict = port_conflict
    actual_host, actual_port = server.server_address[:2]
    display_host = (mobile_pairing.descobrir_ip_lan() or actual_host) if actual_host in ("0.0.0.0", "::") else actual_host
    return server, f"http://{display_host}:{actual_port}"
