"""Sandbox efêmero para geração e hospedagem temporária de Mini-Apps (`create_mini_app`).

Implementa integralmente o contrato `DESKTOP_MINI_APP_CONTRACT.md`:
- Arquivos gravados apenas em diretório temporário isolado por execução.
- HTTP em porta efêmera (`port=0`) vinculado somente a IP LAN privado, Tailscale (100.64.0.0/10)
  ou loopback local (`127.0.0.1` para testes), nunca IP público ou `0.0.0.0`.
- Token efêmero de sessão (`secrets.token_urlsafe(18)`) validado via `hmac.compare_digest`
  em `?token=` ou header `X-Ultron-MiniApp-Token`.
- TTL de auto-encerramento (60..3600s, padrão 900s) + gancho em `seguranca.ganchos_parada`.
"""
from __future__ import annotations

import hmac
import html
import http.server
import ipaddress
import secrets
import shutil
import socketserver
import tempfile
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import seguranca

_MAX_SOURCE_BYTES = 256 * 1024
_TAILSCALE_NET = ipaddress.ip_network("100.64.0.0/10")
_LOCK = threading.RLock()
_SANDBOXES: dict[str, dict] = {}


class _MiniAppHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def _validar_ip_bind(ip_str: str | None, *, prefer_tailscale: bool = False) -> str:
    bruto = str(ip_str or "").strip()
    if not bruto:
        try:
            import mobile_pairing
            enderecos = mobile_pairing.listar_enderecos_alcancaveis()
            if prefer_tailscale and enderecos.get("tailscale_ip"):
                bruto = str(enderecos["tailscale_ip"]).strip()
            else:
                bruto = str(enderecos.get("preferred_ip") or "").strip()
        except Exception:
            bruto = ""
    if not bruto or bruto == "0.0.0.0":
        bruto = "127.0.0.1"
    try:
        ip = ipaddress.ip_address(bruto)
    except ValueError as err:
        raise ValueError(f"Endereço de bind inválido para mini-app: {bruto}") from err
    if ip.is_unspecified or ip.is_link_local or ip.is_multicast:
        raise ValueError(f"Endereço de bind não permitido: {bruto}")
    if ip.is_loopback or ip.is_private:
        return str(ip)
    if isinstance(ip, ipaddress.IPv4Address) and ip in _TAILSCALE_NET:
        return str(ip)
    raise ValueError(f"Endereço público não permitido para mini-app: {bruto}")


def _html_padrao(title: str, spec: str) -> str:
    t = html.escape(title or "Mini-App ULTRON")
    s = html.escape(spec or "Interface local isolada executada no U.L.T.R.O.N.")
    return (
        "<!doctype html>\n"
        "<html lang=\"pt-BR\">\n"
        "<head>\n"
        "  <meta charset=\"utf-8\">\n"
        f"  <title>{t}</title>\n"
        "  <meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">\n"
        "  <style>"
        "body{font-family:system-ui,-apple-system,sans-serif;background:#080c14;color:#eef3fb;"
        "margin:0;padding:24px;line-height:1.5;}"
        ".card{max-width:720px;margin:0 auto;padding:20px 24px;border-radius:14px;"
        "border:1px solid rgba(255,255,255,.12);background:rgba(255,255,255,.04);}"
        "h1{margin:0 0 8px;font-size:20px;color:#5ce1e6;}p{margin:0;opacity:.88;}"
        "  </style>\n"
        "</head>\n"
        "<body>\n"
        f"  <main class=\"card\"><h1>{t}</h1><p>{s}</p></main>\n"
        "</body>\n"
        "</html>\n"
    )


def criar_mini_app(params: dict | None, *, lan_ip: str | None = None, prefer_tailscale: bool = False) -> dict:
    """Cria e hospeda um mini-app HTML isolado em porta efêmera protegido por token."""
    cfg = dict(params or {})
    runtime = str(cfg.get("runtime") or "html").strip().lower()
    if runtime != "html":
        raise ValueError(f"Runtime de mini-app não suportado no sandbox: {runtime}")

    title = " ".join(str(cfg.get("title") or "").split()).strip()
    if not title or len(title) > 120:
        raise ValueError("Parâmetro 'title' obrigatório (1 a 120 caracteres).")
    spec = str(cfg.get("spec") or "").strip()[:2000]

    raw_source = cfg.get("source_code")
    if raw_source is None or not str(raw_source).strip():
        html_code = _html_padrao(title, spec)
    else:
        html_code = str(raw_source)
        if len(html_code.encode("utf-8")) > _MAX_SOURCE_BYTES:
            raise ValueError("Código-fonte do mini-app excede 256 KB.")

    try:
        ttl_raw = int(cfg.get("ttl_seconds", 900))
    except (TypeError, ValueError) as err:
        raise ValueError("Parâmetro 'ttl_seconds' inválido.") from err
    ttl = max(60, min(3600, ttl_raw))

    bind_ip = _validar_ip_bind(lan_ip, prefer_tailscale=prefer_tailscale)
    token = secrets.token_urlsafe(18)
    uid_hex = uuid.uuid4().hex[:10]
    sandbox_id = f"miniapp_{uid_hex}"
    sandbox_dir = Path(tempfile.mkdtemp(prefix=f"ultron_miniapp_{uid_hex}_")).resolve()
    index_file = (sandbox_dir / "index.html").resolve()
    if sandbox_dir not in index_file.parents:
        shutil.rmtree(sandbox_dir, ignore_errors=True)
        raise ValueError("Caminho inválido no sandbox do mini-app.")
    index_file.write_text(html_code, encoding="utf-8")

    class TokenGuardedHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, _format, *_args):
            return

        def _send_bytes(self, status: int, content_type: str, body: bytes):
            try:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                pass

        def do_GET(self):
            parsed = urlparse(self.path)
            if ".." in parsed.path:
                self._send_bytes(403, "text/plain; charset=utf-8", b"Forbidden")
                return
            qs = parse_qs(parsed.query)
            qs_token = (qs.get("token") or [""])[0]
            hdr_token = (self.headers.get("X-Ultron-MiniApp-Token") or "").strip()
            provided = qs_token or hdr_token
            if not provided or not hmac.compare_digest(provided, token):
                self._send_bytes(403, "text/plain; charset=utf-8", b"Invalid or missing session token")
                return
            if parsed.path not in ("", "/", "/index.html"):
                self._send_bytes(404, "text/plain; charset=utf-8", b"Not found")
                return
            try:
                data = index_file.read_bytes()
            except OSError:
                self._send_bytes(404, "text/plain; charset=utf-8", b"Not found")
                return
            self._send_bytes(200, "text/html; charset=utf-8", data)

    server = _MiniAppHTTPServer((bind_ip, 0), TokenGuardedHandler)
    port = int(server.server_address[1])
    srv_thread = threading.Thread(target=server.serve_forever, name=f"ultron-miniapp-{sandbox_id}", daemon=True)
    srv_thread.start()

    timer = threading.Timer(ttl, encerrar_sandbox, args=(sandbox_id,))
    timer.daemon = True
    timer.start()

    agora_utc = datetime.now(timezone.utc)
    expires_iso = (agora_utc + timedelta(seconds=ttl)).isoformat().replace("+00:00", "Z")
    url = f"http://{bind_ip}:{port}/?token={token}"

    with _LOCK:
        _SANDBOXES[sandbox_id] = {
            "sandbox_id": sandbox_id,
            "title": title,
            "bind_ip": bind_ip,
            "port": port,
            "ttl_seconds": ttl,
            "expires_at": expires_iso,
            "criado_ts": time.time(),
            "dir": sandbox_dir,
            "server": server,
            "timer": timer,
        }

    return {
        "ok": True,
        "data": {
            "sandbox_id": sandbox_id,
            "url": url,
            "session_token": token,
            "ttl_seconds": ttl,
            "expires_at": expires_iso,
        },
    }


def encerrar_sandbox(sandbox_id: str) -> bool:
    """Encerra o servidor HTTP do mini-app e limpa o diretório temporário."""
    with _LOCK:
        info = _SANDBOXES.pop(str(sandbox_id or "").strip(), None)
    if info is None:
        return False
    timer = info.get("timer")
    if timer is not None:
        try:
            timer.cancel()
        except Exception:
            pass
    server = info.get("server")
    if server is not None:
        try:
            server.shutdown()
            server.server_close()
        except Exception:
            pass
    pasta = info.get("dir")
    if pasta is not None:
        shutil.rmtree(pasta, ignore_errors=True)
    return True


def encerrar_todos() -> int:
    """Encerra todos os sandboxes de mini-apps ativos (ex.: parada de emergência)."""
    with _LOCK:
        ids = list(_SANDBOXES.keys())
    encerrados = 0
    for sid in ids:
        if encerrar_sandbox(sid):
            encerrados += 1
    return encerrados


def listar_ativos() -> list[dict]:
    """Lista sandboxes ativos sem expor o `session_token`."""
    with _LOCK:
        return [
            {
                "sandbox_id": info["sandbox_id"],
                "title": info["title"],
                "bind_ip": info["bind_ip"],
                "port": info["port"],
                "ttl_seconds": info["ttl_seconds"],
                "expires_at": info["expires_at"],
            }
            for info in _SANDBOXES.values()
        ]


if encerrar_todos not in seguranca.ganchos_parada:
    seguranca.ganchos_parada.append(encerrar_todos)
