"""Controlador thread-safe de Keep-Awake (SetThreadExecutionState) para o Windows."""

from __future__ import annotations

import atexit
import ctypes
import queue
import sys
import threading
import weakref
from typing import Callable

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ES_DISPLAY_REQUIRED = 0x00000002
ES_KEEP_AWAKE = ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED


def _default_win32_executor(flags: int) -> bool:
    """Aplica SetThreadExecutionState na thread proprietária no Windows."""
    if sys.platform != "win32":
        return True
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.SetThreadExecutionState.argtypes = [ctypes.c_uint]
    kernel32.SetThreadExecutionState.restype = ctypes.c_uint
    res = kernel32.SetThreadExecutionState(ctypes.c_uint(flags & 0xFFFFFFFF))
    return bool(res)


def _atexit_cleanup(controller_ref: "weakref.ref[KeepAwakeController]") -> None:
    controller = controller_ref()
    if controller is not None:
        try:
            controller.shutdown()
        except Exception:
            pass


class KeepAwakeController:
    """Mantém SetThreadExecutionState isolado em uma única thread daemon proprietária."""

    def __init__(self, executor: Callable[[int], bool] | None = None) -> None:
        self._executor = executor or _default_win32_executor
        self._active = False
        self._closed = False
        self._lock = threading.Lock()
        self._queue: queue.Queue[tuple[str, bool, threading.Event, list[bool]]] = queue.Queue()
        self._thread = threading.Thread(
            target=self._worker_loop,
            name="ultron-keep-awake",
            daemon=True,
        )
        self._thread.start()
        atexit.register(_atexit_cleanup, weakref.ref(self))

    @property
    def active(self) -> bool:
        with self._lock:
            return self._active

    @property
    def thread_id(self) -> int | None:
        return self._thread.ident

    def _worker_loop(self) -> None:
        while True:
            cmd, target, done, box = self._queue.get()
            try:
                if cmd == "set":
                    flags = ES_KEEP_AWAKE if target else ES_CONTINUOUS
                    ok = bool(self._executor(flags))
                    if ok:
                        with self._lock:
                            self._active = bool(target)
                    box.append(ok)
                elif cmd == "shutdown":
                    with self._lock:
                        was_active = self._active
                    if was_active:
                        try:
                            self._executor(ES_CONTINUOUS)
                        except Exception:
                            pass
                    with self._lock:
                        self._active = False
                    box.append(True)
                    return
            except Exception:
                box.append(False)
            finally:
                done.set()

    def set_enabled(self, enabled: bool) -> bool:
        """Ativa ou desativa Keep-Awake garantindo execução sempre na mesma thread."""
        target = bool(enabled)
        with self._lock:
            if self._closed:
                return False
            if self._active == target:
                return self._active
        done = threading.Event()
        box: list[bool] = []
        self._queue.put(("set", target, done, box))
        done.wait(timeout=2.0)
        return self.active

    def shutdown(self) -> None:
        """Restaura ES_CONTINUOUS na thread proprietária e encerra o controlador de forma idempotente."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
        done = threading.Event()
        box: list[bool] = []
        try:
            self._queue.put_nowait(("shutdown", False, done, box))
            done.wait(timeout=2.0)
        except Exception:
            pass
        if self._thread.is_alive() and threading.current_thread() is not self._thread:
            self._thread.join(timeout=1.0)
