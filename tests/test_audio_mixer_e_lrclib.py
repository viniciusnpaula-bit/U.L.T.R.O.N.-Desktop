import http.client
import json
import queue
import secrets
import sys
import threading
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import audio_apps
import desktop_runtime
import letras_lrclib
from desktop_api import create_server
from desktop_runtime import DesktopRuntime


class FakeEndpointVol:
    def __init__(self, scalar=0.65, muted=0):
        self.scalar = scalar
        self.muted = muted
        self.set_mute_calls = []

    def GetMasterVolumeLevelScalar(self):
        return self.scalar

    def GetMute(self):
        return self.muted

    def SetMute(self, val, _ctx):
        self.muted = int(val)
        self.set_mute_calls.append(self.muted)


class FakeMeter:
    def __init__(self, peak=0.42, fail=False):
        self.peak = peak
        self.fail = fail

    def GetPeakValue(self):
        if self.fail:
            raise RuntimeError("meter unavailable")
        return self.peak


class WasapiMasterAndMeterTests(unittest.TestCase):
    def _patch_com(self, target_obj):
        uninit_calls = []
        fake_ole32 = SimpleNamespace(
            CoInitializeEx=lambda _a, _b: 0,
            CoUninitialize=lambda: uninit_calls.append(1),
        )
        fake_ep = SimpleNamespace(
            Activate=lambda *_a: SimpleNamespace(QueryInterface=lambda _cls: target_obj)
        )
        fake_enum = SimpleNamespace(GetDefaultAudioEndpoint=lambda _flow, _role: fake_ep)
        fake_comtypes = SimpleNamespace(CLSCTX_ALL=1, CoCreateInstance=lambda *_a: fake_enum)
        fake_cls = SimpleNamespace(_iid_="fake-iid")
        return fake_ole32, fake_comtypes, fake_cls, uninit_calls

    def test_obter_volume_mestre_e_definir_mudo_isolam_com_e_fazem_uninit(self):
        ep = FakeEndpointVol(scalar=0.73, muted=1)
        ole32, comtypes_mod, fake_cls, uninit_calls = self._patch_com(ep)
        with patch.object(audio_apps.sys, "platform", "win32"), \
                patch.object(audio_apps.ctypes, "WinDLL", return_value=ole32), \
                patch.object(audio_apps, "_construir_interfaces_wasapi", return_value=(1, 2, 3, 4, 5)), \
                patch.object(audio_apps, "_construir_endpoint_volume", return_value=fake_cls), \
                patch.dict(sys.modules, {"comtypes": comtypes_mod}):
            res = audio_apps.obter_volume_mestre()
            self.assertEqual(res, {"ok": True, "volume": 73, "muted": True})
            res_mute = audio_apps.definir_mudo_mestre(False)
            self.assertEqual(res_mute, {"ok": True, "volume": 73, "muted": False})
            self.assertEqual(ep.set_mute_calls, [0])
        self.assertEqual(len(uninit_calls), 2)

    def test_obter_pico_saida_wasapi_normaliza_e_faz_fallback_seguro(self):
        meter_ok = FakeMeter(peak=1.45)
        ole32, comtypes_mod, fake_cls, uninit_calls = self._patch_com(meter_ok)
        with patch.object(audio_apps.sys, "platform", "win32"), \
                patch.object(audio_apps.ctypes, "WinDLL", return_value=ole32), \
                patch.object(audio_apps, "_construir_interfaces_wasapi", return_value=(1, 2, 3, 4, 5)), \
                patch.object(audio_apps, "_construir_meter_information", return_value=fake_cls), \
                patch.dict(sys.modules, {"comtypes": comtypes_mod}):
            self.assertEqual(audio_apps.obter_pico_saida_wasapi(), 1.0)

        meter_err = FakeMeter(fail=True)
        ole32_2, comtypes_2, fake_cls_2, uninit_2 = self._patch_com(meter_err)
        with patch.object(audio_apps.sys, "platform", "win32"), \
                patch.object(audio_apps.ctypes, "WinDLL", return_value=ole32_2), \
                patch.object(audio_apps, "_construir_interfaces_wasapi", return_value=(1, 2, 3, 4, 5)), \
                patch.object(audio_apps, "_construir_meter_information", return_value=fake_cls_2), \
                patch.dict(sys.modules, {"comtypes": comtypes_2}):
            self.assertEqual(audio_apps.obter_pico_saida_wasapi(), 0.0)
        self.assertEqual(len(uninit_calls), 1)
        self.assertEqual(len(uninit_2), 1)


class LrclibClientTests(unittest.TestCase):
    def setUp(self):
        letras_lrclib.limpar_cache()

    def tearDown(self):
        letras_lrclib.limpar_cache()

    def test_limpar_titulo_faixa_e_parse_lrc(self):
        self.assertEqual(
            letras_lrclib.limpar_titulo_faixa("Time (Official Video) [Remastered 2023] feat. Guest"),
            "Time",
        )
        self.assertEqual(
            letras_lrclib.limpar_titulo_faixa("Numb (Ao Vivo) - Live"),
            "Numb",
        )
        parsed = letras_lrclib.parse_lrc("[00:15.50] Second line\n[00:05.120] First line\n")
        self.assertEqual(parsed, [
            {"time_ms": 5120, "text": "First line"},
            {"time_ms": 15500, "text": "Second line"},
        ])

    def test_buscar_letra_usa_cache_ttl_e_fallback_404(self):
        calls = []

        class FakeSession:
            def get(self, url, params=None, headers=None, timeout=None):
                calls.append((url, dict(params or {}), dict(headers or {}), timeout))
                if params.get("track_name") == "In The End (Official Music Video)":
                    return SimpleNamespace(status_code=404, json=lambda: {})
                return SimpleNamespace(
                    status_code=200,
                    json=lambda: {
                        "trackName": "In The End",
                        "artistName": "Linkin Park",
                        "syncedLyrics": "[00:01.00] It starts with one",
                        "plainLyrics": "It starts with one",
                    },
                )

        now = [100.0]
        sess = FakeSession()
        res1 = letras_lrclib.buscar_letra(
            "In The End (Official Music Video)",
            "Linkin Park",
            "Hybrid Theory",
            session=sess,
            now_fn=lambda: now[0],
        )
        self.assertTrue(res1["found"])
        self.assertFalse(res1["cached"])
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1][1]["track_name"], "In The End")
        self.assertEqual(calls[0][3], (2.5, 4.0))
        self.assertIn("ULTRON-Desktop", calls[0][2]["User-Agent"])

        # Segunda chamada dentro dos 30 min vem do cache
        now[0] = 100.0 + 600.0
        res2 = letras_lrclib.buscar_letra(
            "In The End (Official Music Video)",
            "Linkin Park",
            "Hybrid Theory",
            session=sess,
            now_fn=lambda: now[0],
        )
        self.assertTrue(res2["found"])
        self.assertTrue(res2["cached"])
        self.assertEqual(len(calls), 2)

        # Falha de rede usa cache negativo por 5 min
        class BrokenSession:
            def __init__(self):
                self.n = 0

            def get(self, *_a, **_kw):
                self.n += 1
                raise TimeoutError("timeout")

        broken = BrokenSession()
        r_miss1 = letras_lrclib.buscar_letra("Unknown Song", "Artist", session=broken, now_fn=lambda: now[0])
        r_miss2 = letras_lrclib.buscar_letra("Unknown Song", "Artist", session=broken, now_fn=lambda: now[0] + 60.0)
        self.assertFalse(r_miss1["found"])
        self.assertTrue(r_miss2["cached"])
        self.assertEqual(broken.n, 1)


class MixerMediaRoutesAndStreamTests(unittest.TestCase):
    def _post(self, host, port, token, path, body):
        raw = json.dumps(body).encode("utf-8")
        conn = http.client.HTTPConnection(host, port, timeout=2.0)
        conn.request(
            "POST",
            path,
            body=raw,
            headers={
                "Host": f"{host}:{port}",
                "Content-Type": "application/json",
                "Content-Length": str(len(raw)),
                "X-ULTRON-Token": token,
            },
        )
        resp = conn.getresponse()
        data = json.loads(resp.read().decode("utf-8"))
        conn.close()
        return resp.status, data

    def _get(self, host, port, token, path):
        conn = http.client.HTTPConnection(host, port, timeout=2.0)
        conn.request("GET", path, headers={"Host": f"{host}:{port}", "X-ULTRON-Token": token})
        resp = conn.getresponse()
        data = json.loads(resp.read().decode("utf-8"))
        conn.close()
        return resp.status, data

    def test_rotas_audio_mixer_media_control_e_lyrics(self):
        import sessao
        sessao.desbloquear("pin")
        self.addCleanup(sessao.bloquear)
        token = secrets.token_urlsafe(32)
        runtime = DesktopRuntime(start_voice=False)
        server, base_url = create_server(runtime, token, port=0)
        th = threading.Thread(target=server.serve_forever, daemon=True)
        th.start()
        parsed = urlsplit(base_url)
        host, port = parsed.hostname, parsed.port
        try:
            mixer_payload = {
                "ok": True,
                "master_volume": 55,
                "master_muted": False,
                "mic_muted": False,
                "apps": [{"app": "Spotify", "key": "spotify", "volume": 80, "muted": False, "active": True}],
            }
            with patch.object(runtime, "audio_mixer_status", return_value=mixer_payload), \
                    patch.object(runtime, "audio_mixer_set", return_value={**mixer_payload, "master_volume": 40}) as m_set, \
                    patch.object(runtime, "media_control", return_value={"ok": True, "action": "play_pause"}) as m_media, \
                    patch.object(runtime, "media_lyrics", return_value={"found": True, "synced": [], "plain": "la la"}):
                st, data = self._get(host, port, token, "/api/v1/audio/mixer")
                self.assertEqual(st, 200)
                self.assertEqual(data["master_volume"], 55)

                st_bad, _ = self._post(host, port, token, "/api/v1/audio/mixer", {"target": "master", "volume": 150})
                self.assertEqual(st_bad, 400)

                st_ok, set_res = self._post(host, port, token, "/api/v1/audio/mixer", {"target": "master", "volume": 40})
                self.assertEqual(st_ok, 200)
                self.assertEqual(set_res["master_volume"], 40)
                m_set.assert_called_once()

                st_m_bad, _ = self._post(host, port, token, "/api/v1/media/control", {"action": "explode"})
                self.assertEqual(st_m_bad, 400)

                st_m_ok, m_res = self._post(host, port, token, "/api/v1/media/control", {"action": "play_pause"})
                self.assertEqual(st_m_ok, 200)
                self.assertTrue(m_res["ok"])
                m_media.assert_called_once_with("play_pause")

                st_lyr, lyr_res = self._get(host, port, token, "/api/v1/media/lyrics")
                self.assertEqual(st_lyr, 200)
                self.assertEqual(lyr_res["plain"], "la la")
        finally:
            runtime._stop.set()
            server.shutdown()
            server.server_close()
            th.join(timeout=2)

    def test_pico_wasapi_so_roda_quando_tocando_e_ilha_visivel_sem_fullscreen(self):
        rt = DesktopRuntime(start_voice=False)
        q = rt.subscribe_stream()
        try:
            snap_playing = {
                "core_running": True,
                "api_running": True,
                "media_session": {"title": "Song", "artist": "Art", "playing": True},
            }
            with patch.object(rt, "get_snapshot", return_value=snap_playing), \
                    patch.object(desktop_runtime, "_janela_tela_cheia_ativa", return_value=False), \
                    patch("audio_apps.obter_pico_saida_wasapi", return_value=0.64) as m_pico:
                rt.set_island_visibility(False, False, main_visible=True)
                rt._island_monitor_tick(agora=10.0)
                self.assertEqual(m_pico.call_count, 0)

                rt.set_island_visibility(True, False, main_visible=False)
                while not q.empty():
                    q.get_nowait()
                rt._island_monitor_tick(agora=12.0)
                self.assertEqual(m_pico.call_count, 1)
                ev_list = []
                while not q.empty():
                    ev_list.append(q.get_nowait())
                media_ev = next(e for e in ev_list if e["event"] == "island:media_live")
                self.assertEqual(media_ev["data"]["audio_level"], 0.64)
        finally:
            rt.unsubscribe_stream(q)

    def test_ai_stream_emite_start_delta_done_com_e_sem_voz_e_selo_fast_path(self):
        rt = DesktopRuntime(start_voice=False)
        q = rt.subscribe_stream()
        try:
            class FakeFastStream:
                registro = "neutro"
                resposta_pos_stream = False
                route = "fast_path"

                def __iter__(self):
                    yield "Volume ajustado."

            rt._security = SimpleNamespace(
                redigir=lambda s: s,
                log=SimpleNamespace(warning=lambda *_: None, error=lambda *_: None),
            )
            rt._cerebro = SimpleNamespace(
                processar_stream=lambda texto, confirmar, origem: (FakeFastStream(), lambda: "Volume ajustado."),
            )
            rt._commands.put(("op-fast-1", "comando", "aumenta o volume"))
            rt._commands.put(None)
            rt._command_loop()

            stream_events = []
            while not q.empty():
                item = q.get_nowait()
                if item["event"] == "island:ai_stream":
                    stream_events.append(item["data"])

            self.assertEqual([e["phase"] for e in stream_events], ["start", "delta", "done"])
            self.assertEqual(stream_events[1]["route"], "fast_path")
            self.assertEqual(stream_events[1]["badge"], "LOCAL // FAST-PATH")
            self.assertEqual(stream_events[2]["text"], "Volume ajustado.")

            # Fila legada continua recebendo apenas command_result primeiro
            legacy_ev = rt._events.get_nowait()
            self.assertEqual(legacy_ev["type"], "command_result")
            self.assertEqual(legacy_ev["execution_route"], "fast_path")
        finally:
            rt.unsubscribe_stream(q)


if __name__ == "__main__":
    unittest.main()
