"""Testes abrangentes de paridade U.L.T.R.O.N. Desktop <-> Mobile (v1.5.0 -> v1.7.4)."""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import subprocess
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import psutil
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import audio_apps
import cerebro
import cofre
import config
import disco_ops
import ferramentas
import headset_handoff
import mini_app_sandbox
import mobile_api
import mobile_bridge
import mobile_commands
import mobile_pairing
import processos_ops
import seguranca
import sessao
import skills
import spotify
import tarefas_longas
from audio_apps import SessaoAudio
from mobile_commands import CommandError, MobileCommandDispatcher


def _verify_resp_sig(raw_body: str, headers: dict, secret: str) -> bool:
    def _h(name: str) -> str:
        t = name.lower()
        for k, v in headers.items():
            if k.lower() == t:
                return str(v)
        return ""

    sig = _h("X-Ultron-Signature").strip()
    ts = _h("X-Ultron-Timestamp").strip()
    nonce = _h("X-Ultron-Nonce").strip()
    if not sig or not ts or not nonce:
        return False
    if sig.lower().startswith("sha256="):
        sig = sig[7:]
    expected = hmac.new(
        secret.encode("utf-8"),
        f"{ts}.{nonce}.{raw_body}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest().lower()
    return hmac.compare_digest(sig.lower(), expected)


class MobileSyncV174PairingAndAuthTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        raiz = Path(self.temp.name)
        self.pairing_file = raiz / "mobile_pairing.json"
        self.key_file = raiz / ".cofre.chave"
        self.cofre_file = raiz / "cofre.json"
        for p in (
            patch.object(config, "ARQUIVO_MOBILE_PAIRING", self.pairing_file),
            patch.object(config, "DIR_DADOS", raiz),
            patch.object(cofre, "ARQUIVO_CHAVE", self.key_file),
            patch.object(cofre, "ARQUIVO", self.cofre_file),
        ):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(lambda: setattr(seguranca, "SEGREDOS_MOBILE", ()))
        self.addCleanup(lambda: setattr(seguranca, "SEGREDOS_COFRE", ()))
        seguranca.parada.clear()

    def test_pairing_uri_ks1_e_json_equivalente_com_hosts_lan_local_tailscale(self):
        sec = mobile_pairing.gerar_segredo()
        ks_sec = mobile_pairing.gerar_segredo()

        for ok_url in (
            "http://192.168.1.40:8765",
            "http://10.0.0.15:8765",
            "http://172.16.5.20:8765",
            "http://ultron-pc.local:8765",
            "http://100.88.12.34:8765",
            "https://desktop.tail1234.ts.net:8765",
        ):
            uri = mobile_pairing.gerar_pairing_uri(
                lan_url=ok_url,
                device_id="galaxy-a34",
                shared_secret=sec,
                killswitch_secret=ks_sec,
            )
            qs = parse_qs(urlsplit(uri).query)
            self.assertEqual(qs["ks"][0], "1")
            self.assertEqual(qs["ks_secret"][0], ks_sec)

            parsed_uri = mobile_pairing.parse_pairing_payload(uri)
            self.assertEqual(parsed_uri["url"], ok_url)
            self.assertEqual(parsed_uri["device"], "galaxy-a34")
            self.assertEqual(parsed_uri["secret"], sec)
            self.assertEqual(parsed_uri["ks"], "1")
            self.assertEqual(parsed_uri["ks_secret"], ks_sec)
            self.assertTrue(parsed_uri["sync_killswitch"])

            js = mobile_pairing.gerar_pairing_json(
                lan_url=ok_url,
                device_id="galaxy-a34",
                shared_secret=sec,
                killswitch_secret=ks_sec,
            )
            parsed_json = mobile_pairing.parse_pairing_payload(json.dumps(js))
            self.assertEqual(parsed_json["url"], ok_url)
            self.assertEqual(parsed_json["ks_secret"], ks_sec)
            self.assertTrue(parsed_json["sync_killswitch"])

        uri_same = mobile_pairing.gerar_pairing_uri(
            lan_url="http://192.168.1.40:8765",
            device_id="galaxy-a34",
            shared_secret=sec,
            killswitch_secret=None,
        )
        self.assertEqual(parse_qs(urlsplit(uri_same).query)["ks"][0], "same")
        parsed_same = mobile_pairing.parse_pairing_payload(uri_same)
        self.assertEqual(parsed_same["ks_secret"], sec)
        self.assertTrue(parsed_same["sync_killswitch"])

        for bad_url in (
            "http://8.8.8.8:8765",
            "https://evil.example.com:8765",
            "http://localhost:8765",
            "http://127.0.0.1:8765",
            "http://169.254.169.254:8765",
            "http://0.0.0.0:8765",
        ):
            with self.assertRaises(ValueError):
                mobile_pairing.gerar_pairing_uri(
                    lan_url=bad_url,
                    device_id="galaxy-a34",
                    shared_secret=sec,
                )
            with self.assertRaises(ValueError):
                mobile_pairing.parse_pairing_payload(
                    json.dumps({"url": bad_url, "device": "galaxy-a34", "secret": sec})
                )

    def test_mobile_server_rejeita_bind_em_ip_publico(self):
        with self.assertRaises(ValueError):
            mobile_api.create_mobile_server(host="8.8.8.8", port=0, allow_non_private=False)
        with self.assertRaises(ValueError):
            mobile_api.create_mobile_server(host="1.1.1.1", port=0, allow_non_private=False)
        with self.assertRaises(ValueError):
            mobile_api.create_mobile_server(host="evil.example.com", port=0, allow_non_private=False)


class MobileSyncV174HttpCommandsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        raiz = Path(self.temp.name)
        self.pairing_file = raiz / "mobile_pairing.json"
        self.key_file = raiz / ".cofre.chave"
        self.cofre_file = raiz / "cofre.json"
        self.skills_base = raiz / "skills"
        self.skills_pend = self.skills_base / ".pendentes"
        self.skills_uso = self.skills_base / ".uso.json"
        self.bloco1_cfg = raiz / "bloco1.json"

        for p in (
            patch.object(config, "DIR_DADOS", raiz),
            patch.object(config, "ARQUIVO_MOBILE_PAIRING", self.pairing_file),
            patch.object(cofre, "ARQUIVO_CHAVE", self.key_file),
            patch.object(cofre, "ARQUIVO", self.cofre_file),
            patch.object(skills, "BASE", self.skills_base),
            patch.object(skills, "PENDENTES", self.skills_pend),
            patch.object(skills, "USO", self.skills_uso),
            patch.object(disco_ops, "ARQUIVO_CONFIG_BLOCO1", self.bloco1_cfg),
        ):
            p.start()
            self.addCleanup(p.stop)
        skills.invalidar()
        self.addCleanup(skills.invalidar)
        self.addCleanup(lambda: setattr(seguranca, "SEGREDOS_MOBILE", ()))
        self.addCleanup(lambda: setattr(seguranca, "SEGREDOS_COFRE", ()))
        self.addCleanup(mini_app_sandbox.encerrar_todos)
        seguranca.parada.clear()

        self.now_ts = 1_760_000_000.0
        self.media_keys: list[str] = []
        self.clipboard = ""
        self.dispatcher = MobileCommandDispatcher(
            send_media=self.media_keys.append,
            clipboard_copy=lambda t: setattr(self, "clipboard", t),
            clipboard_paste=lambda: self.clipboard,
            get_version=lambda: "3.1.0",
        )
        self.server, self.url = mobile_api.create_mobile_server(
            host="127.0.0.1",
            port=0,
            now_fn=lambda: self.now_ts,
            dispatcher=self.dispatcher,
        )
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop_server)

        self.pair = mobile_pairing.criar_ou_rotacionar(device_id="galaxy-a34", killswitch_separado=True)
        self.secret = self.pair["shared_secret"]

    def _stop_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def _call(self, command: str, args: dict | None = None):
        ts = str(int(self.now_ts * 1000))
        nc = secrets.token_hex(16)
        raw_body = json.dumps(
            {
                "device_id": "galaxy-a34",
                "command": command,
                "args": args or {},
                "timestamp": ts,
                "nonce": nc,
            },
            separators=(",", ":"),
        )
        sig = mobile_api.compute_command_signature(self.secret, ts, nc, raw_body)
        req = Request(
            f"{self.url}/api/mobile/command",
            data=raw_body.encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "X-Ultron-Device": "galaxy-a34",
                "X-Ultron-Timestamp": ts,
                "X-Ultron-Nonce": nc,
                "X-Ultron-Signature": sig,
            },
            method="POST",
        )
        try:
            with urlopen(req, timeout=4) as resp:
                raw = resp.read().decode("utf-8")
                hdrs = dict(resp.headers.items())
                self.assertTrue(_verify_resp_sig(raw, hdrs, self.secret), f"Resposta sem HMAC válido: {command}")
                return resp.status, json.loads(raw)
        except HTTPError as err:
            raw = err.read().decode("utf-8")
            hdrs = dict(err.headers.items())
            self.assertTrue(_verify_resp_sig(raw, hdrs, self.secret), f"Erro sem HMAC válido: {command}")
            return err.code, json.loads(raw)

    def test_ping_e_pc_status_com_bateria_e_janela_ativa(self):
        st_p, d_p = self._call("PING")
        self.assertEqual(st_p, 200)
        self.assertTrue(d_p["ok"])
        self.assertEqual(d_p["data"]["status"], "online")
        self.assertEqual(d_p["data"]["version"], "3.1.0")

        bat = types.SimpleNamespace(percent=84.5, power_plugged=True, secsleft=-2)
        with patch.object(psutil, "sensors_battery", return_value=bat), \
             patch.object(mobile_commands, "_obter_janela_ativa", return_value={"title": "VS Code", "pid": 1234, "executable": "Code.exe"}):
            st_s, d_s = self._call("PC_STATUS")
        self.assertEqual(st_s, 200)
        self.assertEqual(d_s["data"]["battery"]["percent"], 84.5)
        self.assertTrue(d_s["data"]["battery"]["plugged_in"])
        self.assertEqual(d_s["data"]["active_window"]["executable"], "Code.exe")

    def test_pc_spotify_web_api_e_fallback_midia(self):
        with patch.object(spotify, "configurado", return_value=False):
            st_st, d_st = self._call("PC_SPOTIFY", {"action": "status"})
            self.assertEqual(st_st, 200)
            self.assertFalse(d_st["data"]["configured"])

            st_nx, d_nx = self._call("PC_SPOTIFY", {"action": "next"})
            self.assertEqual(st_nx, 200)
            self.assertEqual(d_nx["data"]["mode"], "media_key_fallback")
            self.assertEqual(self.media_keys[-1], "nexttrack")

        with patch.object(spotify, "configurado", return_value=True), \
             patch.object(spotify, "estado", return_value={"tocando": True, "faixa": "Numb", "artista": "Linkin Park"}), \
             patch.object(spotify, "tocar", return_value="Tocando Numb — Linkin Park."), \
             patch.object(spotify, "controlar_player", return_value="Música pausada no Spotify."), \
             patch.object(spotify, "transferir_reproducao", return_value={"ok": True, "device_name": "Notebook"}), \
             patch.object(spotify, "tocar_playlist", return_value={"ok": True, "playlist": "Foco"}):
            st1, d1 = self._call("PC_SPOTIFY", {"action": "play", "query": "Numb"})
            self.assertEqual(st1, 200)
            self.assertIn("Numb", d1["data"]["message"])

            st2, d2 = self._call("PC_SPOTIFY", {"action": "transfer", "device": "Computer"})
            self.assertEqual(st2, 200)
            self.assertTrue(d2["data"]["ok"])
            self.assertEqual(d2["data"]["device_name"], "Notebook")

            st3, d3 = self._call("PC_SPOTIFY", {"action": "play_playlist", "playlist": "Foco"})
            self.assertEqual(st3, 200)
            self.assertTrue(d3["data"]["ok"])

    def test_pc_clipboard_pull_redige_tokens_e_preserva_texto_comum(self):
        seguranca.SEGREDOS_COFRE = ("cofre-ultra-secreto-999",)
        self.clipboard = (
            "chave=sk-proj1234567890abcdef "
            "google=AIzaSyDummyKey1234567890 "
            "auth=Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTYifQ.sig123456 "
            "mobile=" + self.secret + " cofre=cofre-ultra-secreto-999"
        )
        st, d = self._call("PC_CLIPBOARD_PULL")
        self.assertEqual(st, 200)
        txt = d["data"]["text"]
        self.assertTrue(d["data"]["redacted"])
        self.assertNotIn("sk-proj1234567890abcdef", txt)
        self.assertNotIn("AIzaSyDummyKey1234567890", txt)
        self.assertNotIn("eyJhbGciOiJIUzI1NiJ9", txt)
        self.assertNotIn(self.secret, txt)
        self.assertNotIn("cofre-ultra-secreto-999", txt)

        self.clipboard = "segredo-super-confidencial-123"
        st2, d2 = self._call("PC_CLIPBOARD_PULL")
        self.assertEqual(st2, 200)
        self.assertEqual(d2["data"]["text"], "segredo-super-confidencial-123")
        self.assertFalse(d2["data"]["redacted"])

    def test_pc_temp_e_pc_thermal(self):
        with patch.object(processos_ops, "_obter_temperatura_cpu", return_value=71.2), \
             patch.object(processos_ops, "_obter_temperatura_gpu", return_value=66.0):
            st, d = self._call("PC_TEMP")
        self.assertEqual(st, 200)
        self.assertEqual(d["data"]["cpu_celsius"], 71.2)
        self.assertEqual(d["data"]["gpu_celsius"], 66.0)
        self.assertEqual(d["data"]["thermal_state"], "normal")

        with patch.object(processos_ops, "proteger_temperatura", return_value={"sucesso": True, "temperatura": 86.0, "risco_throttling": True, "processos_limitados": 1, "simulacao": False}) as m_prot, \
             patch.object(processos_ops, "_obter_temperatura_gpu", return_value=74.0):
            st2, d2 = self._call("PC_THERMAL", {"mode": "protect", "limit_celsius": 80})
        self.assertEqual(st2, 200)
        self.assertTrue(d2["data"]["risco_throttling"])
        self.assertEqual(d2["data"]["thermal_state"], "critical")
        m_prot.assert_called_once_with(limite_celsius=80, simular=False)

    def test_pc_power_plan_listar_e_alternar(self):
        with patch.object(processos_ops, "listar_planos_energia", return_value={"sucesso": True, "ativo_guid": "g1", "ativo_nome": "Equilibrado", "planos": [{"id": "balanced", "active": True}]}):
            st_list, d_list = self._call("PC_POWER_PLAN", {"plan": "list"})
        self.assertEqual(st_list, 200)
        self.assertEqual(d_list["data"]["ativo_nome"], "Equilibrado")

        with patch.object(processos_ops, "gerenciar_plano_energia", return_value={"sucesso": True, "modo": "desempenho", "plano_guid": processos_ops.GUID_ALTO_DESEMPENHO}) as m_pwr:
            st_set, d_set = self._call("PC_POWER_PLAN", {"plan": "high_performance"})
        self.assertEqual(st_set, 200)
        self.assertEqual(d_set["data"]["modo"], "desempenho")
        m_pwr.assert_called_once_with(modo="desempenho", esquema="")

        st_bad, d_bad = self._call("PC_POWER_PLAN", {"plan": "invalid_plan"})
        self.assertEqual(st_bad, 400)
        self.assertEqual(d_bad["error"], "invalid_power_plan")

    def test_pc_app_volume_listar_e_ajustar(self):
        with patch.object(audio_apps, "listar_volumes_apps_dados", return_value={"ok": True, "apps": [{"app": "Spotify", "volume": 80, "muted": False}], "summary": "Spotify: 80%"}):
            st_l, d_l = self._call("PC_APP_VOLUME", {"action": "list"})
        self.assertEqual(st_l, 200)
        self.assertEqual(d_l["data"]["apps"][0]["app"], "Spotify")

        with patch.object(audio_apps, "controlar_volume_app", return_value="Volume de Spotify ajustado para 45%.") as m_vol:
            st_v, d_v = self._call("PC_APP_VOLUME", {"app": "spotify", "volume": 45})
        self.assertEqual(st_v, 200)
        self.assertIn("45%", d_v["data"]["message"])
        m_vol.assert_called_once_with("spotify", nivel=45, acao="definir")

    def test_pc_kill_frozen_protege_sistema(self):
        travadas = [
            {"hwnd": 1, "pid": 4444, "titulo": "App Travado", "exe": "travado.exe"},
            {"hwnd": 2, "pid": 888, "titulo": "Sistema", "exe": "svchost.exe"},
        ]
        mortos = []
        with patch.object(processos_ops, "_listar_janelas_travadas", return_value=travadas), \
             patch.object(processos_ops, "_encerrar_pid", side_effect=lambda pid: mortos.append(pid) or True):
            st, d = self._call("PC_KILL_FROZEN", {})
        self.assertEqual(st, 200)
        self.assertEqual(mortos, [4444])
        self.assertEqual(d["data"]["encerrados"], 1)
        self.assertEqual(d["data"]["ignorados_protegidos"], 1)

    def test_pc_backup_clean_disk_e_eject_usb(self):
        with patch.object(disco_ops, "executar_backup_incremental", return_value={"sucesso": True, "copiados": 3, "inalterados": 10, "total": 13, "erros": []}):
            st_b, d_b = self._call("PC_BACKUP", {})
        self.assertEqual(st_b, 200)
        self.assertEqual(d_b["data"]["copiados"], 3)

        with patch.object(disco_ops, "limpar_disco", return_value={"executado": True, "bytes_liberados": 2097152, "mb_liberados": 2.0, "simulado": False}):
            st_c, d_c = self._call("PC_CLEAN_DISK", {"scope": "temp"})
        self.assertEqual(st_c, 200)
        self.assertEqual(d_c["data"]["mb_liberados"], 2.0)

        with patch.object(disco_ops, "ejetar_usb_ocioso", return_value={"sucesso": True, "unidade": "E:\\", "erro": ""}):
            st_u, d_u = self._call("PC_EJECT_USB", {"drive": "E:"})
        self.assertEqual(st_u, 200)
        self.assertTrue(d_u["data"]["sucesso"])

        st_ubad, d_ubad = self._call("PC_EJECT_USB", {"drive": "C:\\Windows"})
        self.assertEqual(st_ubad, 400)
        self.assertEqual(d_ubad["error"], "invalid_drive")

    def test_pc_delegate_task_status_e_cancel_compat_mobile(self):
        fake_task = {
            "id": "abcdef123456",
            "perfil": "pesquisador",
            "objetivo": "Estudar normas NBR",
            "status": "executando",
        }
        with patch.object(tarefas_longas, "iniciar", return_value=fake_task) as m_init, \
             patch.object(tarefas_longas, "obter", return_value=fake_task), \
             patch.object(tarefas_longas, "cancelar", return_value={**fake_task, "status": "cancelada"}):
            st_d, d_d = self._call("PC_DELEGATE_TASK", {"query": "Estudar normas NBR", "objective": "Estudar normas NBR"})
            self.assertEqual(st_d, 200)
            self.assertEqual(d_d["data"]["task_id"], "abcdef123456")
            m_init.assert_called_once()

            st_s, d_s = self._call("PC_TASK_STATUS", {"task_id": "abcdef123456"})
            self.assertEqual(st_s, 200)
            self.assertEqual(d_s["data"]["task"]["id"], "abcdef123456")

            st_c, d_c = self._call("PC_TASK_CANCEL", {"task_id": "abcdef123456"})
            self.assertEqual(st_c, 200)
            self.assertEqual(d_c["data"]["cancelada"]["status"], "cancelada")

    def test_skills_e_exec_tool_e_mini_app(self):
        st_ls, d_ls = self._call("PC_LIST_SKILLS", {})
        self.assertEqual(st_ls, 200)
        ids = [s["id"] for s in d_ls["data"]["skills"]]
        self.assertIn("permutacao_do_fone", ids)

        st_sync, d_sync = self._call(
            "PC_SYNC_MOBILE_SKILLS",
            {"skills": [{"id": "modo_estudo", "slug": "modo_estudo", "title": "Modo Estudo", "actionCount": 2}]},
        )
        self.assertEqual(st_sync, 200)
        self.assertEqual(d_sync["data"]["synced"], 1)

        with patch.object(headset_handoff, "executar_permutacao", return_value={"ok": True, "skill": "permutacao_do_fone", "direction": "to_mobile", "dongle_disabled": True}) as m_perm:
            st_perm, d_perm = self._call("PC_RUN_SKILL", {"skill": "permutacao_do_fone", "direction": "to_mobile"})
        self.assertEqual(st_perm, 200)
        self.assertTrue(d_perm["data"]["dongle_disabled"])
        m_perm.assert_called_once_with(direction="to_mobile", headset="Attack Shark L30 Pro", origem="mobile")

        # Tool bloqueada -> 403; tool desconhecida -> 501
        st_blk, d_blk = self._call("PC_EXEC_TOOL", {"tool": "executar_comando", "params": {}})
        self.assertEqual(st_blk, 403)
        self.assertEqual(d_blk["error"], "tool_not_allowed")

        st_501, d_501 = self._call("PC_EXEC_TOOL", {"tool": "ferramenta_desconhecida", "params": {}})
        self.assertEqual(st_501, 501)
        self.assertEqual(d_501["error"], "tool_not_supported")

        # Fallback PC_EXEC_TOOL:listar_skills
        st_fb, d_fb = self._call("PC_EXEC_TOOL", {"tool": "listar_skills", "params": {}})
        self.assertEqual(st_fb, 200)
        self.assertIn("permutacao_do_fone", [s["id"] for s in d_fb["data"]["skills"]])

        # create_mini_app real via HTTP + verificacao de preferencia Tailscale
        st_ma, d_ma = self._call(
            "PC_EXEC_TOOL",
            {"tool": "create_mini_app", "params": {"title": "Calc Real", "ttl_seconds": 120}},
        )
        self.assertEqual(st_ma, 200)
        self.assertTrue(d_ma["data"]["sandbox_id"].startswith("miniapp_"))
        self.assertIn("token=", d_ma["data"]["url"])
        self.assertEqual(d_ma["data"]["ttl_seconds"], 120)
        mini_app_sandbox.encerrar_sandbox(d_ma["data"]["sandbox_id"])

        with patch.object(
            mini_app_sandbox,
            "criar_mini_app",
            return_value={
                "ok": True,
                "data": {
                    "sandbox_id": "miniapp_ts1234",
                    "url": "http://100.88.12.34:54321/?token=abc123def456",
                    "session_token": "abc123def456",
                    "ttl_seconds": 900,
                    "expires_at": "2026-12-01T21:30:00Z",
                },
            },
        ) as m_mini:
            res_ts = self.dispatcher.dispatch(
                "galaxy-a34",
                "PC_EXEC_TOOL",
                {"tool": "create_mini_app", "params": {"title": "Calc TS", "ttl_seconds": 120}},
                client_ip="100.88.12.99",
                local_ip="100.88.12.34",
            )
        self.assertTrue(res_ts["ok"])
        self.assertIn("100.88.12.34:", res_ts["data"]["url"])
        m_mini.assert_called_once_with(
            {"title": "Calc TS", "ttl_seconds": 120},
            lan_ip="100.88.12.34",
            prefer_tailscale=True,
        )


class HeadsetHandoffAndReverseBridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        raiz = Path(self.temp.name)
        p = patch.object(config, "DIR_DADOS", raiz)
        p.start()
        self.addCleanup(p.stop)
        seguranca.parada.clear()

    def test_headset_handoff_to_mobile_to_desktop_auto_e_prevencao_loop(self):
        pnp_json = json.dumps([
            {
                "InstanceId": "USB\\VID_1234&PID_5678\\ATTACKSHARK",
                "FriendlyName": "Attack Shark L30 Pro 2.4G Dongle",
                "Status": "OK",
                "Class": "USB",
            }
        ])
        chamadas = []

        def fake_runner(cmd, timeout=8.0):
            chamadas.append(cmd)
            if cmd[0] == "powershell" and "Get-PnpDevice" in cmd[-1]:
                return subprocess.CompletedProcess(cmd, 0, stdout=pnp_json, stderr="")
            return subprocess.CompletedProcess(cmd, 0, stdout="OK", stderr="")

        class FakeBridge:
            def __init__(self):
                self.enqueued = []

            def enqueue_and_wait(self, command, args=None, **_kwargs):
                self.enqueued.append((command, args))
                return {"ok": True, "message": "Bluetooth conectado."}

        br = FakeBridge()
        # Origem desktop + auto (Status=OK -> to_mobile) envia HEADSET_HANDOFF ao Mobile
        res_desk = headset_handoff.executar_permutacao(
            "auto",
            origem="desktop",
            runner=fake_runner,
            bridge=br,
            settle_s=0.0,
        )
        self.assertEqual(res_desk["direction"], "to_mobile")
        self.assertTrue(res_desk["dongle_disabled"])
        self.assertTrue(res_desk["mobile_notified"])
        self.assertEqual(len(br.enqueued), 1)
        self.assertEqual(br.enqueued[0][0], "HEADSET_HANDOFF")

        # Origem mobile -> NAO envia de volta (prevencao de loop)
        br.enqueued.clear()
        res_mob = headset_handoff.executar_permutacao(
            "to_mobile",
            origem="mobile",
            runner=fake_runner,
            bridge=br,
            settle_s=0.0,
        )
        self.assertTrue(res_mob["dongle_disabled"])
        self.assertFalse(res_mob["mobile_notified"])
        self.assertEqual(len(br.enqueued), 0)

        # Modo to_desktop reabilita dongle e transfere Spotify para Computer
        with patch.object(spotify, "configurado", return_value=True), \
             patch.object(spotify, "transferir_reproducao", return_value={"ok": True, "device_name": "DESKTOP-PC"}):
            res_pc = headset_handoff.executar_permutacao(
                "to_desktop",
                origem="mobile",
                runner=fake_runner,
                bridge=br,
                settle_s=0.0,
            )
        self.assertTrue(res_pc["dongle_enabled"])
        self.assertTrue(res_pc["spotify_transferred"])
        self.assertEqual(res_pc["spotify_device"], "DESKTOP-PC")

    def test_ponte_reversa_novos_comandos_e_atalho_voz_cerebro(self):
        self.assertEqual(mobile_bridge.validate_reverse_command("LIST_SKILLS", {}), ("LIST_SKILLS", {}))
        self.assertEqual(
            mobile_bridge.validate_reverse_command("RUN_SKILL", {"skill": "modo_estudo"}),
            ("RUN_SKILL", {"skill": "modo_estudo"}),
        )
        self.assertEqual(
            mobile_bridge.validate_reverse_command("HEADSET_HANDOFF", {"direction": "pro celular"}),
            ("HEADSET_HANDOFF", {"direction": "to_mobile"}),
        )
        self.assertEqual(
            mobile_bridge.validate_reverse_command("HEADSET_HANDOFF", {"direction": "pro pc"}),
            ("HEADSET_HANDOFF", {"direction": "to_desktop"}),
        )
        self.assertEqual(
            mobile_bridge.validate_reverse_command("CALL_PHONE", {"target": "Maria"}),
            ("CALL_PHONE", {"target": "Maria"}),
        )
        self.assertEqual(
            mobile_bridge.validate_reverse_command("WHATSAPP_CALL", {"target": "Maria", "video": True}),
            ("WHATSAPP_CALL", {"target": "Maria", "video": True}),
        )
        self.assertIn("CALL_PHONE", mobile_bridge.SENSITIVE_MOBILE_COMMANDS)
        self.assertIn("WHATSAPP_CALL", mobile_bridge.SENSITIVE_MOBILE_COMMANDS)

        self.assertEqual(cerebro._acao_rapida("Permute a conexão do fone"), "permutacao_fone:auto")
        self.assertEqual(cerebro._acao_rapida("Troque a conexão do fone pro celular"), "permutacao_fone:to_mobile")
        self.assertEqual(cerebro._acao_rapida("Permutar a conexão do fone pro PC"), "permutacao_fone:to_desktop")

        chamadas = []
        with patch.object(ferramentas, "executar", side_effect=lambda n, a, _c, o: chamadas.append((n, a, o)) or "Dongle desconectado."):
            resp = cerebro.processar("Permute a conexão do fone pro celular", lambda _m, _p: True, "desktop")
        self.assertIn("Dongle desconectado", resp)
        self.assertEqual(chamadas, [("permutacao_do_fone", {"direcao": "to_mobile"}, "desktop")])


if __name__ == "__main__":
    unittest.main()
