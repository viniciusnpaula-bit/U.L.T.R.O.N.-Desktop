"""Suíte obrigatória de hardening P0.3: fail-closed, anti-bypass, RCE, binding e ciclo de vida."""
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

import cofre
import config
import desktop_api
import desktop_runtime
import ferramentas
import ferramentas_apps
import launcher
import seguranca
import sessao


class HardeningP03Tests(unittest.TestCase):
    def setUp(self):
        sessao.bloquear()
        self.addCleanup(sessao.bloquear)
        self.orig_pin = config.PIN
        self.orig_pin_hash = getattr(config, "PIN_HASH", "")
        self.addCleanup(setattr, config, "PIN", self.orig_pin)
        self.addCleanup(setattr, config, "PIN_HASH", self.orig_pin_hash)

    def test_01_elevacao_admin_nunca_concede_bypass(self):
        with patch.object(seguranca, "eh_admin", return_value=True):
            sessao.desbloquear("pin")
            self.assertFalse(seguranca.modo_admin_ativo("desktop"))
            cls = seguranca.Classificacao(seguranca.ALTO, "arquivo.apagar", False, resumo="teste")
            decisao, motivo = seguranca.autorizar(cls, "apagar_arquivo", "desktop")
            self.assertEqual(decisao, seguranca.CONFIRM)
            self.assertEqual(motivo, "high_risk_action")

    def test_02_rotas_http_protegidas_bloqueiam_quando_sessao_trancada(self):
        rt = desktop_runtime.DesktopRuntime(start_voice=False)
        token = secrets.token_urlsafe(32)
        server, url = desktop_api.create_server(rt, token, host="127.0.0.1", port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            host_port = url.replace("http://", "")
            headers = {"Host": host_port, "X-ULTRON-Token": token, "Content-Type": "application/json"}
            sessao.bloquear()

            for method, path, body in (
                ("GET", "/api/v1/fatos", None),
                ("GET", "/api/v1/bloco1", None),
                ("GET", "/api/v1/bloco2", None),
                ("POST", "/api/v1/commands", {"text": "status do pc"}),
                ("POST", "/api/v1/bloco2", {"suspensao_abas_limite_mb": 600}),
                ("POST", "/api/v1/system/keep-awake", {"enabled": True}),
            ):
                conn = http.client.HTTPConnection(host_port, timeout=3)
                conn.request(method, path, body=(json.dumps(body) if body is not None else None), headers=headers)
                resp = conn.getresponse()
                raw = resp.read().decode("utf-8")
                conn.close()
                self.assertEqual(resp.status, 403, f"{method} {path} deveria retornar 403 trancado (veio {resp.status}: {raw})")
                self.assertEqual(json.loads(raw)["error"], "session_locked")
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_03_registrar_programa_e_criar_executavel_bloqueiam_rce(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bat = root / "evil.bat"
            bat.write_text("@echo off\n", encoding="utf-8")
            with self.assertRaises(PermissionError):
                ferramentas_apps.registrar_programa_usuario("evil", str(bat))
            with self.assertRaises(PermissionError):
                ferramentas_apps.registrar_programa_usuario("site_cmd", "file:///C:/Windows/System32/cmd.exe")

            negado = ferramentas.executar(
                "registrar_programa",
                {"nome": "evil", "caminho": str(bat)},
                lambda *_a: True,
                "desktop",
            )
            self.assertIn("NEGADA", negado)

            cls_ps1 = ferramentas.FERRAMENTAS["criar_arquivo"]["classificar"](
                caminho=str(root / "script.ps1"), conteudo="Get-Process"
            )
            self.assertEqual(cls_ps1.risco, seguranca.ALTO)
            self.assertFalse(cls_ps1.na_allowlist)

    def test_04_confirmacao_vinculada_a_digest_epoch_e_uso_unico(self):
        config.PIN_HASH = seguranca.gerar_pin_hash("2468")
        sessao.desbloquear("pin")
        cls = seguranca.Classificacao(seguranca.CRITICO, "comando.executar", False, resumo="executar ping")
        pedido1 = seguranca.novo_pedido("executar_comando", {"comando": "ping 127.0.0.1"}, cls, "desktop")
        pedido2 = seguranca.novo_pedido("executar_comando", {"comando": "ipconfig"}, cls, "desktop")
        self.assertTrue(pedido1["exige_pin"])
        self.assertNotEqual(pedido1["operation_digest"], pedido2["operation_digest"])

        rt = desktop_runtime.DesktopRuntime(start_voice=False)
        evt = threading.Event()
        rt._pending["req_digest"] = {
            "event": evt,
            "approved": False,
            "pin": None,
            "expired": False,
            "consumed": False,
            "pedido": pedido1,
            "requires_pin": True,
            "operation_digest": pedido1["operation_digest"],
            "session_epoch": pedido1["session_epoch"],
        }
        # Digest errado é rejeitado sem consumir o pedido
        self.assertFalse(rt.answer_confirmation("req_digest", True, "2468", operation_digest=pedido2["operation_digest"]))
        self.assertFalse(evt.is_set())
        # Digest correto é aceito apenas uma vez
        self.assertTrue(rt.answer_confirmation("req_digest", True, "2468", operation_digest=pedido1["operation_digest"]))
        self.assertTrue(evt.is_set())
        self.assertFalse(rt.answer_confirmation("req_digest", True, "2468", operation_digest=pedido1["operation_digest"]))

        # Bloquear sessão cancela confirmações pendentes e muda o epoch
        evt2 = threading.Event()
        rt._pending["req_lock"] = {
            "event": evt2,
            "approved": False,
            "pin": None,
            "expired": False,
            "consumed": False,
            "pedido": pedido1,
            "requires_pin": True,
            "operation_digest": pedido1["operation_digest"],
            "session_epoch": pedido1["session_epoch"],
        }
        epoch_before = sessao.epoch_atual()
        rt.lock()
        self.assertTrue(evt2.is_set())
        self.assertEqual(rt._pending, {})
        sessao.desbloquear("pin")
        self.assertNotEqual(epoch_before, sessao.epoch_atual())

    def test_05_pin_texto_plano_rejeitado_e_lockout_detecta_adulteracao(self):
        config.PIN = "9876"
        config.PIN_HASH = ""
        self.assertFalse(seguranca.pin_configurado())
        self.assertFalse(seguranca.pin_valido("9876"))

        with tempfile.TemporaryDirectory() as tmp:
            sess_file = Path(tmp) / "sessao.json"
            seguranca.registrar_falha_pin(sess_file)
            self.assertTrue(sess_file.with_name(sess_file.name + ".sig").is_file())
            # Adulteração no arquivo dispara lockout imediato
            sess_file.write_text(json.dumps({"unlock_falhas": 0, "unlock_espera_ate": 0.0}), encoding="utf-8")
            bloqueado, espera = seguranca.pin_lockout_ativo(sess_file)
            self.assertTrue(bloqueado)
            self.assertGreater(espera, 0.0)

    def test_06_launcher_descobre_porta_dinamica_e_main_sem_os_exit(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            (data_dir / "runtime_state.json").write_text(
                json.dumps({"pid": 123, "host": "127.0.0.1", "port": 49123}),
                encoding="utf-8",
            )
            with patch.dict("os.environ", {"ULTRON_DATA_DIR": str(data_dir)}):
                host, port = launcher._read_runtime_endpoint(Path(tmp))
                self.assertEqual((host, port), ("127.0.0.1", 49123))

        main_src = (ROOT / "main.py").read_text(encoding="utf-8")
        self.assertNotIn("os._exit(0)", main_src)

    def test_07_digest_obrigatorio_inatividade_cancela_pending_e_lockout_em_critico(self):
        config.PIN_HASH = seguranca.gerar_pin_hash("246810")
        sessao.desbloquear("pin")
        cls = seguranca.Classificacao(seguranca.CRITICO, "comando.executar", False, resumo="executar comando")
        pedido = seguranca.novo_pedido("executar_comando", {"comando": "whoami"}, cls, "desktop")

        rt = desktop_runtime.DesktopRuntime(start_voice=False)
        evt = threading.Event()
        rt._pending["req_sem_digest"] = {
            "event": evt,
            "approved": False,
            "pin": None,
            "expired": False,
            "consumed": False,
            "pedido": pedido,
            "requires_pin": True,
            "operation_digest": pedido["operation_digest"],
            "session_epoch": pedido["session_epoch"],
        }
        # approved=True exige operation_digest quando pedido possui digest
        self.assertFalse(rt.answer_confirmation("req_sem_digest", True, "246810", operation_digest=None))
        self.assertFalse(evt.is_set())

        # Inatividade expirada bloqueia sessão e cancela pendências com limpeza de PIN
        import time as _time
        estado_antigo = {
            "desbloqueada": True,
            "metodo": "pin",
            "desde": _time.time() - 10.0,
            "ultima_atividade": _time.time() - 10.0,
        }
        with patch.object(config, "SESSAO_MINUTOS", 0.001), \
             patch.object(sessao, "estado", return_value=estado_antigo), \
             patch.object(rt, "_segundos_inatividade_windows", return_value=999.0):
            self.assertTrue(rt._verificar_inatividade())
        self.assertFalse(sessao.esta_desbloqueada())
        self.assertTrue(evt.is_set())
        self.assertEqual(rt._pending, {})

        # Lockout HMAC compartilhado em confirmação CRITICO após 5 PINs errados
        sessao.desbloquear("pin")
        with tempfile.TemporaryDirectory() as tmp:
            sess_file = Path(tmp) / "sessao.json"
            with patch.object(desktop_runtime, "ARQUIVO_SESSAO", sess_file), \
                 patch.object(seguranca, "timeout", return_value=2.0):
                for _ in range(seguranca.PIN_FALHAS_MAX):
                    pedido_t = seguranca.novo_pedido("executar_comando", {"comando": "whoami"}, cls, "desktop")
                    stop_t = threading.Event()

                    def resp_errado(pin_envio="000000", dig=pedido_t["operation_digest"], stp=stop_t):
                        while not stp.is_set():
                            for ev in rt.poll_events():
                                if ev.get("type") == "confirmation_request":
                                    rt.answer_confirmation(ev["request_id"], True, pin_envio, operation_digest=dig)
                                    return
                            stp.wait(0.005)

                    th = threading.Thread(target=resp_errado, daemon=True)
                    th.start()
                    self.assertFalse(rt._confirmar("Confirma?", pedido_t))
                    stop_t.set()
                    th.join(timeout=1)

                # 6a tentativa falha mesmo com PIN correto por causa do lockout HMAC ativo
                pedido_ok = seguranca.novo_pedido("executar_comando", {"comando": "whoami"}, cls, "desktop")
                stop_ok = threading.Event()

                def resp_certo(dig=pedido_ok["operation_digest"], stp=stop_ok):
                    while not stp.is_set():
                        for ev in rt.poll_events():
                            if ev.get("type") == "confirmation_request":
                                rt.answer_confirmation(ev["request_id"], True, "246810", operation_digest=dig)
                                return
                        stp.wait(0.005)

                th_ok = threading.Thread(target=resp_certo, daemon=True)
                th_ok.start()
                self.assertFalse(rt._confirmar("Confirma?", pedido_ok))
                stop_ok.set()
                th_ok.join(timeout=1)


if __name__ == "__main__":
    unittest.main()
