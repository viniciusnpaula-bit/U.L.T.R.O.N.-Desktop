"""Ponte reversa PC -> Celular via WebSocket RPC (bridge_protocol.json) e fallback Long-Poll HTTP LAN."""
from __future__ import annotations

import re
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass

import mobile_pairing
import seguranca

BRIDGE_PROTOCOL = "ultron-bridge/2.0"
ALLOWED_WS_METHODS = frozenset({
    "unlocks_sync",
    "md_delta_sync",
    "telemetry_subscribe",
    "telemetry_sample",
    "desktop_remote_action",
    "mobile_island_push",
    "ping",
})
PROFILE_PRIMARY_HEX = {
    "ultron": "#D92332",
    "jarvis": "#3E8FBF",
    "visao": "#F5A623",
}
ALLOWED_ISLAND_MODES = frozenset({"idle", "listening", "thinking", "speaking", "executing", "alert"})
ALLOWED_SFX_EVENTS = frozenset({
    "wakeDetected",
    "speechEnd",
    "ttsStart",
    "ttsEnd",
    "actionDone",
    "modeSwitch",
    "cardOpen",
    "cardDismiss",
    "jarvisTakeover",
    "visionFusion",
    "vaultUnlock",
    "vaultLock",
    "clipboardSecureCopy",
})
HEARTBEAT_INTERVAL_MS = 5000
HEARTBEAT_TIMEOUT_MS = 15000

POLL_WAIT_MIN_S = 1
POLL_WAIT_MAX_S = 25
POLL_WAIT_DEFAULT_S = 20

DEFAULT_RESULT_TIMEOUT_S = 14.0
SENSITIVE_RESULT_TIMEOUT_S = 25.0

MEDIA_ACTIONS = frozenset({"play_pause", "play", "pause", "next", "previous", "stop"})
SENSITIVE_MOBILE_COMMANDS = frozenset({
    "WHATSAPP",
    "WHATSAPP_CALL",
    "SMS",
    "REPLY_MESSAGE",
    "DIAL",
    "CALL_PHONE",
    "CREATE_EVENT",
})
ALLOWED_MOBILE_COMMANDS = frozenset({
    "PING",
    "DEVICE_STATUS",
    "OPEN_APP",
    "OPEN_CAMERA",
    "TORCH_ON",
    "TORCH_OFF",
    "TORCH_TOGGLE",
    "VOLUME_SET",
    "VOLUME_UP",
    "VOLUME_DOWN",
    "VOLUME_MUTE",
    "MEDIA",
    "VIBRATE",
    "NOTE",
    "READ_CALENDAR",
    "READ_MESSAGES",
    "LIST_SKILLS",
    "RUN_SKILL",
    "HEADSET_HANDOFF",
    "PERMUTACAO_DO_FONE",
    *SENSITIVE_MOBILE_COMMANDS,
})

_DIAL_RE = re.compile(r"^[0-9+\-()\s*#]{2,32}$")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class MobileBridgeError(RuntimeError):
    """Erro controlado ao despachar ou aguardar comando para o U.L.T.R.O.N. Mobile."""

    def __init__(self, error_code: str, message: str):
        super().__init__(message)
        self.error_code = error_code
        self.message = message


def _limpar_texto(valor, campo: str, *, max_len: int, permitir_quebra: bool = False) -> str:
    if not isinstance(valor, str):
        raise ValueError(f"Campo '{campo}' deve ser texto.")
    texto = valor.strip() if not permitir_quebra else valor.strip("\r\n ").replace("\r\n", "\n")
    if not texto:
        raise ValueError(f"Campo '{campo}' é obrigatório.")
    if len(texto) > max_len:
        raise ValueError(f"Campo '{campo}' excede {max_len} caracteres.")
    if _CONTROL_RE.search(texto) or (not permitir_quebra and ("\n" in texto or "\r" in texto)):
        raise ValueError(f"Campo '{campo}' contém caracteres de controle inválidos.")
    return texto


def _exigir_int(valor, campo: str, minimo: int, maximo: int) -> int:
    if isinstance(valor, bool) or not isinstance(valor, int):
        if isinstance(valor, str) and valor.strip().lstrip("+-").isdigit():
            valor = int(valor.strip())
        else:
            raise ValueError(f"Campo '{campo}' deve ser inteiro entre {minimo} e {maximo}.")
    if valor < minimo or valor > maximo:
        raise ValueError(f"Campo '{campo}' deve estar entre {minimo} e {maximo}.")
    return valor


def validate_reverse_command(command: str, args: dict | None = None) -> tuple[str, dict]:
    """Valida comando PC -> Celular em allowlist estrita antes de enfileirar."""
    if not isinstance(command, str) or not command.strip():
        raise ValueError("Comando Mobile ausente.")
    cmd = command.strip().upper()
    if cmd not in ALLOWED_MOBILE_COMMANDS:
        raise ValueError(f"Comando Mobile não permitido: {cmd}")
    raw = {} if args is None else args
    if not isinstance(raw, dict):
        raise ValueError("Argumentos do comando Mobile devem formar um objeto.")

    if cmd in {
        "PING",
        "DEVICE_STATUS",
        "OPEN_CAMERA",
        "TORCH_ON",
        "TORCH_OFF",
        "TORCH_TOGGLE",
        "VOLUME_UP",
        "VOLUME_DOWN",
        "VOLUME_MUTE",
        "READ_MESSAGES",
        "LIST_SKILLS",
    }:
        return cmd, {}

    if cmd == "RUN_SKILL":
        skill = _limpar_texto(
            raw.get("skill") or raw.get("id") or raw.get("name"),
            "skill",
            max_len=80,
        )
        out = {"skill": skill}
        if raw.get("args"):
            out["args"] = _limpar_texto(str(raw.get("args")), "args", max_len=300)
        if raw.get("direction"):
            out["direction"] = _limpar_texto(str(raw.get("direction")), "direction", max_len=32)
        if raw.get("headset"):
            out["headset"] = _limpar_texto(str(raw.get("headset")), "headset", max_len=80)
        return cmd, out

    if cmd in {"HEADSET_HANDOFF", "PERMUTACAO_DO_FONE"}:
        raw_dir = str(raw.get("direction") or raw.get("args") or "auto").strip().lower()
        if any(tok in raw_dir for tok in ("mobile", "celular", "telefone", "bluetooth")) or raw_dir == "bt":
            dir_norm = "to_mobile"
        elif any(tok in raw_dir for tok in ("desktop", "pc", "computador", "dongle", "windows")):
            dir_norm = "to_desktop"
        elif raw_dir in {"", "auto"}:
            dir_norm = "auto"
        else:
            raise ValueError(f"Direção inválida para handoff do fone: {raw_dir}")
        out = {"direction": dir_norm}
        if raw.get("headset"):
            out["headset"] = _limpar_texto(str(raw.get("headset")), "headset", max_len=80)
        return cmd, out

    if cmd == "CALL_PHONE":
        target = _limpar_texto(raw.get("target") or raw.get("number"), "target", max_len=120)
        return cmd, {"target": target}

    if cmd == "WHATSAPP_CALL":
        target = _limpar_texto(raw.get("target") or raw.get("number"), "target", max_len=120)
        video = bool(raw.get("video", False) or str(raw.get("mode") or "").strip().lower() == "video")
        return cmd, {"target": target, "video": video}

    if cmd == "OPEN_APP":
        return cmd, {"app": _limpar_texto(raw.get("app"), "app", max_len=80)}

    if cmd == "VOLUME_SET":
        percent = _exigir_int(raw.get("percent"), "percent", 0, 100)
        return cmd, {"percent": percent}

    if cmd == "MEDIA":
        action = _limpar_texto(raw.get("action"), "action", max_len=32).lower()
        if action not in MEDIA_ACTIONS:
            raise ValueError(f"Ação de mídia inválida: {action}")
        return cmd, {"action": action}

    if cmd == "VIBRATE":
        dur = 280 if "durationMs" not in raw or raw.get("durationMs") is None else _exigir_int(
            raw.get("durationMs"), "durationMs", 50, 5000
        )
        return cmd, {"durationMs": dur}

    if cmd == "NOTE":
        return cmd, {"text": _limpar_texto(raw.get("text"), "text", max_len=4000, permitir_quebra=True)}

    if cmd == "READ_CALENDAR":
        days = 3 if "days" not in raw or raw.get("days") is None else _exigir_int(
            raw.get("days"), "days", 1, 14
        )
        return cmd, {"days": days}

    if cmd in {"WHATSAPP", "SMS", "REPLY_MESSAGE"}:
        target = _limpar_texto(raw.get("target"), "target", max_len=120)
        text = _limpar_texto(raw.get("text"), "text", max_len=2000, permitir_quebra=True)
        return cmd, {"target": target, "text": text}

    if cmd == "DIAL":
        number = _limpar_texto(raw.get("number"), "number", max_len=32)
        if not _DIAL_RE.fullmatch(number) or not any(ch.isdigit() for ch in number):
            raise ValueError("Número de telefone inválido.")
        return cmd, {"number": number}

    if cmd == "CREATE_EVENT":
        title = _limpar_texto(raw.get("title"), "title", max_len=200)
        start = _limpar_texto(raw.get("start"), "start", max_len=64)
        out = {"title": title, "start": start}
        if raw.get("end"):
            out["end"] = _limpar_texto(raw.get("end"), "end", max_len=64)
        if raw.get("notes"):
            out["notes"] = _limpar_texto(raw.get("notes"), "notes", max_len=1000, permitir_quebra=True)
        return cmd, out

    raise ValueError(f"Comando Mobile não suportado: {cmd}")


@dataclass
class _QueuedCommand:
    command_id: str
    device_id: str
    command: str
    args: dict


@dataclass
class _PendingResult:
    command_id: str
    device_id: str
    command: str
    event: threading.Event
    result: dict | None = None


@dataclass
class _PendingRpc:
    msg_id: str
    device_id: str
    method: str
    event: threading.Event
    response: dict | None = None
    error: dict | None = None


def validate_island_push_payload(payload: dict) -> dict:
    """Valida payload de `mobile_island_push` conforme bridge_protocol.json."""
    if not isinstance(payload, dict):
        raise ValueError("Payload de mobile_island_push deve ser um objeto.")
    target = str(payload.get("target") or payload.get("package") or "").strip().lower()
    if "ultron-vault" in target or "vault" in str(payload.get("route") or "").lower():
        raise MobileBridgeError("vault_isolation_violation", "mobile_island_push nunca pode atingir ultron-vault.")
    mode = str(payload.get("mode") or "").strip().lower()
    if mode not in ALLOWED_ISLAND_MODES:
        raise ValueError(f"Modo inválido em mobile_island_push: {mode}")
    title = _limpar_texto(payload.get("title"), "title", max_len=80)
    subtitle = _limpar_texto(payload.get("subtitle"), "subtitle", max_len=160)
    profile_id = str(payload.get("activeProfileId") or "").strip().lower()
    if profile_id == "vision":
        profile_id = "visao"
    if profile_id not in PROFILE_PRIMARY_HEX:
        raise ValueError(f"activeProfileId inválido: {profile_id}")
    primary_hex = str(payload.get("primaryHex") or PROFILE_PRIMARY_HEX[profile_id]).strip().upper()
    if primary_hex != PROFILE_PRIMARY_HEX[profile_id]:
        primary_hex = PROFILE_PRIMARY_HEX[profile_id]
    sfx_event = payload.get("sfxEvent")
    if sfx_event is not None:
        sfx_event = str(sfx_event).strip()
        if sfx_event not in ALLOWED_SFX_EVENTS:
            raise ValueError(f"sfxEvent inválido: {sfx_event}")
    ttl_ms = 4500 if payload.get("ttlMs") is None else _exigir_int(payload.get("ttlMs"), "ttlMs", 500, 30000)
    priority = str(payload.get("priority") or "normal").strip().lower()
    if priority not in {"low", "normal", "high"}:
        raise ValueError(f"priority inválido: {priority}")
    return {
        "mode": mode,
        "title": title,
        "subtitle": subtitle,
        "activeProfileId": profile_id,
        "primaryHex": primary_hex,
        "sfxEvent": sfx_event,
        "ttlMs": ttl_ms,
        "priority": priority,
    }


class MobileReverseBridge:
    """Coordena fila de comandos PC -> Mobile com WebSocket RPC e fallback Long-Poll."""

    def __init__(self, pairing_module=None, now_fn=None):
        self._pairing = pairing_module
        self._now = now_fn or time.monotonic
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._queues: dict[str, deque[_QueuedCommand]] = {}
        self._pending: dict[str, _PendingResult] = {}
        self._ws_peers: dict[str, dict] = {}
        self._rpc_pending: dict[str, _PendingRpc] = {}
        self._telemetry_state: dict = {
            "subscribed": False,
            "subscriptionId": None,
            "intervalMs": 1000,
            "device_id": None,
            "latestSample": None,
            "samplesReceived": 0,
        }
        self._island_history: deque[dict] = deque(maxlen=20)
        self._last_poll_at: dict[str, float] = {}
        self._last_activity: dict[str, dict] = {}
        self._closed = False

    def record_poll(self, device_id: str, client_ip: str = "") -> bool:
        """Registra atividade de long-poll de device_id; retorna True na 1ª conexão ou reconexão (>60s)."""
        agora = time.monotonic()
        parede = time.time()
        with self._cond:
            anterior = self._last_poll_at.get(device_id)
            self._last_poll_at[device_id] = agora
            self._last_activity[device_id] = {
                "monotonic": agora,
                "wall": parede,
                "kind": "poll",
                "client_ip": str(client_ip or ""),
            }
            return anterior is None or (agora - anterior) > 60.0

    def record_activity(self, device_id: str, kind: str = "command", client_ip: str = "") -> None:
        """Registra atividade autenticada recente (ping, command, result) do celular."""
        agora = time.monotonic()
        parede = time.time()
        with self._cond:
            self._last_activity[device_id] = {
                "monotonic": agora,
                "wall": parede,
                "kind": str(kind or "command"),
                "client_ip": str(client_ip or ""),
            }

    def connection_snapshot(self, max_age_s: float = 60.0) -> dict:
        """Resumo ao vivo do último ping/poll autenticado de qualquer celular pareado."""
        agora = time.monotonic()
        with self._cond:
            if not self._last_activity:
                return {
                    "connected": False,
                    "device_id": None,
                    "last_seen_at": None,
                    "last_seen_age_s": None,
                    "last_event": None,
                    "last_client_ip": None,
                }
            dev_id, entry = max(
                self._last_activity.items(),
                key=lambda item: float(item[1].get("monotonic") or 0.0),
            )
            age_s = max(0, int(round(agora - float(entry.get("monotonic") or 0.0))))
            return {
                "connected": age_s <= max(1.0, float(max_age_s)),
                "device_id": dev_id,
                "last_seen_at": entry.get("wall"),
                "last_seen_age_s": age_s,
                "last_event": entry.get("kind"),
                "last_client_ip": entry.get("client_ip") or None,
            }

    def has_recent_poll(self, device_id: str, max_age_s: float = 60.0) -> bool:
        with self._cond:
            ts = self._last_poll_at.get(device_id)
            if ts is None:
                return False
            return (time.monotonic() - ts) <= max(1.0, float(max_age_s))

    def reopen(self) -> None:
        with self._cond:
            self._closed = False
            self._cond.notify_all()

    def close(self) -> None:
        """Acorda imediatamente todos os long-polls, RPCs WebSocket e chamadores em espera no shutdown."""
        close_fns = []
        with self._cond:
            self._closed = True
            for pending in self._pending.values():
                pending.event.set()
            for rpc in self._rpc_pending.values():
                rpc.event.set()
            for peer in self._ws_peers.values():
                if callable(peer.get("close_fn")):
                    close_fns.append(peer["close_fn"])
            self._ws_peers.clear()
            self._telemetry_state["subscribed"] = False
            self._cond.notify_all()
        for fn in close_fns:
            try:
                fn()
            except Exception:
                pass

    def register_ws_peer(self, device_id: str, send_fn, close_fn=None, client_ip: str = "") -> None:
        agora = time.monotonic()
        parede = time.time()
        with self._cond:
            self._ws_peers[device_id] = {
                "send_fn": send_fn,
                "close_fn": close_fn,
                "connected_at": agora,
                "client_ip": str(client_ip or ""),
            }
            self._last_activity[device_id] = {
                "monotonic": agora,
                "wall": parede,
                "kind": "websocket",
                "client_ip": str(client_ip or ""),
            }
            self._cond.notify_all()

    def unregister_ws_peer(self, device_id: str, send_fn=None) -> None:
        with self._cond:
            atual = self._ws_peers.get(device_id)
            if atual is None:
                return
            if send_fn is not None and atual.get("send_fn") is not send_fn:
                return
            self._ws_peers.pop(device_id, None)
            if self._telemetry_state.get("device_id") == device_id:
                self._telemetry_state["subscribed"] = False
            for rpc in self._rpc_pending.values():
                if rpc.device_id == device_id:
                    rpc.error = {"code": "ws_disconnected", "message": "WebSocket desconectado."}
                    rpc.event.set()
            self._cond.notify_all()

    def has_ws_peer(self, device_id: str) -> bool:
        with self._cond:
            return device_id in self._ws_peers

    def send_ws_rpc(
        self,
        device_id: str,
        method: str,
        payload: dict,
        *,
        msg_type: str = "request",
        timeout_s: float = 10.0,
    ) -> dict:
        if method not in ALLOWED_WS_METHODS:
            raise MobileBridgeError("command_not_allowlisted", f"Método RPC não permitido: {method}")
        with self._cond:
            peer = self._ws_peers.get(device_id)
            if peer is None or self._closed:
                raise MobileBridgeError("ws_not_connected", f"Dispositivo '{device_id}' não conectado via WebSocket.")
            send_fn = peer["send_fn"]
            msg_id = uuid.uuid4().hex[:24]
            pending = None
            if msg_type == "request":
                pending = _PendingRpc(
                    msg_id=msg_id,
                    device_id=device_id,
                    method=method,
                    event=threading.Event(),
                )
                self._rpc_pending[msg_id] = pending

        try:
            send_fn(method, payload, msg_type=msg_type, msg_id=msg_id)
        except Exception as exc:
            if pending is not None:
                with self._cond:
                    self._rpc_pending.pop(msg_id, None)
            raise MobileBridgeError("ws_send_failed", f"Falha ao enviar RPC '{method}': {type(exc).__name__}")

        if pending is None:
            return {"sent": True, "id": msg_id}

        signaled = pending.event.wait(timeout=max(0.05, float(timeout_s)))
        with self._cond:
            self._rpc_pending.pop(msg_id, None)
            resp = pending.response
            err = pending.error
        if err is not None:
            raise MobileBridgeError(str(err.get("code") or "internal_error"), str(err.get("message") or "Erro RPC"))
        if resp is not None:
            return resp
        if not signaled:
            raise MobileBridgeError("mobile_timeout", f"Timeout aguardando resposta RPC '{method}' de '{device_id}'.")
        raise MobileBridgeError("bridge_closed", "Ponte WebSocket encerrada antes da resposta.")

    def handle_ws_response(self, device_id: str, envelope: dict) -> bool:
        msg_id = str(envelope.get("id") or "")
        with self._cond:
            pending = self._rpc_pending.get(msg_id)
            if pending is None or pending.device_id != device_id:
                return False
            if envelope.get("type") == "error" or envelope.get("ok") is False:
                err = envelope.get("error")
                pending.error = err if isinstance(err, dict) else {"code": "internal_error", "message": "Erro remoto"}
            else:
                payload = envelope.get("payload")
                pending.response = payload if isinstance(payload, dict) else {}
            pending.event.set()
            self._cond.notify_all()
            return True

    def push_mobile_island(self, payload: dict, *, device_id: str | None = None) -> dict:
        limpo = validate_island_push_payload(payload)
        self._island_history.append({"at": time.time(), **limpo})
        try:
            target = self.resolve_target_device(device_id)
        except MobileBridgeError:
            return {"delivered": False, "transport": "unpaired", "payload": limpo}
        if self.has_ws_peer(target):
            try:
                resp = self.send_ws_rpc(target, "mobile_island_push", limpo, msg_type="request", timeout_s=5.0)
                return {"delivered": bool(resp.get("delivered", True)), "transport": "websocket", **resp, "payload": limpo}
            except MobileBridgeError:
                pass
        return {"delivered": False, "transport": "offline", "payload": limpo}

    def subscribe_telemetry(
        self,
        *,
        device_id: str | None = None,
        interval_ms: int = 1000,
        reason: str = "tab_open",
    ) -> dict:
        interval = max(1000, min(5000, int(interval_ms)))
        sub_id = f"sub-{uuid.uuid4().hex[:12]}"
        with self._cond:
            self._telemetry_state.update({
                "subscribed": True,
                "subscriptionId": sub_id,
                "intervalMs": interval,
                "device_id": device_id,
            })
        try:
            target = self.resolve_target_device(device_id)
        except MobileBridgeError:
            return self.telemetry_snapshot()
        with self._cond:
            self._telemetry_state["device_id"] = target
        if self.has_ws_peer(target):
            try:
                self.send_ws_rpc(
                    target,
                    "telemetry_subscribe",
                    {
                        "action": "subscribe",
                        "subscriptionId": sub_id,
                        "intervalMs": interval,
                        "reason": str(reason or "tab_open"),
                    },
                    msg_type="request",
                    timeout_s=5.0,
                )
            except MobileBridgeError:
                pass
        return self.telemetry_snapshot()

    def unsubscribe_telemetry(self, *, device_id: str | None = None, reason: str = "tab_close") -> dict:
        with self._cond:
            sub_id = self._telemetry_state.get("subscriptionId") or f"sub-{uuid.uuid4().hex[:12]}"
            target_dev = device_id or self._telemetry_state.get("device_id")
            interval = int(self._telemetry_state.get("intervalMs") or 1000)
            self._telemetry_state["subscribed"] = False
        if target_dev and self.has_ws_peer(target_dev):
            try:
                self.send_ws_rpc(
                    target_dev,
                    "telemetry_subscribe",
                    {
                        "action": "unsubscribe",
                        "subscriptionId": sub_id,
                        "intervalMs": interval,
                        "reason": str(reason or "tab_close"),
                    },
                    msg_type="request",
                    timeout_s=3.0,
                )
            except MobileBridgeError:
                pass
        return self.telemetry_snapshot()

    def record_telemetry_sample(self, device_id: str, sample: dict) -> dict:
        if not isinstance(sample, dict):
            raise ValueError("Amostra de telemetria inválida.")
        self.record_activity(device_id, kind="telemetry")
        with self._cond:
            self._telemetry_state["device_id"] = device_id
            self._telemetry_state["latestSample"] = dict(sample)
            self._telemetry_state["samplesReceived"] = int(self._telemetry_state.get("samplesReceived") or 0) + 1
            return dict(self._telemetry_state)

    def telemetry_snapshot(self) -> dict:
        with self._cond:
            return {
                "subscribed": bool(self._telemetry_state.get("subscribed")),
                "subscriptionId": self._telemetry_state.get("subscriptionId"),
                "intervalMs": int(self._telemetry_state.get("intervalMs") or 1000),
                "device_id": self._telemetry_state.get("device_id"),
                "latestSample": dict(self._telemetry_state["latestSample"])
                if isinstance(self._telemetry_state.get("latestSample"), dict)
                else None,
                "samplesReceived": int(self._telemetry_state.get("samplesReceived") or 0),
            }

    def resolve_target_device(self, device_id: str | None = None, pairing_module=None) -> str:
        pairing = pairing_module or self._pairing or mobile_pairing
        if device_id is not None and str(device_id).strip():
            dev_id = pairing.validar_device_id(str(device_id))
            if not pairing.obter_segredo_dispositivo(dev_id):
                raise MobileBridgeError(
                    "device_not_paired",
                    f"O dispositivo '{dev_id}' não está pareado no momento.",
                )
            return dev_id
        status = pairing.status_publico()
        devices = status.get("devices") if isinstance(status, dict) else []
        if not devices:
            raise MobileBridgeError(
                "no_paired_device",
                "Nenhum celular está pareado no momento. Gere e leia o QR Code na aba Celular.",
            )
        return str(devices[0]["device_id"])

    def enqueue_and_wait(
        self,
        command: str,
        args: dict | None = None,
        *,
        device_id: str | None = None,
        timeout_s: float | None = None,
        pairing_module=None,
    ) -> dict:
        cmd, clean_args = validate_reverse_command(command, args)
        target_device = self.resolve_target_device(device_id, pairing_module=pairing_module)
        wait_timeout = (
            float(timeout_s)
            if timeout_s is not None
            else (SENSITIVE_RESULT_TIMEOUT_S if cmd in SENSITIVE_MOBILE_COMMANDS else DEFAULT_RESULT_TIMEOUT_S)
        )
        wait_timeout = max(0.05, wait_timeout)

        command_id = str(uuid.uuid4())
        if self.has_ws_peer(target_device):
            try:
                ws_res = self.send_ws_rpc(
                    target_device,
                    "desktop_remote_action",
                    {
                        "command_id": command_id,
                        "command": cmd,
                        "args": clean_args,
                        "requiresLocalConfirmation": cmd in SENSITIVE_MOBILE_COMMANDS,
                    },
                    msg_type="request",
                    timeout_s=wait_timeout,
                )
                return {
                    "command_id": str(ws_res.get("command_id") or command_id),
                    "device_id": target_device,
                    "command": str(ws_res.get("command") or cmd),
                    "ok": bool(ws_res.get("ok", True)),
                    "status": str(ws_res.get("status") or ("executed" if ws_res.get("ok", True) else "failed")),
                    "message": str(ws_res.get("message") or ""),
                    "data": ws_res.get("data") if isinstance(ws_res.get("data"), dict) else {},
                }
            except MobileBridgeError as exc:
                if exc.error_code != "ws_not_connected":
                    raise

        item = _QueuedCommand(
            command_id=command_id,
            device_id=target_device,
            command=cmd,
            args=clean_args,
        )
        pending = _PendingResult(
            command_id=command_id,
            device_id=target_device,
            command=cmd,
            event=threading.Event(),
        )

        with self._cond:
            if self._closed:
                raise MobileBridgeError(
                    "bridge_closed",
                    "O servidor Mobile está encerrado no momento.",
                )
            fila = self._queues.setdefault(target_device, deque())
            fila.append(item)
            self._pending[command_id] = pending
            self._cond.notify_all()

        risco = seguranca.CRITICO if cmd in SENSITIVE_MOBILE_COMMANDS else seguranca.BAIXO
        seguranca.log_seg(
            "desktop",
            f"mobile_send_{cmd.lower()}",
            risco,
            seguranca.ALLOW,
            "queued_for_mobile",
            args=clean_args,
            usuario=target_device,
        )

        signaled = pending.event.wait(timeout=wait_timeout)

        with self._cond:
            self._pending.pop(command_id, None)
            fila = self._queues.get(target_device)
            if fila:
                filtrada = deque(entry for entry in fila if entry.command_id != command_id)
                if filtrada:
                    self._queues[target_device] = filtrada
                else:
                    self._queues.pop(target_device, None)
            closed = self._closed
            resultado = pending.result

        if resultado is not None:
            return resultado
        if closed and signaled:
            raise MobileBridgeError(
                "bridge_closed",
                "A conexão Mobile foi encerrada antes de o celular responder.",
            )
        polled = self.has_recent_poll(target_device)
        reason_code = "mobile_timeout" if polled else "mobile_not_polling"
        seguranca.log_seg(
            "desktop",
            f"mobile_send_{cmd.lower()}",
            risco,
            seguranca.DENY,
            reason_code,
            usuario=target_device,
        )
        if not polled:
            raise MobileBridgeError(
                "mobile_timeout",
                (
                    f"O celular pareado ({target_device}) não respondeu porque ainda não conectou no canal "
                    "de escuta do PC (/api/mobile/poll). Abra o U.L.T.R.O.N. Mobile atualizado na mesma rede "
                    "Wi-Fi e confira se o listener PC -> Celular está ativo no aplicativo."
                ),
            )
        raise MobileBridgeError(
            "mobile_timeout",
            (
                f"O celular pareado ({target_device}) não respondeu a tempo para '{cmd}'. "
                "Ele pode estar offline, com a tela bloqueada ou ocupado."
            ),
        )

    def poll_next(self, device_id: str, wait_s: float = POLL_WAIT_DEFAULT_S) -> dict | None:
        """Aguarda até wait_s por um comando pendente para device_id; retorna None no timeout/close."""
        espera = min(max(float(wait_s), 0.05), float(POLL_WAIT_MAX_S))
        deadline = time.monotonic() + espera
        with self._cond:
            self._last_poll_at[device_id] = time.monotonic()
            while not self._closed:
                fila = self._queues.get(device_id)
                if fila:
                    item = fila.popleft()
                    if not fila:
                        self._queues.pop(device_id, None)
                    return {
                        "command_id": item.command_id,
                        "device_id": item.device_id,
                        "command": item.command,
                        "args": dict(item.args),
                    }
                restante = deadline - time.monotonic()
                if restante <= 0:
                    return None
                self._cond.wait(timeout=restante)
            return None

    def submit_result(self, device_id: str, payload: dict) -> tuple[bool, str]:
        """Recebe resultado enviado pelo Mobile e acorda o chamador aguardando command_id."""
        if not isinstance(payload, dict):
            return False, "json_object_required"
        command_id = payload.get("command_id")
        if not isinstance(command_id, str) or not command_id.strip():
            return False, "invalid_command_id"
        command_id = command_id.strip()

        with self._cond:
            pending = self._pending.get(command_id)
            if pending is None:
                return False, "unknown_or_expired_command"
            if pending.device_id != device_id:
                return False, "device_mismatch"
            if pending.result is not None:
                return False, "duplicate_result"
            raw_cmd = payload.get("command")
            if isinstance(raw_cmd, str) and raw_cmd.strip() and raw_cmd.strip().upper() != pending.command:
                return False, "command_mismatch"
            ok = payload.get("ok")
            if not isinstance(ok, bool):
                return False, "invalid_ok_flag"
            data = payload.get("data", {})
            if not isinstance(data, dict):
                return False, "invalid_data"
            message = payload.get("message", "")
            status = payload.get("status", "executed" if ok else "failed")
            pending.result = {
                "command_id": command_id,
                "device_id": device_id,
                "command": pending.command,
                "ok": ok,
                "status": str(status or ("executed" if ok else "failed")),
                "message": str(message or ""),
                "data": data,
            }
            pending.event.set()
            self._cond.notify_all()
        return True, "accepted"


_BRIDGE_LOCK = threading.Lock()
_DEFAULT_BRIDGE: MobileReverseBridge | None = None


def get_bridge() -> MobileReverseBridge:
    global _DEFAULT_BRIDGE
    with _BRIDGE_LOCK:
        if _DEFAULT_BRIDGE is None:
            _DEFAULT_BRIDGE = MobileReverseBridge()
        return _DEFAULT_BRIDGE


def set_bridge(bridge: MobileReverseBridge | None) -> None:
    global _DEFAULT_BRIDGE
    with _BRIDGE_LOCK:
        _DEFAULT_BRIDGE = bridge
