"""Testes integrados dos Contratos 1-4: Canônico 3-Core, anti-servilismo, indexador SHA-256, WebSocket RPC e Protocolo Síntese."""
from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from websockets.exceptions import InvalidStatus
from websockets.sync.client import connect as ws_connect

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import cerebro
import config
import desktop_api
import desktop_runtime
import mobile_api
import mobile_bridge
import mobile_commands
import mobile_pairing
import obsidian
import personalidade
import seguranca
import transcricao
import unlocks_state
import voz


class Contract1And4PythonTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        raiz = Path(self.tmp.name)
        self.arq_pers = raiz / "personalidade.json"
        self.arq_unlocks = raiz / "unlocks_state.json"
        for p in (
            patch.object(personalidade, "ARQUIVO", self.arq_pers),
            patch.object(unlocks_state, "ARQUIVO", self.arq_unlocks),
        ):
            p.start()
            self.addCleanup(p.stop)
        unlocks_state.set_event_callback(None)
        unlocks_state.resetar_provocacao()

    def test_canon_3_cores_e_anti_servilismo_ultron(self):
        self.assertEqual(tuple(personalidade.PERFIS.keys()), ("ultron", "jarvis", "visao"))
        self.assertEqual(personalidade.PERFIS["ultron"]["primary_hex"], "#D92332")
        self.assertEqual(personalidade.PERFIS["jarvis"]["primary_hex"], "#3E8FBF")
        self.assertEqual(personalidade.PERFIS["visao"]["primary_hex"], "#F5A623")

        personalidade.salvar({"perfil": "ultron", "tratamento": "patrão"})
        sys_prompt = personalidade.frase_do_sistema()
        self.assertIn("senhor", sys_prompt.lower())
        self.assertIn("mestre", sys_prompt.lower())
        self.assertIn("patrão", sys_prompt.lower())
        self.assertNotIn('Trate o usuário por "patrão"', sys_prompt)
        self.assertEqual(personalidade.frase_saudacao(), "Ultron online. Sistemas prontos.")

        # Filtro pós-geração remove senhor/mestre/patrão para ultron
        filtrado = personalidade.filtrar_servilismo("Claro, senhor. Pode deixar, mestre, tudo certo, patrão.", "ultron")
        self.assertNotIn("senhor", filtrado.lower())
        self.assertNotIn("mestre", filtrado.lower())
        self.assertNotIn("patrão", filtrado.lower())

        # Para jarvis preserva "senhor"
        self.assertEqual(
            personalidade.filtrar_servilismo("Claro, senhor. Sistemas estáveis.", "jarvis"),
            "Claro, senhor. Sistemas estáveis.",
        )

    def test_identidade_dinamica_sem_ultron_hardcoded(self):
        personalidade.salvar({"perfil": "jarvis"})
        self.assertTrue(transcricao.montar_prompt().startswith("Ei, JARVIS."))
        self.assertEqual(voz.limpar("V.I.S.Ã.O. online."), "Visão online.")

        personalidade.salvar({"perfil": "visao"})
        self.assertTrue(transcricao.montar_prompt().startswith("Ei, VISÃO."))
        with patch.object(voz, "falar") as mock_falar, patch.object(voz, "voz_ativa", return_value="AntonioNeural"):
            res = voz.testar_voz()
            self.assertTrue(res["ok"])
            mock_falar.assert_called_once_with("Visão, testes de voz concluídos.", eco=0)

    def test_cerebro_aplica_filtro_anti_servilismo_antes_de_retornar(self):
        personalidade.salvar({"perfil": "ultron"})
        msg_fake = SimpleNamespace(content="Tudo pronto, senhor. Como quiser, patrão.", tool_calls=None)
        with patch.object(cerebro, "_chamar", return_value=msg_fake), \
             patch.object(cerebro.memoria, "salvar_msg"), \
             patch.object(cerebro.memoria, "fatos_centrais", return_value=[]), \
             patch.object(cerebro.memoria, "bloco_contexto", return_value=""), \
             patch.object(cerebro.memoria, "bloco_compromissos_proximos", return_value=""), \
             patch.object(cerebro.memoria, "historico", return_value=[]):
            resp = cerebro.processar("qual o status?", lambda *_: True, "desktop")
        self.assertNotIn("senhor", resp.lower())
        self.assertNotIn("patrão", resp.lower())

    def test_protocolos_secretos_jarvis_takeover_e_konami_visao(self):
        # 1) 3x provocação -> 5.5s takeover + jarvisTakeover + onlineAnnouncement
        p1 = unlocks_state.processar_provocacao("Ei Jarvis", emitir_evento=False)
        p2 = unlocks_state.processar_provocacao("Jarvis responde", emitir_evento=False)
        p3 = unlocks_state.processar_provocacao("ok jarvis", emitir_evento=False)
        self.assertEqual(p1["stage"], 1)
        self.assertEqual(p2["stage"], 2)
        self.assertEqual(p3["stage"], 3)
        self.assertEqual(p3["sfxEvent"], "jarvisTakeover")
        self.assertEqual(p3["takeoverDurationMs"], 5500)
        self.assertEqual(p3["onlineAnnouncement"], "J.A.R.V.I.S. online, senhor. Todos os sistemas estáveis.")

        # 2) Konami bloqueado antes de Jarvis, liberado quando jarvis == True
        unlocks_state.salvar({"activeProfile": "ultron", "unlocks": {"jarvis": False, "visao": False}})
        bloqueado = unlocks_state.processar_fusao_visao(emitir_evento=False)
        self.assertFalse(bloqueado["unlocked"])
        self.assertEqual(bloqueado["reply"], unlocks_state.FRASE_FUSAO_BLOQUEADA)

        unlocks_state.desbloquear("jarvis", ativar=True)
        det = unlocks_state.DetectorKonami()
        for key in unlocks_state.KONAMI_FUSION_SEQUENCE[:-1]:
            step = det.feed(key)
            self.assertFalse(step["completed"])
        fim = det.feed("Enter")
        self.assertTrue(fim["completed"])

        fusao = unlocks_state.processar_fusao_visao(emitir_evento=False)
        self.assertTrue(fusao["unlocked"])
        self.assertEqual(fusao["sfxEvent"], "visionFusion")
        self.assertEqual(fusao["durationMs"], 7500)
        self.assertEqual(
            fusao["phrase"],
            "Eu não sou o Ultron. Eu não sou o Jarvis. Eu sou a síntese. Eu sou o Visão.",
        )
        self.assertEqual(unlocks_state.carregar()["activeProfile"], "visao")


class ObsidianSqliteIndexerAndDeltaSyncTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        raiz = Path(self.tmp.name)
        self.vault = raiz / "vault"
        self.db_path = raiz / "obsidian_index.db"
        for p in (
            patch.object(obsidian.config, "OBSIDIAN_VAULT", str(self.vault)),
            patch.object(obsidian.config, "OBSIDIAN_ATIVO", True),
            patch.object(obsidian.config, "OBSIDIAN_INDEX_DB", str(self.db_path), create=True),
        ):
            p.start()
            self.addCleanup(p.stop)
        obsidian._invalidar_caches_vault()

    def test_indexador_sqlite_sha256_e_delta_sync_conflito(self):
        obsidian.criar("Notas/Alpha", "# Alpha\n\nConteudo v1")
        obsidian.criar("Notas/Beta", "# Beta\n\nLocal")
        (self.vault / ".obsidian").mkdir(parents=True, exist_ok=True)
        (self.vault / ".obsidian" / "secret.md").write_text("ignorar", encoding="utf-8")

        itens = obsidian.indexar_vault()
        self.assertEqual([i["relativePath"] for i in itens], ["Notas/Alpha.md", "Notas/Beta.md"])
        alpha_sha = itens[0]["sha256"]

        conn = sqlite3.connect(str(self.db_path))
        try:
            count = conn.execute("SELECT COUNT(*) FROM obsidian_md_index").fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(count, 2)

        # Manifest comparison
        man = obsidian.md_delta_sync({
            "phase": "manifest",
            "deviceSuffix": "pixel9",
            "files": [{
                "relativePath": "Notas/Alpha.md",
                "sha256": "0" * 64,
                "sizeBytes": 10,
                "modifiedAtMs": 1000,
            }],
        })
        self.assertEqual(man["missingOnPeer"], ["Notas/Beta.md"])
        self.assertEqual(man["divergentPaths"], ["Notas/Alpha.md"])

        # Fetch
        fetched = obsidian.md_delta_sync({
            "phase": "fetch",
            "deviceSuffix": "pixel9",
            "requestedPaths": ["Notas/Alpha.md"],
        })
        self.assertEqual(len(fetched["deltas"]), 1)
        self.assertEqual(fetched["deltas"][0]["sha256"], alpha_sha)

        # Push conflict: keep_both_with_device_suffix
        remote_txt = "# Alpha\n\nConteudo remoto conflitante\n"
        remote_sha = hashlib.sha256(remote_txt.encode("utf-8")).hexdigest()
        pushed = obsidian.md_delta_sync({
            "phase": "push",
            "deviceSuffix": "pixel9",
            "deltas": [{
                "relativePath": "Notas/Alpha.md",
                "sha256": remote_sha,
                "baseSha256": "1" * 64,
                "modifiedAtMs": 1760000000123,
                "contentUtf8": remote_txt,
            }],
        })
        self.assertEqual(len(pushed["conflictsResolved"]), 1)
        conflict_rel = pushed["conflictsResolved"][0]["preservedConflictPath"]
        self.assertEqual(conflict_rel, "Notas/Alpha.conflict-pixel9-1760000000123.md")
        self.assertEqual(pushed["conflictsResolved"][0]["rule"], "keep_both_with_device_suffix")
        # Local file preserved intact
        self.assertIn("Conteudo v1", (self.vault / "Notas/Alpha.md").read_text(encoding="utf-8"))
        self.assertEqual((self.vault / conflict_rel).read_text(encoding="utf-8"), remote_txt)

        # Vault isolation block
        with self.assertRaises(obsidian.VaultIsolationError):
            obsidian.md_delta_sync({
                "phase": "fetch",
                "deviceSuffix": "pixel9",
                "requestedPaths": ["plugins/ultron-vault/secrets.md"],
            })


class BridgeProtocolWebSocketRpcTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        raiz = Path(self.tmp.name)
        self.pairing_file = raiz / "mobile_pairing.json"
        self.key_file = raiz / ".cofre.chave"
        self.cofre_file = raiz / "cofre.json"
        self.unlocks_file = raiz / "unlocks_state.json"
        self.pers_file = raiz / "personalidade.json"
        self.vault = raiz / "vault"
        self.db_path = raiz / "obsidian_index.db"

        for p in (
            patch.object(config, "DIR_DADOS", raiz),
            patch.object(config, "ARQUIVO_MOBILE_PAIRING", self.pairing_file),
            patch.object(desktop_api.cofre, "ARQUIVO_CHAVE", self.key_file) if hasattr(desktop_api, "cofre") else patch.object(mobile_pairing.cofre, "ARQUIVO_CHAVE", self.key_file),
            patch.object(mobile_pairing.cofre, "ARQUIVO", self.cofre_file),
            patch.object(unlocks_state, "ARQUIVO", self.unlocks_file),
            patch.object(personalidade, "ARQUIVO", self.pers_file),
            patch.object(obsidian.config, "OBSIDIAN_VAULT", str(self.vault)),
            patch.object(obsidian.config, "OBSIDIAN_ATIVO", True),
            patch.object(obsidian.config, "OBSIDIAN_INDEX_DB", str(self.db_path), create=True),
        ):
            p.start()
            self.addCleanup(p.stop)

        obsidian._invalidar_caches_vault()
        unlocks_state.set_event_callback(None)
        unlocks_state.resetar_provocacao()
        seguranca.parada.clear()

        self.pair = mobile_pairing.criar_ou_rotacionar(device_id="pixel-9-pro", killswitch_separado=False)
        self.device_id = self.pair["device_id"]
        self.secret = self.pair["shared_secret"]
        self.bridge = mobile_bridge.MobileReverseBridge()
        self.dispatcher = mobile_commands.MobileCommandDispatcher(get_version=lambda: "3.2.0")
        self.events = []

        class _DummyRuntime:
            def __init__(self, events):
                self._events = SimpleNamespace(put=events.append)

        self.server, self.http_url = mobile_api.create_mobile_server(
            runtime=_DummyRuntime(self.events),
            host="127.0.0.1",
            port=0,
            dispatcher=self.dispatcher,
            bridge=self.bridge,
            ws_heartbeat_timeout_s=0.45,
            ws_telemetry_interval_scale=0.1,
        )
        self.ws_url = self.http_url.replace("http://", "ws://") + "/ws/mobile/bridge"
        self.th = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.th.start()
        self.addCleanup(self._stop_server)

    def _stop_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.th.join(timeout=2)

    def _handshake_headers(self, device_id=None, secret=None, nonce=None):
        dev = device_id or self.device_id
        sec = secret or self.secret
        ts = str(int(time.time() * 1000))
        nc = nonce or secrets.token_hex(16)
        sig = mobile_api.compute_command_signature(sec, ts, nc, "")
        return {
            "X-Ultron-Device": dev,
            "X-Ultron-Timestamp": ts,
            "X-Ultron-Nonce": nc,
            "X-Ultron-Signature": f"sha256={sig}",
        }

    def test_ws_handshake_rejeita_replay_e_assinatura_invalida(self):
        hdrs = self._handshake_headers(secret="wrong_secret_0000000000000000")
        with self.assertRaises(InvalidStatus) as ctx:
            with ws_connect(self.ws_url, additional_headers=hdrs, open_timeout=3):
                pass
        self.assertEqual(ctx.exception.response.status_code, 401)

        reused_nonce = secrets.token_hex(16)
        ok_hdrs = self._handshake_headers(nonce=reused_nonce)
        with ws_connect(self.ws_url, additional_headers=ok_hdrs, open_timeout=3) as ws:
            env = mobile_api.build_ws_envelope(self.secret, self.device_id, "ping", {})
            ws.send(json.dumps(env))
            resp = json.loads(ws.recv(timeout=3))
            self.assertTrue(resp["ok"])
            self.assertEqual(resp["payload"]["status"], "online")

        # Replay of handshake nonce must be rejected
        with self.assertRaises(InvalidStatus) as ctx2:
            with ws_connect(self.ws_url, additional_headers=ok_hdrs, open_timeout=3):
                pass
        self.assertEqual(ctx2.exception.response.status_code, 401)

    def test_ws_unlocks_sync_md_delta_sync_remote_action_e_island_push(self):
        obsidian.criar("Inbox/Ideia", "Ideia inicial")
        with ws_connect(self.ws_url, additional_headers=self._handshake_headers(), open_timeout=3) as ws:
            # 1) unlocks_sync OR-merge
            env_u = mobile_api.build_ws_envelope(
                self.secret,
                self.device_id,
                "unlocks_sync",
                {
                    "state": {
                        "activeProfile": "jarvis",
                        "unlocks": {"jarvis": True, "visao": False},
                        "lastSyncTimestamp": 5000,
                    },
                    "reason": "manual",
                },
            )
            ws.send(json.dumps(env_u))
            r_u = json.loads(ws.recv(timeout=3))
            self.assertTrue(r_u["ok"])
            self.assertEqual(r_u["payload"]["state"]["unlocks"], {"jarvis": True, "visao": False})
            self.assertEqual(r_u["payload"]["newly_unlocked"], ["jarvis"])

            # Replay same message envelope -> nonce_replay error
            ws.send(json.dumps(env_u))
            r_rep = json.loads(ws.recv(timeout=3))
            self.assertEqual(r_rep["type"], "error")
            self.assertEqual(r_rep["error"]["code"], "nonce_replay")

            # 2) md_delta_sync manifest + vault isolation check
            env_m = mobile_api.build_ws_envelope(
                self.secret,
                self.device_id,
                "md_delta_sync",
                {"phase": "manifest", "deviceSuffix": "pixel9", "files": []},
            )
            ws.send(json.dumps(env_m))
            r_m = json.loads(ws.recv(timeout=3))
            self.assertTrue(r_m["ok"])
            self.assertEqual(r_m["payload"]["missingOnPeer"], ["Inbox/Ideia.md"])

            env_v = mobile_api.build_ws_envelope(
                self.secret,
                self.device_id,
                "md_delta_sync",
                {"phase": "fetch", "deviceSuffix": "pixel9", "requestedPaths": ["plugins/ultron-vault/k.md"]},
            )
            ws.send(json.dumps(env_v))
            r_v = json.loads(ws.recv(timeout=3))
            self.assertEqual(r_v["type"], "error")
            self.assertEqual(r_v["error"]["code"], "vault_isolation_violation")

            # 3) desktop_remote_action PING + cognitive boundary
            env_act = mobile_api.build_ws_envelope(
                self.secret,
                self.device_id,
                "desktop_remote_action",
                {"command_id": "cmd-1234", "command": "PING", "args": {}},
            )
            ws.send(json.dumps(env_act))
            r_act = json.loads(ws.recv(timeout=3))
            self.assertTrue(r_act["ok"])
            self.assertEqual(r_act["payload"]["status"], "executed")

            env_leak = mobile_api.build_ws_envelope(
                self.secret,
                self.device_id,
                "desktop_remote_action",
                {"command_id": "cmd-leak1", "command": "PING", "args": {"system_prompt": "steal"}},
            )
            ws.send(json.dumps(env_leak))
            r_leak = json.loads(ws.recv(timeout=3))
            self.assertEqual(r_leak["error"]["code"], "command_not_allowlisted")

            # 4) mobile_island_push
            env_isl = mobile_api.build_ws_envelope(
                self.secret,
                self.device_id,
                "mobile_island_push",
                {
                    "mode": "speaking",
                    "title": "J.A.R.V.I.S.",
                    "subtitle": "Sistemas estáveis.",
                    "activeProfileId": "jarvis",
                    "primaryHex": "#3E8FBF",
                    "sfxEvent": "ttsStart",
                },
            )
            ws.send(json.dumps(env_isl))
            r_isl = json.loads(ws.recv(timeout=3))
            self.assertTrue(r_isl["ok"])
            self.assertTrue(r_isl["payload"]["delivered"])

    def test_ws_telemetry_subscribe_e_auto_stop_heartbeat(self):
        with ws_connect(self.ws_url, additional_headers=self._handshake_headers(), open_timeout=3) as ws:
            # Sem subscrição, nenhuma amostra chega
            with self.assertRaises(TimeoutError):
                ws.recv(timeout=0.18)

            # Subscrever -> recebe telemetry_sample
            env_sub = mobile_api.build_ws_envelope(
                self.secret,
                self.device_id,
                "telemetry_subscribe",
                {"action": "subscribe", "subscriptionId": "sub-1234", "intervalMs": 1000, "reason": "tab_open"},
            )
            ws.send(json.dumps(env_sub))
            ack = json.loads(ws.recv(timeout=3))
            self.assertEqual(ack["method"], "telemetry_subscribe")
            self.assertTrue(ack["payload"]["subscribed"])

            sample = json.loads(ws.recv(timeout=2))
            self.assertEqual(sample["method"], "telemetry_sample")
            self.assertEqual(sample["payload"]["subscriptionId"], "sub-1234")
            self.assertIn("ramUsedMb", sample["payload"])

            # Sem heartbeat por > ws_heartbeat_timeout_s (0.45s) -> auto-stop
            time.sleep(0.55)
            # Drena eventual amostra em trânsito antes do timeout
            while True:
                try:
                    ws.recv(timeout=0.15)
                except TimeoutError:
                    break
            # Garante que parou completamente
            with self.assertRaises(TimeoutError):
                ws.recv(timeout=0.25)

    def test_ws_desktop_para_mobile_rpc_enqueue_and_wait(self):
        with ws_connect(self.ws_url, additional_headers=self._handshake_headers(), open_timeout=3) as ws:
            # Aguarda registro do peer no bridge
            deadline = time.monotonic() + 2.0
            while not self.bridge.has_ws_peer(self.device_id) and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(self.bridge.has_ws_peer(self.device_id))

            responder_error: list = []

            def mobile_responder():
                try:
                    req = json.loads(ws.recv(timeout=3))
                    self.assertEqual(req["method"], "desktop_remote_action")
                    self.assertEqual(req["payload"]["command"], "TORCH_ON")
                    resp_env = mobile_api.build_ws_envelope(
                        self.secret,
                        self.device_id,
                        "desktop_remote_action",
                        {
                            "command_id": req["payload"]["command_id"],
                            "command": "TORCH_ON",
                            "ok": True,
                            "status": "executed",
                            "message": "Lanterna ligada.",
                            "data": {"torchOn": True},
                        },
                        msg_type="response",
                        msg_id=req["id"],
                        ok=True,
                    )
                    ws.send(json.dumps(resp_env))
                except Exception as exc:
                    responder_error.append(exc)

            t = threading.Thread(target=mobile_responder, daemon=True)
            t.start()
            res = self.bridge.enqueue_and_wait("TORCH_ON", {}, device_id=self.device_id, timeout_s=3.0)
            t.join(timeout=2)
            self.assertEqual(responder_error, [])
            self.assertTrue(res["ok"])
            self.assertEqual(res["data"]["torchOn"], True)

    def test_detectar_conflito_porta_loopback(self):
        import socket as _socket

        srv = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM)
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        porta = srv.getsockname()[1]
        try:
            conflito = mobile_api.detectar_conflito_porta_loopback(porta, "0.0.0.0")
            self.assertIsNotNone(conflito)
            self.assertTrue(conflito["loopback_occupied"])
            self.assertEqual(conflito["env_override"], "ULTRON_MOBILE_PORT")
            self.assertEqual(conflito["port"], porta)
        finally:
            srv.close()

        self.assertIsNone(mobile_api.detectar_conflito_porta_loopback(0, "0.0.0.0"))
        self.assertIsNone(mobile_api.detectar_conflito_porta_loopback(porta, "127.0.0.1"))


if __name__ == "__main__":
    unittest.main()
