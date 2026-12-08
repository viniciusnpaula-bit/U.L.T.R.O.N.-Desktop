"""Suíte obrigatória P0.2: Onboarding em 7 etapas, Modo de Diagnóstico e Cofre DPAPI."""
from __future__ import annotations

import http.client
import json
import secrets
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import cerebro
import cofre
import config
import desktop
import desktop_api
import desktop_runtime
import diagnostico
import seguranca
import sessao


class OnboardingP02Tests(unittest.TestCase):
    def setUp(self):
        sessao.bloquear()
        self.addCleanup(sessao.bloquear)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.orig_paths = (
            config.ARQUIVO_ONBOARDING,
            config.ARQUIVO_COFRE,
            config.ARQUIVO_PREFS_MIC,
            config.DIR_DADOS,
            config.DIR_LOGS,
            config.PIN,
            getattr(config, "PIN_HASH", ""),
            dict(config.CHAVES),
            list(config.PROVEDORES),
        )
        config.DIR_DADOS = self.root / "dados"
        config.DIR_LOGS = self.root / "logs"
        config.ARQUIVO_ONBOARDING = config.DIR_DADOS / "onboarding.json"
        config.ARQUIVO_COFRE = config.DIR_DADOS / "cofre.dpapi"
        config.ARQUIVO_PREFS_MIC = config.DIR_DADOS / "microphone.json"
        config.PIN = ""
        config.PIN_HASH = ""
        for k in config.CHAVES:
            config.CHAVES[k] = ""

    def tearDown(self):
        (
            config.ARQUIVO_ONBOARDING,
            config.ARQUIVO_COFRE,
            config.ARQUIVO_PREFS_MIC,
            config.DIR_DADOS,
            config.DIR_LOGS,
            config.PIN,
            config.PIN_HASH,
            chaves,
            provedores,
        ) = self.orig_paths
        config.CHAVES.clear()
        config.CHAVES.update(chaves)
        config.PROVEDORES[:] = provedores

    def test_01_desktop_inicia_sem_chave_ia_em_modo_diagnostico(self):
        src = (ROOT / "desktop.py").read_text(encoding="utf-8")
        self.assertNotIn("if not any(config.CHAVES.values()):", src)
        with patch.object(cerebro, "_loop", side_effect=RuntimeError("no key")):
            resp = cerebro.processar("olá", None, "desktop")
        self.assertIn("Modo de Diagnóstico", resp)
        self.assertNotIn("erro_nuvem", resp)

    def test_02_fluxo_completo_onboarding_e_travamento_pos_conclusao(self):
        rt = desktop_runtime.DesktopRuntime(start_voice=False)
        token = secrets.token_urlsafe(32)
        server, url = desktop_api.create_server(rt, token, host="127.0.0.1", port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            host_port = url.replace("http://", "")
            headers = {"Host": host_port, "X-ULTRON-Token": token, "Content-Type": "application/json"}

            def req(method, path, body=None):
                conn = http.client.HTTPConnection(host_port, timeout=3)
                conn.request(method, path, body=(json.dumps(body) if body is not None else None), headers=headers)
                r = conn.getresponse()
                data = json.loads(r.read().decode("utf-8"))
                conn.close()
                return r.status, data

            st0, info0 = req("GET", "/api/v1/onboarding")
            self.assertEqual(st0, 200)
            self.assertFalse(info0["completed"])
            self.assertTrue(info0["diagnostic_mode"])

            # Salva chave no cofre durante setup sem expor segredo na resposta
            chave_fake = "AIzaTestKeyOnboarding1234567890"
            with patch.object(cofre, "guardar") as m_guard, patch.object(cofre, "status", return_value={"gemini": True}):
                st1, d1 = req("POST", "/api/v1/onboarding/provider", {"provider": "gemini", "api_key": chave_fake, "make_primary": True})
            self.assertEqual(st1, 200)
            m_guard.assert_called_once_with("gemini", chave_fake)
            self.assertNotIn(chave_fake, json.dumps(d1))

            # Configura PIN via onboarding_set_pin -> hash PBKDF2
            with patch.object(cofre, "guardar_pin_hash") as m_pin:
                st2, d2 = req("POST", "/api/v1/onboarding/pin", {"pin": "654321"})
            self.assertEqual(st2, 200)
            self.assertTrue(d2["ok"])
            self.assertTrue(m_pin.called)
            saved_hash = m_pin.call_args.args[0]
            self.assertTrue(saved_hash.startswith("pbkdf2_sha256$"))
            self.assertNotIn("654321", saved_hash)

            # Conclui onboarding
            st3, d3 = req("POST", "/api/v1/onboarding/complete", {"diagnostic_mode": False, "skipped_steps": []})
            self.assertEqual(st3, 200)
            self.assertTrue(d3["status"]["completed"])

            # Após conclusão e sessão bloqueada, rotas de setup pre-auth ficam fechadas
            sessao.bloquear()
            st4, _ = req("POST", "/api/v1/onboarding/provider", {"provider": "groq", "api_key": "gsk_12345678901234567890"})
            self.assertEqual(st4, 403)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_03_diagnostico_estruturado_e_microfone_rms(self):
        rep = diagnostico.diagnosticar_estruturado()
        self.assertIn("obrigatorios", rep)
        self.assertIn("opcionais", rep)
        opt_ids = {item["id"] for item in rep["opcionais"]}
        self.assertTrue({"ia", "audio", "obsidian", "spotify", "telegram", "mobile"}.issubset(opt_ids))

        rt = desktop_runtime.DesktopRuntime(start_voice=False)
        with patch("voz.testar_microfone", return_value={"capturando": True, "nivel": 0.12}):
            mic_res = rt.microfone_testar()
        self.assertTrue(mic_res["ok"])
        self.assertEqual(mic_res["qualidade"], "bom")

    def test_04_upgrade_legado_nao_bloqueia_instalacao_existente(self):
        config.PIN_HASH = seguranca.gerar_pin_hash("123456")
        rt = desktop_runtime.DesktopRuntime(start_voice=False)
        st = rt.onboarding_status()
        self.assertTrue(st["completed"])
        self.assertTrue(st["legacy_upgraded"])

    def test_05_pos_conclusao_provider_exige_alto_e_pin_exige_current_pin_e_critico(self):
        rt = desktop_runtime.DesktopRuntime(start_voice=False)
        rt.onboarding_complete(diagnostic_mode=True, skipped_steps=[])
        config.PIN_HASH = seguranca.gerar_pin_hash("135790")
        sessao.desbloquear("pin")

        token = secrets.token_urlsafe(32)
        server, url = desktop_api.create_server(rt, token, host="127.0.0.1", port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            host_port = url.replace("http://", "")
            headers = {"Host": host_port, "X-ULTRON-Token": token, "Content-Type": "application/json"}

            def req(method, path, body=None):
                conn = http.client.HTTPConnection(host_port, timeout=3)
                conn.request(method, path, body=(json.dumps(body) if body is not None else None), headers=headers)
                r = conn.getresponse()
                data = json.loads(r.read().decode("utf-8"))
                conn.close()
                return r.status, data

            # Reabrir onboarding não reabre setup inicial
            st_reopen, d_reopen = req("POST", "/api/v1/onboarding/reopen", {})
            self.assertEqual(st_reopen, 200)
            self.assertTrue(d_reopen["status"]["completed"])
            self.assertFalse(rt.onboarding_open_for_setup())

            stop_resp = threading.Event()
            decisao = {"approved": False, "pin": None}

            def responder():
                while not stop_resp.is_set():
                    for ev in rt.poll_events():
                        if ev.get("type") == "confirmation_request":
                            req(
                                "POST",
                                "/api/v1/confirmations",
                                {
                                    "request_id": ev["request_id"],
                                    "approved": decisao["approved"],
                                    "pin": decisao["pin"],
                                    "operation_digest": ev.get("operation_digest"),
                                },
                            )
                    stop_resp.wait(0.01)

            resp_t = threading.Thread(target=responder, daemon=True)
            resp_t.start()
            try:
                # Salvar api_key após onboarding concluído exige ALTO (negado -> 403 sem gravar no cofre)
                with patch.object(cofre, "guardar") as m_guard:
                    st_prov, d_prov = req(
                        "POST",
                        "/api/v1/onboarding/provider",
                        {"provider": "gemini", "api_key": "AIzaPosOnboardingKey12345"},
                    )
                self.assertEqual(st_prov, 403)
                self.assertEqual(d_prov["error"], "action_denied")
                self.assertEqual(m_guard.call_count, 0)

                # Trocar PIN com sessão já desbloqueada exige current_pin válido sempre
                with patch.object(desktop_runtime, "ARQUIVO_SESSAO", self.root / "sessao.json"), \
                     patch.object(cofre, "guardar_pin_hash") as m_pin:
                    st_sem_atual, _ = req("POST", "/api/v1/onboarding/pin", {"pin": "246810"})
                    self.assertEqual(st_sem_atual, 403)
                    self.assertEqual(m_pin.call_count, 0)

                    # current_pin válido + confirmação sem aprovação -> 403
                    st_neg, _ = req(
                        "POST",
                        "/api/v1/onboarding/pin",
                        {"pin": "246810", "current_pin": "135790"},
                    )
                    self.assertEqual(st_neg, 403)
                    self.assertEqual(m_pin.call_count, 0)

                    # current_pin válido + confirmação CRITICO com PIN válido -> 200
                    decisao["approved"] = True
                    decisao["pin"] = "135790"
                    st_ok, d_ok = req(
                        "POST",
                        "/api/v1/onboarding/pin",
                        {"pin": "246810", "current_pin": "135790"},
                    )
                    self.assertEqual(st_ok, 200)
                    self.assertTrue(d_ok["ok"])
                    self.assertEqual(m_pin.call_count, 1)
            finally:
                stop_resp.set()
                resp_t.join(timeout=1)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
