"""Roteamento seguro (allowlist + fail-closed) para comandos autenticados do U.L.T.R.O.N. Mobile."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import os
import re
import secrets
import socket
import time
from datetime import datetime, timezone
from pathlib import Path

import psutil

import config
import desktop_api
import ferramentas_apps
import hardware
import seguranca
import sessao
import skills

ALLOWED_COMMANDS = frozenset({
    "PING",
    "STATUS",
    "PC_STATUS",
    "PC_TEMP",
    "PC_THERMAL",
    "PC_OPEN_APP",
    "PC_MEDIA",
    "PC_SPOTIFY",
    "PC_CLIPBOARD_PUSH",
    "PC_CLIPBOARD_PULL",
    "PC_POWER_PLAN",
    "PC_APP_VOLUME",
    "PC_KILL_FROZEN",
    "PC_BACKUP",
    "PC_CLEAN_DISK",
    "PC_EJECT_USB",
    "PC_LIST_SKILLS",
    "PC_RUN_SKILL",
    "PC_SYNC_MOBILE_SKILLS",
    "PC_SYNC_UNLOCKS",
    "SYNC_UNLOCKS",
    "PC_EXEC_TOOL",
    "PC_TASKS",
    "PC_TASK_STATUS",
    "PC_DELEGATE_TASK",
    "PC_TASK_CANCEL",
})

_READ_ONLY_DURING_STOP = frozenset({
    "PING",
    "STATUS",
    "PC_STATUS",
    "PC_TEMP",
    "PC_TASKS",
    "PC_TASK_STATUS",
    "PC_LIST_SKILLS",
    "PC_SYNC_UNLOCKS",
    "SYNC_UNLOCKS",
})

MAX_CLIPBOARD_CHARS = 32768
_MAX_APP_LEN = 80
_SHELL_META_CHARS = frozenset(";&|><$`\r\n\x00")
_BLOCKED_REMOTE_APPS = frozenset({
    "cmd", "cmd.exe", "command prompt", "prompt de comando",
    "powershell", "powershell.exe", "windows powershell", "pwsh", "pwsh.exe",
    "wt", "windows terminal", "terminal",
    "bash", "wsl", "wsl.exe",
    "regedit", "regedit.exe", "editor do registro",
    "mshta", "mshta.exe", "wscript", "wscript.exe", "cscript", "cscript.exe",
    "rundll32", "rundll32.exe", "mmc", "mmc.exe", "diskpart", "diskpart.exe",
})
_BLOCKED_REMOTE_TOOLS = frozenset({
    "executar_comando", "exec_shell", "run_cmd", "shell", "powershell",
    "cmd", "bash", "eval", "exec", "delete_files", "apagar_arquivo", "format",
})
_SKILL_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.-]{0,79}$")
_TASK_ID_RE = re.compile(r"^[a-f0-9]{12}$")

_CLIPBOARD_BEARER_RE = re.compile(r"(?i)\b(Bearer)\s+[A-Za-z0-9._\-~+/]+=*")
_CLIPBOARD_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")
_CLIPBOARD_PEM_RE = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----"
)
_CLIPBOARD_AWS_RE = re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")
_CLIPBOARD_KV_SECRET_RE = re.compile(
    r"(?i)\b(api[_-]?key|access[_-]?token|refresh[_-]?token|client[_-]?secret|secret[_-]?key|password|senha)"
    r"(\s*[:=]\s*)([\"']?)([^\s\"'`;]{6,})\3"
)

ALLOWED_MEDIA_ACTIONS = {
    "play_pause": "playpause",
    "play": "playpause",
    "pause": "playpause",
    "next": "nexttrack",
    "previous": "prevtrack",
    "prev": "prevtrack",
    "stop": "stop",
    "mute": "volumemute",
    "unmute": "volumemute",
    "volume_up": "volumeup",
    "volume_down": "volumedown",
}

_WIN_VK_MEDIA = {
    "playpause": 0xB3,
    "nexttrack": 0xB0,
    "prevtrack": 0xB1,
    "stop": 0xB2,
    "volumemute": 0xAD,
    "volumeup": 0xAF,
    "volumedown": 0xAE,
}


class CommandError(Exception):
    """Erro estruturado mapeado diretamente para resposta HTTP."""

    def __init__(self, status_code: int, error_code: str, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.error_code = error_code
        self.message = message


def _default_launch_app(target: str) -> None:
    if os.name == "nt":
        os.startfile(target)  # noqa: S606 - target vem estritamente da allowlist explícita
        return
    raise RuntimeError("Lançamento de aplicativo remoto disponível apenas no Windows.")


def _default_send_media(mapped_key: str) -> None:
    if os.name == "nt" and mapped_key in _WIN_VK_MEDIA:
        vk = _WIN_VK_MEDIA[mapped_key]
        user32 = ctypes.windll.user32
        user32.keybd_event(vk, 0, 0, 0)
        user32.keybd_event(vk, 0, 0x0002, 0)
        return
    import pyautogui
    pyautogui.press(mapped_key)


def _default_clipboard_copy(text: str) -> None:
    import pyperclip
    pyperclip.copy(text)


def _default_clipboard_paste() -> str:
    import pyperclip
    return str(pyperclip.paste() or "")


def _default_lock_workstation() -> None:
    if os.name != "nt":
        raise RuntimeError("LockWorkStation disponível apenas no Windows.")
    ok = ctypes.windll.user32.LockWorkStation()
    if not ok:
        raise RuntimeError("Falha ao bloquear a estação de trabalho no Windows.")


def _obter_bateria() -> dict | None:
    try:
        bat = psutil.sensors_battery()
    except Exception:
        return None
    if bat is None:
        return None
    secs = bat.secsleft
    return {
        "percent": round(float(bat.percent), 1),
        "plugged_in": bool(bat.power_plugged),
        "secs_left": int(secs) if (secs is not None and isinstance(secs, (int, float)) and secs >= 0) else None,
    }


def _obter_janela_ativa() -> dict | None:
    if os.name != "nt":
        return None
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None
        tam = user32.GetWindowTextLengthW(hwnd)
        titulo = ""
        if tam > 0:
            buf = ctypes.create_unicode_buffer(tam + 1)
            user32.GetWindowTextW(hwnd, buf, tam + 1)
            titulo = str(buf.value or "").strip()[:160]
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        pid_val = int(pid.value or 0)
        exe = ""
        if pid_val > 0:
            try:
                exe = psutil.Process(pid_val).name()
            except Exception:
                exe = ""
        if not titulo and not exe:
            return None
        return {"title": titulo, "pid": pid_val, "executable": exe}
    except Exception:
        return None


def _redigir_clipboard(text: str) -> str:
    red = seguranca.redigir(text)
    red = _CLIPBOARD_PEM_RE.sub("[PRIVATE_KEY_REDACTED]", red)
    red = _CLIPBOARD_JWT_RE.sub("***", red)
    red = _CLIPBOARD_BEARER_RE.sub(r"\1 ***", red)
    red = _CLIPBOARD_AWS_RE.sub("***", red)
    red = _CLIPBOARD_KV_SECRET_RE.sub(r"\1\2\3***\3", red)
    return red


class MobileCommandDispatcher:
    """Executa comandos remotos do Mobile com allowlist estrita e política fail-closed."""

    def __init__(
        self,
        runtime=None,
        *,
        launch_app=None,
        resolve_installed_app=None,
        launch_installed_item=None,
        send_media=None,
        clipboard_copy=None,
        clipboard_paste=None,
        lock_workstation=None,
        get_version=None,
    ):
        self.runtime = runtime
        self._custom_launch_app = launch_app is not None
        self._launch_app = launch_app or _default_launch_app
        self._resolve_installed_app = resolve_installed_app or ferramentas_apps._resolver_app
        self._launch_installed_item = launch_installed_item
        self._send_media = send_media or _default_send_media
        self._clipboard_copy = clipboard_copy or _default_clipboard_copy
        self._clipboard_paste = clipboard_paste or _default_clipboard_paste
        self._lock_workstation = lock_workstation or _default_lock_workstation
        self._get_version = get_version or desktop_api._obter_versao

    def _autorizar_mobile(
        self,
        device_id: str,
        operacao: str,
        risco: str,
        na_allowlist: bool,
        resumo: str,
        args: dict,
    ) -> None:
        bloqueado = any(isinstance(v, str) and seguranca.comando_bloqueado(v) for v in (args or {}).values())
        cls = seguranca.Classificacao(
            risco,
            operacao,
            na_allowlist and not bloqueado,
            negar="blocked_command" if bloqueado else "",
            resumo=resumo,
        )
        confirmar_cb = None
        if self.runtime is not None and hasattr(self.runtime, "_confirmar"):
            confirmar_cb = lambda msg, pedido: self.runtime._confirmar(msg, pedido)
        ok, motivo = seguranca.exigir_autorizacao(
            cls,
            operacao,
            args if isinstance(args, dict) else {},
            confirmar=confirmar_cb,
            origem="mobile",
        )
        if not ok:
            seguranca.log_seg(
                "mobile",
                operacao,
                risco,
                seguranca.DENY,
                motivo or "security_policy_denied",
                args,
                usuario=device_id,
            )
            raise CommandError(403, "action_denied", f"Ação bloqueada pela política de segurança: {operacao}.")

    def dispatch(
        self,
        device_id: str,
        command: str,
        args: dict,
        *,
        client_ip: str = "",
        local_ip: str = "",
    ) -> dict:
        cmd = str(command or "").strip().upper()
        if cmd not in ALLOWED_COMMANDS:
            seguranca.log_seg(
                "mobile",
                f"cmd:{cmd or 'empty'}",
                seguranca.ALTO,
                seguranca.DENY,
                "command_not_allowed",
                args,
                usuario=device_id,
            )
            raise CommandError(403, "command_not_allowed", f"Comando não permitido: {cmd or '(vazio)'}")

        if cmd not in _READ_ONLY_DURING_STOP and seguranca.parada.is_set():
            seguranca.log_seg(
                "mobile",
                cmd,
                seguranca.MEDIO,
                seguranca.DENY,
                "emergency_stop_active",
                usuario=device_id,
            )
            raise CommandError(409, "emergency_stop_active", "Parada de emergência ativa no Desktop.")

        if cmd in {"PING", "STATUS", "PC_STATUS"}:
            return self._handle_status(device_id, cmd)
        if cmd == "PC_TEMP":
            return self._handle_temp(device_id)
        if cmd == "PC_THERMAL":
            return self._handle_thermal(device_id, args)
        if cmd in {"PC_TASKS", "PC_TASK_STATUS"}:
            return self._handle_tasks_status(device_id, cmd, args)
        if cmd == "PC_DELEGATE_TASK":
            return self._handle_delegate_task(device_id, args)
        if cmd == "PC_TASK_CANCEL":
            return self._handle_task_cancel(device_id, args)
        if cmd == "PC_OPEN_APP":
            return self._handle_open_app(device_id, args)
        if cmd == "PC_MEDIA":
            return self._handle_media(device_id, args)
        if cmd == "PC_SPOTIFY":
            return self._handle_spotify(device_id, args)
        if cmd == "PC_CLIPBOARD_PUSH":
            return self._handle_clipboard_push(device_id, args)
        if cmd == "PC_CLIPBOARD_PULL":
            return self._handle_clipboard_pull(device_id)
        if cmd == "PC_POWER_PLAN":
            return self._handle_power_plan(device_id, args)
        if cmd == "PC_APP_VOLUME":
            return self._handle_app_volume(device_id, args)
        if cmd == "PC_KILL_FROZEN":
            return self._handle_kill_frozen(device_id, args)
        if cmd == "PC_BACKUP":
            return self._handle_backup(device_id, args)
        if cmd == "PC_CLEAN_DISK":
            return self._handle_clean_disk(device_id, args)
        if cmd == "PC_EJECT_USB":
            return self._handle_eject_usb(device_id, args)
        if cmd == "PC_LIST_SKILLS":
            return self._handle_list_skills(device_id)
        if cmd == "PC_RUN_SKILL":
            return self._handle_run_skill(device_id, args)
        if cmd == "PC_SYNC_MOBILE_SKILLS":
            return self._handle_sync_mobile_skills(device_id, args)
        if cmd in {"PC_SYNC_UNLOCKS", "SYNC_UNLOCKS"}:
            return self._handle_sync_unlocks(device_id, args)
        if cmd == "PC_EXEC_TOOL":
            return self._handle_exec_tool(device_id, args, client_ip=client_ip, local_ip=local_ip)
        raise CommandError(403, "command_not_allowed", f"Comando não permitido: {cmd}")

    def _handle_status(self, device_id: str, cmd: str) -> dict:
        cpu = psutil.cpu_percent(interval=0.0 if cmd == "PING" else 0.05)
        mem = psutil.virtual_memory()
        uptime_seconds = max(0, int(time.time() - psutil.boot_time()))
        st = sessao.estado()
        runtime_running = bool(self.runtime is not None and getattr(self.runtime, "_started", False))
        battery = _obter_bateria()
        active_window = None if cmd == "PING" else _obter_janela_ativa()
        data = {
            "status": "online",
            "version": str(self._get_version()),
            "hostname": socket.gethostname(),
            "cpu_percent": round(float(cpu), 1),
            "ram_percent": round(float(mem.percent), 1),
            "ram_used_mb": int(mem.used // (1024 * 1024)),
            "ram_total_mb": int(mem.total // (1024 * 1024)),
            "battery": battery,
            "active_window": active_window,
            "uptime_seconds": uptime_seconds,
            "uptime_human": hardware._uptime(),
            "session": {
                "unlocked": bool(st.get("desbloqueada")),
                "method": st.get("metodo"),
            },
            "runtime_running": runtime_running,
            "timestamp": int(time.time() * 1000),
        }
        seguranca.log_seg("mobile", cmd, seguranca.BAIXO, seguranca.ALLOW, "ok", usuario=device_id)
        return {
            "ok": True,
            "command": cmd,
            **data,
            "data": data,
        }

    @staticmethod
    def _build_app_allowlist() -> dict[str, tuple[str, str]]:
        """Mapeia nomes normalizados -> (nome_canonico, alvo) exclusivamente da allowlist."""
        programas = seguranca.allowlist("programas", {}) or {}
        mobile_extra = seguranca.allowlist("mobile_programas", {}) or {}
        combined: dict[str, str] = {}
        if isinstance(programas, dict):
            combined.update(programas)
        if isinstance(mobile_extra, dict):
            combined.update(mobile_extra)

        indice: dict[str, tuple[str, str]] = {}
        for chave, alvo in combined.items():
            if not isinstance(chave, str) or not isinstance(alvo, str):
                continue
            nome_limpo = chave.strip()
            alvo_limpo = alvo.strip()
            if not nome_limpo or not alvo_limpo:
                continue
            par = (nome_limpo, alvo_limpo)
            indice[nome_limpo.lower()] = par
            indice[seguranca.normalizar(nome_limpo).strip()] = par
            alvo_stem = alvo_limpo.rstrip(":").lower()
            if alvo_stem and not any(sep in alvo_stem for sep in ("/", "\\", " ")):
                indice.setdefault(alvo_stem, par)
            elif "\\" in alvo_limpo or "/" in alvo_limpo:
                stem = Path(alvo_limpo).stem.lower()
                if stem:
                    indice.setdefault(stem, par)
        return indice

    def _handle_open_app(self, device_id: str, args: dict) -> dict:
        app = args.get("app")
        if not isinstance(app, str) or not 1 <= len(app.strip()) <= _MAX_APP_LEN:
            seguranca.log_seg(
                "mobile", "PC_OPEN_APP", seguranca.MEDIO, seguranca.DENY,
                "invalid_app_payload", args, usuario=device_id,
            )
            raise CommandError(400, "invalid_app_payload", "Parâmetro 'app' inválido.")
        app_limpo = app.strip()
        if any(ch in _SHELL_META_CHARS for ch in app_limpo):
            seguranca.log_seg(
                "mobile", "PC_OPEN_APP", seguranca.ALTO, seguranca.DENY,
                "shell_metachar_rejected", {"app": app_limpo}, usuario=device_id,
            )
            raise CommandError(403, "app_not_allowed", "Caracteres inválidos no nome do aplicativo.")

        app_lower = app_limpo.lower()
        app_norm = seguranca.normalizar(app_limpo).strip()
        if (
            app_lower in _BLOCKED_REMOTE_APPS
            or app_norm in _BLOCKED_REMOTE_APPS
            or "powershell" in app_norm
            or seguranca.comando_bloqueado(app_limpo)
        ):
            seguranca.log_seg(
                "mobile", "PC_OPEN_APP", seguranca.CRITICO, seguranca.DENY,
                "blocked_target", {"app": app_limpo}, usuario=device_id,
            )
            raise CommandError(403, "app_not_allowed", "Aplicativo bloqueado pela política de segurança.")

        indice = self._build_app_allowlist()
        achado = indice.get(app_lower) or indice.get(app_norm)
        if achado:
            nome_canonico, alvo = achado
            if seguranca.comando_bloqueado(alvo):
                seguranca.log_seg(
                    "mobile", "PC_OPEN_APP", seguranca.CRITICO, seguranca.DENY,
                    "blocked_target", {"app": nome_canonico}, usuario=device_id,
                )
                raise CommandError(403, "app_not_allowed", "Alvo bloqueado pela política de segurança.")

            self._launch_app(alvo)
            seguranca.log_seg(
                "mobile", "PC_OPEN_APP", seguranca.BAIXO, "EXECUTED", "ok",
                {"app": nome_canonico}, usuario=device_id,
            )
            data = {"app": nome_canonico, "launched": True}
            return {
                "ok": True,
                "command": "PC_OPEN_APP",
                **data,
                "data": data,
            }

        if bool(seguranca.allowlist("aceitar_apps_instalados", False)):
            item, score = self._resolve_installed_app(app_limpo)
            if item and score >= 0.9:
                nome_canonico, tipo, valor = item
                if isinstance(valor, str) and valor.strip():
                    valor_limpo = valor.strip()
                    stem = Path(valor_limpo).stem.lower()
                    nome_norm = seguranca.normalizar(str(nome_canonico)).strip()
                    bloqueado = (
                        tipo not in ("appid", "uri", "arquivo")
                        or any(ch in _SHELL_META_CHARS for ch in valor_limpo)
                        or nome_norm in _BLOCKED_REMOTE_APPS
                        or "powershell" in nome_norm
                        or stem in _BLOCKED_REMOTE_APPS
                        or seguranca.comando_bloqueado(valor_limpo)
                        or seguranca.comando_bloqueado(str(nome_canonico))
                    )
                    if bloqueado:
                        seguranca.log_seg(
                            "mobile", "PC_OPEN_APP", seguranca.CRITICO, seguranca.DENY,
                            "blocked_target", {"app": str(nome_canonico)}, usuario=device_id,
                        )
                        raise CommandError(403, "app_not_allowed", "Alvo bloqueado pela política de segurança.")

                    if self._launch_installed_item is not None:
                        self._launch_installed_item(item)
                    elif self._custom_launch_app:
                        self._launch_app(
                            f"shell:AppsFolder\\{valor_limpo}" if tipo == "appid" else valor_limpo
                        )
                    else:
                        ferramentas_apps._lancar((nome_canonico, tipo, valor_limpo))

                    seguranca.log_seg(
                        "mobile", "PC_OPEN_APP", seguranca.BAIXO, "EXECUTED", "installed_app",
                        {"app": str(nome_canonico)}, usuario=device_id,
                    )
                    data = {"app": str(nome_canonico), "launched": True}
                    return {
                        "ok": True,
                        "command": "PC_OPEN_APP",
                        **data,
                        "data": data,
                    }

        seguranca.log_seg(
            "mobile", "PC_OPEN_APP", seguranca.MEDIO, seguranca.DENY,
            "app_not_allowed", {"app": app_limpo}, usuario=device_id,
        )
        raise CommandError(403, "app_not_allowed", f"Aplicativo fora da allowlist: {app_limpo}")

    def _handle_media(self, device_id: str, args: dict) -> dict:
        action = args.get("action")
        if not isinstance(action, str) or not action.strip():
            seguranca.log_seg(
                "mobile", "PC_MEDIA", seguranca.BAIXO, seguranca.DENY,
                "invalid_media_action", args, usuario=device_id,
            )
            raise CommandError(400, "invalid_media_action", "Parâmetro 'action' inválido.")
        key = action.strip().lower().replace("-", "_").replace(" ", "_")
        mapped = ALLOWED_MEDIA_ACTIONS.get(key)
        if not mapped:
            seguranca.log_seg(
                "mobile", "PC_MEDIA", seguranca.BAIXO, seguranca.DENY,
                "invalid_media_action", {"action": key}, usuario=device_id,
            )
            raise CommandError(400, "invalid_media_action", f"Ação de mídia não suportada: {action}")

        self._send_media(mapped)
        seguranca.log_seg(
            "mobile", "PC_MEDIA", seguranca.BAIXO, "EXECUTED", "ok",
            {"action": key}, usuario=device_id,
        )
        data = {"action": key, "executed": True}
        return {
            "ok": True,
            "command": "PC_MEDIA",
            **data,
            "data": data,
        }

    def _handle_spotify(self, device_id: str, args: dict) -> dict:
        import spotify

        raw_action = str(args.get("action") or "status").strip().lower().replace("-", "_")
        action_aliases = {
            "status": "status",
            "estado": "status",
            "devices": "devices",
            "dispositivos": "devices",
            "play": "play",
            "tocar": "play",
            "continuar": "play",
            "pause": "pause",
            "pausar": "pause",
            "play_pause": "play_pause",
            "next": "next",
            "proxima": "next",
            "próxima": "next",
            "previous": "previous",
            "prev": "previous",
            "anterior": "previous",
            "playlists": "playlists",
            "play_playlist": "play_playlist",
            "transfer": "transfer",
            "transferir": "transfer",
        }
        action = action_aliases.get(raw_action)
        if not action:
            raise CommandError(400, "invalid_spotify_action", f"Ação Spotify não suportada: {raw_action}")

        query = str(args.get("query") or "").strip()
        playlist = str(args.get("playlist") or "").strip()
        target_dev = str(args.get("device") or args.get("target") or args.get("target_type") or "").strip()

        if not spotify.configurado():
            fallback_keys = {
                "play": "playpause",
                "pause": "playpause",
                "play_pause": "playpause",
                "next": "nexttrack",
                "previous": "prevtrack",
            }
            if action in fallback_keys and not query and not playlist:
                self._send_media(fallback_keys[action])
                data = {
                    "configured": False,
                    "mode": "media_key_fallback",
                    "action": action,
                    "executed": True,
                }
                seguranca.log_seg("mobile", "PC_SPOTIFY", seguranca.BAIXO, "EXECUTED", "media_fallback", {"action": action}, usuario=device_id)
                return {"ok": True, "command": "PC_SPOTIFY", **data, "data": data}

            data = {
                "configured": False,
                "action": action,
                "message": "Spotify Web API não configurado no Desktop.",
            }
            seguranca.log_seg("mobile", "PC_SPOTIFY", seguranca.BAIXO, seguranca.ALLOW, "not_configured", {"action": action}, usuario=device_id)
            return {"ok": True, "command": "PC_SPOTIFY", **data, "data": data}

        if action == "status":
            data = {"configured": True, **spotify.estado()}
        elif action == "devices":
            data = {"configured": True, "devices": spotify.listar_dispositivos()}
        elif action == "playlists":
            data = {"configured": True, "playlists": spotify.minhas_playlists()}
        elif action == "play_playlist":
            alvo_pl = playlist or query
            if not alvo_pl:
                raise CommandError(400, "invalid_spotify_playlist", "Informe o nome ou URI da playlist.")
            res_pl = spotify.tocar_playlist(alvo_pl)
            data = {"configured": True, "action": action, **res_pl}
        elif action == "transfer":
            res_tr = spotify.transferir_reproducao(target_dev, tocar_agora=bool(args.get("play", True)))
            data = {"configured": True, "action": action, **res_tr}
        elif action == "play":
            if query:
                msg = spotify.tocar(query)
                if msg.startswith(("Abra o Spotify", "Não consegui")):
                    local_msg = spotify.ativar_e_tocar_local(query, msg)
                    if local_msg:
                        msg = local_msg
                data = {"configured": True, "action": action, "query": query, "message": msg, "state": spotify.estado()}
            else:
                msg = spotify.controlar_player("continuar") or ""
                if not msg:
                    self._send_media("playpause")
                    msg = "Reprodução alternada via tecla de mídia."
                data = {"configured": True, "action": action, "message": msg, "state": spotify.estado()}
        elif action == "play_pause":
            atual = spotify.estado()
            sub = "pausar" if atual.get("tocando") else "continuar"
            msg = spotify.controlar_player(sub) or ""
            if not msg:
                self._send_media("playpause")
                msg = "Reprodução alternada via tecla de mídia."
            data = {"configured": True, "action": action, "message": msg, "state": spotify.estado()}
        else:
            mapa_ctrl = {"pause": "pausar", "next": "proxima", "previous": "anterior"}
            msg = spotify.controlar_player(mapa_ctrl[action]) or ""
            if not msg:
                fb = {"pause": "playpause", "next": "nexttrack", "previous": "prevtrack"}[action]
                self._send_media(fb)
                msg = "Controle enviado via tecla de mídia."
            data = {"configured": True, "action": action, "message": msg}

        seguranca.log_seg(
            "mobile", "PC_SPOTIFY", seguranca.BAIXO, "EXECUTED", "ok",
            {"action": action}, usuario=device_id,
        )
        return {"ok": True, "command": "PC_SPOTIFY", **data, "data": data}

    def _handle_clipboard_push(self, device_id: str, args: dict) -> dict:
        if "text" not in args or not isinstance(args.get("text"), str):
            seguranca.log_seg(
                "mobile", "PC_CLIPBOARD_PUSH", seguranca.MEDIO, seguranca.DENY,
                "invalid_clipboard_payload", usuario=device_id,
            )
            raise CommandError(400, "invalid_clipboard_payload", "Campo 'text' deve ser string.")
        text = args["text"]
        if len(text) > MAX_CLIPBOARD_CHARS:
            seguranca.log_seg(
                "mobile", "PC_CLIPBOARD_PUSH", seguranca.MEDIO, seguranca.DENY,
                "clipboard_too_large", {"length": len(text)}, usuario=device_id,
            )
            raise CommandError(413, "clipboard_too_large", f"Texto excede o limite de {MAX_CLIPBOARD_CHARS} caracteres.")

        self._clipboard_copy(text)
        seguranca.log_seg(
            "mobile", "PC_CLIPBOARD_PUSH", seguranca.MEDIO, "EXECUTED", "ok",
            {"text": text}, usuario=device_id,
        )
        data = {"length": len(text)}
        return {
            "ok": True,
            "command": "PC_CLIPBOARD_PUSH",
            **data,
            "data": data,
        }

    def _handle_clipboard_pull(self, device_id: str) -> dict:
        raw_text = str(self._clipboard_paste() or "")
        truncated = len(raw_text) > MAX_CLIPBOARD_CHARS
        sliced = raw_text[:MAX_CLIPBOARD_CHARS]
        redacted_text = _redigir_clipboard(sliced)
        was_redacted = redacted_text != sliced
        seguranca.log_seg(
            "mobile", "PC_CLIPBOARD_PULL", seguranca.MEDIO, "EXECUTED", "ok",
            {"length": len(redacted_text), "truncated": truncated, "redacted": was_redacted},
            usuario=device_id,
        )
        data = {
            "text": redacted_text,
            "length": len(redacted_text),
            "truncated": truncated,
            "redacted": was_redacted,
        }
        return {
            "ok": True,
            "command": "PC_CLIPBOARD_PULL",
            **data,
            "data": data,
        }

    def _handle_list_skills(self, device_id: str) -> dict:
        import headset_handoff

        lista = []
        slugs_vistos = set()
        for sk in skills.listar():
            slugs_vistos.add(sk.slug)
            lista.append({
                "id": sk.slug,
                "slug": sk.slug,
                "title": sk.nome,
                "description": sk.descricao,
                "builtin": False,
            })

        if headset_handoff.SKILL_ID not in slugs_vistos:
            lista.append({
                "id": headset_handoff.SKILL_ID,
                "slug": headset_handoff.SKILL_ID,
                "title": headset_handoff.SKILL_TITLE,
                "description": headset_handoff.SKILL_DESCRIPTION,
                "builtin": True,
            })

        seguranca.log_seg(
            "mobile", "PC_LIST_SKILLS", seguranca.BAIXO, seguranca.ALLOW, "ok",
            {"count": len(lista)}, usuario=device_id,
        )
        data = {"skills": lista}
        return {
            "ok": True,
            "command": "PC_LIST_SKILLS",
            "skills": lista,
            "data": data,
        }

    def _handle_sync_mobile_skills(self, device_id: str, args: dict) -> dict:
        raw_skills = args.get("skills")
        if not isinstance(raw_skills, list):
            raise CommandError(400, "invalid_skills_payload", "Campo 'skills' deve ser uma lista.")
        if len(raw_skills) > 100:
            raise CommandError(400, "too_many_skills", "Máximo de 100 skills por sincronização.")

        sanitized = []
        for item in raw_skills:
            if not isinstance(item, dict):
                continue
            sid = str(item.get("id") or item.get("slug") or "").strip()[:80]
            if not sid or "/" in sid or "\\" in sid or ".." in sid:
                continue
            sanitized.append({
                "id": sid,
                "slug": str(item.get("slug") or sid).strip()[:80],
                "title": str(item.get("title") or sid).strip()[:120],
                "description": str(item.get("description") or "").strip()[:300],
                "actionCount": int(item.get("actionCount") or 0),
                "riskLevel": str(item.get("riskLevel") or "safe").strip()[:24],
                "requiresConfirmation": bool(item.get("requiresConfirmation", False)),
            })

        catalog_path = getattr(config, "DIR_DADOS", config.BASE / "dados") / "mobile_skills_catalog.json"
        try:
            catalog_path.parent.mkdir(parents=True, exist_ok=True)
            try:
                existing = json.loads(catalog_path.read_text(encoding="utf-8"))
                if not isinstance(existing, dict):
                    existing = {}
            except (OSError, ValueError):
                existing = {}
            existing[device_id] = {
                "synced_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                "skills": sanitized,
            }
            tmp = catalog_path.with_name(f"{catalog_path.name}.{secrets.token_hex(4)}.tmp")
            tmp.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, catalog_path)
        except OSError as err:
            raise CommandError(500, "sync_persist_failed", f"Falha ao persistir catálogo mobile: {err}") from err

        seguranca.log_seg(
            "mobile", "PC_SYNC_MOBILE_SKILLS", seguranca.BAIXO, "EXECUTED", "ok",
            {"synced": len(sanitized)}, usuario=device_id,
        )
        data = {"device_id": device_id, "synced": len(sanitized), "skills": sanitized}
        return {
            "ok": True,
            "command": "PC_SYNC_MOBILE_SKILLS",
            **data,
            "data": data,
        }

    def _handle_run_skill(self, device_id: str, args: dict) -> dict:
        skill_name = args.get("skill")
        if not isinstance(skill_name, str):
            seguranca.log_seg(
                "mobile", "PC_RUN_SKILL", seguranca.ALTO, seguranca.DENY,
                "invalid_skill_name", usuario=device_id,
            )
            raise CommandError(400, "invalid_skill_name", "Nome de skill inválido.")
        raw = skill_name.strip()
        if (
            not raw
            or "/" in raw
            or "\\" in raw
            or ".." in raw
            or "\x00" in raw
            or not _SKILL_NAME_RE.fullmatch(raw)
        ):
            seguranca.log_seg(
                "mobile", "PC_RUN_SKILL", seguranca.ALTO, seguranca.DENY,
                "invalid_skill_name", {"skill": raw}, usuario=device_id,
            )
            raise CommandError(400, "invalid_skill_name", "Nome de skill inválido.")

        if not getattr(config, "SKILLS_ATIVO", True):
            seguranca.log_seg(
                "mobile", "PC_RUN_SKILL", seguranca.MEDIO, seguranca.DENY,
                "skills_disabled", {"skill": raw}, usuario=device_id,
            )
            raise CommandError(409, "skills_disabled", "Skills estão desativadas.")

        raw_lower = raw.lower()
        raw_norm = seguranca.normalizar(raw).strip().replace("-", "_").replace(" ", "_")
        if raw_norm in {"permutacao_do_fone", "headset_handoff"}:
            import headset_handoff
            direcao = str(args.get("direction") or args.get("args") or "auto").strip()
            headset = str(args.get("headset") or headset_handoff.DEFAULT_HEADSET_NAME).strip()
            res = headset_handoff.executar_permutacao(
                direction=direcao,
                headset=headset,
                origem="mobile",
            )
            seguranca.log_seg(
                "mobile", "PC_RUN_SKILL", seguranca.BAIXO, "EXECUTED", "builtin",
                {"skill": headset_handoff.SKILL_ID, "direction": res.get("direction")},
                usuario=device_id,
            )
            return {
                "ok": True,
                "command": "PC_RUN_SKILL",
                "status": "executed",
                "skill": headset_handoff.SKILL_ID,
                "nome": headset_handoff.SKILL_TITLE,
                "data": res,
            }

        matched = next(
            (s for s in skills.listar() if s.slug == raw or s.nome.strip().lower() == raw_lower),
            None,
        )
        if matched is None:
            pendente = next(
                (s for s in skills.pendentes() if s.slug == raw or s.nome.strip().lower() == raw_lower),
                None,
            )
            if pendente is not None:
                seguranca.log_seg(
                    "mobile", "PC_RUN_SKILL", seguranca.ALTO, seguranca.DENY,
                    "skill_pending_approval", {"skill": pendente.slug}, usuario=device_id,
                )
                raise CommandError(403, "skill_pending_approval", f"Skill '{pendente.slug}' aguarda aprovação no Desktop.")
            seguranca.log_seg(
                "mobile", "PC_RUN_SKILL", seguranca.MEDIO, seguranca.DENY,
                "skill_not_found", {"skill": raw}, usuario=device_id,
            )
            raise CommandError(404, "skill_not_found", f"Skill autorizada não encontrada: {raw}")

        if not skills.corpo(matched.slug):
            raise CommandError(404, "skill_not_found", f"Skill sem conteúdo válido: {matched.slug}")

        skills.marcar_uso(matched.slug)
        skill_args = str(args.get("args") or "").strip()[:300]
        if self.runtime is not None and getattr(self.runtime, "_started", False) and hasattr(self.runtime, "submit_command"):
            prompt = f"Use a skill aprovada '{matched.slug}' ({matched.nome}) e siga o procedimento dela."
            if skill_args:
                prompt += f" Parâmetros informados pelo usuário: {skill_args}"
            operation_id = self.runtime.submit_command(prompt)
            seguranca.log_seg(
                "mobile", "PC_RUN_SKILL", seguranca.MEDIO, "EXECUTED", "queued",
                {"skill": matched.slug, "operation_id": operation_id}, usuario=device_id,
            )
            data = {
                "status": "queued",
                "skill": matched.slug,
                "nome": matched.nome,
                "operation_id": operation_id,
            }
            return {
                "ok": True,
                "command": "PC_RUN_SKILL",
                **data,
                "data": data,
            }

        seguranca.log_seg(
            "mobile", "PC_RUN_SKILL", seguranca.MEDIO, "EXECUTED", "loaded",
            {"skill": matched.slug}, usuario=device_id,
        )
        data = {
            "status": "loaded",
            "skill": matched.slug,
            "nome": matched.nome,
            "descricao": matched.descricao,
        }
        return {
            "ok": True,
            "command": "PC_RUN_SKILL",
            **data,
            "data": data,
        }

    def _handle_temp(self, device_id: str) -> dict:
        import processos_ops
        cpu_temp = processos_ops._obter_temperatura_cpu()
        gpu_temp = processos_ops._obter_temperatura_gpu()
        temps = [t for t in (cpu_temp, gpu_temp) if t is not None]
        if not temps:
            thermal_state = "unavailable"
        else:
            pico = max(temps)
            thermal_state = "critical" if pico >= 85.0 else ("warm" if pico >= 75.0 else "normal")
        disponivel = bool(temps)
        seguranca.log_seg("mobile", "PC_TEMP", seguranca.BAIXO, seguranca.ALLOW, "ok", usuario=device_id)
        data = {
            "cpu_celsius": cpu_temp,
            "gpu_celsius": gpu_temp,
            "thermal_state": thermal_state,
            "disponivel": disponivel,
            "timestamp": int(time.time() * 1000),
        }
        return {
            "ok": True,
            "command": "PC_TEMP",
            **data,
            "data": data,
        }

    def _handle_thermal(self, device_id: str, args: dict) -> dict:
        import processos_ops
        mode = str(args.get("mode") or "status").strip().lower()
        simular = mode not in {"protect", "apply", "mitigar", "ativar", "enforce"}
        raw_limit = args.get("limit_celsius", 82)
        try:
            limit = int(raw_limit)
        except (TypeError, ValueError) as err:
            raise CommandError(400, "invalid_thermal_limit", "Parâmetro 'limit_celsius' inválido.") from err
        limit = max(50, min(105, limit))

        res = processos_ops.proteger_temperatura(limite_celsius=limit, simular=simular)
        gpu_temp = processos_ops._obter_temperatura_gpu()
        cpu_temp = res.get("temperatura")
        temps = [t for t in (cpu_temp, gpu_temp) if t is not None]
        if not temps:
            thermal_state = "unavailable"
        else:
            pico = max(temps)
            thermal_state = "critical" if pico >= limit else ("warm" if pico >= (limit - 8) else "normal")
        data = {
            **res,
            "cpu_celsius": cpu_temp,
            "gpu_celsius": gpu_temp,
            "thermal_state": thermal_state,
            "mode": mode,
            "timestamp": int(time.time() * 1000),
        }
        seguranca.log_seg(
            "mobile", "PC_THERMAL", seguranca.BAIXO, "EXECUTED" if not simular else seguranca.ALLOW,
            mode, usuario=device_id,
        )
        return {"ok": True, "command": "PC_THERMAL", **data, "data": data}

    def _handle_power_plan(self, device_id: str, args: dict) -> dict:
        import processos_ops
        plan_raw = str(args.get("plan") or args.get("mode") or "status").strip().lower().replace("-", "_").replace(" ", "_")
        if plan_raw in {"", "list", "listar", "status", "consultar", "get"}:
            res = processos_ops.listar_planos_energia()
            seguranca.log_seg("mobile", "PC_POWER_PLAN", seguranca.BAIXO, seguranca.ALLOW, "list", usuario=device_id)
            return {"ok": True, "command": "PC_POWER_PLAN", **res, "data": res}

        mapa = {
            "power_saver": ("silencioso", ""),
            "saver": ("silencioso", ""),
            "economia": ("silencioso", ""),
            "economia_energia": ("silencioso", ""),
            "silencioso": ("silencioso", ""),
            "silent": ("silencioso", ""),
            "balanced": ("equilibrado", ""),
            "equilibrado": ("equilibrado", ""),
            "normal": ("equilibrado", ""),
            "high_performance": ("desempenho", ""),
            "high": ("desempenho", ""),
            "performance": ("desempenho", ""),
            "alto_desempenho": ("desempenho", ""),
            "desempenho": ("desempenho", ""),
            "ultimate": ("desempenho", "maximo"),
            "ultimate_performance": ("desempenho", "maximo"),
            "maximo": ("desempenho", "maximo"),
            "desempenho_maximo": ("desempenho", "maximo"),
            "auto": ("auto", ""),
        }
        escolha = mapa.get(plan_raw)
        if escolha is None:
            raise CommandError(400, "invalid_power_plan", f"Plano de energia inválido: {plan_raw}")

        modo, esquema = escolha
        self._autorizar_mobile(
            device_id,
            "mobile.power_plan",
            seguranca.MEDIO,
            True,
            f"alterar plano de energia para '{modo}'",
            {"modo": modo, "esquema": esquema},
        )
        res = processos_ops.gerenciar_plano_energia(modo=modo, esquema=esquema)
        seguranca.log_seg(
            "mobile", "PC_POWER_PLAN", seguranca.BAIXO, "EXECUTED", modo,
            {"plan": plan_raw}, usuario=device_id,
        )
        return {"ok": bool(res.get("sucesso", True)), "command": "PC_POWER_PLAN", **res, "data": res}

    def _handle_app_volume(self, device_id: str, args: dict) -> dict:
        import audio_apps
        tool = str(args.get("tool") or "").strip().lower()
        action_raw = str(args.get("action") or "").strip().lower()
        app = str(args.get("app") or "").strip()

        if tool == "listar_volumes_apps" or action_raw in {"list", "listar"} or not app:
            res = audio_apps.listar_volumes_apps_dados()
            seguranca.log_seg("mobile", "PC_APP_VOLUME", seguranca.BAIXO, seguranca.ALLOW, "list", usuario=device_id)
            return {"ok": bool(res.get("ok", True)), "command": "PC_APP_VOLUME", **res, "data": res}

        if len(app) > _MAX_APP_LEN or any(ch in _SHELL_META_CHARS for ch in app):
            raise CommandError(400, "invalid_app_name", "Nome de aplicativo inválido.")

        if isinstance(args.get("mute"), bool) and not action_raw:
            acao_pt = "mutar" if args["mute"] else "desmutar"
        else:
            acao_map = {
                "": "definir",
                "set": "definir",
                "definir": "definir",
                "up": "aumentar",
                "aumentar": "aumentar",
                "down": "diminuir",
                "diminuir": "diminuir",
                "mute": "mutar",
                "mutar": "mutar",
                "unmute": "desmutar",
                "desmutar": "desmutar",
                "toggle": "alternar_mudo",
                "alternar_mudo": "alternar_mudo",
                "get": "consultar",
                "status": "consultar",
                "consultar": "consultar",
            }
            acao_pt = acao_map.get(action_raw)
            if acao_pt is None:
                raise CommandError(400, "invalid_volume_action", f"Ação de volume inválida: {action_raw}")

        raw_nivel = args.get("volume", args.get("level", -1))
        try:
            nivel = int(raw_nivel)
        except (TypeError, ValueError) as err:
            raise CommandError(400, "invalid_volume_level", "Nível de volume inválido.") from err
        if nivel < -1 or nivel > 100:
            raise CommandError(400, "invalid_volume_level", "Nível de volume deve estar entre 0 e 100.")

        msg = audio_apps.controlar_volume_app(app, nivel=nivel, acao=acao_pt)
        data = {"app": app, "action": acao_pt, "volume": nivel, "message": msg}
        seguranca.log_seg(
            "mobile", "PC_APP_VOLUME", seguranca.BAIXO, "EXECUTED", acao_pt,
            {"app": app, "volume": nivel}, usuario=device_id,
        )
        return {"ok": True, "command": "PC_APP_VOLUME", **data, "data": data}

    def _handle_kill_frozen(self, device_id: str, args: dict) -> dict:
        import processos_ops
        target = str(args.get("target") or "").strip()
        if len(target) > _MAX_APP_LEN or any(ch in _SHELL_META_CHARS for ch in target):
            raise CommandError(400, "invalid_target", "Alvo inválido para encerramento de travados.")
        simulate = bool(args.get("simulate", False))
        if not simulate:
            self._autorizar_mobile(
                device_id,
                "mobile.kill_frozen",
                seguranca.MEDIO,
                True,
                f"encerrar processos travados ({target or 'todos'})",
                {"target": target},
            )
        res = processos_ops.encerrar_processos_travados(matar=not simulate, alvo=target)
        seguranca.log_seg(
            "mobile", "PC_KILL_FROZEN", seguranca.MEDIO, "EXECUTED", "ok",
            {"target": target, "encerrados": res.get("encerrados", 0)}, usuario=device_id,
        )
        return {"ok": True, "command": "PC_KILL_FROZEN", **res, "data": res}

    def _handle_backup(self, device_id: str, args: dict) -> dict:
        import disco_ops
        origem = str(args.get("origem") or args.get("source") or args.get("target") or "").strip()
        destino = str(args.get("destino") or args.get("destination") or "").strip()
        for campo, val in (("origem", origem), ("destino", destino)):
            if val and (".." in val or "\x00" in val or any(ch in _SHELL_META_CHARS for ch in val)):
                raise CommandError(400, "invalid_backup_path", f"Caminho inválido para '{campo}'.")
        import ferramentas
        for campo, val in (("origem", origem), ("destino", destino)):
            if val and ferramentas._protegido(val):
                raise CommandError(403, "protected_path", f"Caminho protegido para '{campo}'.")
        self._autorizar_mobile(
            device_id,
            "mobile.backup",
            seguranca.MEDIO,
            True,
            "executar backup incremental",
            {"origem": origem, "destino": destino},
        )
        res = disco_ops.executar_backup_incremental(origem=origem, destino=destino)
        seguranca.log_seg(
            "mobile", "PC_BACKUP", seguranca.MEDIO, "EXECUTED",
            "ok" if res.get("sucesso") else "failed", usuario=device_id,
        )
        return {"ok": bool(res.get("sucesso", True)), "command": "PC_BACKUP", **res, "data": res}

    def _handle_clean_disk(self, device_id: str, args: dict) -> dict:
        import disco_ops
        scope = str(args.get("scope") or "all").strip().lower()
        if scope not in {"all", "temp", "cache", "simulate"}:
            raise CommandError(400, "invalid_clean_scope", f"Escopo de limpeza inválido: {scope}")
        execute = bool(args.get("execute", scope != "simulate"))
        if execute:
            alto = scope == "all"
            self._autorizar_mobile(
                device_id,
                f"mobile.clean_disk.{scope}",
                seguranca.ALTO if alto else seguranca.MEDIO,
                not alto,
                f"limpar disco no escopo '{scope}'",
                {"scope": scope, "execute": execute},
            )
        res = disco_ops.limpar_disco(
            executar=execute,
            incluir_docker=(scope == "all"),
            incluir_builds=(scope == "all"),
            limite_pct=0,
            incluir_temp=(scope in {"all", "temp", "simulate"}),
        )
        seguranca.log_seg(
            "mobile", "PC_CLEAN_DISK", seguranca.MEDIO, "EXECUTED", scope,
            {"bytes_liberados": res.get("bytes_liberados", 0)}, usuario=device_id,
        )
        return {"ok": True, "command": "PC_CLEAN_DISK", **res, "data": res}

    def _handle_eject_usb(self, device_id: str, args: dict) -> dict:
        import disco_ops
        drive = str(args.get("drive") or args.get("unidade") or "").strip()
        if drive and not re.fullmatch(r"[A-Za-z]:?\\?", drive):
            raise CommandError(400, "invalid_drive", "Unidade USB inválida (ex: 'E' ou 'E:').")
        if drive and drive[0].upper() == "C":
            raise CommandError(403, "protected_drive", "Unidade do sistema não pode ser ejetada.")
        self._autorizar_mobile(
            device_id,
            "mobile.eject_usb",
            seguranca.MEDIO,
            True,
            f"ejetar unidade USB '{drive or 'ociosa'}'",
            {"drive": drive},
        )
        res = disco_ops.ejetar_usb_ocioso(unidade=drive)
        seguranca.log_seg(
            "mobile", "PC_EJECT_USB", seguranca.MEDIO, "EXECUTED",
            "ok" if res.get("sucesso") else "failed",
            {"drive": drive}, usuario=device_id,
        )
        return {"ok": bool(res.get("sucesso", True)), "command": "PC_EJECT_USB", **res, "data": res}

    def _handle_tasks_status(self, device_id: str, cmd: str, args: dict) -> dict:
        import tarefas_longas
        tid_raw = args.get("task_id") if args.get("task_id") is not None else args.get("id")
        if tid_raw is not None and str(tid_raw).strip():
            tid = str(tid_raw).strip()
            if not _TASK_ID_RE.fullmatch(tid):
                raise CommandError(400, "invalid_task_id", "Identificador de tarefa inválido.")
            item = tarefas_longas.obter(tid, incluir_relatorio=bool(args.get("include_report", False)))
            if item is None:
                raise CommandError(404, "task_not_found", f"Tarefa não encontrada: {tid}")
            seguranca.log_seg("mobile", cmd, seguranca.BAIXO, seguranca.ALLOW, "single", {"task_id": tid}, usuario=device_id)
            data = {"task": item, "timestamp": int(time.time() * 1000)}
            return {"ok": True, "command": cmd, "task": item, "data": data}

        itens = tarefas_longas.listar()
        ativas = tarefas_longas.ativas_count()
        ledger = tarefas_longas.ledger() if hasattr(tarefas_longas, "ledger") else {}
        aguardando = (
            tarefas_longas.pendentes_aprovacao_count()
            if hasattr(tarefas_longas, "pendentes_aprovacao_count")
            else 0
        )
        seguranca.log_seg("mobile", cmd, seguranca.BAIXO, seguranca.ALLOW, "ok", usuario=device_id)
        data = {
            "ativas": ativas,
            "aguardando_aprovacao": aguardando,
            "tarefas": itens,
            "ledger": ledger,
            "timestamp": int(time.time() * 1000),
        }
        return {
            "ok": True,
            "command": cmd,
            **data,
            "data": data,
        }

    def _handle_delegate_task(self, device_id: str, args: dict) -> dict:
        import tarefas_longas
        objetivo = args.get("objetivo") or args.get("objective") or args.get("query")
        if not isinstance(objetivo, str) or not 1 <= len(objetivo.strip()) <= 300:
            seguranca.log_seg(
                "mobile", "PC_DELEGATE_TASK", seguranca.MEDIO, seguranca.DENY,
                "invalid_task_objective", args, usuario=device_id,
            )
            raise CommandError(400, "invalid_task_objective", "Parâmetro 'objetivo' inválido (1 a 300 caracteres).")

        perfil = str(args.get("perfil") or args.get("profile") or "pesquisador").strip().lower()
        if perfil not in {"pesquisador", "analista_arquivos", "lote_pdfs"}:
            seguranca.log_seg(
                "mobile", "PC_DELEGATE_TASK", seguranca.MEDIO, seguranca.DENY,
                "invalid_task_profile", {"perfil": perfil}, usuario=device_id,
            )
            raise CommandError(400, "invalid_task_profile", "Perfil de subagente não permitido pelo Mobile.")

        abrir_palco = bool(args.get("abrir_palco", True))
        extra_params = {"aplicar": False} if perfil == "lote_pdfs" else None
        try:
            if extra_params is not None:
                info = tarefas_longas.iniciar(
                    objetivo.strip(),
                    perfil=perfil,
                    abrir_palco=abrir_palco,
                    origem="mobile",
                    params=extra_params,
                )
            else:
                info = tarefas_longas.iniciar(
                    objetivo.strip(),
                    perfil=perfil,
                    abrir_palco=abrir_palco,
                    origem="mobile",
                )
        except RuntimeError as err:
            seguranca.log_seg(
                "mobile", "PC_DELEGATE_TASK", seguranca.BAIXO, seguranca.DENY,
                "concurrency_limit", usuario=device_id,
            )
            raise CommandError(409, "task_limit_reached", str(err))
        except ValueError as err:
            raise CommandError(400, "invalid_task_payload", str(err))

        seguranca.log_seg(
            "mobile", "PC_DELEGATE_TASK", seguranca.BAIXO, "EXECUTED", "started",
            {"task_id": info["id"], "perfil": perfil}, usuario=device_id,
        )
        data = {"task_id": info["id"], "task": info}
        return {
            "ok": True,
            "command": "PC_DELEGATE_TASK",
            **data,
            "data": data,
        }

    def _handle_exec_tool(
        self,
        device_id: str,
        args: dict,
        *,
        client_ip: str = "",
        local_ip: str = "",
    ) -> dict:
        tool = str(args.get("tool") or "").strip().lower()
        if not tool or tool in _BLOCKED_REMOTE_TOOLS:
            seguranca.log_seg(
                "mobile", "PC_EXEC_TOOL", seguranca.ALTO, seguranca.DENY,
                "tool_not_allowed", {"tool": tool}, usuario=device_id,
            )
            raise CommandError(403, "tool_not_allowed", f"Ferramenta não permitida via Mobile: {tool or '(vazia)'}")

        params = args.get("params")
        if params is None:
            params = {}
        if not isinstance(params, dict):
            raise CommandError(400, "invalid_tool_params", "Parâmetro 'params' deve ser um objeto.")

        if tool == "create_mini_app":
            self._autorizar_mobile(
                device_id,
                "mobile.create_mini_app",
                seguranca.MEDIO,
                True,
                f"criar mini-app '{str(params.get('title') or 'Mini-App')[:60]}'",
                params,
            )
            import mini_app_sandbox
            import mobile_pairing

            prefer_ts = bool(client_ip and mobile_pairing.is_tailscale_ip(client_ip))
            bind_ip = None
            if local_ip and mobile_pairing.is_reachable_mobile_ip(local_ip):
                bind_ip = local_ip
            try:
                res = mini_app_sandbox.criar_mini_app(
                    params,
                    lan_ip=bind_ip,
                    prefer_tailscale=prefer_ts,
                )
            except ValueError as err:
                seguranca.log_seg(
                    "mobile", "PC_EXEC_TOOL", seguranca.ALTO, seguranca.DENY,
                    "invalid_mini_app_params", {"tool": tool}, usuario=device_id,
                )
                raise CommandError(400, "invalid_tool_params", str(err))

            data = dict(res.get("data") or {})
            seguranca.log_seg(
                "mobile", "PC_EXEC_TOOL", seguranca.ALTO, "EXECUTED", "ok",
                {"tool": tool, "sandbox_id": data.get("sandbox_id", ""), "ttl_seconds": data.get("ttl_seconds", 0)},
                usuario=device_id,
            )
            return {
                "ok": True,
                "command": "PC_EXEC_TOOL",
                "tool": tool,
                "data": data,
            }

        if tool == "listar_skills":
            res = self._handle_list_skills(device_id)
            return {"ok": True, "command": "PC_EXEC_TOOL", "tool": tool, "data": res["data"]}
        if tool == "verificar_protecao_termica":
            res = self._handle_thermal(device_id, params)
            return {"ok": True, "command": "PC_EXEC_TOOL", "tool": tool, "data": res["data"]}
        if tool == "controlar_plano_energia":
            merged = {**params}
            if "plan" not in merged and "mode" not in merged and "plan" in args:
                merged["plan"] = args["plan"]
            res = self._handle_power_plan(device_id, merged)
            return {"ok": bool(res["ok"]), "command": "PC_EXEC_TOOL", "tool": tool, "data": res["data"]}
        if tool == "listar_volumes_apps":
            res = self._handle_app_volume(device_id, {"action": "list"})
            return {"ok": bool(res["ok"]), "command": "PC_EXEC_TOOL", "tool": tool, "data": res["data"]}
        if tool == "ajustar_volume_app":
            merged = {**params}
            for k in ("app", "volume", "level", "action", "mute"):
                if k not in merged and k in args:
                    merged[k] = args[k]
            res = self._handle_app_volume(device_id, merged)
            return {"ok": bool(res["ok"]), "command": "PC_EXEC_TOOL", "tool": tool, "data": res["data"]}
        if tool == "encerrar_apps_travados":
            merged = {**params}
            if "target" not in merged and "target" in args:
                merged["target"] = args["target"]
            res = self._handle_kill_frozen(device_id, merged)
            return {"ok": True, "command": "PC_EXEC_TOOL", "tool": tool, "data": res["data"]}
        if tool == "executar_backup_incremental":
            merged = {**params}
            for k in ("origem", "destino", "source", "destination", "target"):
                if k not in merged and k in args:
                    merged[k] = args[k]
            res = self._handle_backup(device_id, merged)
            return {"ok": bool(res["ok"]), "command": "PC_EXEC_TOOL", "tool": tool, "data": res["data"]}
        if tool == "limpar_disco":
            merged = {**params}
            for k in ("scope", "execute"):
                if k not in merged and k in args:
                    merged[k] = args[k]
            res = self._handle_clean_disk(device_id, merged)
            return {"ok": True, "command": "PC_EXEC_TOOL", "tool": tool, "data": res["data"]}
        if tool == "ejetar_usb_ocioso":
            merged = {**params}
            for k in ("drive", "unidade"):
                if k not in merged and k in args:
                    merged[k] = args[k]
            res = self._handle_eject_usb(device_id, merged)
            return {"ok": bool(res["ok"]), "command": "PC_EXEC_TOOL", "tool": tool, "data": res["data"]}
        if tool == "permutacao_do_fone":
            res = self._handle_run_skill(device_id, {"skill": "permutacao_do_fone", **params})
            return {"ok": True, "command": "PC_EXEC_TOOL", "tool": tool, "data": res["data"]}

        seguranca.log_seg(
            "mobile", "PC_EXEC_TOOL", seguranca.MEDIO, seguranca.DENY,
            "tool_not_supported", {"tool": tool}, usuario=device_id,
        )
        raise CommandError(501, "tool_not_supported", f"Ferramenta não suportada neste Desktop: {tool}")

    def _handle_task_cancel(self, device_id: str, args: dict) -> dict:
        import tarefas_longas
        tid = args.get("task_id") if args.get("task_id") is not None else args.get("id")
        if not isinstance(tid, str) or not _TASK_ID_RE.fullmatch(tid.strip()):
            seguranca.log_seg(
                "mobile", "PC_TASK_CANCEL", seguranca.MEDIO, seguranca.DENY,
                "invalid_task_id", args, usuario=device_id,
            )
            raise CommandError(400, "invalid_task_id", "Identificador de tarefa inválido.")
        try:
            info = tarefas_longas.cancelar(tid.strip())
        except LookupError:
            raise CommandError(404, "task_not_found", f"Tarefa não encontrada: {tid}")
        except ValueError as err:
            raise CommandError(400, "invalid_task_id", str(err))

        seguranca.log_seg(
            "mobile", "PC_TASK_CANCEL", seguranca.BAIXO, "EXECUTED", "cancelled",
            {"task_id": info["id"]}, usuario=device_id,
        )
        data = {"task_id": info["id"], "cancelada": info}
        return {
            "ok": True,
            "command": "PC_TASK_CANCEL",
            **data,
            "data": data,
        }

    def _handle_sync_unlocks(self, device_id: str, args: dict) -> dict:
        import unlocks_state
        if not isinstance(args, dict):
            raise CommandError(400, "invalid_unlocks_payload", "Payload de unlocks inválido.")
        remoto = args.get("state") if isinstance(args.get("state"), dict) else args
        res = unlocks_state.merge_unlocks_or(remoto)
        if self.runtime is not None and hasattr(self.runtime, "_events"):
            try:
                self.runtime._events.put({
                    "type": "synthesis_state",
                    "state": res["state"],
                    "newly_unlocked": res["newly_unlocked"],
                })
            except Exception:
                pass
        seguranca.log_seg(
            "mobile",
            "PC_SYNC_UNLOCKS",
            seguranca.BAIXO,
            seguranca.ALLOW,
            "ok",
            {"newly_unlocked": res["newly_unlocked"]},
            usuario=device_id,
        )
        return {
            "ok": True,
            "command": "PC_SYNC_UNLOCKS",
            "data": res["state"],
            "newly_unlocked": res["newly_unlocked"],
        }

    def execute_killswitch(self, reason: str, source: str, actor_label: str) -> dict:
        clean_reason = re.sub(r"[\r\n\x00-\x1f\x7f]+", " ", str(reason or "manual")).strip()[:120] or "manual"
        self._lock_workstation()
        sessao.bloquear()
        seguranca.log_seg(
            "mobile",
            "killswitch",
            seguranca.CRITICO,
            seguranca.ALLOW,
            "lock_workstation",
            {"reason": clean_reason, "source": str(source)[:40]},
            resultado="locked",
            usuario=actor_label,
        )
        data = {
            "locked": True,
            "reason": clean_reason,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        return {
            "ok": True,
            "command": "LOCK_WORKSTATION",
            **data,
            "data": data,
        }
