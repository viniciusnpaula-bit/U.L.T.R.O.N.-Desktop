"""Lifecycle and request coordination for the local Desktop panel."""
from __future__ import annotations

import hmac
import importlib
import inspect
import json
import logging
import os
import queue
import re
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from microphone_devices import enumerate_input_devices

import config
import seguranca as _seguranca_politica
import sessao

# Limite de falhas de PIN e janela de espera (persistidos em dados/sessao.json).
UNLOCK_FALHAS_MAX = 5
UNLOCK_ESPERA_S = 30.0
ARQUIVO_SESSAO = getattr(config, "ARQUIVO_SESSAO", getattr(config, "DIR_DADOS", config.BASE / "dados") / "sessao.json")

_CLASSES_DESKTOP = frozenset({
    "Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd",
    "NotifyIconOverflowWindow", "Windows.UI.Core.CoreWindow",
    "MultitaskingViewFrame", "TaskSwitcherWnd", "ForegroundStaging",
    "XamlExplorerHostIslandWindow", "Shell_InputSwitchTopLevelWindow",
    "TaskListThumbnailWnd",
})


_DISK_USAGE_TTL_S = 10.0
_CHILD_PID_CACHE: dict[int, tuple[float, bool]] = {}
_CHILD_PID_LOCK = threading.Lock()


def _eh_processo_filho_ultron(pid: int) -> bool:
    """Retorna True se o PID pertencer ao próprio processo ou a um descendente direto/indireto."""
    if not pid or pid <= 0:
        return False
    meu_pid = os.getpid()
    if pid == meu_pid:
        return True
    agora = time.monotonic()
    with _CHILD_PID_LOCK:
        cached = _CHILD_PID_CACHE.get(pid)
        if cached is not None and (agora - cached[0]) < 15.0:
            return cached[1]
    eh_filho = False
    try:
        import psutil
        proc = psutil.Process(pid)
        for _ in range(4):
            ppid = proc.ppid()
            if not ppid or ppid <= 0:
                break
            if ppid == meu_pid:
                eh_filho = True
                break
            proc = psutil.Process(ppid)
    except Exception:
        eh_filho = False
    with _CHILD_PID_LOCK:
        if len(_CHILD_PID_CACHE) > 256:
            _CHILD_PID_CACHE.clear()
        _CHILD_PID_CACHE[pid] = (agora, eh_filho)
    return eh_filho


def _avaliar_tela_cheia(
    *,
    visible: bool,
    iconic: bool,
    cloaked: bool,
    class_name: str,
    title: str,
    rect: tuple[int, int, int, int],
    monitor_rect: tuple[int, int, int, int],
    work_rect: tuple[int, int, int, int],
    has_caption: bool = False,
    zoomed: bool = False,
    d3d_fullscreen: bool = False,
    own_process: bool = False,
    quns_state: int = 0,
) -> bool:
    """Decide se uma janela em primeiro plano ocupa tela cheia real (nunca desktop/minimizada/maximizada comum)."""
    if own_process or not visible or iconic or cloaked:
        return False
    if class_name in _CLASSES_DESKTOP or str(title or "").upper().startswith("U.L.T.R.O.N."):
        return False
    if d3d_fullscreen or quns_state in (3, 4):
        return True
    left, top, right, bottom = rect
    mon_left, mon_top, mon_right, mon_bottom = monitor_rect
    cobre_monitor = (
        left <= mon_left + 2
        and top <= mon_top + 2
        and right >= mon_right - 2
        and bottom >= mon_bottom - 2
    )
    if not cobre_monitor:
        return False
    if has_caption and zoomed:
        return False
    if quns_state == 2:
        return True
    return True


def _janela_tela_cheia_ativa(own_pids: set[int] | frozenset[int] | None = None) -> bool:
    """Detecta se há um jogo ou aplicativo em tela cheia real no Windows."""
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)

    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return False

    pid_val = wintypes.DWORD(0)
    try:
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid_val))
    except Exception:
        pass
    fg_pid = int(pid_val.value or 0)
    own_process = bool(
        fg_pid and (
            fg_pid == os.getpid()
            or (own_pids and fg_pid in own_pids)
            or _eh_processo_filho_ultron(fg_pid)
        )
    )
    if own_process:
        return False

    visible = bool(user32.IsWindowVisible(hwnd))
    iconic = bool(user32.IsIconic(hwnd))
    if not visible or iconic:
        return False

    cloaked = False
    try:
        cloaked_val = ctypes.c_uint(0)
        hr = dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked_val), ctypes.sizeof(cloaked_val))
        if hr == 0 and cloaked_val.value != 0:
            cloaked = True
    except Exception:
        cloaked = False

    cls_buf = ctypes.create_unicode_buffer(128)
    user32.GetClassNameW(hwnd, cls_buf, 128)
    class_name = cls_buf.value
    title_buf = ctypes.create_unicode_buffer(128)
    user32.GetWindowTextW(hwnd, title_buf, 128)
    title = title_buf.value

    class _RECT(ctypes.Structure):
        _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG),
                    ("right", wintypes.LONG), ("bottom", wintypes.LONG)]

    class _MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", _RECT),
                    ("rcWork", _RECT), ("dwFlags", wintypes.DWORD)]

    rect = _RECT()
    got_rect = False
    try:
        if dwmapi.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(rect), ctypes.sizeof(rect)) == 0:
            got_rect = True
    except Exception:
        got_rect = False
    if not got_rect and not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return False

    hmon = user32.MonitorFromWindow(hwnd, 2)
    if not hmon:
        return False
    info = _MONITORINFO()
    info.cbSize = ctypes.sizeof(_MONITORINFO)
    if not user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
        return False

    style = int(user32.GetWindowLongW(hwnd, -16) or 0)
    has_caption = bool((style & 0x00C00000) == 0x00C00000)
    zoomed = bool(user32.IsZoomed(hwnd))

    quns_state = 0
    d3d_fullscreen = False
    try:
        notif_state = ctypes.c_int(0)
        if shell32.SHQueryUserNotificationState(ctypes.byref(notif_state)) == 0:
            quns_state = int(notif_state.value)
            d3d_fullscreen = quns_state in (3, 4)
    except Exception:
        quns_state = 0
        d3d_fullscreen = False

    mon = info.rcMonitor
    work = info.rcWork
    return _avaliar_tela_cheia(
        visible=visible,
        iconic=iconic,
        cloaked=cloaked,
        class_name=class_name,
        title=title,
        rect=(rect.left, rect.top, rect.right, rect.bottom),
        monitor_rect=(mon.left, mon.top, mon.right, mon.bottom),
        work_rect=(work.left, work.top, work.right, work.bottom),
        has_caption=has_caption,
        zoomed=zoomed,
        d3d_fullscreen=d3d_fullscreen,
        own_process=own_process,
        quns_state=quns_state,
    )


class IslandEventBus:
    """Barramento Pub/Sub thread-safe para distribuição SSE em 127.0.0.1."""

    def __init__(self, max_queue_size: int = 256):
        self._lock = threading.Lock()
        self._subscribers: set[queue.Queue[dict]] = set()
        self._seq = 0
        self._max_queue_size = max(16, int(max_queue_size))

    def subscribe(self) -> queue.Queue[dict]:
        q: queue.Queue[dict] = queue.Queue(maxsize=self._max_queue_size)
        with self._lock:
            self._subscribers.add(q)
        return q

    def unsubscribe(self, q: queue.Queue[dict] | None) -> None:
        if q is None:
            return
        with self._lock:
            self._subscribers.discard(q)

    def subscriber_count(self) -> int:
        with self._lock:
            return len(self._subscribers)

    def publish(self, event_type: str, data: dict | None = None) -> dict:
        with self._lock:
            self._seq += 1
            envelope = {
                "id": self._seq,
                "event": str(event_type),
                "data": dict(data) if isinstance(data, dict) else {},
                "ts": time.time(),
            }
            targets = list(self._subscribers)
        for q in targets:
            try:
                q.put_nowait(envelope)
            except queue.Full:
                try:
                    q.get_nowait()
                except queue.Empty:
                    pass
                try:
                    q.put_nowait(envelope)
                except queue.Full:
                    pass
        return envelope


_ACOES_SETUP_INICIAL = frozenset({
    "onboarding.provider",
    "onboarding.pin",
    "onboarding.test_ai",
    "onboarding.complete",
    "microphone.select",
    "microphone.test",
    "voz.testar",
})


class DesktopRuntime:
    """Runs one core voice loop and serializes Desktop commands through the core."""

    def __init__(self, start_voice: bool = True, stop_event: threading.Event | None = None):
        self.start_voice = start_voice
        self._events: queue.Queue[dict] = queue.Queue(maxsize=256)
        self._commands: queue.Queue[tuple[str, str, str] | None] = queue.Queue()
        self._workflow_pending: dict[str, str] = {}
        self._workflow_lock = threading.Lock()
        self._pending: dict[str, dict] = {}
        self._pending_lock = threading.Lock()
        self._lifecycle_lock = threading.RLock()
        self._microphone_lock = threading.RLock()
        self._stop = stop_event if stop_event is not None else threading.Event()
        self._started = False
        self._api_running = False
        self._shutdown_requested = False
        self._error: str | None = None
        self._voice_state = "iniciando" if start_voice else "desativado"
        self._microphone_error: str | None = None
        self._main = None
        self._security = None
        self._cerebro = None
        self._ouvido = None
        self._turns: list[dict] = []
        self._turns_lock = threading.Lock()
        try:
            import atualizacao
            self._updater = atualizacao.UpdateManager(Path(__file__).resolve().parent,
                                                      repo=os.environ.get("ULTRON_UPDATE_REPO"),
                                                      log=self._log_update)
        except Exception:
            self._updater = None
        self._microphone_preference = self._load_microphone_preference()
        self._microphone_device_id = self._microphone_preference["id"] if self._microphone_preference else None
        self._microphone_device_index = None
        self._command_thread: threading.Thread | None = None
        self._voice_thread: threading.Thread | None = None
        self._notification_callback = None
        self._speech_queue: queue.Queue[tuple[str, str] | None] = queue.Queue()
        self._speech_thread: threading.Thread | None = None
        self._speech_lock = threading.Lock()
        self._recent_notifications: dict[str, float] = {}
        self._pending_notifications: set[str] = set()
        self._speaking_notification: str | None = None
        self._stop_hook = None
        self._voz_barge_in_hook = None
        self._task_listener = None
        self._control_listener = None

        self._unlock_lock = threading.Lock()
        self._unlock_falhas, self._unlock_espera_ate = self._ler_estado_unlock()
        self._session_thread: threading.Thread | None = None
        self._vigilancia_disco = None
        self._vigilancia_processos = None
        self._mobile_lock = threading.Lock()
        self._mobile_server = None
        self._mobile_thread: threading.Thread | None = None
        self._mobile_api_running = False
        self._mobile_api_url: str | None = None
        self._event_bus = IslandEventBus()
        self._own_pids: set[int] = {os.getpid()}
        self._own_pids_lock = threading.Lock()
        self._disk_usage_cache: tuple[float, float] | None = None
        self._disk_usage_lock = threading.Lock()
        self._island_visibility_lock = threading.Lock()
        self._island_visible = False
        self._island_expanded = False
        self._main_visible = True
        self._island_thread: threading.Thread | None = None
        self._last_fullscreen_state: bool | None = None
        self._last_status_pushed: dict | None = None
        self._last_badges_pushed: dict | None = None
        self._last_telemetry_push_ts: float = 0.0
        self._media_listener = None
        self._last_media_live: dict | None = None
        import keep_awake
        self._keep_awake = keep_awake.KeepAwakeController()
        self._last_live_activity_sig: tuple | None = None
        self._last_mobile_connected: bool | None = None
        self._active_notice_keys: set[str] = set()
        self._notices_lock = threading.Lock()
        self._onboarding_legacy_checked = False

    def _obter_seguranca(self):
        for cand in (getattr(self, "_security", None), sys.modules.get("seguranca")):
            if (
                cand is not None
                and hasattr(cand, "classificar_acao_runtime")
                and hasattr(cand, "autorizar_escopo")
                and hasattr(cand, "escopo_sistema")
            ):
                return cand
        return _seguranca_politica

    def _autorizar_operacao(
        self,
        acao: str,
        *,
        args_meta: dict | None = None,
        contexto: dict | None = None,
        origem: str = "desktop",
        permitir_setup: bool = False,
        derivar: frozenset[str] = frozenset(),
    ):
        sec = self._obter_seguranca()
        ctx = dict(contexto or {})
        if permitir_setup is True and acao in _ACOES_SETUP_INICIAL:
            try:
                ctx["contexto_setup"] = bool(self.onboarding_open_for_setup())
            except Exception:
                ctx["contexto_setup"] = False
        else:
            ctx["contexto_setup"] = False
        cls = sec.classificar_acao_runtime(acao, ctx)
        if hasattr(self, "_events") or "_confirmar" in getattr(self, "__dict__", {}):
            confirmar = getattr(self, "_confirmar", None)
        else:
            confirmar = None
        return sec.autorizar_escopo(
            cls,
            acao,
            args=(args_meta or {}),
            confirmar=confirmar,
            origem=origem,
            derivar=derivar,
        )

    def _cancelar_confirmacoes_pendentes(self) -> None:
        if not hasattr(self, "_pending_lock"):
            self._pending_lock = threading.Lock()
        if not hasattr(self, "_pending"):
            self._pending = {}
        with self._pending_lock:
            for req in self._pending.values():
                req["approved"] = False
                req["pin"] = None
                req["expired"] = True
                req["consumed"] = True
                ev = req.get("event")
                if ev is not None:
                    ev.set()
            self._pending.clear()

    def _emit_event(self, event: dict, *, legacy: bool = True) -> None:
        if not isinstance(event, dict):
            return
        if legacy and hasattr(self, "_events"):
            try:
                self._events.put_nowait(event)
            except queue.Full:
                try:
                    self._events.get_nowait()
                except queue.Empty:
                    pass
                try:
                    self._events.put_nowait(event)
                except queue.Full:
                    pass
        ev_type = str(event.get("type") or "").strip()
        bus = getattr(self, "_event_bus", None)
        if ev_type and bus is not None:
            payload = {k: v for k, v in event.items() if k != "type"}
            bus.publish(ev_type, payload)

    def subscribe_stream(self) -> queue.Queue[dict]:
        return self._event_bus.subscribe()

    def unsubscribe_stream(self, q: queue.Queue[dict] | None) -> None:
        self._event_bus.unsubscribe(q)

    def is_stopping(self) -> bool:
        return bool(self._stop.is_set() or self._shutdown_requested)

    def register_client_pid(self, pid: int | None) -> None:
        if isinstance(pid, int) and not isinstance(pid, bool) and pid > 0:
            with self._own_pids_lock:
                self._own_pids.add(pid)

    def _snapshot_own_pids(self) -> frozenset[int]:
        lock = getattr(self, "_own_pids_lock", None)
        own = getattr(self, "_own_pids", None)
        if lock is None or own is None:
            return frozenset({os.getpid()})
        with lock:
            return frozenset(own)

    def _lifecycle_state_name(self, fullscreen: bool, visible: bool, expanded: bool) -> str:
        if fullscreen:
            return "hidden_fullscreen"
        if expanded:
            return "expanded"
        if visible:
            return "compact"
        return "collapsed"

    def set_island_visibility(
        self,
        visible: bool,
        expanded: bool = False,
        main_visible: bool | None = None,
        client_pid: int | None = None,
    ) -> dict:
        with self._autorizar_operacao(
            "island.visibility",
            args_meta={"visible": bool(visible), "expanded": bool(expanded)},
        ):
            if client_pid is not None:
                self.register_client_pid(client_pid)
            with self._island_visibility_lock:
                self._island_visible = bool(visible)
                self._island_expanded = bool(expanded)
                if main_visible is not None:
                    self._main_visible = bool(main_visible)
                cur_visible = self._island_visible
                cur_expanded = self._island_expanded
                cur_main = self._main_visible
                fullscreen = bool(self._last_fullscreen_state)
            telemetry_active = bool((cur_main or cur_visible) and not fullscreen)
            state_name = self._lifecycle_state_name(fullscreen, cur_visible, cur_expanded)
            self._event_bus.publish(
                "island:lifecycle",
                {
                    "state": state_name,
                    "fullscreen": fullscreen,
                    "visible": cur_visible,
                    "expanded": cur_expanded,
                    "main_visible": cur_main,
                    "reason": "visibility_update",
                },
            )
            return {
                "visible": cur_visible,
                "expanded": cur_expanded,
                "main_visible": cur_main,
                "fullscreen": fullscreen,
                "telemetry_active": telemetry_active,
            }

    def _cached_disk_percent(self, psutil_mod) -> float | None:
        agora = time.monotonic()
        lock = getattr(self, "_disk_usage_lock", None)
        if lock is not None:
            with lock:
                cache = getattr(self, "_disk_usage_cache", None)
                if cache is not None and (agora - cache[0]) < _DISK_USAGE_TTL_S:
                    return cache[1]
        try:
            pct = float(psutil_mod.disk_usage(os.path.abspath(os.sep)).percent)
        except Exception:
            return None
        if lock is not None:
            with lock:
                self._disk_usage_cache = (agora, pct)
        return pct

    def start(self) -> None:
        with self._lifecycle_lock:
            if self._started:
                return
            self._stop.clear()
            self._main = importlib.import_module("main")
            self._security = importlib.import_module("seguranca")
            self._cerebro = importlib.import_module("cerebro")
            try:
                import unlocks_state
                unlocks_state.set_event_callback(lambda ev: self._emit_event(ev))
            except Exception:
                pass
            try:
                import ferramentas_apps
                ferramentas_apps.aquecer_catalogo_background()
            except Exception:
                pass
            try:
                import midia_windows
                self._media_listener = self._on_media_update
                if hasattr(midia_windows, "registrar_ouvinte"):
                    midia_windows.registrar_ouvinte(self._media_listener)
                midia_windows.iniciar_monitor()
            except Exception:
                self._media_listener = None
            self._main.pausado.clear()
            self._shutdown_requested = False
            self._voice_state = "iniciando" if self.start_voice else "desativado"
            self._microphone_error = None
            if self.start_voice:
                try:
                    if self._microphone_preference:
                        self._resolve_microphone_preference()
                    else:
                        self._resolve_default_microphone()
                except Exception:
                    self._microphone_device_index = -1
                    self._microphone_error = "Não foi possível acessar a lista de entradas de microfone. Verifique a permissão de microfone do Windows."
                    self._voice_state = "erro"
            notifiers = getattr(self._cerebro, "NOTIFICADORES", None)
            if isinstance(notifiers, list):
                self._notification_callback = self._notify
                if self._notification_callback not in notifiers:
                    notifiers.append(self._notification_callback)
            hooks = getattr(self._security, "ganchos_parada", None)
            if isinstance(hooks, list):
                self._stop_hook = self._on_emergency_stop
                if self._stop_hook not in hooks:
                    hooks.append(self._stop_hook)
            if self.start_voice:
                try:
                    self._registrar_barge_in_voz(importlib.import_module("voz"))
                except Exception:
                    pass
            try:
                import tarefas_longas
                self._task_listener = self._on_task_update
                tarefas_longas.registrar_ouvinte(self._task_listener)
            except Exception:
                self._task_listener = None
            try:
                import navegador
                self._control_listener = self._on_control_update
                navegador.registrar_ouvinte_controle(self._control_listener)
            except Exception:
                self._control_listener = None
            with self._speech_lock:
                while True:
                    try:
                        self._speech_queue.get_nowait()
                    except queue.Empty:
                        break
                self._pending_notifications.clear()
                self._recent_notifications.clear()
                self._speaking_notification = None
            self._command_thread = threading.Thread(
                target=self._command_loop, name="ultron-desktop-commands", daemon=True)
            self._command_thread.start()
            self._started = True
            self._error = None
            self._island_thread = threading.Thread(
                target=self._island_monitor_loop, name="ultron-desktop-island-bus", daemon=True)
            self._island_thread.start()
            if self._inatividade_limite() > 0:
                self._session_thread = threading.Thread(
                    target=self._session_monitor, name="ultron-desktop-sessao", daemon=True)
                self._session_thread.start()
            if self.start_voice:
                self._speech_thread = threading.Thread(
                    target=self._speech_loop, name="ultron-desktop-fala", daemon=True)
                self._speech_thread.start()
                self._voice_thread = threading.Thread(
                    target=self._voice_loop, name="ultron-desktop-voice", daemon=True)
                self._voice_thread.start()
            try:
                import vigilancia_disco
                self._vigilancia_disco = vigilancia_disco.VigilanciaDisco()
                self._vigilancia_disco.iniciar()
            except Exception as e:
                logging.getLogger("ultron.desktop").warning("Falha ao iniciar vigilancia_disco: %s", e)
            try:
                import vigilancia_processos
                self._vigilancia_processos = vigilancia_processos.VigilanciaProcessos()
                self._vigilancia_processos.iniciar()
            except Exception as e:
                logging.getLogger("ultron.desktop").warning("Falha ao iniciar vigilancia_processos: %s", e)

    # ---- bloqueio por inatividade (ULTRON_SESSAO_MINUTOS)
    def _inatividade_limite(self) -> float:
        """Segundos sem uso até bloquear; 0 desliga o monitor."""
        try:
            return max(0.0, float(getattr(config, "SESSAO_MINUTOS", 60) or 0)) * 60
        except (TypeError, ValueError):
            return 60 * 60

    @staticmethod
    def _segundos_inatividade_windows() -> float | None:
        """Segundos desde a última entrada de teclado/mouse no Windows (GetLastInputInfo)."""
        if sys.platform != "win32":
            return None
        try:
            import ctypes
            from ctypes import wintypes

            class _LASTINPUTINFO(ctypes.Structure):
                _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

            info = _LASTINPUTINFO()
            info.cbSize = ctypes.sizeof(_LASTINPUTINFO)
            if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
                return None
            tick_atual = ctypes.windll.kernel32.GetTickCount() & 0xFFFFFFFF
            delta_ms = (tick_atual - (info.dwTime & 0xFFFFFFFF)) & 0xFFFFFFFF
            return max(0.0, delta_ms / 1000.0)
        except Exception:
            return None

    def _verificar_inatividade(self) -> bool:
        """Bloqueia a sessão se passou do limite. True quando acabou de bloquear."""
        with self._obter_seguranca().escopo_sistema("monitoring_readonly"):
            limite = self._inatividade_limite()
            if limite <= 0:
                return False
            estado = sessao.estado()
            if not estado.get("desbloqueada"):
                return False
            agora = time.time()
            desde = estado.get("ultima_atividade") or estado.get("desde") or 0.0
            inativo_sessao = max(0.0, agora - desde)
            inativo_pc = self._segundos_inatividade_windows()
            if inativo_pc is not None and inativo_pc < inativo_sessao:
                if inativo_pc < limite:
                    sessao.tocar()
                    return False
                inativo_efetivo = inativo_pc
            else:
                inativo_efetivo = inativo_sessao
            if inativo_efetivo < limite:
                return False
            sessao.bloquear()
            self._cancelar_confirmacoes_pendentes()
            self._log_seg("lock", "ALLOW", "inactivity_timeout")
            self._emit_event({"type": "session_locked", "motivo": "inatividade"})
            return True

    def _session_monitor(self) -> None:
        while not self._stop.wait(5.0):
            try:
                self._verificar_inatividade()
            except Exception:
                pass

    def _voice_loop(self) -> None:
        try:
            kwargs = {
                "bandeja": False,
                "entrada_teclado": False,
                "stop_event": self._stop,
                "ouvido_pronto": self._set_ouvido,
            }
            parameters = inspect.signature(self._main.modo_voz).parameters
            if "microphone_device_index" in parameters:
                kwargs["microphone_device_index"] = self._microphone_device_index
            if "microphone_device_id" in parameters:
                kwargs["microphone_device_id"] = self._microphone_device_id
            if "conversa" in parameters:
                kwargs["conversa"] = self._registrar_conversa
            if "converter_confirmacao" in parameters:
                kwargs["converter_confirmacao"] = self._confirmar_interpretacao
            if "confirmar_desktop" in parameters:
                kwargs["confirmar_desktop"] = self._confirmar
            if "notificar_voz" in parameters:
                kwargs["notificar_voz"] = False
            try:
                if "estado_voz" in inspect.signature(self._main.modo_voz).parameters:
                    kwargs["estado_voz"] = self._set_voice_state
            except (TypeError, ValueError):
                pass
            self._main.modo_voz(**kwargs)
        except Exception:
            self._error = "Falha ao iniciar ou manter a escuta do ULTRON."
            self._set_voice_state("erro", self._error)

    MAX_TURNOS = 15   # últimas mensagens mantidas na sessão (voz e texto)

    def _registrar_conversa(self, papel: str, texto: str, origem: str = "voz",
                            emitir: bool = True) -> None:
        """Registra um turno do bate-papo. Nunca guarda PIN, chave ou token.

        `emitir=False` guarda o turno para a reconciliação do painel sem publicar
        `conversation_turn`: no comando digitado a interface já mostrou o turno
        na hora, e reemitir criaria duplicata.
        """
        if papel not in {"user", "assistant"} or not texto:
            return
        try:
            seguro = self._security.redigir(str(texto)) if self._security else str(texto)
        except Exception:
            seguro = "—"
        turno = {
            "type": "conversation_turn",
            "role": papel,
            "text": str(seguro)[:2000],
            "source": str(origem)[:16],
            "at": time.time(),
        }
        if emitir:
            self._emit_event(turno)
        with self._turns_lock:
            self._turns.append({key: turno[key] for key in ("role", "text", "source", "at")})
            if len(self._turns) > self.MAX_TURNOS:
                del self._turns[:-self.MAX_TURNOS]

    # ---- voz e personalidade (Fase 2)
    def voz_info(self) -> dict:
        try:
            import voz
            return {"preferencias": voz.preferencias(), "ativas": voz.voz_ativa(),
                    "vozes": voz.vozes_disponiveis()}
        except Exception as erro:
            self._registrar_falha("voz.info", erro)
            return {"preferencias": {}, "ativas": {}, "vozes": [], "erro": "Módulo de voz indisponível."}

    def voz_salvar(self, valores: dict) -> dict:
        import voz
        campos = sorted(str(k) for k in (valores or {}))[:20] if isinstance(valores, dict) else []
        with self._autorizar_operacao("voz.config", args_meta={"campos": campos}):
            salvo = voz.salvar_preferencias(valores or {})
            if salvo.get("modo") == "classico":
                try:
                    import voz_live
                    voz_live.parar_sessao_live_ativa()
                except Exception:
                    pass
            afe = getattr(self._ouvido, "afe", None)
            if afe is not None and hasattr(afe, "definir_barge_in_livre") and isinstance(salvo.get("barge_in_livre"), bool):
                afe.definir_barge_in_livre(salvo["barge_in_livre"])
            return salvo

    def _on_task_update(self, tarefa: dict) -> None:
        self._emit_event({"type": "task_update", "tarefa": dict(tarefa)})

    def _on_control_update(self, controle: dict) -> None:
        self._emit_event({"type": "control_active", "control": dict(controle)})

    def tarefas_listar(self) -> dict:
        import tarefas_longas
        itens = tarefas_longas.listar()
        return {
            "tarefas": itens,
            "ativas": tarefas_longas.ativas_count(),
            "aguardando_aprovacao": tarefas_longas.pendentes_aprovacao_count(),
            "ledger": tarefas_longas.ledger(),
        }

    def tarefa_cancelar(self, task_id: str) -> dict:
        import tarefas_longas
        with self._autorizar_operacao("tarefa.cancelar", args_meta={"id": str(task_id)}):
            cancelada = tarefas_longas.cancelar(task_id)
            return {
                "cancelada": cancelada,
                "tarefas": tarefas_longas.listar(),
                "ativas": tarefas_longas.ativas_count(),
                "aguardando_aprovacao": tarefas_longas.pendentes_aprovacao_count(),
                "ledger": tarefas_longas.ledger(),
            }

    def tarefa_aprovar(self, task_id: str, aprovada: bool) -> dict:
        import sessao
        import tarefas_longas
        st = sessao.estado()
        if aprovada and not bool(st.get("desbloqueada")):
            raise PermissionError("Sessão bloqueada: desbloqueie com Windows Hello ou PIN para aprovar.")
        with self._autorizar_operacao(
            "tarefa.aprovar",
            args_meta={"id": str(task_id), "aprovada": bool(aprovada)},
            contexto={"aprovada": bool(aprovada)},
        ):
            metodo = str(st.get("metodo") or "pin")
            resolvida = tarefas_longas.resolver_aprovacao(task_id, bool(aprovada), metodo=metodo)
            return {
                "tarefa": resolvida,
                "tarefas": tarefas_longas.listar(),
                "ativas": tarefas_longas.ativas_count(),
                "aguardando_aprovacao": tarefas_longas.pendentes_aprovacao_count(),
                "ledger": tarefas_longas.ledger(),
            }

    def telemetria_resumo(self, dias: int = 7) -> dict:
        import telemetria
        dados = telemetria.resumo(dias=dias)
        dados["heartbeat_ativo"] = bool(getattr(config, "HEARTBEAT_ATIVO", True))
        dados["heartbeat_intervalo_min"] = int(getattr(config, "HEARTBEAT_INTERVALO_MIN", 30) or 30)
        return dados

    def voz_restaurar(self) -> dict:
        import voz
        with self._autorizar_operacao("voz.restaurar"):
            return voz.restaurar_preferencias()

    def voz_testar(self, texto: str = "") -> dict:
        """Fala uma frase curta. Avisa que o áudio sai pelo PC, não para a nuvem."""
        import voz
        with self._autorizar_operacao(
            "voz.testar",
            args_meta={"tamanho": len(str(texto or ""))},
            permitir_setup=True,
        ):
            frase = (texto or "").strip()[:120] or "U.L.T.R.O.N., teste de voz concluído."
            resultado = voz.testar_voz(frase)
            resultado["aviso"] = "O texto é enviado ao serviço de voz (Edge TTS) só para gerar o áudio."
            return resultado

    def microfone_testar(self) -> dict:
        import voz
        with self._autorizar_operacao("microphone.test", permitir_setup=True):
            resultado = dict(voz.testar_microfone(1.2) or {})
            nivel = float(resultado.get("nivel") or 0.0)
            if not resultado.get("capturando", True) or nivel < 0.005:
                qualidade = "sem_sinal"
                ok = False
            elif nivel < 0.02:
                qualidade = "baixo"
                ok = True
            elif nivel <= 0.65:
                qualidade = "bom"
                ok = True
            else:
                qualidade = "alto"
                ok = True
            resultado.setdefault("qualidade", qualidade)
            resultado["ok"] = bool(resultado.get("ok", ok))
            resultado["aviso"] = "O teste só mede o nível RMS local; nada é gravado nem enviado."
            return resultado

    # ---- cofre de credenciais
    def cofre_status(self) -> dict:
        import cofre
        return cofre.status()

    def cofre_guardar(self, nome: str, valor: str) -> dict:
        import cofre
        with self._autorizar_operacao("cofre.guardar", args_meta={"nome": str(nome)}):
            cofre.guardar(nome, valor)
            return cofre.status()

    def cofre_remover(self, nome: str) -> dict:
        import cofre
        with self._autorizar_operacao("cofre.remover", args_meta={"nome": str(nome)}):
            cofre.remover(nome)
            return cofre.status()

    def cofre_testar(self, nome: str) -> dict:
        """Testa a chave fazendo uma chamada mínima ao provedor (sem gastar tokens)."""
        import cofre, config
        if nome not in cofre.PROVEDORES:
            raise ValueError("Só provedores de IA podem ser testados aqui.")
        with self._autorizar_operacao("cofre.testar", args_meta={"nome": str(nome)}):
            chave = cofre.obter(nome) or config.CHAVES.get(nome, "")
            if not chave:
                return {"ok": False, "mensagem": f"{nome}: nenhuma chave configurada."}
            try:
                from openai import OpenAI
                cliente = OpenAI(api_key=chave, base_url=config.URLS[nome], timeout=15)
                modelos = [m.id for m in cliente.models.list().data][:3]
                return {"ok": True, "mensagem": f"{nome}: chave aceita ({len(modelos)} modelo(s) visíveis)."}
            except Exception as erro:
                nome_erro = type(erro).__name__
                return {"ok": False, "mensagem": f"{nome}: a chave foi recusada ou a rede falhou ({nome_erro})."}

    # ---- memória (Fase 3)
    def fatos_listar(self, busca: str = "") -> dict:
        import memoria
        termo = str(busca or "").strip()[:300]
        try:
            fatos = memoria.buscar_fatos(termo, 50) if termo else memoria.fatos_com_id(50)
            return {"fatos": fatos or [], "limite": 50}
        except Exception:
            return {"fatos": [], "limite": 50}

    def fatos_corrigir(self, id_, texto) -> dict:
        import memoria
        with self._autorizar_operacao("memoria.fato.alterar", args_meta={"acao": "corrigir", "id": str(id_)}):
            memoria.corrigir_fato(id_, texto)
            return self.fatos_listar()

    def fatos_apagar(self, id_=None, trecho=None) -> dict:
        import memoria
        with self._autorizar_operacao(
            "memoria.fato.alterar",
            args_meta={"acao": "apagar", "id": str(id_) if id_ is not None else ""},
        ):
            if id_ is not None:
                memoria.apagar_fato_por_id(id_)
            elif trecho:
                memoria.apagar_fato(trecho)
            return self.fatos_listar()

    def lembretes_listar(self) -> dict:
        import memoria
        return {"lembretes": memoria.lembretes_numerados(),
                "aviso": "Lembretes só são avisados com o ULTRON aberto."}

    def lembrete_cancelar(self, numero=None, trecho=None) -> dict:
        import memoria
        with self._autorizar_operacao("lembrete.cancelar", args_meta={"numero": numero}):
            mensagem = memoria.cancelar_lembrete(numero=numero, trecho=trecho or "")
            return {"mensagem": mensagem, **self.lembretes_listar()}

    def agenda_listar(self) -> dict:
        import memoria
        return {"eventos": memoria.eventos_numerados(),
                "aviso": "Eventos e fluxos agendados só disparam com o ULTRON aberto."}

    def agenda_criar(self, texto, quando, repetir="") -> dict:
        import memoria
        with self._autorizar_operacao("agenda.criar", args_meta={"repetir": str(repetir or "")}):
            minutos = memoria.minutos_de_recorrencia(repetir)
            due = memoria._quando_do_texto(quando)
            memoria.add_evento(due, texto, minutos)
            return {"mensagem": "Evento criado.", **self.agenda_listar()}

    def agenda_cancelar(self, numero=None, trecho=None) -> dict:
        import memoria
        with self._autorizar_operacao("agenda.cancelar", args_meta={"numero": numero}):
            mensagem = memoria.cancelar_evento(numero=numero, trecho=trecho or "")
            return {"mensagem": mensagem, **self.agenda_listar()}

    def fluxos_listar(self) -> dict:
        import fluxos
        return {"fluxos": fluxos.listar()}

    def personalidade_info(self) -> dict:
        import personalidade
        return {"atual": personalidade.carregar(),
                "perfis": personalidade.perfis_disponiveis(),
                "jeitos": personalidade.jeitos_disponiveis()}

    def personalidade_salvar(self, valores: dict) -> dict:
        import personalidade
        import unlocks_state
        campos = sorted(str(k) for k in (valores or {}))[:20] if isinstance(valores, dict) else []
        with self._autorizar_operacao("personalidade.config", args_meta={"campos": campos}):
            dados = dict(valores or {})
            if "perfil" in dados:
                alvo = str(dados.get("perfil") or "ultron").strip().lower()
                if not unlocks_state.perfil_desbloqueado(alvo):
                    dados["perfil"] = unlocks_state.carregar().get("activeProfile", "ultron")
            salvo = personalidade.salvar(dados)
            if "perfil" in dados:
                unlocks_state.definir_perfil_ativo(salvo.get("perfil", "ultron"))
            return salvo

    def synthesis_info(self) -> dict:
        import unlocks_state
        return unlocks_state.carregar()

    def synthesis_update(self, payload: dict) -> dict:
        import unlocks_state
        campos = sorted(str(k) for k in (payload or {}))[:20] if isinstance(payload, dict) else []
        with self._autorizar_operacao("synthesis.config", args_meta={"campos": campos}):
            dados = dict(payload or {})
            if dados.get("reset_provoke") is True:
                unlocks_state.resetar_provocacao()
                return unlocks_state.carregar()
            if dados.get("konami_fusion") is True:
                res = unlocks_state.processar_fusao_visao(emitir_evento=False)
                self._emit_event({"type": "synthesis_event", **res})
                if res.get("unlocked"):
                    self._emit_event({
                        "type": "synthesis_state",
                        "state": res["state"],
                        "newly_unlocked": res.get("newly_unlocked", []),
                    })
                return res
            if isinstance(dados.get("sync"), dict):
                res = unlocks_state.merge_unlocks_or(dados["sync"])
                self._emit_event({"type": "synthesis_state", "state": res["state"], "newly_unlocked": res["newly_unlocked"]})
                return res["state"]
            unlock_target = dados.get("unlock")
            if isinstance(unlock_target, str) and unlock_target.strip():
                ativar = dados.get("activate", True) is not False
                estado = unlocks_state.desbloquear(unlock_target, ativar=ativar)
                self._emit_event({"type": "synthesis_state", "state": estado, "newly_unlocked": [unlock_target.strip().lower()]})
                return estado
            active = dados.get("activeProfile")
            if isinstance(active, str) and active.strip():
                estado = unlocks_state.definir_perfil_ativo(active)
                try:
                    import personalidade
                    personalidade.salvar({"perfil": estado["activeProfile"]})
                except Exception:
                    pass
                self._emit_event({"type": "synthesis_state", "state": estado})
                return estado
            return unlocks_state.carregar()

    def synthesis_provoke(self, texto: str) -> dict:
        import unlocks_state
        with self._autorizar_operacao("synthesis.provoke", args_meta={"tamanho": len(str(texto or ""))}):
            res = unlocks_state.processar_provocacao(texto, emitir_evento=False)
            if res is None:
                return {"handled": False, "state": unlocks_state.carregar()}
            self._emit_event({"type": "synthesis_event", **res})
            if res.get("stage") == 3:
                self._emit_event({"type": "synthesis_state", "state": res["state"], "newly_unlocked": ["jarvis"]})
            return res

    def personalidade_restaurar(self) -> dict:
        import personalidade
        with self._autorizar_operacao("personalidade.restaurar"):
            return personalidade.restaurar_padrao()

    def personalidade_previa(self) -> dict:
        """Mostra a instrução que a IA recebe com o perfil atual (sem chamar provedor)."""
        import personalidade
        return {"instrucao": personalidade.frase_do_sistema(), "atual": personalidade.carregar()}

    def skills_listar(self) -> dict:
        import skills
        return {
            "skills": [
                {"slug": s.slug, "nome": s.nome, "descricao": s.descricao,
                 "quando": s.quando, "estado": skills.estado(s)}
                for s in skills.listar()
            ],
            "pendentes": [
                {"slug": s.slug, "nome": s.nome, "quando": s.quando, "corpo": s.corpo}
                for s in skills.pendentes()
            ],
        }

    def skills_aprovar(self, nome: str) -> dict:
        import skills
        with self._autorizar_operacao("skill.aprovar", args_meta={"nome": str(nome)}):
            return {"ok": True, "slug": skills.aprovar(nome)}

    def skills_descartar(self, nome: str) -> dict:
        import skills
        with self._autorizar_operacao("skill.descartar", args_meta={"nome": str(nome)}):
            skills.descartar(nome)
            return {"ok": True}

    def _confirmar_interpretacao(self, fala: str, incerteza: dict, timeout: float = 20.0) -> bool:
        """Pede confirmação ao painel quando o reconhecimento ficou ambíguo.

        Usa o MESMO canal de confirmações (request_id + evento), com prazo. Sem
        resposta (ou painel fechado) o resultado é recusa: nada é executado.
        """
        request_id = uuid.uuid4().hex
        pendente = {"event": threading.Event(), "approved": False, "expired": False,
                    "pedido": {"risco": "MEDIO"}, "requires_pin": False, "pin": None}
        with self._pending_lock:
            self._pending[request_id] = pendente
        self._emit_event({
            "type": "speech_confirm",
            "request_id": request_id,
            "fala": str(fala)[:300],
            "alternativas": [str(a)[:300] for a in list(incerteza.get("opcoes") or [])[:3]],
            "motivo": str(incerteza.get("motivo") or "")[:200],
        })
        try:
            return bool(pendente["event"].wait(timeout) and pendente["approved"])
        finally:
            with self._pending_lock:
                self._pending.pop(request_id, None)

    def _log_update(self, mensagem: str) -> None:
        try:
            if self._security:
                self._security.log.info(str(mensagem)[:300])
            else:
                print(f"[atualizacao] {mensagem}"[:300])
        except Exception:
            pass

    def _registrar_falha(self, onde: str, erro: Exception | None = None) -> None:
        """Registra só o rótulo interno e o TIPO do erro (nunca texto do usuário)."""
        tipo = type(erro).__name__ if erro is not None else "?"
        try:
            if self._security is not None:
                self._security.log.warning(f"falha interna em {onde} ({tipo})")
            else:
                print(f"[aviso] falha interna em {onde} ({tipo})")
        except Exception:
            pass

    def update_info(self) -> dict:
        if self._updater is None:
            return {"current_version": "desconhecida", "status": "indisponivel"}
        return self._updater.describe()

    def check_update(self) -> dict:
        if self._updater is None:
            return {"status": "indisponivel", "message": "Módulo de atualização não carregado."}
        return self._updater.check()

    def apply_update(self, restart_after: bool = False) -> dict:
        _ = restart_after
        if self._updater is None:
            return {"status": "indisponivel", "message": "Módulo de atualização não carregado."}
        with self._autorizar_operacao("sistema.update.preparar", args_meta={"acao": "preparar"}):
            return self._updater.apply(restart_after=False)

    def update_and_restart(self) -> dict:
        """Prepara e verifica a atualização em staging sem executar nem reiniciar."""
        if self._updater is None:
            return {"status": "indisponivel", "message": "Módulo de atualização não carregado."}
        with self._autorizar_operacao("sistema.update.preparar", args_meta={"acao": "preparar"}):
            job = self._updater._job or {}
            if job.get("status") == "pronto":
                return {
                    "status": "pronto",
                    "needs_restart": True,
                    "message": "Atualização preparada em staging. Execute via lançamento com PIN para aplicar e reiniciar.",
                    "job": job,
                }
            job = self._updater.apply(restart_after=False)
            return {"status": "baixando", "job": job}

    def launch_update(self) -> bool:
        with self._autorizar_operacao("sistema.update.executar", args_meta={"acao": "launch_update"}):
            disparado = bool(self._updater and self._updater.launch_apply())
            if disparado:
                self.request_shutdown()
            return disparado

    def rollback_update(self) -> bool:
        with self._autorizar_operacao("sistema.update.rollback", args_meta={"acao": "rollback_update"}):
            return bool(self._updater and self._updater.rollback())

    def conversation_turns(self) -> list[dict]:
        with self._turns_lock:
            return list(self._turns)

    def limpar_conversa(self) -> int:
        """Esvazia o bate-papo da sessão. Devolve quantas mensagens saíram."""
        with self._autorizar_operacao("conversa.limpar"):
            with self._turns_lock:
                removidas = len(self._turns)
                self._turns.clear()
            return removidas

    def _set_voice_state(self, state: str, error: str | None = None) -> None:
        self._voice_state = str(state)[:40]
        if state == "erro" and error:
            try:
                safe_error = self._security.redigir(str(error))
            except Exception:
                safe_error = "Falha ao acessar ou reconhecer o microfone."
            self._microphone_error = safe_error[:180]
        else:
            self._microphone_error = None

    def _set_ouvido(self, ouvido) -> None:
        if hasattr(ouvido, "set_device") and (
            ouvido.device_index != self._microphone_device_index or
            getattr(ouvido, "device_id", None) != self._microphone_device_id
        ):
            ouvido.set_device(self._microphone_device_index, self._microphone_device_id)
        self._ouvido = ouvido

    def shutdown(self) -> None:
        with self._lifecycle_lock:
            if not self._started:
                return
            self._main.pausado.set()
            self._stop.set()
            self._cancelar_confirmacoes_pendentes()
            self._commands.put(None)
            self._cancelar_falas(parar_voz=True)
            with self._speech_lock:
                speech_thread = self._speech_thread
                if speech_thread is not None:
                    self._speech_queue.put(None)

            ouvido = self._ouvido
            deadline = time.monotonic() + 4.0
            while ouvido is not None and ouvido.capturando.is_set() and time.monotonic() < deadline:
                time.sleep(0.01)
            for thread in (self._voice_thread, self._command_thread, self._session_thread, self._island_thread):
                if thread is not None and thread is not threading.current_thread():
                    thread.join(timeout=2.5 if thread is self._island_thread else 4.5)
            if speech_thread is not None and speech_thread is not threading.current_thread():
                speech_thread.join(timeout=1.5)
            self._speech_thread = None
            self._session_thread = None
            self._island_thread = None
            if self._vigilancia_disco is not None:
                try:
                    self._vigilancia_disco.parar()
                except Exception:
                    pass
                self._vigilancia_disco = None
            if self._vigilancia_processos is not None:
                try:
                    self._vigilancia_processos.parar()
                except Exception:
                    pass
                self._vigilancia_processos = None
            with self._obter_seguranca().escopo_sistema("graceful_shutdown"):
                self.stop_mobile_server()
                try:
                    import midia_windows
                    if self._media_listener is not None and hasattr(midia_windows, "remover_ouvinte"):
                        midia_windows.remover_ouvinte(self._media_listener)
                    self._media_listener = None
                    midia_windows.parar_monitor()
                except Exception:
                    pass
                ka = getattr(self, "_keep_awake", None)
                if ka is not None:
                    try:
                        with self._autorizar_operacao("sistema.keep_awake.liberar"):
                            ka.shutdown()
                    except Exception:
                        pass
            self._api_running = False
            self._started = False
            notifiers = getattr(self._cerebro, "NOTIFICADORES", None)
            if isinstance(notifiers, list) and self._notification_callback in notifiers:
                notifiers.remove(self._notification_callback)
            self._notification_callback = None
            hooks = getattr(self._security, "ganchos_parada", None)
            if isinstance(hooks, list) and self._stop_hook in hooks:
                hooks.remove(self._stop_hook)
            self._stop_hook = None
            if self._task_listener is not None:
                try:
                    import tarefas_longas
                    tarefas_longas.remover_ouvinte(self._task_listener)
                    tarefas_longas.cancelar_todas()
                except Exception:
                    pass
                self._task_listener = None
            if self._control_listener is not None:
                try:
                    import navegador
                    navegador.remover_ouvinte_controle(self._control_listener)
                except Exception:
                    pass
                self._control_listener = None
            try:
                import voz_live
                voz_live.parar_sessao_live_ativa()
            except Exception:
                pass
            try:
                self._remover_barge_in_voz(sys.modules.get("voz"))
            except Exception:
                pass

    def request_shutdown(self) -> None:
        self._shutdown_requested = True

    def set_api_running(self, running: bool) -> None:
        self._api_running = bool(running)

    def set_mobile_api_state(self, running: bool, url: str | None = None) -> None:
        self._mobile_api_running = bool(running)
        self._mobile_api_url = str(url) if (running and url) else None

    def ensure_mobile_server_running(self) -> bool:
        """Inicia o servidor LAN Mobile sob demanda quando houver pareamento ativo."""
        if not getattr(config, "MOBILE_ENABLED", True):
            return False
        with self._autorizar_operacao("sistema.lifecycle.iniciar"):
            with self._mobile_lock:
                if self._mobile_server is not None and self._mobile_api_running:
                    return True
                import mobile_api
                import mobile_pairing
                if not mobile_pairing.tem_pareamento_ativo():
                    return False
                srv, mobile_url = mobile_api.create_mobile_server(self)
                t = threading.Thread(target=srv.serve_forever, name="ultron-mobile-api", daemon=True)
                t.start()
                self._mobile_server = srv
                self._mobile_thread = t
                self.set_mobile_api_state(True, mobile_url)
                return True

    def stop_mobile_server(self) -> None:
        with self._mobile_lock:
            srv = self._mobile_server
            t = self._mobile_thread
            self._mobile_server = None
            self._mobile_thread = None
            self.set_mobile_api_state(False, None)
        if srv is not None:
            with self._autorizar_operacao("sistema.lifecycle.encerrar"):
                try:
                    srv.shutdown()
                except Exception:
                    pass
                try:
                    srv.server_close()
                except Exception:
                    pass
        if t is not None and t is not threading.current_thread():
            t.join(timeout=3)

    def mobile_pairing_status(self) -> dict:
        import mobile_bridge
        import mobile_pairing
        dados = mobile_pairing.status_publico()
        dados["mobile_server_running"] = bool(self._mobile_api_running)
        dados["mobile_server_url"] = self._mobile_api_url
        dados["connection"] = mobile_bridge.get_bridge().connection_snapshot()
        dados["port_conflict"] = getattr(self._mobile_server, "port_conflict", None)
        return dados

    def mobile_pairing_qr(self, device_id: str | None = None) -> dict:
        """Obtém o QR Code persistido em modo estritamente somente-leitura (sem criar segredo nem chamar netsh)."""
        import mobile_bridge
        import mobile_pairing
        resultado = mobile_pairing.obter_pareamento_ativo_com_qr(device_id=device_id)
        comum = {
            "mobile_server_running": bool(self._mobile_api_running),
            "mobile_server_url": self._mobile_api_url,
            "connection": mobile_bridge.get_bridge().connection_snapshot(),
            "port_conflict": getattr(self._mobile_server, "port_conflict", None),
            "firewall": mobile_pairing.status_firewall_windows(),
        }
        if resultado is None:
            return {"configured": False, "paired": False, **comum}
        return {"configured": True, "paired": True, **resultado, **comum}

    def mobile_pairing_rotate(
        self,
        device_id: str | None = None,
        killswitch_separado: bool = False,
    ) -> dict:
        import mobile_bridge
        import mobile_pairing
        with self._autorizar_operacao(
            "mobile.pairing.rotacionar",
            args_meta={"device_id": device_id or "auto", "killswitch_separado": bool(killswitch_separado)},
            derivar=frozenset({"sistema.lifecycle.iniciar"}),
        ):
            resultado = mobile_pairing.criar_ou_rotacionar(
                device_id=device_id,
                killswitch_separado=bool(killswitch_separado),
            )
            try:
                self.ensure_mobile_server_running()
            except Exception as erro:
                self._registrar_falha("mobile_api.start", erro)
            resultado["mobile_server_running"] = bool(self._mobile_api_running)
            resultado["mobile_server_url"] = self._mobile_api_url
            resultado["connection"] = mobile_bridge.get_bridge().connection_snapshot()
            resultado["port_conflict"] = getattr(self._mobile_server, "port_conflict", None)
            resultado["firewall"] = mobile_pairing.status_firewall_windows()
            self._log_seg("mobile_pairing_rotate", "ALLOW", "user_requested")
            return resultado

    def mobile_pairing_revoke(self, device_id: str | None = None) -> dict:
        import mobile_pairing
        with self._autorizar_operacao(
            "mobile.pairing.revogar",
            args_meta={"device_id": device_id or "all"},
            derivar=frozenset({"sistema.lifecycle.encerrar"}),
        ):
            resultado = mobile_pairing.revogar(device_id)
            if not resultado.get("configured"):
                self.stop_mobile_server()
                try:
                    import midia_windows
                    if self._media_listener is not None and hasattr(midia_windows, "remover_ouvinte"):
                        midia_windows.remover_ouvinte(self._media_listener)
                    self._media_listener = None
                except Exception:
                    pass
            resultado["mobile_server_running"] = bool(self._mobile_api_running)
            self._log_seg("mobile_pairing_revoke", "ALLOW", "user_requested")
            return resultado

    def mobile_firewall_configurar(self) -> dict:
        import mobile_pairing
        with self._autorizar_operacao("mobile.firewall", args_meta={"acao": "garantir_firewall_windows"}):
            fw = mobile_pairing.garantir_firewall_windows()
            return {"ok": bool(fw.get("configured")), "firewall": fw}

    def mobile_telemetry_info(self) -> dict:
        import mobile_bridge
        bridge = mobile_bridge.get_bridge()
        return {
            **bridge.telemetry_snapshot(),
            "connection": bridge.connection_snapshot(),
        }

    def mobile_telemetry_subscribe(
        self,
        action: str,
        *,
        device_id: str | None = None,
        interval_ms: int = 1000,
        reason: str = "tab_open",
    ) -> dict:
        import mobile_bridge
        with self._autorizar_operacao("mobile.telemetry", args_meta={"action": str(action or "")}):
            bridge = mobile_bridge.get_bridge()
            if str(action or "").strip().lower() == "subscribe":
                return bridge.subscribe_telemetry(device_id=device_id, interval_ms=interval_ms, reason=reason)
            return bridge.unsubscribe_telemetry(device_id=device_id, reason=reason)

    def mobile_island_push(self, payload: dict) -> dict:
        import mobile_bridge
        with self._autorizar_operacao(
            "mobile.island.push",
            args_meta={"mode": str((payload or {}).get("mode") or "") if isinstance(payload, dict) else ""},
        ):
            return mobile_bridge.get_bridge().push_mobile_island(payload)

    def mobile_md_sync(self, payload: dict) -> dict:
        import obsidian
        op = ""
        if isinstance(payload, dict):
            op = str(payload.get("phase") or payload.get("op") or "").strip().lower()
        with self._autorizar_operacao("mobile.md_sync", args_meta={"op": op}, contexto={"op": op}):
            return obsidian.md_delta_sync(payload)

    def set_microphone_paused(self, paused: bool) -> bool:
        with self._autorizar_operacao("microphone.pause", args_meta={"paused": bool(paused)}):
            with self._microphone_lock:
                if not self._started:
                    return False
                if paused:
                    self._main.pausado.set()
                    ouvido = self._ouvido
                    deadline = time.monotonic() + 4.0
                    while ouvido is not None and ouvido.capturando.is_set() and time.monotonic() < deadline:
                        time.sleep(0.01)
                    return ouvido is None or not ouvido.capturando.is_set()
                if self._stop.is_set():
                    return False
                self._main.pausado.clear()
                return True

    @staticmethod
    def _microphone_settings_path() -> Path:
        eh_portatil = os.environ.get("ULTRON_PORTABLE") == "1" or (config.BASE / ".portable").exists()
        if eh_portatil or os.environ.get("ULTRON_DATA_DIR"):
            return getattr(config, "ARQUIVO_PREFS_MIC", getattr(config, "DIR_DADOS", config.BASE / "dados") / "microphone.json")
        local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
        if local_app_data:
            return Path(local_app_data) / "ULTRON" / "microphone.json"
        return getattr(config, "ARQUIVO_PREFS_MIC", getattr(config, "DIR_DADOS", config.BASE / "dados") / "microphone.json")

    @classmethod
    def _load_microphone_preference(cls):
        try:
            value = json.loads(cls._microphone_settings_path().read_text(encoding="utf-8"))
            if isinstance(value, dict) and isinstance(value.get("id"), str) and isinstance(value.get("name"), str):
                return {"id": value["id"][:512], "name": value["name"][:256]}
        except (OSError, ValueError, TypeError):
            pass
        return None

    @staticmethod
    def _audio_inputs():
        return enumerate_input_devices()

    def _resolve_microphone_preference(self, inputs=None):
        _audio, inputs = self._audio_inputs() if inputs is None else (None, inputs)
        selected = next((device for device in inputs if device["id"] == self._microphone_preference["id"]), None)
        self._microphone_device_index = selected["index"] if selected else -1
        self._microphone_device_id = self._microphone_preference["id"]
        if selected is None:
            self._microphone_error = f"O microfone selecionado não está disponível: {self._microphone_preference['name']}. Escolha outra entrada antes de retomar a escuta."
            self._voice_state = "erro"
        return selected

    def _resolve_default_microphone(self):
        audio, inputs = self._audio_inputs()
        default = next((device for device in inputs if device["index"] == audio.default.device[0]), None)
        self._microphone_device_index = default["index"] if default else -1
        self._microphone_device_id = None
        if default is None:
            self._microphone_error = "Nenhuma entrada padrão de microfone está disponível. Conecte ou selecione um dispositivo de entrada."
            self._voice_state = "erro"
        return default

    def list_microphones(self):
        audio, inputs = self._audio_inputs()
        selected = next((device for device in inputs if self._microphone_preference and
                         device["id"] == self._microphone_preference["id"]), None)
        default_index = audio.default.device[0]
        default = next((device for device in inputs if device["index"] == default_index), None)
        if self._microphone_preference:
            selected_available = selected is not None
            selected_name = selected["name"] if selected else self._microphone_preference["name"]
            target_index = selected["index"] if selected else -1
        else:
            selected_available = default is not None
            selected_name = default["name"] if default else "Padrão do sistema"
            target_index = default["index"] if default else -1
        if not selected_available:
            self._microphone_device_index = -1
            self._microphone_error = (
                f"O microfone selecionado não está disponível: {selected_name}. Escolha outra entrada antes de retomar a escuta."
                if self._microphone_preference
                else "Nenhuma entrada padrão de microfone está disponível. Conecte ou selecione um dispositivo de entrada."
            )
            if not getattr(self, "_started", False):
                self._voice_state = "erro"
        devices = [{"id": None, "name": "Padrão do sistema"}]
        devices.extend({"id": device["id"], "name": device["name"]} for device in inputs)
        return {"devices": devices, "selected_id": self._microphone_preference["id"] if self._microphone_preference else None,
                "selected_name": selected_name, "selected_available": selected_available,
                "active_name": selected_name if selected_available else None}

    def select_microphone(self, device_id):
        if device_id is not None and (not isinstance(device_id, str) or len(device_id) > 512):
            raise ValueError("Identificador de microfone inválido.")
        with self._autorizar_operacao(
            "microphone.select",
            args_meta={"has_device": device_id is not None},
            permitir_setup=True,
        ):
            audio, inputs = self._audio_inputs()
            selected = next((device for device in inputs if device["id"] == device_id), None) if device_id else None
            if device_id is not None and selected is None:
                raise LookupError("O microfone escolhido não está disponível. Atualize a lista e selecione uma entrada conectada.")
            target_index = selected["index"] if selected else next(
                (item["index"] for item in inputs if item["index"] == audio.default.device[0]), -1)
            if target_index == -1:
                raise LookupError("Não há entrada padrão de áudio disponível. Conecte um microfone ou escolha outra entrada.")
            preference = {"id": selected["id"], "name": selected["name"]} if selected else None
            with self._microphone_lock:
                was_paused = bool(self._started and self._main.pausado.is_set())
                if self._started:
                    self._main.pausado.set()
                    ouvido = self._ouvido
                    deadline = time.monotonic() + 4.0
                    while ouvido is not None and ouvido.capturando.is_set() and time.monotonic() < deadline:
                        time.sleep(0.01)
                    if ouvido is not None and ouvido.capturando.is_set():
                        raise RuntimeError("A captura atual não foi liberada; tente novamente.")
                settings = self._microphone_settings_path()
                try:
                    settings.parent.mkdir(parents=True, exist_ok=True)
                    temporary = settings.with_suffix(".tmp")
                    temporary.write_text(json.dumps(preference or {"id": None, "name": "Padrão do sistema"}, ensure_ascii=False), encoding="utf-8")
                    temporary.replace(settings)
                except OSError as exc:
                    if self._started and not was_paused and not self._stop.is_set():
                        self._main.pausado.clear()
                    raise RuntimeError("Não foi possível salvar a preferência do microfone no perfil local do Windows.") from exc
                self._microphone_preference = preference
                self._apply_microphone_device(target_index, device_id)
                self._microphone_error = None
                self._voice_state = "iniciando"
                if self._started and not was_paused and not self._stop.is_set():
                    self._main.pausado.clear()
            return {"selected_id": device_id, "selected_name": selected["name"] if selected else "Padrão do sistema",
                    "selected_available": True, "active_name": selected["name"] if selected else
                    next(item["name"] for item in inputs if item["index"] == target_index)}

    def _apply_microphone_device(self, device_index, device_id=None):
        with self._microphone_lock:
            current = getattr(self._ouvido, "device_index", self._microphone_device_index)
            current_id = getattr(self._ouvido, "device_id", self._microphone_device_id)
            if self._microphone_device_index == device_index and current == device_index and current_id == device_id:
                return
            was_paused = bool(self._started and self._main.pausado.is_set())
            if self._started and not was_paused:
                self._main.pausado.set()
            ouvido = self._ouvido
            deadline = time.monotonic() + 4.0
            while ouvido is not None and ouvido.capturando.is_set() and time.monotonic() < deadline:
                time.sleep(0.01)
            if ouvido is not None and ouvido.capturando.is_set():
                raise RuntimeError("A captura atual não foi liberada para atualizar o microfone.")
            self._microphone_device_index = device_index
            self._microphone_device_id = device_id
            if ouvido is not None and hasattr(ouvido, "set_device"):
                ouvido.set_device(device_index, device_id)
            if device_index == -1:
                name = self._microphone_preference["name"] if self._microphone_preference else "Padrão do sistema"
                self._microphone_error = f"O microfone selecionado não está disponível: {name}. Escolha outra entrada antes de retomar a escuta."
                self._voice_state = "erro"
            elif self._microphone_error and "não está disponível" in self._microphone_error:
                self._microphone_error = None
                self._voice_state = "iniciando"
            if self._started and not was_paused and not self._stop.is_set():
                self._main.pausado.clear()

    def submit_command(self, text: str) -> str:
        if not self._started or self._stop.is_set():
            raise RuntimeError("O ULTRON Desktop não está em execução.")
        if not isinstance(text, str) or not text.strip() or len(text) > 4000:
            raise ValueError("O comando deve conter de 1 a 4000 caracteres.")
        if sessao.estado().get("desbloqueada"):
            sessao.tocar()
        operation_id = uuid.uuid4().hex
        self._commands.put((operation_id, "comando", text.strip()))
        return operation_id

    def submit_fluxo(self, fluxo_id: str) -> str:
        if not self._started or self._stop.is_set():
            raise RuntimeError("O ULTRON Desktop não está em execução.")
        if not isinstance(fluxo_id, str) or not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,39}", fluxo_id):
            raise ValueError("Identificador de fluxo inválido.")
        if sessao.estado().get("desbloqueada"):
            sessao.tocar()
        with self._workflow_lock:
            pendente = self._workflow_pending.get(fluxo_id)
            if pendente:
                return pendente
        import fluxos
        if fluxos.obter(fluxo_id) is None:
            raise LookupError(fluxo_id)
        with self._workflow_lock:
            pendente = self._workflow_pending.get(fluxo_id)
            if pendente:
                return pendente
            operation_id = uuid.uuid4().hex
            self._workflow_pending[fluxo_id] = operation_id
            self._commands.put((operation_id, "fluxo", fluxo_id))
            return operation_id

    def _executar_fluxo_direto(self, fluxo_id: str) -> str:
        import ferramentas
        return ferramentas.executar("executar_fluxo", {"fluxo": fluxo_id}, self._confirmar, "desktop")

    # ---- sessão local (ed0): Hello, PIN e bloqueio
    def _log_seg(self, acao: str, decisao: str, motivo: str) -> None:
        try:
            security = self._security or importlib.import_module("seguranca")
            security.log_seg("desktop", acao, "-", decisao, motivo)
        except Exception:
            pass

    def _biometria(self):
        try:
            return importlib.import_module("biometria")
        except Exception:
            return None

    def unlock_info(self) -> dict:
        bio = self._biometria()
        try:
            hello = bio.disponivel() if bio else {"disponivel": False, "motivo": "Windows Hello indisponível"}
        except Exception:
            hello = {"disponivel": False, "motivo": "Windows Hello indisponível"}
        try:
            security = self._security or importlib.import_module("seguranca")
        except Exception:
            security = None
        try:
            pin_configurado = bool(security.pin_configurado())
        except Exception:
            pin_configurado = False
        try:
            irreversiveis = sorted(getattr(security, "IRREVERSIVEIS", ()))
        except Exception:
            irreversiveis = []
        info = {
            "session": sessao.estado(),
            "hello": hello,
            "pin_configurado": pin_configurado,
            "irreversiveis": irreversiveis,
            "admin_elevated": getattr(security, "eh_admin", lambda: False)(),
            "admin_mode": getattr(security, "modo_admin_ativo", lambda o: False)("desktop"),
            "versao": self.update_info().get("current_version", "desconhecida"),
        }
        try:
            import memoria
            info["historico"] = memoria.status_criptografia()
        except Exception:
            pass          # 5it ainda não existe: a tela mostra só "histórico local"
        return info

    def undo_list(self, limite: int = 10) -> dict:
        limite = max(1, min(int(limite), 20))
        try:
            diario = importlib.import_module("desfazer")
            itens = diario.listar(limite)
        except Exception as erro:
            print(f"[aviso] diário de desfazer indisponível: {type(erro).__name__}")
            return {"itens": [], "limite": limite, "indisponivel": True}
        return {"itens": itens, "limite": limite}

    def unlock_hello(self) -> dict:
        bio = self._biometria()
        try:
            hello = bio.disponivel() if bio else {"disponivel": False}
        except Exception:
            hello = {"disponivel": False}
        if not hello.get("disponivel"):
            self._log_seg("unlock", "DENY", "hello_unavailable")
            return {"unlocked": False, "error": "hello_unavailable"}
        try:
            verificado = bio.verificar() is True
        except bio.Ocupado:
            return {"unlocked": False, "error": "busy"}
        except Exception:
            verificado = False
        if not verificado:
            self._log_seg("unlock", "DENY", "hello_not_verified")
            return {"unlocked": False, "error": "not_verified"}
        estado = sessao.desbloquear("hello")
        self._log_seg("unlock", "ALLOW", "hello_verified")
        return {"unlocked": True, "method": "hello", "session": estado}

    # ---- tentativas de PIN persistidas com selo HMAC (seguranca.py)
    @staticmethod
    def _ler_estado_unlock() -> tuple[int, float]:
        import seguranca
        try:
            bloqueado, espera = seguranca.pin_lockout_ativo(ARQUIVO_SESSAO)
            falhas, espera_lida, _ = seguranca._ler_estado_pin_unlocked(ARQUIVO_SESSAO)
            return (0 if bloqueado else falhas), float(espera if bloqueado else espera_lida)
        except Exception:
            return 0, 0.0

    @staticmethod
    def _gravar_estado_unlock(falhas: int, espera_ate: float) -> None:
        import seguranca
        try:
            with seguranca._PIN_LOCK:
                seguranca._gravar_estado_pin_unlocked(int(falhas), float(espera_ate), ARQUIVO_SESSAO)
        except Exception:
            pass

    def unlock_pin(self, pin: str) -> dict:
        seg_mod = importlib.import_module("seguranca")
        try:
            use_unified = bool(
                (self._security is None and hasattr(seg_mod, "verificar_pin_com_lockout"))
                or (self._security is not None and hasattr(self._security, "verificar_pin_com_lockout"))
            )
            if use_unified:
                lock_sec = self._security if self._security is not None else seg_mod
                valido, motivo = lock_sec.verificar_pin_com_lockout(pin, ARQUIVO_SESSAO)
                falhas_atual, espera_atual = self._ler_estado_unlock()
                with self._unlock_lock:
                    self._unlock_falhas = int(falhas_atual)
                    self._unlock_espera_ate = float(espera_atual)
                if not valido:
                    if motivo == "pin_locked_out":
                        self._log_seg("unlock", "DENY", "pin_locked_out")
                        return {"unlocked": False, "error": "too_many_attempts"}
                    if motivo == "no_method_configured":
                        self._log_seg("unlock", "DENY", "no_method_configured")
                        return {"unlocked": False, "error": "no_method_configured"}
                    self._log_seg("unlock", "DENY", "pin_invalid_or_missing")
                    return {"unlocked": False, "error": "pin_invalid"}
                with self._unlock_lock:
                    self._unlock_falhas = 0
                    self._unlock_espera_ate = 0.0
                estado = sessao.desbloquear("pin")
                self._log_seg("unlock", "ALLOW", "pin_verified")
                return {"unlocked": True, "method": "pin", "session": estado}

            tem_lock_sec = bool(
                self._security is not None
                and hasattr(self._security, "pin_lockout_ativo")
                and hasattr(self._security, "registrar_falha_pin")
                and hasattr(self._security, "limpar_falhas_pin")
            )
            lock_sec = self._security if tem_lock_sec else (seg_mod if hasattr(seg_mod, "pin_lockout_ativo") else None)
            if lock_sec is not None:
                bloqueado_pre, espera_pre = lock_sec.pin_lockout_ativo(ARQUIVO_SESSAO)
                self._unlock_espera_ate = float(espera_pre)
                if bloqueado_pre:
                    self._log_seg("unlock", "DENY", "pin_locked_out")
                    return {"unlocked": False, "error": "too_many_attempts"}
            elif time.time() < self._unlock_espera_ate:
                self._log_seg("unlock", "DENY", "pin_locked_out")
                return {"unlocked": False, "error": "too_many_attempts"}
            try:
                security = self._security or seg_mod
                tem_pin = bool(security.pin_configurado())
            except Exception:
                security = None
                tem_pin = False
            if not tem_pin:
                self._log_seg("unlock", "DENY", "no_method_configured")
                return {"unlocked": False, "error": "no_method_configured"}
            try:
                valido = bool(security.pin_valido(pin))
            except Exception:
                valido = False
            if not valido:
                if lock_sec is not None:
                    bloqueado, falhas, espera_ate = lock_sec.registrar_falha_pin(ARQUIVO_SESSAO)
                    with self._unlock_lock:
                        self._unlock_falhas = int(falhas)
                        self._unlock_espera_ate = float(espera_ate)
                else:
                    with self._unlock_lock:
                        self._unlock_falhas += 1
                        bloqueado = self._unlock_falhas >= UNLOCK_FALHAS_MAX
                        if bloqueado:
                            self._unlock_falhas = 0
                            self._unlock_espera_ate = time.time() + UNLOCK_ESPERA_S
                        self._gravar_estado_unlock(self._unlock_falhas, self._unlock_espera_ate)
                self._log_seg("unlock", "DENY", "pin_locked_out" if bloqueado else "pin_invalid_or_missing")
                return {"unlocked": False, "error": "too_many_attempts" if bloqueado else "pin_invalid"}
            if lock_sec is not None:
                lock_sec.limpar_falhas_pin(ARQUIVO_SESSAO)
            else:
                self._gravar_estado_unlock(0, 0.0)
            with self._unlock_lock:
                self._unlock_falhas = 0
                self._unlock_espera_ate = 0.0
            estado = sessao.desbloquear("pin")
            self._log_seg("unlock", "ALLOW", "pin_verified")
            return {"unlocked": True, "method": "pin", "session": estado}
        finally:
            pin = None

    def lock(self) -> dict:
        sessao.bloquear()
        self._cancelar_confirmacoes_pendentes()
        self._log_seg("lock", "ALLOW", "session_locked")
        return {"locked": True}

    def set_autostart(self, enabled: bool) -> dict:
        """Ativa ou desativa a inicialização automática do ULTRON com o Windows."""
        with self._autorizar_operacao("sistema.autostart", args_meta={"enabled": bool(enabled)}):
            autostart_mod = importlib.import_module("desktop_autostart")
            if enabled:
                exe_atual = Path(sys.executable)
                pythonw = exe_atual.with_name("pythonw.exe")
                python_exe = pythonw if pythonw.is_file() else exe_atual
                script_path = Path(__file__).resolve().with_name("desktop.py")
                autostart_mod.install(None, python_exe, script_path)
                self._log_seg("autostart", "ALLOW", "enabled")
            else:
                autostart_mod.remove(None)
                self._log_seg("autostart", "ALLOW", "disabled")
            return {"autostart_installed": bool(autostart_mod.is_installed())}

    def get_snapshot(self, *, include_telemetry: bool = True) -> dict:
        autostart = False
        try:
            autostart = importlib.import_module("desktop_autostart").is_installed()
        except Exception:
            autostart = False
        fullscreen = False
        try:
            fullscreen = _janela_tela_cheia_ativa(own_pids=self._snapshot_own_pids())
        except Exception:
            fullscreen = False
        metrics = {}
        if include_telemetry:
            try:
                psutil = importlib.import_module("psutil")
                metrics = {
                    "cpu_percent": psutil.cpu_percent(interval=None),
                    "ram_percent": psutil.virtual_memory().percent,
                    "disk_percent": self._cached_disk_percent(psutil),
                }
            except Exception:
                pass
        palco_atual = None
        try:
            import palco
            palco_atual = palco.estado()
        except Exception:
            palco_atual = None
        voice_live_active = False
        try:
            voz_live_mod = sys.modules.get("voz_live")
            if voz_live_mod is not None and callable(getattr(voz_live_mod, "sessao_live_ativa", None)):
                voice_live_active = bool(voz_live_mod.sessao_live_ativa())
        except Exception:
            voice_live_active = False
        active_tasks_count = 0
        try:
            tarefas_mod = sys.modules.get("tarefas_longas")
            if tarefas_mod is not None and callable(getattr(tarefas_mod, "ativas_count", None)):
                active_tasks_count = int(tarefas_mod.ativas_count())
        except Exception:
            active_tasks_count = 0
        active_control = {"ativo": False, "acao": "", "alvo": "", "desde": None}
        try:
            nav_mod = sys.modules.get("navegador")
            if nav_mod is not None and callable(getattr(nav_mod, "estado_controle_ativo", None)):
                active_control = nav_mod.estado_controle_ativo()
        except Exception:
            pass
        mobile_conn = {
            "configured": False,
            "server_running": bool(self._mobile_api_running),
            "connected": False,
            "device_id": None,
            "last_seen_age_s": None,
            "last_event": None,
            "port": int(getattr(config, "MOBILE_PORT", 8765)),
        }
        try:
            import mobile_bridge
            import mobile_pairing
            snap = mobile_bridge.get_bridge().connection_snapshot()
            mobile_conn["configured"] = bool(mobile_pairing.tem_pareamento_ativo())
            mobile_conn["connected"] = bool(snap.get("connected"))
            mobile_conn["device_id"] = snap.get("device_id")
            mobile_conn["last_seen_age_s"] = snap.get("last_seen_age_s")
            mobile_conn["last_event"] = snap.get("last_event")
        except Exception:
            pass
        midia_atual = {}
        try:
            import midia_windows
            midia_atual = midia_windows.estado_atual()
        except Exception:
            midia_atual = {}
        awaiting_reply = False
        main_mod = getattr(self, "_main", None)
        try:
            if main_mod is not None and callable(getattr(main_mod, "aguardando_resposta_ativa", None)):
                awaiting_reply = bool(main_mod.aguardando_resposta_ativa())
        except Exception:
            awaiting_reply = False
        return {
            **metrics,
            "core_running": bool(self._started and not self._stop.is_set()),
            "api_running": self._api_running,
            "microphone_paused": bool(self._main is not None and self._main.pausado.is_set()),
            "speaking": bool(getattr(sys.modules.get("voz"), "falando", None) and sys.modules["voz"].falando.is_set()),
            "awaiting_reply": awaiting_reply,
            "spotify_track": str(midia_atual.get("title") or ""),
            "spotify_artist": str(midia_atual.get("artist") or ""),
            "spotify_playing": bool(midia_atual.get("playing")),
            "media_title": str(midia_atual.get("title") or ""),
            "media_artist": str(midia_atual.get("artist") or ""),
            "media_album": str(midia_atual.get("album") or ""),
            "media_cover": str(midia_atual.get("cover_data_url") or ""),
            "media_app": str(midia_atual.get("app") or ""),
            "media_session": midia_atual or None,
            "microphone_state": self._voice_state,
            "microphone_error": self._microphone_error,
            "microphone_capturing": bool(self._ouvido is not None and self._ouvido.capturando.is_set()),
            "microphone_level": int(getattr(self._ouvido, "nivel_atual", 0)) if self._ouvido else 0,
            "microphone_threshold": int(getattr(self._ouvido, "limiar", 0)) if self._ouvido else 0,
            "microphone_device": self._microphone_preference["name"] if self._microphone_preference else "Padrão do sistema",
            "microphone_device_available": self._microphone_device_index != -1,
            "voice_mode": str(getattr(config, "VOZ_MODO", "auto") or "auto"),
            "voice_live_active": voice_live_active,
            "barge_in_livre": bool(getattr(config, "VOZ_BARGE_IN_LIVRE", True)),
            "active_tasks_count": active_tasks_count,
            "active_control": active_control,
            "mobile_connection": mobile_conn,
            "autostart_installed": autostart,
            "fullscreen_active": fullscreen,
            "shutdown_requested": self._shutdown_requested,
            "admin_elevated": getattr(self._security, "eh_admin", lambda: False)(),
            "admin_mode": getattr(self._security, "modo_admin_ativo", lambda o: False)("desktop"),
            "error": self._error,
            "palco": palco_atual,
            "session_desbloqueada": bool(sessao.estado()["desbloqueada"]),
        }

    def fechar_palco(self) -> dict:
        """Fecha o palco da interface e limpa o estado compartilhado."""
        import palco
        with self._autorizar_operacao("palco.fechar"):
            return palco.fechar()

    def _notify(self, text: str) -> None:
        try:
            full_text = str(self._security.redigir(str(text)))
        except Exception:
            try:
                import personalidade
                rotulo = personalidade.nome_exibicao_ativo()
            except Exception:
                rotulo = "Assistente"
            full_text = f"Notificação de {rotulo}."
        self._emit_event({"type": "notification", "message": full_text[:1000]})
        try:
            import personalidade
            rotulo = personalidade.nome_exibicao_ativo()
        except Exception:
            rotulo = "Assistente"
        self.publish_notice(
            source="pc",
            title=rotulo,
            message=full_text[:320],
            severity="info",
            ttl_ms=7000,
        )
        self._agendar_fala(full_text[:4000], notificacao=True)

    def _safe_redact(self, text: str) -> str:
        sec = getattr(self, "_security", None)
        if sec is not None and callable(getattr(sec, "redigir", None)):
            try:
                return str(sec.redigir(str(text)))
            except Exception:
                pass
        return str(text)

    def publish_notice(
        self,
        *,
        source: str,
        title: str,
        message: str = "",
        severity: str = "info",
        clear_key: str | None = None,
        clear: bool = False,
        action: dict | None = None,
        ttl_ms: int | None = 7000,
        deduplicate: bool = False,
    ) -> dict | None:
        bus = getattr(self, "_event_bus", None)
        if bus is None:
            return None
        lock = getattr(self, "_notices_lock", None)
        keys = getattr(self, "_active_notice_keys", None)
        key_str = str(clear_key or "").strip()[:80]
        if clear:
            if not key_str:
                return None
            if keys is not None and lock is not None:
                with lock:
                    if key_str not in keys:
                        return None
                    keys.discard(key_str)
            payload = {"clear": True, "clear_key": key_str, "ts": time.time()}
            bus.publish("island:notices", payload)
            return payload

        if key_str and keys is not None and lock is not None:
            with lock:
                if deduplicate and key_str in keys:
                    return None
                keys.add(key_str)

        sev = str(severity or "info").strip().lower()
        if sev not in {"info", "warn", "error", "success"}:
            sev = "info"
        payload: dict = {
            "id": f"notice_{uuid.uuid4().hex[:10]}",
            "source": str(source or "pc").strip()[:24],
            "title": self._safe_redact(str(title or "Aviso")).strip()[:80],
            "message": self._safe_redact(str(message or "")).strip()[:320],
            "severity": sev,
            "ttl_ms": None if ttl_ms is None else max(1500, min(30000, int(ttl_ms))),
            "ts": time.time(),
            "clear": False,
        }
        if key_str:
            payload["clear_key"] = key_str
        if isinstance(action, dict) and action.get("label") and action.get("kind"):
            payload["action"] = {
                "label": str(action["label"]).strip()[:32],
                "kind": str(action["kind"]).strip()[:32],
                "command": str(action.get("command") or "").strip()[:200],
            }
        bus.publish("island:notices", payload)
        return payload

    def publish_mobile_notice(self, device_id: str | None, payload: dict) -> dict | None:
        if not isinstance(payload, dict):
            return None
        priority = str(payload.get("priority") or "normal").strip().lower()
        sev = "warn" if priority == "high" else "info"
        ttl_ms = int(payload.get("ttlMs") or 5500)
        rotulo_device = str(payload.get("title") or device_id or "Celular").strip()[:80]
        return self.publish_notice(
            source="mobile",
            title=rotulo_device,
            message=str(payload.get("subtitle") or payload.get("mode") or "Notificação mobile"),
            severity=sev,
            ttl_ms=ttl_ms,
        )

    def _coletar_live_activity(self, agora_wall: float | None = None) -> dict:
        ka = getattr(self, "_keep_awake", None)
        keep_awake = bool(ka.active) if ka is not None else False
        now_wall = time.time() if agora_wall is None else float(agora_wall)
        timers: list[dict] = []
        try:
            import memoria
            pendentes = memoria.lembretes_pendentes()
            for idx, item in enumerate(pendentes or []):
                if not isinstance(item, (tuple, list)) or len(item) < 2:
                    continue
                due_ts = float(item[0])
                label = str(item[1] or "").strip()
                if due_ts < (now_wall - 60.0) or due_ts > (now_wall + 86400.0):
                    continue
                rem = max(0, int(round(due_ts - now_wall)))
                timers.append({
                    "id": f"rem_{int(due_ts)}_{idx}",
                    "label": self._safe_redact(label)[:80] or "Lembrete",
                    "due_ts": due_ts,
                    "remaining_s": rem,
                })
                if len(timers) >= 5:
                    break
        except Exception:
            timers = []
        return {"keep_awake": keep_awake, "timers": timers}

    def _publish_live_activity(self, *, force: bool = False, agora_wall: float | None = None) -> dict:
        data = self._coletar_live_activity(agora_wall=agora_wall)
        sig = (
            bool(data["keep_awake"]),
            tuple((round(t["due_ts"], 2), t["label"]) for t in data["timers"]),
        )
        bus = getattr(self, "_event_bus", None)
        if bus is not None and (force or sig != getattr(self, "_last_live_activity_sig", None)):
            self._last_live_activity_sig = sig
            bus.publish("island:live_activity", data)
        return data

    def set_keep_awake(self, enabled: bool) -> dict:
        with self._autorizar_operacao("sistema.keep_awake", args_meta={"enabled": bool(enabled)}):
            ka = getattr(self, "_keep_awake", None)
            if ka is None:
                import keep_awake
                ka = keep_awake.KeepAwakeController()
                self._keep_awake = ka
            active = bool(ka.set_enabled(bool(enabled)))
            self._publish_live_activity(force=True)
            return {"ok": True, "keep_awake": active}

    def _verificar_transicao_mobile_bridge(self, mobile_conn: dict | None) -> None:
        if not isinstance(mobile_conn, dict):
            return
        configured = bool(mobile_conn.get("configured"))
        connected = bool(mobile_conn.get("connected"))
        if not configured:
            self._last_mobile_connected = None
            return
        prev = getattr(self, "_last_mobile_connected", None)
        self._last_mobile_connected = connected
        if prev is True and not connected:
            self.publish_notice(
                source="bridge",
                title="Ponte Mobile desconectada",
                message="O celular pareado perdeu a conexão com a ponte local.",
                severity="warn",
                clear_key="mobile_bridge_disconnected",
                deduplicate=True,
                ttl_ms=None,
            )
        elif connected and prev is False:
            self.publish_notice(
                source="bridge",
                title="",
                clear_key="mobile_bridge_disconnected",
                clear=True,
            )

    def _ler_item_shelf(self, raw_path: str) -> dict:
        if not isinstance(raw_path, str) or not raw_path.strip() or "\x00" in raw_path:
            raise ValueError("Caminho de arquivo inválido.")
        raw_str = raw_path.strip()
        candidate = Path(raw_str)
        if raw_str.startswith("\\\\") or ".." in candidate.parts:
            raise ValueError("Travessia de caminho não permitida.")
        if candidate.is_symlink():
            raise ValueError("Links simbólicos não são permitidos na Shelf.")
        try:
            resolved = candidate.resolve(strict=True)
        except OSError as exc:
            raise ValueError("Arquivo não encontrado na Shelf.") from exc
        if not resolved.is_file():
            raise ValueError("Apenas arquivos regulares são aceitos na Shelf.")
        import ferramentas
        import tempfile
        temp_root = Path(tempfile.gettempdir()).resolve()
        in_temp = resolved == temp_root or temp_root in resolved.parents
        if not in_temp and ferramentas._protegido(resolved):
            raise PermissionError("Caminho protegido não permitido na Shelf.")
        if not in_temp and not ferramentas._pasta_ok(resolved):
            raise PermissionError("Arquivo fora das pastas autorizadas para a Shelf.")

        size_bytes = int(resolved.stat().st_size)
        ext = resolved.suffix.lower()
        image_exts = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".ico"}
        if ext in image_exts:
            return {
                "name": resolved.name,
                "path": str(resolved),
                "size_bytes": size_bytes,
                "kind": "image",
                "preview": f"[Imagem: {resolved.name} ({size_bytes} bytes)]",
                "truncated": False,
            }

        max_bytes = 65536
        with resolved.open("rb") as fh:
            raw_bytes = fh.read(max_bytes + 1)
        truncated = len(raw_bytes) > max_bytes or size_bytes > max_bytes
        chunk = raw_bytes[:max_bytes]
        if b"\x00" in chunk[:8192]:
            return {
                "name": resolved.name,
                "path": str(resolved),
                "size_bytes": size_bytes,
                "kind": "binary",
                "preview": f"[Arquivo binário: {resolved.name} ({size_bytes} bytes)]",
                "truncated": False,
            }

        text: str | None
        try:
            text = chunk.decode("utf-8")
        except UnicodeDecodeError:
            text = None
            if len(chunk) >= max_bytes:
                for trim in (1, 2, 3):
                    try:
                        text = chunk[:-trim].decode("utf-8")
                        break
                    except UnicodeDecodeError:
                        continue
            if text is None:
                if any(b < 9 or (13 < b < 32) for b in chunk[:512]):
                    text = None
                else:
                    text = chunk.decode("latin-1")

        if text is None:
            return {
                "name": resolved.name,
                "path": str(resolved),
                "size_bytes": size_bytes,
                "kind": "binary",
                "preview": f"[Arquivo binário: {resolved.name} ({size_bytes} bytes)]",
                "truncated": False,
            }

        redacted = self._safe_redact(text)
        return {
            "name": resolved.name,
            "path": str(resolved),
            "size_bytes": size_bytes,
            "kind": "text",
            "preview": redacted,
            "truncated": truncated,
        }

    def processar_shelf_drop(self, action: str, paths: list[str]) -> dict:
        acao = str(action or "").strip().lower()
        if acao not in {"analyze", "obsidian", "mobile"}:
            raise ValueError("Ação de shelf inválida.")
        if not isinstance(paths, list) or not paths or len(paths) > 5:
            raise ValueError("Envie entre 1 e 5 arquivos para a Shelf.")

        sec = self._obter_seguranca()
        cls_shelf = sec.Classificacao(
            sec.MEDIO,
            f"shelf.{acao}",
            True,
            resumo=f"processar {len(paths)} arquivo(s) na Shelf ({acao})",
        )
        confirmar = (
            getattr(self, "_confirmar", None)
            if (hasattr(self, "_events") or "_confirmar" in getattr(self, "__dict__", {}))
            else None
        )
        with sec.autorizar_escopo(
            cls_shelf,
            f"island.shelf.{acao}",
            args={"action": acao, "count": len(paths)},
            confirmar=confirmar,
            origem="desktop",
        ):
            itens = [self._ler_item_shelf(p) for p in paths]
            nomes = ", ".join(item["name"] for item in itens)
            bus = getattr(self, "_event_bus", None)

            if acao == "analyze":
                blocos = []
                orcamento = max(400, (3600 // max(1, len(itens))))
                for item in itens:
                    cab = f"Arquivo: {item['name']} ({item['size_bytes']} bytes)"
                    if item["truncated"]:
                        cab += " [truncado a 64 KB]"
                    trecho = item["preview"][:orcamento]
                    blocos.append(f"{cab}\n{trecho}")
                prompt = (
                    f"Analise os arquivos recebidos na Ilha ({nomes}):\n\n"
                    + "\n\n---\n\n".join(blocos)
                )[:4000]
                submit_res = self.submit_command(prompt)
                res = {
                    "ok": True,
                    "action": "analyze",
                    "count": len(itens),
                    "names": [i["name"] for i in itens],
                    "message": f"Analisando {nomes}...",
                    "queued": submit_res.get("queued", True) if isinstance(submit_res, dict) else True,
                }
                if bus is not None:
                    bus.publish("island:shelf_drop", res)
                return res

            if acao == "obsidian":
                import datetime
                import obsidian
                if not obsidian.ativo():
                    res = {
                        "ok": False,
                        "action": "obsidian",
                        "count": len(itens),
                        "names": [i["name"] for i in itens],
                        "error": "Cofre Obsidian não está ativo ou configurado.",
                    }
                    if bus is not None:
                        bus.publish("island:shelf_drop", res)
                    return res
                agora = datetime.datetime.now()
                nota = f"Inbox/Shelf {agora:%Y-%m-%d %H%M%S_%f}"
                partes = [f"# Captura da Ilha ({agora:%d/%m/%Y %H:%M})", ""]
                for item in itens:
                    partes.append(f"## {item['name']} ({item['kind']}, {item['size_bytes']} bytes)")
                    if item["truncated"]:
                        partes.append("_Conteúdo truncado para 64 KB._")
                    partes.append("")
                    if item["kind"] == "text":
                        partes.append("```")
                        partes.append(item["preview"][:16000])
                        partes.append("```")
                    else:
                        partes.append(item["preview"])
                    partes.append("")
                criado = obsidian.criar(nota, "\n".join(partes), sources=[i["name"] for i in itens])
                res = {
                    "ok": True,
                    "action": "obsidian",
                    "count": len(itens),
                    "names": [i["name"] for i in itens],
                    "note_path": str(criado),
                    "message": f"Salvo no cofre Obsidian: {nota}",
                }
                if bus is not None:
                    bus.publish("island:shelf_drop", res)
                return res

            # acao == "mobile": nunca aciona IA remota no desktop nem delega para IA mobile; apenas envia nota via ponte.
            import mobile_bridge
            partes_nota = [f"Shelf Desktop ({nomes}):"]
            for item in itens:
                trecho = item["preview"][:700]
                partes_nota.append(f"- {item['name']}: {trecho}")
            note_text = self._safe_redact("\n".join(partes_nota))[:2000]
            try:
                mobile_bridge.get_bridge().enqueue_and_wait(
                    "NOTE",
                    {"text": note_text, "source": "desktop_shelf"},
                    timeout_s=4.0,
                )
                res = {
                    "ok": True,
                    "action": "mobile",
                    "count": len(itens),
                    "names": [i["name"] for i in itens],
                    "message": f"Nota enviada ao Galaxy A34 ({nomes}).",
                }
            except mobile_bridge.MobileBridgeError as exc:
                friendly = "Galaxy A34 offline ou desconectado."
                if getattr(exc, "error_code", "") not in {"device_offline", "disconnected", "timeout"}:
                    friendly = exc.message or friendly
                res = {
                    "ok": False,
                    "action": "mobile",
                    "count": len(itens),
                    "names": [i["name"] for i in itens],
                    "error": friendly,
                }
            if bus is not None:
                bus.publish("island:shelf_drop", res)
            return res

    def _island_monitor_tick(self, agora: float | None = None) -> None:
        now = time.monotonic() if agora is None else float(agora)
        if self._event_bus.subscriber_count() == 0:
            return
        try:
            import palco
            for ev in palco.eventos():
                self._emit_event(ev, legacy=False)
        except Exception:
            pass

        with self._island_visibility_lock:
            visible = self._island_visible
            expanded = self._island_expanded
            main_visible = self._main_visible

        try:
            fullscreen = _janela_tela_cheia_ativa(own_pids=self._snapshot_own_pids())
        except Exception:
            fullscreen = False

        if self._last_fullscreen_state != fullscreen:
            self._last_fullscreen_state = fullscreen
            state_name = self._lifecycle_state_name(fullscreen, visible, expanded)
            self._event_bus.publish(
                "island:lifecycle",
                {
                    "state": state_name,
                    "fullscreen": fullscreen,
                    "visible": visible,
                    "expanded": expanded,
                    "main_visible": main_visible,
                    "reason": "fullscreen_change",
                },
            )

        telemetry_active = bool((main_visible or visible) and not fullscreen)
        emit_telemetry = telemetry_active and ((now - self._last_telemetry_push_ts) >= 1.0)
        snap = self.get_snapshot(include_telemetry=emit_telemetry)
        if emit_telemetry:
            self._last_telemetry_push_ts = now
        elif self._last_status_pushed:
            for k in ("cpu_percent", "ram_percent", "disk_percent"):
                if k in self._last_status_pushed and k not in snap:
                    snap[k] = self._last_status_pushed[k]

        if snap != self._last_status_pushed:
            self._last_status_pushed = dict(snap)
            self._event_bus.publish("system_status", snap)

        ka = getattr(self, "_keep_awake", None)
        badges = {
            "mic_muted": bool(snap.get("microphone_paused")),
            "mic_capturing": bool(snap.get("microphone_capturing")),
            "mic_level": int(snap.get("microphone_level") or 0),
            "mic_threshold": int(snap.get("microphone_threshold") or 0),
            "speaking": bool(snap.get("speaking")),
            "fullscreen": fullscreen,
            "telemetry_active": telemetry_active,
            "keep_awake": bool(ka.active) if ka is not None else False,
        }
        if emit_telemetry:
            badges["cpu_percent"] = snap.get("cpu_percent")
            badges["ram_percent"] = snap.get("ram_percent")
            badges["disk_percent"] = snap.get("disk_percent")
        elif self._last_badges_pushed:
            for k in ("cpu_percent", "ram_percent", "disk_percent"):
                if k in self._last_badges_pushed:
                    badges[k] = self._last_badges_pushed[k]

        if badges != self._last_badges_pushed:
            self._last_badges_pushed = dict(badges)
            self._event_bus.publish("island:system_badges", badges)

        self._publish_live_activity()
        self._verificar_transicao_mobile_bridge(snap.get("mobile_connection"))

        media_playing = bool(snap.get("media_session") and snap["media_session"].get("playing"))
        if media_playing and visible and not fullscreen:
            try:
                import audio_apps
                pico = float(audio_apps.obter_pico_saida_wasapi())
            except Exception:
                pico = 0.0
            self._on_media_update(snap.get("media_session") or {}, audio_level=pico)

    def _on_media_update(self, media: dict, *, audio_level: float = 0.0) -> None:
        bus = getattr(self, "_event_bus", None)
        if bus is None or not isinstance(media, dict):
            return
        title = str(media.get("title") or "").strip()
        payload = {
            "active": bool(title),
            "playing": bool(media.get("playing")),
            "title": title,
            "artist": str(media.get("artist") or "").strip(),
            "album": str(media.get("album") or "").strip(),
            "app": str(media.get("app") or "").strip(),
            "cover_data_url": str(media.get("cover_data_url") or ""),
            "audio_level": round(max(0.0, min(1.0, float(audio_level or 0.0))), 3),
        }
        if payload != getattr(self, "_last_media_live", None):
            self._last_media_live = dict(payload)
            bus.publish("island:media_live", payload)

    def audio_mixer_status(self) -> dict:
        import audio_apps
        mestre = audio_apps.obter_volume_mestre()
        apps_res = audio_apps.listar_volumes_apps_dados()
        mic_muted = bool(self._main is not None and self._main.pausado.is_set())
        return {
            "ok": bool(mestre.get("ok") or apps_res.get("ok")),
            "master_volume": int(mestre.get("volume", 50)),
            "master_muted": bool(mestre.get("muted", False)),
            "mic_muted": mic_muted,
            "apps": list(apps_res.get("apps") or []),
        }

    def audio_mixer_set(self, payload: dict) -> dict:
        import audio_apps
        if not isinstance(payload, dict):
            raise ValueError("Payload do mixer inválido.")
        target = str(payload.get("target") or "").strip()
        if not target or len(target) > 120:
            raise ValueError("Alvo de áudio inválido.")
        volume = payload.get("volume")
        muted = payload.get("muted")
        if volume is not None and (type(volume) is not int or not 0 <= volume <= 100):
            raise ValueError("Volume deve estar entre 0 e 100.")
        if muted is not None and type(muted) is not bool:
            raise ValueError("Estado de mudo inválido.")
        if volume is None and muted is None:
            raise ValueError("Informe volume ou muted.")

        with self._autorizar_operacao(
            "audio.mixer",
            args_meta={"target": target},
            derivar=frozenset({"microphone.pause"}),
        ):
            if target == "master":
                if volume is not None:
                    audio_apps.definir_volume_mestre(volume)
                if muted is not None:
                    audio_apps.definir_mudo_mestre(muted)
            elif target == "mic":
                if muted is not None:
                    self.set_microphone_paused(muted)
            else:
                if volume is not None:
                    audio_apps.controlar_volume_app(target, nivel=volume, acao="definir")
                if muted is not None:
                    audio_apps.controlar_volume_app(target, acao=("mutar" if muted else "desmutar"))
            return self.audio_mixer_status()

    def media_control(self, action: str) -> dict:
        acao = str(action or "").strip().lower()
        mapa_acoes = {"play_pause": "pausar", "next": "proxima", "previous": "anterior"}
        if acao not in mapa_acoes:
            raise ValueError("Ação de mídia inválida.")
        import ferramentas
        ferramentas.executar("controlar_midia", {"acao": mapa_acoes[acao]}, self._confirmar, "desktop")
        return {"ok": True, "action": acao}

    def media_lyrics(self) -> dict:
        import letras_lrclib
        import midia_windows
        atual = midia_windows.estado_atual() or {}
        return letras_lrclib.buscar_letra(
            str(atual.get("title") or ""),
            str(atual.get("artist") or ""),
            str(atual.get("album") or ""),
        )

    def get_skills_graph(self) -> dict:
        cached = getattr(self, "_skills_graph_cache", None)
        if cached is not None:
            return cached
        import habilidades_grafo
        graph = habilidades_grafo.build_skills_graph()
        self._skills_graph_cache = graph
        return graph

    def _island_monitor_loop(self) -> None:
        while not self._stop.wait(0.5):
            try:
                self._island_monitor_tick()
            except Exception:
                pass

    def poll_events(self) -> list[dict]:
        events = []
        while True:
            try:
                events.append(self._events.get_nowait())
            except queue.Empty:
                break
        try:
            import palco
            events.extend(palco.eventos())
        except Exception:
            pass
        return events

    def answer_confirmation(
        self,
        request_id: str,
        approved: bool,
        pin: str | None = None,
        operation_digest: str | None = None,
    ) -> bool:
        if not isinstance(request_id, str) or type(approved) is not bool:
            return False
        if pin is not None and not isinstance(pin, str):
            return False
        if operation_digest is not None and not isinstance(operation_digest, str):
            return False
        if not hasattr(self, "_pending_lock"):
            self._pending_lock = threading.Lock()
        if not hasattr(self, "_pending"):
            self._pending = {}
        with self._pending_lock:
            pending = self._pending.get(request_id)
            if pending is None or pending.get("expired") or pending.get("consumed") or pending["event"].is_set():
                return False
            expected_digest = str(pending.get("operation_digest") or "")
            if expected_digest:
                if approved is True:
                    if not operation_digest or not hmac.compare_digest(operation_digest, expected_digest):
                        return False
                elif operation_digest is not None and not hmac.compare_digest(operation_digest, expected_digest):
                    return False
            pending["consumed"] = True
            pending["approved"] = approved
            pending["pin"] = pin if approved else None
            pending["event"].set()
            return True

    def _confirmar(self, message: str, pedido: dict):
        request_id = uuid.uuid4().hex
        risk = str(pedido.get("risco", "")).upper()
        desbloqueada = sessao.estado()["desbloqueada"]
        requires_pin = (risk == "CRITICO" or bool(pedido.get("exige_pin"))) or (not desbloqueada and risk == "CRITICO")
        if not desbloqueada and bool(pedido.get("exige_pin")):
            requires_pin = True
        op_digest = str(pedido.get("operation_digest") or "")
        session_epoch = str(pedido.get("session_epoch") or sessao.epoch_atual() or "")
        pending = {
            "event": threading.Event(),
            "approved": False,
            "pin": None,
            "expired": False,
            "consumed": False,
            "pedido": pedido,
            "requires_pin": requires_pin,
            "operation_digest": op_digest,
            "session_epoch": session_epoch,
        }
        if not hasattr(self, "_pending_lock"):
            self._pending_lock = threading.Lock()
        if not hasattr(self, "_pending"):
            self._pending = {}
        with self._pending_lock:
            self._pending[request_id] = pending
        ev = {
            "type": "confirmation_request",
            "request_id": request_id,
            "message": str(message)[:1000],
            "risk": risk,
            "requires_pin": requires_pin,
        }
        if op_digest:
            ev["operation_digest"] = op_digest
        self._emit_event(ev)
        sec_mod = self._security if self._security is not None else importlib.import_module("seguranca")
        try:
            timeout = max(0.0, float(sec_mod.timeout("confirmacao_teclado")))
        except Exception:
            timeout = 20.0
        answered = pending["event"].wait(timeout)
        with self._pending_lock:
            if not answered:
                pending["expired"] = True
                pending["consumed"] = True
            self._pending.pop(request_id, None)
            approved = pending["approved"] if answered else False
            pin = pending["pin"]
            pending["pin"] = None
        try:
            if not answered or not approved:
                return False if answered else None
            if session_epoch:
                if not sessao.esta_desbloqueada():
                    return False
                if hasattr(sessao, "epoch_atual") and sessao.epoch_atual() != session_epoch:
                    return False
            if requires_pin:
                try:
                    if hasattr(sec_mod, "verificar_pin_com_lockout"):
                        valid, pin_reason = sec_mod.verificar_pin_com_lockout(pin, ARQUIVO_SESSAO)
                    else:
                        valid = bool(pin) and bool(sec_mod.pin_valido(pin))
                        pin_reason = "ok" if valid else "pin_invalid_or_missing"
                except Exception:
                    valid = False
                    pin_reason = "pin_invalid_or_missing"
                if not valid:
                    try:
                        sec_mod.log_seg(
                            pedido.get("origem", "desktop"),
                            pedido.get("acao", ""),
                            risk,
                            "DENY",
                            pin_reason,
                        )
                    except Exception:
                        pass
                    return False
            return True
        finally:
            pin = None

    _DEDUP_NOTIFICACAO_S = 2.0

    @staticmethod
    def _normalizar_fala(texto: str) -> str:
        return " ".join(str(texto).split()).strip()

    def _parada_ativa(self) -> bool:
        parada = getattr(self._security, "parada", None)
        return bool(parada is not None and callable(getattr(parada, "is_set", None)) and parada.is_set())

    def _voz_habilitada(self, *, notificacao: bool = False) -> bool:
        if not self.start_voice or not self._started:
            return False
        if self._stop.is_set() or self._shutdown_requested or self._parada_ativa():
            return False
        if not bool(getattr(config, "VOZ_ATIVO", True)):
            return False
        voz_conf = str(getattr(config, "VOZ", "pt-BR-AntonioNeural") or "").strip().lower()
        if voz_conf in {"off", "desligada", "desligado", "none", "false", "0"}:
            return False
        voz_mod = sys.modules.get("voz")
        pref_fn = getattr(voz_mod, "preferencias", None)
        if callable(pref_fn):
            try:
                prefs = pref_fn() or {}
                if isinstance(prefs, dict):
                    if prefs.get("ativa") is False or prefs.get("ativo") is False:
                        return False
                    if notificacao and prefs.get("notificacoes") is False:
                        return False
            except Exception:
                pass
        if notificacao:
            if not bool(getattr(config, "VOZ_NOTIFICACOES", True)):
                return False
            pausado = getattr(self._main, "pausado", None)
            if pausado is not None and callable(getattr(pausado, "is_set", None)) and pausado.is_set():
                return False
        return True

    def _on_emergency_stop(self) -> None:
        self._cancelar_falas(parar_voz=True)
        try:
            import voz_live
            voz_live.parar_sessao_live_ativa()
        except Exception:
            pass
        try:
            import tarefas_longas
            tarefas_longas.cancelar_todas()
        except Exception:
            pass

    def _registrar_barge_in_voz(self, voz_mod) -> None:
        registrar = getattr(voz_mod, "registrar_gancho_parada", None)
        if not callable(registrar):
            return
        if self._voz_barge_in_hook is None:
            self._voz_barge_in_hook = lambda: self._cancelar_falas(parar_voz=False)
        registrar(self._voz_barge_in_hook)

    def _remover_barge_in_voz(self, voz_mod) -> None:
        remover = getattr(voz_mod, "remover_gancho_parada", None)
        if callable(remover) and self._voz_barge_in_hook is not None:
            remover(self._voz_barge_in_hook)
        self._voz_barge_in_hook = None

    def _cancelar_falas(self, *, parar_voz: bool = False) -> None:
        with self._speech_lock:
            while True:
                try:
                    self._speech_queue.get_nowait()
                except queue.Empty:
                    break
            self._pending_notifications.clear()
            self._recent_notifications.clear()
        if parar_voz:
            voz_mod = sys.modules.get("voz")
            parar = getattr(voz_mod, "parar_fala", None)
            if callable(parar):
                try:
                    parar()
                except Exception:
                    pass

    def _falar_resposta(self, texto: str) -> None:
        """Fala uma resposta ou aviso; roda em segundo plano para o painel não esperar o áudio."""
        try:
            import voz
            voz.falar(texto)
        except Exception as erro:
            try:
                self._security.log.warning(f"Voz da resposta/aviso falhou: {type(erro).__name__}")
            except Exception:
                self._registrar_falha("voz.falar", erro)

    def _speech_loop(self) -> None:
        while True:
            item = self._speech_queue.get()
            if item is None:
                return
            origem, texto = item
            notificacao = origem == "notificacao"
            chave = self._normalizar_fala(texto) if notificacao else None
            if notificacao and chave:
                with self._speech_lock:
                    self._pending_notifications.discard(chave)
            if not self._voz_habilitada(notificacao=notificacao):
                continue
            if notificacao and chave:
                with self._speech_lock:
                    self._speaking_notification = chave
            try:
                self._falar_resposta(texto)
            finally:
                main_mod = getattr(self, "_main", None)
                if not notificacao and main_mod is not None:
                    estender = getattr(main_mod, "estender_janela_seguimento", None)
                    if callable(estender):
                        try:
                            estender(texto)
                        except Exception:
                            pass
                if notificacao:
                    with self._speech_lock:
                        self._speaking_notification = None

    def _agendar_fala(self, texto, *, notificacao: bool = False) -> None:
        """Só fala texto de verdade (confirmações devolvem True/False/None)."""
        if not isinstance(texto, str) or not texto.strip():
            return
        if not self._voz_habilitada(notificacao=notificacao):
            return
        chave = self._normalizar_fala(texto)
        if not chave:
            return
        with self._speech_lock:
            if not self._voz_habilitada(notificacao=notificacao):
                return
            if notificacao:
                agora = time.monotonic()
                expiradas = [k for k, ts in self._recent_notifications.items()
                             if agora - ts > self._DEDUP_NOTIFICACAO_S]
                for k in expiradas:
                    self._recent_notifications.pop(k, None)
                if chave == self._speaking_notification or chave in self._pending_notifications:
                    return
                ultimo = self._recent_notifications.get(chave)
                if ultimo is not None and (agora - ultimo) < self._DEDUP_NOTIFICACAO_S:
                    return
                self._recent_notifications[chave] = agora
                self._pending_notifications.add(chave)
            if self._speech_thread is None or not self._speech_thread.is_alive():
                self._speech_thread = threading.Thread(
                    target=self._speech_loop, name="ultron-desktop-fala", daemon=True)
                self._speech_thread.start()
            self._speech_queue.put(("notificacao" if notificacao else "resposta", texto))

    def _perfil_ativo_id(self) -> str:
        try:
            import personalidade
            if callable(getattr(personalidade, "perfil_ativo_id", None)):
                return str(personalidade.perfil_ativo_id() or "ultron")
            return str((personalidade.carregar() or {}).get("perfil") or "ultron")
        except Exception:
            return "ultron"

    def _publish_ai_stream(
        self,
        operation_id: str,
        phase: str,
        *,
        delta: str = "",
        text: str = "",
        route: str = "cloud",
        core_state: str = "streaming",
    ) -> None:
        bus = getattr(self, "_event_bus", None)
        if bus is None:
            return
        norm_route = "fast_path" if str(route or "").strip().lower() == "fast_path" else "cloud"
        bus.publish(
            "island:ai_stream",
            {
                "operation_id": str(operation_id or ""),
                "phase": str(phase or "delta"),
                "delta": str(delta or "")[:1000],
                "text": str(text or "")[:2000],
                "core_state": str(core_state or "streaming"),
                "route": norm_route,
                "badge": "LOCAL // FAST-PATH" if norm_route == "fast_path" else "",
                "profile": self._perfil_ativo_id(),
            },
        )

    def _command_loop(self) -> None:
        while True:
            item = self._commands.get()
            if item is None:
                return
            operation_id, tipo, valor = item
            workflow_id = valor if tipo == "fluxo" else None
            falou_no_stream = False
            route_used = "cloud"
            if self._stop.is_set():
                try:
                    import personalidade
                    nome = personalidade.nome_exibicao_ativo()
                except Exception:
                    nome = "Desktop"
                response = f"Comando cancelado pelo encerramento de {nome}."
            elif workflow_id is not None:
                try:
                    response = self._executar_fluxo_direto(workflow_id)
                except Exception:
                    self._error = "Falha ao executar um fluxo do Desktop."
                    try:
                        self._security.log.error(self._error)
                    except Exception:
                        pass
                    response = self._error
            elif callable(getattr(self._cerebro, "processar_stream", None)):
                self._publish_ai_stream(operation_id, "start", route="cloud", core_state="thinking")
                try:
                    frases, finalizar = self._cerebro.processar_stream(valor, self._confirmar, "desktop")
                    route_used = str(getattr(frases, "route", "cloud") or "cloud")
                    stream_self = self

                    class _StreamPartes:
                        def __init__(self, origem, rota):
                            self._origem = origem
                            self._rota = rota
                            self.emitidas = 0
                            self.acumulado = ""

                        @property
                        def registro(self):
                            return getattr(self._origem, "registro", "neutro")

                        def __iter__(self):
                            for trecho in self._origem:
                                if stream_self._stop.is_set():
                                    break
                                pedaco = str(trecho or "")
                                if pedaco.strip():
                                    self.emitidas += 1
                                    self.acumulado = (self.acumulado + " " + pedaco.strip()).strip() if self.acumulado else pedaco.strip()
                                    stream_self._publish_ai_stream(
                                        operation_id,
                                        "delta",
                                        delta=pedaco,
                                        text=self.acumulado,
                                        route=self._rota,
                                        core_state="streaming",
                                    )
                                yield trecho

                    stream_wrapper = _StreamPartes(frases, route_used)
                    voz_ativa = self._voz_habilitada(notificacao=False)
                    if voz_ativa:
                        try:
                            import voz
                            voz.falar_partes(stream_wrapper, eco=0.2)
                        except Exception as erro_voz:
                            try:
                                self._security.log.warning(f"Voz em streaming falhou: {type(erro_voz).__name__}")
                            except Exception:
                                self._registrar_falha("voz.falar_partes", erro_voz)
                    else:
                        for _ in stream_wrapper:
                            pass
                    response = finalizar()
                    falou_no_stream = voz_ativa and stream_wrapper.emitidas > 0 and not getattr(frases, "resposta_pos_stream", False)
                    self._publish_ai_stream(
                        operation_id,
                        "done",
                        text=str(response or ""),
                        route=route_used,
                        core_state="idle",
                    )
                except Exception:
                    self._error = "Falha ao processar um comando do Desktop."
                    try:
                        self._security.log.error(self._error)
                    except Exception:
                        pass
                    response = self._error
                    self._publish_ai_stream(operation_id, "error", text=response, route="cloud", core_state="error")
            else:
                self._publish_ai_stream(operation_id, "start", route="cloud", core_state="thinking")
                try:
                    response = self._cerebro.processar(valor, self._confirmar, "desktop")
                    self._publish_ai_stream(operation_id, "done", text=str(response or ""), route="cloud", core_state="idle")
                except Exception:
                    self._error = "Falha ao processar um comando do Desktop."
                    try:
                        self._security.log.error(self._error)
                    except Exception:
                        pass
                    response = self._error
                    self._publish_ai_stream(operation_id, "error", text=response, route="cloud", core_state="error")
            # O painel já mostrou os comandos digitados; registra o acionamento
            # do fluxo sem pedir ao modelo para interpretar seu identificador.
            texto_usuario = f"Executar fluxo: {workflow_id}" if workflow_id else valor
            self._registrar_conversa("user", texto_usuario, "texto", emitir=False)
            self._registrar_conversa("assistant", response, "texto", emitir=False)
            evento = {"type": "command_result", "operation_id": operation_id,
                      "response": response, "execution_route": route_used}
            if workflow_id is not None:
                evento["workflow_id"] = workflow_id
            self._emit_event(evento)
            if workflow_id is not None:
                with self._workflow_lock:
                    if self._workflow_pending.get(workflow_id) == operation_id:
                        self._workflow_pending.pop(workflow_id, None)
            main_mod = getattr(self, "_main", None)
            if main_mod is not None:
                estender = getattr(main_mod, "estender_janela_seguimento", None)
                if callable(estender):
                    try:
                        estender(response)
                    except Exception:
                        pass
            if not falou_no_stream:
                self._agendar_fala(response)

    # ---- Bloco 1: Arquivos, Downloads e Disco
    def obter_estado_bloco1(self) -> dict:
        import disco_ops
        import seguranca
        cfg = disco_ops.carregar_config_bloco1()
        status_monitores = self._vigilancia_disco.status() if self._vigilancia_disco else {"ativo": False}
        return {
            "config": cfg,
            "status_monitores": status_monitores,
            "admin_elevated": seguranca.eh_admin(),
            "admin_mode": seguranca.modo_admin_ativo("desktop"),
        }

    def atualizar_config_bloco1(self, dados: dict) -> dict:
        import disco_ops
        campos = sorted(str(k) for k in (dados or {}))[:20] if isinstance(dados, dict) else []
        with self._autorizar_operacao("bloco1.config", args_meta={"campos": campos}):
            nova_cfg = disco_ops.salvar_config_bloco1(dados)
            return {"sucesso": True, "config": nova_cfg}

    def executar_acao_bloco1(self, acao: str, params: dict | None = None) -> dict:
        import disco_ops
        import ferramentas
        import seguranca
        params = dict(params or {})
        acoes = {
            "organizar_pdf": lambda: disco_ops.organizar_pdf_downloads(params.get("pasta", "~/Downloads"), params.get("aplicar", True)),
            "extrair_instalador": lambda: disco_ops.extrair_e_limpar_instalador(params.get("arquivo", ""), params.get("destino", ""), params.get("apagar_origem", False)),
            "limpar_duplicados": lambda: disco_ops.limpar_duplicados(params.get("pasta", ""), params.get("executar", False)),
            "limpar_disco": lambda: disco_ops.limpar_disco(params.get("executar", True), params.get("incluir_docker", True), params.get("incluir_builds", True)),
            "converter_imagens": lambda: disco_ops.converter_imagens(params.get("alvo", ""), params.get("formato", "png"), params.get("apagar_original", False)),
            "arquivar_projetos": lambda: disco_ops.arquivar_projetos_antigos(params.get("pasta", ""), params.get("meses", 6), params.get("executar", False)),
            "backup_incremental": lambda: disco_ops.executar_backup_incremental(params.get("origem", ""), params.get("destino", "")),
            "arquivar_capturas": lambda: disco_ops.arquivar_capturas_desktop(params.get("dias", 7), params.get("executar", True)),
            "corrigir_permissoes": lambda: disco_ops.corrigir_permissoes_pasta(params.get("pasta", ""), params.get("remover_readonly", True), params.get("corrigir_acl", True)),
            "ejetar_usb": lambda: disco_ops.ejetar_usb_ocioso(params.get("unidade", ""), params.get("minutos_ocioso", 5)),
        }
        fn = acoes.get(acao)
        if not fn:
            return {"sucesso": False, "erro": f"Ação desconhecida: {acao}"}
        for chave_path in ("pasta", "arquivo", "destino", "alvo", "origem"):
            val = str(params.get(chave_path) or "").strip()
            if val and (ferramentas._protegido(val) or not ferramentas._pasta_ok(val)):
                return {"sucesso": False, "erro": "Caminho protegido ou fora das pastas permitidas."}
        unidade = str(params.get("unidade") or "").strip()
        if acao == "ejetar_usb" and unidade and unidade[0].upper() == "C":
            return {"sucesso": False, "erro": "Unidade do sistema protegida."}
        mapa_risco = {
            "organizar_pdf": (seguranca.MEDIO, "arquivo.organizar_pdf", True),
            "extrair_instalador": (seguranca.ALTO, "arquivo.extrair_instalador", False),
            "limpar_duplicados": (seguranca.ALTO if params.get("executar") else seguranca.BAIXO, "arquivo.limpar_duplicados", not bool(params.get("executar"))),
            "limpar_disco": (seguranca.ALTO if params.get("executar", True) else seguranca.BAIXO, "disco.limpar", not bool(params.get("executar", True))),
            "converter_imagens": (seguranca.MEDIO, "imagem.converter", True),
            "arquivar_projetos": (seguranca.ALTO if params.get("executar") else seguranca.BAIXO, "projeto.arquivar", not bool(params.get("executar"))),
            "backup_incremental": (seguranca.ALTO, "backup.executar", False),
            "arquivar_capturas": (seguranca.MEDIO if params.get("executar", True) else seguranca.BAIXO, "desktop.arquivar_capturas", not bool(params.get("executar", True))),
            "corrigir_permissoes": (seguranca.ALTO, "permissao.corrigir", False),
            "ejetar_usb": (seguranca.MEDIO, "usb.ejetar", False),
        }
        risco, op, allow = mapa_risco[acao]
        sec_bloco1 = self._obter_seguranca()
        cls = sec_bloco1.Classificacao(risco, op, allow, resumo=f"executar ação de disco '{acao}'")
        confirmar = (
            getattr(self, "_confirmar", None)
            if (hasattr(self, "_events") or "_confirmar" in getattr(self, "__dict__", {}))
            else None
        )
        try:
            with sec_bloco1.autorizar_escopo(cls, f"bloco1.{acao}", args=params, confirmar=confirmar, origem="desktop"):
                resultado = fn()
                return {"sucesso": True, "resultado": resultado}
        except sec_bloco1.AcaoNegadaError as exc:
            return {"sucesso": False, "erro": f"Ação bloqueada ou cancelada ({exc.motivo})."}
        except Exception as e:
            return {"sucesso": False, "erro": str(e)}

    # ---- Bloco 2: Processos, Memória e Hardware
    def obter_estado_bloco2(self) -> dict:
        import processos_ops
        import seguranca
        cfg = processos_ops.carregar_config_bloco2()
        status_monitores = self._vigilancia_processos.status() if self._vigilancia_processos else {"ativo": False}
        return {
            "config": cfg,
            "status_monitores": status_monitores,
            "admin_elevated": seguranca.eh_admin(),
            "admin_mode": seguranca.modo_admin_ativo("desktop"),
            "temperatura_cpu": processos_ops._obter_temperatura_cpu(),
            "plano_ativo": processos_ops._obter_plano_energia_ativo(),
        }

    def atualizar_config_bloco2(self, dados: dict) -> dict:
        import processos_ops
        campos = sorted(str(k) for k in (dados or {}))[:20] if isinstance(dados, dict) else []
        with self._autorizar_operacao("bloco2.config", args_meta={"campos": campos}):
            nova_cfg = processos_ops.salvar_config_bloco2(dados)
            return {"sucesso": True, "config": nova_cfg}

    def executar_acao_bloco2(self, acao: str, params: dict | None = None) -> dict:
        import processos_ops
        import seguranca
        params = dict(params or {})
        acoes = {
            "suspender_abas": lambda: processos_ops.suspender_abas_pesadas(params.get("limite_mb", 500), params.get("desuspender", False), params.get("simular", False)),
            "matar_travados": lambda: processos_ops.encerrar_processos_travados(params.get("matar", True)),
            "plano_energia": lambda: processos_ops.gerenciar_plano_energia(params.get("modo", "auto"), params.get("esquema", "")),
            "otimizar_cpu": lambda: processos_ops.otimizar_cpu_foco(params.get("em_reuniao_ou_jogo"), params.get("aplicar", True)),
            "proteger_temperatura": lambda: processos_ops.proteger_temperatura(params.get("limite_celsius", 82), params.get("simular", False)),
            "guardiao_startup": lambda: processos_ops.guardiao_startup(params.get("acao", "auditar"), params.get("item", "")),
            "otimizar_janela_ativa": lambda: processos_ops.otimizar_janela_ativa(params.get("aplicar", True)),
            "limpar_ram": lambda: processos_ops.limpar_ram_ociosa(params.get("agressivo", False)),
            "ajustar_display": lambda: processos_ops.ajustar_display(params.get("brilho"), params.get("temperatura_k"), params.get("taxa_hz"), params.get("modo", "auto")),
            "bluetooth_ocioso": lambda: processos_ops.desconectar_bluetooth_ocioso(params.get("minutos_ocioso", 5), params.get("executar", True)),
        }
        fn = acoes.get(acao)
        if not fn:
            return {"sucesso": False, "erro": f"Ação desconhecida: {acao}"}
        agressivo = bool(params.get("agressivo", False))
        startup_acao = str(params.get("acao") or "auditar").strip().lower()
        mapa_risco2 = {
            "suspender_abas": (seguranca.BAIXO if params.get("simular") else seguranca.MEDIO, "processo.suspender_abas", bool(params.get("simular"))),
            "matar_travados": (seguranca.ALTO if params.get("matar", True) else seguranca.BAIXO, "processo.encerrar_travados", not bool(params.get("matar", True))),
            "plano_energia": (seguranca.MEDIO, "energia.plano", True),
            "otimizar_cpu": (seguranca.BAIXO, "processo.otimizar_cpu", True),
            "proteger_temperatura": (seguranca.BAIXO if params.get("simular") else seguranca.MEDIO, "hardware.temperatura", bool(params.get("simular"))),
            "guardiao_startup": (seguranca.BAIXO if startup_acao == "auditar" else seguranca.ALTO, "sistema.startup", startup_acao == "auditar"),
            "otimizar_janela_ativa": (seguranca.BAIXO, "processo.prioridade", True),
            "limpar_ram": (seguranca.ALTO if agressivo else seguranca.BAIXO, "memoria.purgar", not agressivo),
            "ajustar_display": (seguranca.BAIXO, "display.ajustar", True),
            "bluetooth_ocioso": (seguranca.BAIXO if not params.get("executar", True) else seguranca.MEDIO, "bluetooth.desconectar", not bool(params.get("executar", True))),
        }
        risco, op, allow = mapa_risco2[acao]
        sec_bloco2 = self._obter_seguranca()
        cls = sec_bloco2.Classificacao(risco, op, allow, resumo=f"executar ação de sistema '{acao}'")
        confirmar = (
            getattr(self, "_confirmar", None)
            if (hasattr(self, "_events") or "_confirmar" in getattr(self, "__dict__", {}))
            else None
        )
        try:
            with sec_bloco2.autorizar_escopo(cls, f"bloco2.{acao}", args=params, confirmar=confirmar, origem="desktop"):
                resultado = fn()
                return {"sucesso": True, "resultado": resultado}
        except sec_bloco2.AcaoNegadaError as exc:
            return {"sucesso": False, "erro": f"Ação bloqueada ou cancelada ({exc.motivo})."}
        except Exception as e:
            return {"sucesso": False, "erro": str(e)}

    # ---- P0.2: Onboarding Profissional & Diagnóstico Estruturado
    @staticmethod
    def _onboarding_path() -> Path:
        return getattr(config, "ARQUIVO_ONBOARDING", getattr(config, "DIR_DADOS", config.BASE / "dados") / "onboarding.json")

    def _ler_onboarding_estado(self) -> dict:
        padrao = {
            "completed": False,
            "reopened": False,
            "diagnostic_mode": False,
            "legacy_upgraded": False,
            "primary_provider": "",
            "skipped_steps": [],
            "completed_at": None,
        }
        arq = self._onboarding_path()
        if not arq.is_file():
            return padrao
        try:
            raw = json.loads(arq.read_text(encoding="utf-8", errors="replace"))
            if isinstance(raw, dict):
                padrao.update({k: v for k, v in raw.items() if k in padrao})
        except (OSError, ValueError, TypeError):
            pass
        return padrao

    def _gravar_onboarding_estado(self, dados: dict) -> dict:
        arq = self._onboarding_path()
        arq.parent.mkdir(parents=True, exist_ok=True)
        tmp = arq.with_suffix(".tmp")
        tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, arq)
        return dados

    @staticmethod
    def _tem_alguma_chave_ia() -> bool:
        try:
            import cofre
            st = cofre.status()
            if any(bool(st.get(p)) for p in config.PROVEDORES):
                return True
        except Exception:
            pass
        return any(bool(config.CHAVES.get(p)) for p in config.PROVEDORES)

    def onboarding_open_for_setup(self) -> bool:
        return not bool(self.onboarding_status().get("completed", False))

    def onboarding_status(self) -> dict:
        import cofre
        import seguranca
        arq = self._onboarding_path()
        estado = self._ler_onboarding_estado()
        tem_chave = self._tem_alguma_chave_ia()
        try:
            tem_pin = bool(seguranca.pin_configurado())
        except Exception:
            tem_pin = False
        if not getattr(self, "_onboarding_legacy_checked", False):
            self._onboarding_legacy_checked = True
            if not arq.is_file() and not estado.get("completed") and (tem_chave or tem_pin):
                estado["completed"] = True
                estado["legacy_upgraded"] = True
                estado["diagnostic_mode"] = not tem_chave
                estado["completed_at"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
                try:
                    self._gravar_onboarding_estado(estado)
                except OSError:
                    pass
        st_cofre = cofre.status()
        bio = self._biometria()
        try:
            hello = bio.disponivel() if bio else {"disponivel": False}
        except Exception:
            hello = {"disponivel": False}
        providers = [p for p in config.PROVEDORES if st_cofre.get(p) or config.CHAVES.get(p)]
        return {
            "completed": bool(estado.get("completed", False)),
            "reopened": bool(estado.get("reopened", False)),
            "diagnostic_mode": bool(estado.get("diagnostic_mode", False)) or (not tem_chave),
            "legacy_upgraded": bool(estado.get("legacy_upgraded", False)),
            "has_ai_key": tem_chave,
            "primary_provider": str(estado.get("primary_provider") or (config.PROVEDORES[0] if config.PROVEDORES else "gemini")),
            "providers_configured": providers,
            "has_pin": tem_pin,
            "hello_available": bool(hello.get("disponivel")),
            "microphone": self._microphone_preference or {"id": None, "name": "Padrão do sistema"},
            "skipped_steps": list(estado.get("skipped_steps") or []),
        }

    def onboarding_set_provider(self, provider: str, api_key: str = "", make_primary: bool = True) -> dict:
        import cofre
        prov = str(provider or "").strip().lower()
        if prov not in cofre.PROVEDORES:
            raise ValueError("Provedor de IA não suportado.")
        chave = str(api_key or "").strip()
        try:
            with self._autorizar_operacao(
                "onboarding.provider",
                args_meta={"provider": prov, "tem_chave": bool(chave)},
                contexto={"tem_chave": bool(chave)},
                permitir_setup=True,
            ):
                if chave:
                    cofre.guardar(prov, chave)
                if make_primary and hasattr(config, "definir_provedor_primario"):
                    config.definir_provedor_primario(prov)
                estado = self._ler_onboarding_estado()
                estado["primary_provider"] = prov
                if self._tem_alguma_chave_ia():
                    estado["diagnostic_mode"] = False
                self._gravar_onboarding_estado(estado)
                return {
                    "ok": True,
                    "provider": prov,
                    "primary": config.PROVEDORES[0] if config.PROVEDORES else prov,
                    "cofre": cofre.status(),
                    "status": self.onboarding_status(),
                }
        finally:
            chave = ""

    def onboarding_test_ai(self, provider: str | None = None) -> dict:
        import cofre
        prov = str(provider or (config.PROVEDORES[0] if config.PROVEDORES else "gemini")).strip().lower()
        if prov not in cofre.PROVEDORES:
            raise ValueError("Provedor de IA não suportado.")
        with self._autorizar_operacao("onboarding.test_ai", args_meta={"provider": prov}, permitir_setup=True):
            chave = cofre.obter(prov) or config.CHAVES.get(prov, "")
            if not chave:
                return {
                    "ok": False,
                    "provider": prov,
                    "latency_ms": None,
                    "mensagem": f"{prov}: nenhuma chave configurada no cofre.",
                    "resposta": "",
                }
            t0 = time.monotonic()
            try:
                from openai import OpenAI
                cliente = OpenAI(api_key=chave, base_url=config.URLS[prov], timeout=15)
                modelo = config.MODELOS.get(prov) or "gpt-4o-mini"
                resp = cliente.chat.completions.create(
                    model=modelo,
                    messages=[{"role": "user", "content": "Responda apenas: OK"}],
                    max_tokens=8,
                )
                latency_ms = max(1, int(round((time.monotonic() - t0) * 1000)))
                texto = ""
                if getattr(resp, "choices", None):
                    msg = getattr(resp.choices[0], "message", None)
                    texto = str(getattr(msg, "content", "") or "").strip()
                return {
                    "ok": True,
                    "provider": prov,
                    "model": modelo,
                    "latency_ms": latency_ms,
                    "mensagem": f"{prov}: conectividade e inferência validadas em {latency_ms} ms.",
                    "resposta": self._safe_redact(texto)[:120],
                }
            except Exception as erro:
                latency_ms = max(1, int(round((time.monotonic() - t0) * 1000)))
                return {
                    "ok": False,
                    "provider": prov,
                    "latency_ms": latency_ms,
                    "mensagem": f"{prov}: falha na conexão ou autenticação ({type(erro).__name__}).",
                    "resposta": "",
                }

    def onboarding_set_pin(self, pin: str, current_pin: str | None = None) -> dict:
        import cofre
        sec = self._obter_seguranca()
        novo = str(pin or "").strip()
        try:
            if len(novo) < 6 or len(novo) > 64 or any(ch.isspace() for ch in novo):
                raise ValueError("O PIN deve ter entre 6 e 64 caracteres sem espaços.")
            ja_configurado = bool(sec.pin_configurado())
            if ja_configurado:
                ok_atual, motivo_atual = sec.verificar_pin_com_lockout(current_pin, ARQUIVO_SESSAO)
                if not ok_atual:
                    if motivo_atual == "pin_locked_out":
                        raise PermissionError("Muitas tentativas de PIN incorretas. Aguarde antes de tentar novamente.")
                    raise PermissionError("PIN atual inválido ou ausente.")
            with self._autorizar_operacao(
                "onboarding.pin",
                args_meta={"acao": "alterar_pin" if ja_configurado else "definir_pin"},
                contexto={"pin_configurado": ja_configurado},
                permitir_setup=True,
            ):
                pin_hash = sec.gerar_pin_hash(novo)
                cofre.guardar_pin_hash(pin_hash)
                if not sessao.esta_desbloqueada() and self.onboarding_open_for_setup():
                    sessao.desbloquear("pin")
                return {"ok": True, "has_pin": True, "status": self.onboarding_status()}
        finally:
            novo = None
            current_pin = None

    def onboarding_complete(self, diagnostic_mode: bool = False, skipped_steps: list[str] | None = None) -> dict:
        with self._autorizar_operacao(
            "onboarding.complete",
            args_meta={"diagnostic_mode": bool(diagnostic_mode)},
            permitir_setup=True,
        ):
            estado = self._ler_onboarding_estado()
            tem_chave = self._tem_alguma_chave_ia()
            estado["completed"] = True
            estado["reopened"] = False
            estado["diagnostic_mode"] = bool(diagnostic_mode) or (not tem_chave)
            estado["skipped_steps"] = [str(s)[:40] for s in (skipped_steps or [])][:10]
            estado["completed_at"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            self._gravar_onboarding_estado(estado)
            return {"ok": True, "status": self.onboarding_status()}

    def onboarding_reopen(self) -> dict:
        with self._autorizar_operacao("onboarding.reopen"):
            estado = self._ler_onboarding_estado()
            estado["reopened"] = True
            self._gravar_onboarding_estado(estado)
            return {"ok": True, "status": self.onboarding_status()}

    def diagnostics_report(self) -> dict:
        import diagnostico
        return diagnostico.diagnosticar_estruturado(self)

