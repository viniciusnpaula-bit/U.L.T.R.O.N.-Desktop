import http.client
import inspect
import json
import secrets
import sys
import threading
import time
import types
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import desktop_api
import desktop_runtime
import sessao
from desktop_api import create_server
from desktop_runtime import DesktopRuntime, IslandEventBus


def _read_sse_until(resp, predicate, *, timeout: float = 2.0) -> str:
    """Lê bytes do stream SSE até o predicado retornar True ou vencer o prazo."""
    deadline = time.monotonic() + timeout
    chunks: list[str] = []
    sock = getattr(getattr(resp, "fp", None), "raw", None)
    raw_sock = getattr(sock, "_sock", None)
    if raw_sock is not None:
        raw_sock.settimeout(0.25)
    while time.monotonic() < deadline:
        try:
            data = resp.read1(4096) if hasattr(resp, "read1") else resp.read(256)
        except TimeoutError:
            data = b""
        except OSError:
            break
        if not data:
            if predicate("".join(chunks)):
                break
            time.sleep(0.01)
            continue
        chunks.append(data.decode("utf-8", errors="replace"))
        if predicate("".join(chunks)):
            break
    return "".join(chunks)


class IslandPushSseTests(unittest.TestCase):
    def setUp(self):
        sessao.desbloquear("pin")
        self.token = secrets.token_urlsafe(32)
        self.runtime = DesktopRuntime(start_voice=False)
        self.server, self.base_url = create_server(self.runtime, self.token, port=0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        parsed = urlsplit(self.base_url)
        self.host = parsed.hostname
        self.port = parsed.port

    def tearDown(self):
        self.runtime._stop.set()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        sessao.bloquear()

    def test_stream_requires_valid_token_and_local_host(self):
        conn = http.client.HTTPConnection(self.host, self.port, timeout=2.0)
        conn.request("GET", "/api/v1/stream")
        resp = conn.getresponse()
        self.assertEqual(resp.status, 401)
        resp.read()
        conn.close()

        conn2 = http.client.HTTPConnection(self.host, self.port, timeout=2.0)
        conn2.request(
            "GET",
            "/api/v1/stream",
            headers={
                "Host": f"{self.host}:{self.port}",
                "Origin": "https://evil.example",
                "X-ULTRON-Token": self.token,
            },
        )
        resp2 = conn2.getresponse()
        self.assertEqual(resp2.status, 403)
        resp2.read()
        conn2.close()

    def test_stream_handshake_delivers_connected_initial_frames_and_bus_events(self):
        conn = http.client.HTTPConnection(self.host, self.port, timeout=2.0)
        conn.request(
            "GET",
            "/api/v1/stream",
            headers={
                "Host": f"{self.host}:{self.port}",
                "X-ULTRON-Token": self.token,
            },
        )
        resp = conn.getresponse()
        self.assertEqual(resp.status, 200)
        self.assertEqual(resp.getheader("Content-Type"), "text/event-stream; charset=utf-8")
        self.assertEqual(resp.getheader("Cache-Control"), "no-cache")
        self.assertEqual(resp.getheader("X-Accel-Buffering"), "no")

        initial = _read_sse_until(
            resp,
            lambda txt: ": connected\n\n" in txt
            and "event: system_status" in txt
            and "event: island:lifecycle" in txt,
        )
        self.assertIn(": connected\n\n", initial)
        self.assertIn("event: system_status", initial)
        self.assertIn("event: island:lifecycle", initial)
        self.assertEqual(self.runtime._event_bus.subscriber_count(), 1)

        self.runtime._event_bus.publish(
            "island:system_badges",
            {"mic_muted": True, "cpu_percent": 17},
        )
        pushed = _read_sse_until(
            resp,
            lambda txt: "event: island:system_badges" in txt and '"mic_muted":true' in txt,
        )
        self.assertIn("event: island:system_badges", pushed)
        self.assertIn('"mic_muted":true', pushed)

        conn.close()

    def test_stream_shutdown_unsubscribes_cleanly(self):
        conn = http.client.HTTPConnection(self.host, self.port, timeout=2.0)
        conn.request(
            "GET",
            "/api/v1/stream",
            headers={"Host": f"{self.host}:{self.port}", "X-ULTRON-Token": self.token},
        )
        resp = conn.getresponse()
        _read_sse_until(resp, lambda txt: ": connected\n\n" in txt)
        self.assertEqual(self.runtime._event_bus.subscriber_count(), 1)

        self.runtime._stop.set()
        self.server.shutdown()
        deadline = time.monotonic() + 2.0
        while self.runtime._event_bus.subscriber_count() > 0 and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertEqual(self.runtime._event_bus.subscriber_count(), 0)
        conn.close()

    def test_visibility_endpoint_validates_payload_and_pauses_telemetry_when_hidden(self):
        conn = http.client.HTTPConnection(self.host, self.port, timeout=2.0)
        bad_body = json.dumps({"visible": "sim"}).encode("utf-8")
        conn.request(
            "POST",
            "/api/v1/island/visibility",
            body=bad_body,
            headers={
                "Host": f"{self.host}:{self.port}",
                "Content-Type": "application/json",
                "Content-Length": str(len(bad_body)),
                "X-ULTRON-Token": self.token,
            },
        )
        resp_bad = conn.getresponse()
        self.assertEqual(resp_bad.status, 400)
        resp_bad.read()
        conn.close()

        conn2 = http.client.HTTPConnection(self.host, self.port, timeout=2.0)
        good_body = json.dumps({
            "visible": False,
            "expanded": False,
            "main_visible": False,
            "client_pid": 4321,
        }).encode("utf-8")
        conn2.request(
            "POST",
            "/api/v1/island/visibility",
            body=good_body,
            headers={
                "Host": f"{self.host}:{self.port}",
                "Content-Type": "application/json",
                "Content-Length": str(len(good_body)),
                "X-ULTRON-Token": self.token,
            },
        )
        resp_ok = conn2.getresponse()
        self.assertEqual(resp_ok.status, 200)
        data = json.loads(resp_ok.read().decode("utf-8"))
        conn2.close()
        self.assertFalse(data["visible"])
        self.assertFalse(data["main_visible"])
        self.assertFalse(data["telemetry_active"])
        self.assertIn(4321, self.runtime._snapshot_own_pids())

    def test_disk_usage_ttl_10s_and_autostart_immediate(self):
        disk_calls = 0
        autostart_calls = 0

        def fake_disk(_path):
            nonlocal disk_calls
            disk_calls += 1
            return types.SimpleNamespace(percent=42.5 + disk_calls)

        fake_psutil = types.SimpleNamespace(
            cpu_percent=lambda interval=None: 12.0,
            virtual_memory=lambda: types.SimpleNamespace(percent=51.0),
            disk_usage=fake_disk,
        )

        def fake_is_installed():
            nonlocal autostart_calls
            autostart_calls += 1
            return autostart_calls >= 2

        fake_autostart = types.SimpleNamespace(is_installed=fake_is_installed)
        fake_now = [100.0]

        with patch.dict(sys.modules, {"psutil": fake_psutil, "desktop_autostart": fake_autostart}), \
                patch.object(desktop_runtime.time, "monotonic", side_effect=lambda: fake_now[0]), \
                patch.object(desktop_runtime, "_janela_tela_cheia_ativa", return_value=False):
            snap1 = self.runtime.get_snapshot()
            fake_now[0] = 105.0
            snap2 = self.runtime.get_snapshot()
            self.assertEqual(disk_calls, 1)
            self.assertEqual(snap1["disk_percent"], snap2["disk_percent"])
            self.assertFalse(snap1["autostart_installed"])
            self.assertTrue(snap2["autostart_installed"])
            self.assertEqual(autostart_calls, 2)

            fake_now[0] = 111.0
            snap3 = self.runtime.get_snapshot()
            self.assertEqual(disk_calls, 2)
            self.assertNotEqual(snap3["disk_percent"], snap1["disk_percent"])

    def test_monitor_tick_skips_telemetry_when_hidden_and_emits_when_visible(self):
        q = self.runtime.subscribe_stream()
        try:
            fake_psutil = types.SimpleNamespace(
                cpu_percent=lambda interval=None: 19.0,
                virtual_memory=lambda: types.SimpleNamespace(percent=61.0),
                disk_usage=lambda _path: types.SimpleNamespace(percent=55.0),
            )
            with patch.dict(sys.modules, {"psutil": fake_psutil}), \
                    patch.object(desktop_runtime, "_janela_tela_cheia_ativa", return_value=False):
                self.runtime.set_island_visibility(False, False, main_visible=False)
                # Drena lifecycle publicado por set_island_visibility
                while not q.empty():
                    q.get_nowait()
                self.runtime._island_monitor_tick(agora=10.0)
                items_hidden = []
                while not q.empty():
                    items_hidden.append(q.get_nowait())
                badges_hidden = next(e for e in items_hidden if e["event"] == "island:system_badges")
                self.assertFalse(badges_hidden["data"]["telemetry_active"])
                self.assertNotIn("cpu_percent", badges_hidden["data"])

                self.runtime.set_island_visibility(True, False, main_visible=False)
                while not q.empty():
                    q.get_nowait()
                self.runtime._island_monitor_tick(agora=12.0)
                items_visible = []
                while not q.empty():
                    items_visible.append(q.get_nowait())
                badges_visible = next(e for e in items_visible if e["event"] == "island:system_badges")
                self.assertTrue(badges_visible["data"]["telemetry_active"])
                self.assertEqual(badges_visible["data"]["cpu_percent"], 19.0)
        finally:
            self.runtime.unsubscribe_stream(q)

    def test_fullscreen_ignores_own_process_and_uses_windll_use_last_error(self):
        mon = (0, 0, 1920, 1080)
        work = (0, 0, 1920, 1040)
        # Mesmo em D3D fullscreen ou cobrindo monitor, janela do próprio processo nunca dispara hidden_fullscreen
        self.assertFalse(desktop_runtime._avaliar_tela_cheia(
            visible=True, iconic=False, cloaked=False, class_name="Chrome_WidgetWin_1",
            title="Painel Principal", rect=mon, monitor_rect=mon, work_rect=work,
            d3d_fullscreen=True, own_process=True,
        ))
        # QUNS_BUSY (2) em borderless sem caption dispara tela cheia
        self.assertTrue(desktop_runtime._avaliar_tela_cheia(
            visible=True, iconic=False, cloaked=False, class_name="UnityWndClass",
            title="Game", rect=mon, monitor_rect=mon, work_rect=work,
            has_caption=False, zoomed=False, quns_state=2,
        ))
        # QUNS_PRESENTATION_MODE (4) dispara tela cheia
        self.assertTrue(desktop_runtime._avaliar_tela_cheia(
            visible=True, iconic=False, cloaked=False, class_name="PPTFrameClass",
            title="Slides", rect=(10, 10, 800, 600), monitor_rect=mon, work_rect=work,
            quns_state=4,
        ))
        src = inspect.getsource(desktop_runtime._janela_tela_cheia_ativa)
        self.assertIn("use_last_error=True", src)
        self.assertNotIn("ctypes.windll", src)


if __name__ == "__main__":
    unittest.main()
