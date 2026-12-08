import http.client
import json
import os
import queue
import secrets
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import desktop_runtime
import keep_awake
import mobile_bridge
import sessao
from desktop_api import create_server
from desktop_runtime import DesktopRuntime


class KeepAwakeControllerTests(unittest.TestCase):
    def test_executor_sempre_na_mesma_thread_e_cleanup_no_shutdown(self):
        calls = []
        controller = keep_awake.KeepAwakeController(
            executor=lambda flags: calls.append((threading.get_ident(), flags)) or True
        )
        try:
            self.assertTrue(controller.set_enabled(True))
            self.assertTrue(controller.active)
            # Chamada redundante não dispara novo SetThreadExecutionState
            self.assertTrue(controller.set_enabled(True))
            self.assertEqual(len(calls), 1)
            self.assertFalse(controller.set_enabled(False))
            self.assertFalse(controller.active)
            self.assertTrue(controller.set_enabled(True))
        finally:
            controller.shutdown()
            controller.shutdown()  # Idempotente

        self.assertFalse(controller.active)
        tids = {tid for tid, _ in calls}
        self.assertEqual(tids, {controller.thread_id})
        self.assertEqual(
            [flags for _, flags in calls],
            [
                keep_awake.ES_KEEP_AWAKE,
                keep_awake.ES_CONTINUOUS,
                keep_awake.ES_KEEP_AWAKE,
                keep_awake.ES_CONTINUOUS,
            ],
        )


def _make_runtime():
    rt = object.__new__(DesktopRuntime)
    rt._event_bus = desktop_runtime.IslandEventBus()
    rt._events = queue.Queue()
    rt._notices_lock = threading.Lock()
    rt._active_notice_keys = set()
    rt._last_live_activity_sig = None
    rt._last_mobile_connected = None
    rt._security = SimpleNamespace(redigir=lambda s: str(s).replace("SEGREDO123", "[REDIGIDO]"))
    rt._keep_awake = keep_awake.KeepAwakeController(executor=lambda _f: True)
    return rt


class LiveActivityAndNoticesTests(unittest.TestCase):
    def test_coleta_timers_24h_e_deduplica_emissao_sse(self):
        rt = _make_runtime()
        q = rt._event_bus.subscribe()
        now = 1_700_000_000.0
        lembretes = [
            (now - 120.0, "Expirado antigo"),
            (now + 90.0, "Reunião com SEGREDO123"),
            (now + 90000.0, "Fora de 24h"),
        ]
        try:
            with patch("memoria.lembretes_pendentes", return_value=lembretes):
                d1 = rt._publish_live_activity(agora_wall=now)
                d2 = rt._publish_live_activity(agora_wall=now + 5.0)
            self.assertEqual(len(d1["timers"]), 1)
            self.assertEqual(d1["timers"][0]["remaining_s"], 90)
            self.assertNotIn("SEGREDO123", d1["timers"][0]["label"])
            ev1 = q.get(timeout=0.5)
            self.assertEqual(ev1["event"], "island:live_activity")
            # Mesmos timers 5s depois não reemitem SSE para evitar ticking
            with self.assertRaises(queue.Empty):
                q.get_nowait()
            self.assertEqual(d2["timers"][0]["remaining_s"], 85)
        finally:
            rt._event_bus.unsubscribe(q)
            rt._keep_awake.shutdown()

    def test_transicao_ponte_mobile_emite_uma_vez_e_limpa_ao_reconectar(self):
        rt = _make_runtime()
        q = rt._event_bus.subscribe()
        try:
            # Sem pareamento: nunca dispara aviso
            rt._verificar_transicao_mobile_bridge({"configured": False, "connected": False})
            with self.assertRaises(queue.Empty):
                q.get_nowait()

            # Pareado e conectado -> desconecta -> reconecta
            rt._verificar_transicao_mobile_bridge({"configured": True, "connected": True})
            with self.assertRaises(queue.Empty):
                q.get_nowait()

            rt._verificar_transicao_mobile_bridge({"configured": True, "connected": False})
            rt._verificar_transicao_mobile_bridge({"configured": True, "connected": False})
            ev_off = q.get(timeout=0.5)
            self.assertEqual(ev_off["event"], "island:notices")
            self.assertEqual(ev_off["data"]["clear_key"], "mobile_bridge_disconnected")
            self.assertFalse(ev_off["data"]["clear"])
            with self.assertRaises(queue.Empty):
                q.get_nowait()

            rt._verificar_transicao_mobile_bridge({"configured": True, "connected": True})
            ev_on = q.get(timeout=0.5)
            self.assertEqual(ev_on["event"], "island:notices")
            self.assertTrue(ev_on["data"]["clear"])
            self.assertEqual(ev_on["data"]["clear_key"], "mobile_bridge_disconnected")
        finally:
            rt._event_bus.unsubscribe(q)
            rt._keep_awake.shutdown()

    def test_publish_mobile_notice_encaminha_para_island_notices(self):
        rt = _make_runtime()
        q = rt._event_bus.subscribe()
        try:
            rt.publish_mobile_notice("dev-1234", {
                "title": "Bateria",
                "subtitle": "Carga em 15%",
                "priority": "high",
                "ttlMs": 6000,
            })
            ev = q.get(timeout=0.5)
            self.assertEqual(ev["event"], "island:notices")
            self.assertEqual(ev["data"]["source"], "mobile")
            self.assertEqual(ev["data"]["severity"], "warn")
            self.assertEqual(ev["data"]["title"], "Bateria")
        finally:
            rt._event_bus.unsubscribe(q)
            rt._keep_awake.shutdown()


class ShelfDropAndApiTests(unittest.TestCase):
    def test_shelf_drop_valida_traversal_limite_64kb_e_despacha_acoes(self):
        sessao.desbloquear("pin")
        self.addCleanup(sessao.bloquear)
        rt = _make_runtime()
        submitted = []
        rt.submit_command = lambda prompt: submitted.append(prompt) or {"queued": True}

        with tempfile.TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            grande = base / "nota_grande.txt"
            grande.write_text(("SEGREDO123 " + "A" * 70000), encoding="utf-8")
            img = base / "foto.png"
            img.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")

            with self.assertRaises(ValueError):
                rt.processar_shelf_drop("invalida", [str(grande)])
            with self.assertRaises(ValueError):
                rt.processar_shelf_drop("analyze", [])
            with self.assertRaises(ValueError):
                rt.processar_shelf_drop("analyze", [str(grande)] * 6)
            with self.assertRaises(ValueError):
                rt.processar_shelf_drop("analyze", [str(base / ".." / "x.txt")])
            with self.assertRaises(ValueError):
                rt.processar_shelf_drop("analyze", [str(base / "nao_existe.txt")])

            # 1) Analisar no perfil ativo (truncado a 64 KB + redigido + imagem segura)
            res_analyze = rt.processar_shelf_drop("analyze", [str(grande), str(img)])
            self.assertTrue(res_analyze["ok"])
            self.assertEqual(res_analyze["count"], 2)
            self.assertTrue(submitted)
            self.assertNotIn("SEGREDO123", submitted[0])
            self.assertIn("truncado a 64 KB", submitted[0])
            self.assertIn("[Imagem: foto.png", submitted[0])

            # 2) Obsidian ativo cria nota
            criado_path = base / "Inbox" / "Shelf.md"
            with patch("obsidian.ativo", return_value=True), \
                    patch("obsidian.criar", return_value=criado_path) as mock_criar:
                res_obs = rt.processar_shelf_drop("obsidian", [str(grande)])
            self.assertTrue(res_obs["ok"])
            self.assertEqual(mock_criar.call_count, 1)

            # 3) Mobile offline retorna erro amigável
            fake_bridge = SimpleNamespace(
                enqueue_and_wait=lambda *_a, **_kw: (_ for _ in ()).throw(
                    mobile_bridge.MobileBridgeError("device_offline", "offline")
                )
            )
            with patch("mobile_bridge.get_bridge", return_value=fake_bridge):
                res_mob = rt.processar_shelf_drop("mobile", [str(img)])
            self.assertFalse(res_mob["ok"])
            self.assertIn("offline", res_mob["error"].lower())

        rt._keep_awake.shutdown()

    def test_http_endpoints_keep_awake_e_shelf_e_stream_inicial(self):
        sessao.desbloquear("pin")
        self.addCleanup(sessao.bloquear)
        rt = _make_runtime()
        rt.get_snapshot = lambda: {"fullscreen_active": False, "core_running": True}
        rt.subscribe_stream = rt._event_bus.subscribe
        rt.unsubscribe_stream = rt._event_bus.unsubscribe
        rt.is_stopping = lambda: False

        token = secrets.token_hex(24)
        server, url = create_server(rt, token, host="127.0.0.1", port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            host_port = url.replace("http://", "")
            headers = {"Host": host_port, "X-ULTRON-Token": token, "Content-Type": "application/json"}

            # Keep-Awake inválido -> 400
            conn = http.client.HTTPConnection(host_port, timeout=3)
            conn.request("POST", "/api/v1/system/keep-awake", body=json.dumps({"enabled": "sim"}), headers=headers)
            self.assertEqual(conn.getresponse().status, 400)
            conn.close()

            # Keep-Awake válido -> 200
            conn = http.client.HTTPConnection(host_port, timeout=3)
            conn.request("POST", "/api/v1/system/keep-awake", body=json.dumps({"enabled": True}), headers=headers)
            resp = conn.getresponse()
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(data["keep_awake"])
            conn.close()

            # Shelf inválido -> 400
            conn = http.client.HTTPConnection(host_port, timeout=3)
            conn.request("POST", "/api/v1/island/shelf", body=json.dumps({"action": "mobile", "paths": []}), headers=headers)
            self.assertEqual(conn.getresponse().status, 400)
            conn.close()

            # SSE inicial contém island:live_activity
            conn = http.client.HTTPConnection(host_port, timeout=3)
            conn.request("GET", "/api/v1/stream", headers={"Host": host_port, "X-ULTRON-Token": token})
            sse = conn.getresponse()
            linhas = []
            for _ in range(25):
                line = sse.fp.readline().decode("utf-8", errors="ignore")
                linhas.append(line)
                if "island:live_activity" in line:
                    break
            self.assertIn("event: island:live_activity", "".join(linhas))
            conn.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)
            rt._keep_awake.shutdown()


if __name__ == "__main__":
    unittest.main()
