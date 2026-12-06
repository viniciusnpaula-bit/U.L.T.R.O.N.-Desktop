"""Lifecycle and request coordination for the local Desktop panel."""
from __future__ import annotations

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
from pathlib import Path

from microphone_devices import enumerate_input_devices

import config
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


class DesktopRuntime:
    """Runs one core voice loop and serializes Desktop commands through the core."""

    def __init__(self, start_voice: bool = True, stop_event: threading.Event | None = None):
        self.start_voice = start_voice
        self._events: queue.Queue[dict] = queue.Queue()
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

    def _emit_event(self, event: dict, *, legacy: bool = True) -> None:
        if not isinstance(event, dict):
            return
        if legacy and hasattr(self, "_events"):
            self._events.put(event)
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
                midia_windows.iniciar_monitor()
            except Exception:
                pass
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
        return voz.restaurar_preferencias()

    def voz_testar(self, texto: str = "") -> dict:
        """Fala uma frase curta. Avisa que o áudio sai pelo PC, não para a nuvem."""
        import voz
        frase = (texto or "").strip()[:120] or "Ultrason, teste de voz concluído."
        resultado = voz.testar_voz(frase)
        resultado["aviso"] = "O texto é enviado ao serviço de voz (Edge TTS) só para gerar o áudio."
        return resultado

    def microfone_testar(self) -> dict:
        import voz
        resultado = voz.testar_microfone(1.2)
        resultado["aviso"] = "O teste só mede o nível local; nada é gravado nem enviado."
        return resultado

    # ---- cofre de credenciais
    def cofre_status(self) -> dict:
        import cofre
        return cofre.status()

    def cofre_guardar(self, nome: str, valor: str) -> dict:
        import cofre
        cofre.guardar(nome, valor)
        return cofre.status()

    def cofre_remover(self, nome: str) -> dict:
        import cofre
        cofre.remover(nome)
        return cofre.status()

    def cofre_testar(self, nome: str) -> dict:
        """Testa a chave fazendo uma chamada mínima ao provedor (sem gastar tokens)."""
        import cofre, config
        if nome not in cofre.PROVEDORES:
            raise ValueError("Só provedores de IA podem ser testados aqui.")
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
        memoria.corrigir_fato(id_, texto)
        return self.fatos_listar()

    def fatos_apagar(self, id_=None, trecho=None) -> dict:
        import memoria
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
        mensagem = memoria.cancelar_lembrete(numero=numero, trecho=trecho or "")
        return {"mensagem": mensagem, **self.lembretes_listar()}

    def agenda_listar(self) -> dict:
        import memoria
        return {"eventos": memoria.eventos_numerados(),
                "aviso": "Eventos e fluxos agendados só disparam com o ULTRON aberto."}

    def agenda_criar(self, texto, quando, repetir="") -> dict:
        import ferramentas
        import memoria
        minutos = memoria.minutos_de_recorrencia(repetir)
        due = ferramentas._quando_do_texto(quando)
        memoria.add_evento(due, texto, minutos)
        return {"mensagem": "Evento criado.", **self.agenda_listar()}

    def agenda_cancelar(self, numero=None, trecho=None) -> dict:
        import memoria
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
        res = unlocks_state.processar_provocacao(texto, emitir_evento=False)
        if res is None:
            return {"handled": False, "state": unlocks_state.carregar()}
        self._emit_event({"type": "synthesis_event", **res})
        if res.get("stage") == 3:
            self._emit_event({"type": "synthesis_state", "state": res["state"], "newly_unlocked": ["jarvis"]})
        return res

    def personalidade_restaurar(self) -> dict:
        import personalidade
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
        return {"ok": True, "slug": skills.aprovar(nome)}

    def skills_descartar(self, nome: str) -> dict:
        import skills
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
        if self._updater is None:
            return {"status": "indisponivel", "message": "Módulo de atualização não carregado."}
        return self._updater.apply(restart_after=restart_after)

    def update_and_restart(self) -> dict:
        """Passo 2 do botão: aplica o que já foi verificado e, se necessário, reinicia.

        Fluxo: se ainda não há pacote em staging, baixa e verifica; aplica o que dá
        na hora; se sobrar arquivo em uso, dispara o script de troca e encerra o app.
        """
        if self._updater is None:
            return {"status": "indisponivel", "message": "Módulo de atualização não carregado."}
        job = self._updater._job or {}
        if job.get("status") not in {"pronto"}:
            job = self._updater.apply(restart_after=True)
            return {"status": "baixando", "job": job}
        if job.get("needs_restart"):
            disparado = self._updater.launch_apply()
            if disparado:
                self.request_shutdown()
            return {"status": "reiniciando" if disparado else "erro",
                    "message": "Aplicando e reiniciando…" if disparado else "Não consegui iniciar a troca de arquivos.",
                    "job": job}
        return {"status": "aplicado", "message": job.get("message") or "Atualização aplicada.",
                "job": job}

    def launch_update(self) -> bool:
        return bool(self._updater and self._updater.launch_apply())

    def rollback_update(self) -> bool:
        return bool(self._updater and self._updater.rollback())

    def conversation_turns(self) -> list[dict]:
        with self._turns_lock:
            return list(self._turns)

    def limpar_conversa(self) -> int:
        """Esvazia o bate-papo da sessão. Devolve quantas mensagens saíram."""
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
            with self._pending_lock:
                for pending in self._pending.values():
                    pending["approved"] = False
                    pending["pin"] = None
                    pending["event"].set()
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
            self.stop_mobile_server()
            try:
                import midia_windows
                midia_windows.parar_monitor()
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
            try:
                mobile_pairing.garantir_firewall_windows()
            except Exception:
                pass
            return True

    def stop_mobile_server(self) -> None:
        with self._mobile_lock:
            srv = self._mobile_server
            t = self._mobile_thread
            self._mobile_server = None
            self._mobile_thread = None
            self.set_mobile_api_state(False, None)
        if srv is not None:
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
        """Obtém o QR Code persistido (sem rotacionar o segredo), criando só no 1º pareamento."""
        import mobile_bridge
        import mobile_pairing
        resultado = mobile_pairing.obter_pareamento_ativo_com_qr(device_id=device_id)
        if resultado is None:
            resultado = mobile_pairing.criar_ou_rotacionar(
                device_id=device_id,
                killswitch_separado=False,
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
        return resultado

    def mobile_pairing_rotate(
        self,
        device_id: str | None = None,
        killswitch_separado: bool = False,
    ) -> dict:
        import mobile_bridge
        import mobile_pairing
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
        resultado = mobile_pairing.revogar(device_id)
        if not resultado.get("configured"):
            self.stop_mobile_server()
            try:
                import midia_windows
                midia_windows.parar_monitor()
            except Exception:
                pass
        resultado["mobile_server_running"] = bool(self._mobile_api_running)
        self._log_seg("mobile_pairing_revoke", "ALLOW", "user_requested")
        return resultado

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
        bridge = mobile_bridge.get_bridge()
        if str(action or "").strip().lower() == "subscribe":
            return bridge.subscribe_telemetry(device_id=device_id, interval_ms=interval_ms, reason=reason)
        return bridge.unsubscribe_telemetry(device_id=device_id, reason=reason)

    def mobile_island_push(self, payload: dict) -> dict:
        import mobile_bridge
        return mobile_bridge.get_bridge().push_mobile_island(payload)

    def mobile_md_sync(self, payload: dict) -> dict:
        import obsidian
        return obsidian.md_delta_sync(payload)

    def set_microphone_paused(self, paused: bool) -> bool:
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
        root = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(root) / "ULTRON" / "microphone.json"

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
        self._apply_microphone_device(target_index, self._microphone_preference["id"] if self._microphone_preference else None)
        devices = [{"id": None, "name": "Padrão do sistema"}]
        devices.extend({"id": device["id"], "name": device["name"]} for device in inputs)
        return {"devices": devices, "selected_id": self._microphone_preference["id"] if self._microphone_preference else None,
                "selected_name": selected_name, "selected_available": selected_available,
                "active_name": selected_name if selected_available else None}

    def select_microphone(self, device_id):
        if device_id is not None and (not isinstance(device_id, str) or len(device_id) > 512):
            raise ValueError("Identificador de microfone inválido.")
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

    # ---- tentativas de PIN persistidas entre reinícios (dados/sessao.json)
    @staticmethod
    def _ler_estado_unlock() -> tuple[int, float]:
        try:
            value = json.loads(ARQUIVO_SESSAO.read_text(encoding="utf-8"))
            falhas = int(value.get("unlock_falhas", 0))
            espera = float(value.get("unlock_espera_ate", 0.0))
            return max(0, falhas), max(0.0, espera)
        except (OSError, ValueError, TypeError, AttributeError):
            return 0, 0.0

    @staticmethod
    def _gravar_estado_unlock(falhas: int, espera_ate: float) -> None:
        try:
            ARQUIVO_SESSAO.parent.mkdir(parents=True, exist_ok=True)
            temporary = ARQUIVO_SESSAO.with_suffix(".tmp")
            temporary.write_text(json.dumps({"unlock_falhas": int(falhas),
                                             "unlock_espera_ate": float(espera_ate)}),
                                 encoding="utf-8")
            temporary.replace(ARQUIVO_SESSAO)
        except OSError:
            pass          # sem arquivo o bloqueio continua valendo nesta execução

    def unlock_pin(self, pin: str) -> dict:
        if time.time() < self._unlock_espera_ate:
            self._log_seg("unlock", "DENY", "pin_locked_out")
            return {"unlocked": False, "error": "too_many_attempts"}
        try:
            security = self._security or importlib.import_module("seguranca")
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
            with self._unlock_lock:
                self._unlock_falhas += 1
                bloqueado = self._unlock_falhas >= UNLOCK_FALHAS_MAX
                if bloqueado:
                    self._unlock_falhas = 0
                    self._unlock_espera_ate = time.time() + UNLOCK_ESPERA_S
                self._gravar_estado_unlock(self._unlock_falhas, self._unlock_espera_ate)
            self._log_seg("unlock", "DENY", "pin_locked_out" if bloqueado else "pin_invalid_or_missing")
            return {"unlocked": False, "error": "too_many_attempts" if bloqueado else "pin_invalid"}
        with self._unlock_lock:
            self._unlock_falhas = 0
            self._unlock_espera_ate = 0.0
            self._gravar_estado_unlock(0, 0.0)
        estado = sessao.desbloquear("pin")
        self._log_seg("unlock", "ALLOW", "pin_verified")
        return {"unlocked": True, "method": "pin", "session": estado}

    def lock(self) -> dict:
        sessao.bloquear()
        self._log_seg("lock", "ALLOW", "session_locked")
        return {"locked": True}

    def set_autostart(self, enabled: bool) -> dict:
        """Ativa ou desativa a inicialização automática do ULTRON com o Windows."""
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
        self._agendar_fala(full_text[:4000], notificacao=True)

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

        badges = {
            "mic_muted": bool(snap.get("microphone_paused")),
            "mic_capturing": bool(snap.get("microphone_capturing")),
            "mic_level": int(snap.get("microphone_level") or 0),
            "mic_threshold": int(snap.get("microphone_threshold") or 0),
            "speaking": bool(snap.get("speaking")),
            "fullscreen": fullscreen,
            "telemetry_active": telemetry_active,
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

    def answer_confirmation(self, request_id: str, approved: bool, pin: str | None = None) -> bool:
        if not isinstance(request_id, str) or type(approved) is not bool:
            return False
        if pin is not None and not isinstance(pin, str):
            return False
        with self._pending_lock:
            pending = self._pending.get(request_id)
            if pending is None or pending["expired"] or pending["event"].is_set():
                return False
            pending["approved"] = approved
            pending["pin"] = pin if approved else None
            pending["event"].set()
            return True

    def _confirmar(self, message: str, pedido: dict):
        request_id = uuid.uuid4().hex
        risk = str(pedido.get("risco", "")).upper()
        desbloqueada = sessao.estado()["desbloqueada"]
        requires_pin = (risk == "CRITICO" or bool(pedido.get("exige_pin"))) and not desbloqueada
        pending = {
            "event": threading.Event(),
            "approved": False,
            "pin": None,
            "expired": False,
            "pedido": pedido,
            "requires_pin": requires_pin,
        }
        with self._pending_lock:
            self._pending[request_id] = pending
        self._emit_event({
            "type": "confirmation_request",
            "request_id": request_id,
            "message": str(message)[:1000],
            "risk": risk,
            "requires_pin": requires_pin,
        })
        try:
            timeout = max(0.0, float(self._security.timeout("confirmacao_teclado")))
        except Exception:
            timeout = 20.0
        answered = pending["event"].wait(timeout)
        with self._pending_lock:
            if not answered:
                pending["expired"] = True
            self._pending.pop(request_id, None)
            approved = pending["approved"] if answered else False
            pin = pending["pin"]
            pending["pin"] = None
        if not answered or not approved:
            return False if answered else None
        if requires_pin:
            try:
                valid = bool(pin) and bool(self._security.pin_valido(pin))
            except Exception:
                valid = False
            if not valid:
                try:
                    self._security.log_seg(
                        pedido.get("origem", "desktop"), pedido.get("acao", ""), risk,
                        "DENY", "pin_invalid_or_missing")
                except Exception:
                    pass
                return False
        return True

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

    def _command_loop(self) -> None:
        while True:
            item = self._commands.get()
            if item is None:
                return
            operation_id, tipo, valor = item
            workflow_id = valor if tipo == "fluxo" else None
            falou_no_stream = False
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
            elif self._voz_habilitada(notificacao=False) and callable(getattr(self._cerebro, "processar_stream", None)):
                try:
                    import voz
                    frases, finalizar = self._cerebro.processar_stream(valor, self._confirmar, "desktop")
                    stream_self = self

                    class _StreamPartes:
                        def __init__(self, origem):
                            self._origem = origem
                            self.emitidas = 0

                        @property
                        def registro(self):
                            return getattr(self._origem, "registro", "neutro")

                        def __iter__(self):
                            for trecho in self._origem:
                                if stream_self._stop.is_set():
                                    break
                                if str(trecho or "").strip():
                                    self.emitidas += 1
                                yield trecho

                    stream_wrapper = _StreamPartes(frases)
                    try:
                        voz.falar_partes(stream_wrapper, eco=0.2)
                    except Exception as erro_voz:
                        try:
                            self._security.log.warning(f"Voz em streaming falhou: {type(erro_voz).__name__}")
                        except Exception:
                            self._registrar_falha("voz.falar_partes", erro_voz)
                    response = finalizar()
                    falou_no_stream = stream_wrapper.emitidas > 0 and not getattr(frases, "resposta_pos_stream", False)
                except Exception:
                    self._error = "Falha ao processar um comando do Desktop."
                    try:
                        self._security.log.error(self._error)
                    except Exception:
                        pass
                    response = self._error
            else:
                try:
                    response = self._cerebro.processar(valor, self._confirmar, "desktop")
                except Exception:
                    self._error = "Falha ao processar um comando do Desktop."
                    try:
                        self._security.log.error(self._error)
                    except Exception:
                        pass
                    response = self._error
            # O painel já mostrou os comandos digitados; registra o acionamento
            # do fluxo sem pedir ao modelo para interpretar seu identificador.
            texto_usuario = f"Executar fluxo: {workflow_id}" if workflow_id else valor
            self._registrar_conversa("user", texto_usuario, "texto", emitir=False)
            self._registrar_conversa("assistant", response, "texto", emitir=False)
            evento = {"type": "command_result", "operation_id": operation_id,
                      "response": response}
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
        nova_cfg = disco_ops.salvar_config_bloco1(dados)
        return {"sucesso": True, "config": nova_cfg}

    def executar_acao_bloco1(self, acao: str, params: dict | None = None) -> dict:
        import disco_ops
        params = params or {}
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
        try:
            resultado = fn()
            return {"sucesso": True, "resultado": resultado}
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
        nova_cfg = processos_ops.salvar_config_bloco2(dados)
        return {"sucesso": True, "config": nova_cfg}

    def executar_acao_bloco2(self, acao: str, params: dict | None = None) -> dict:
        import processos_ops
        params = params or {}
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
        try:
            resultado = fn()
            return {"sucesso": True, "resultado": resultado}
        except Exception as e:
            return {"sucesso": False, "erro": str(e)}

