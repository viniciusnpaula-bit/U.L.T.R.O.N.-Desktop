"""Testes da Etapa 2 (Borda carmesim + Palco progressivo) e Etapa 3 (Telemetria + API)."""
from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class ControleAtivoEPalcoProgressivoTests(unittest.TestCase):
    def test_navegador_rastreia_e_emite_estado_controle_ativo(self):
        import navegador

        eventos = []
        navegador.registrar_ouvinte_controle(eventos.append)
        try:
            st1 = navegador.notificar_controle(True, "navegador.clicar", "Enviar")
            self.assertTrue(st1["ativo"])
            self.assertEqual(st1["acao"], "navegador.clicar")
            self.assertTrue(navegador.estado_controle_ativo()["ativo"])

            st2 = navegador.notificar_controle(False)
            self.assertFalse(st2["ativo"])
            self.assertEqual(st2["acao"], "")
            self.assertFalse(navegador.estado_controle_ativo()["ativo"])
            self.assertEqual(len(eventos), 2)
        finally:
            navegador.remover_ouvinte_controle(eventos.append)

    def test_palco_atualizar_progresso_preserva_id_estavel(self):
        import palco

        palco.eventos()  # drena fila anterior
        r1 = palco.atualizar_progresso(None, "Pesquisa", "Etapa 1", etapa="1/3", concluido=False)
        self.assertTrue(r1["ok"])
        pid = r1["id"]
        self.assertTrue(r1["palco"]["em_progresso"])

        r2 = palco.atualizar_progresso(pid, "Pesquisa", "Relatório final", etapa="Concluída", concluido=True)
        self.assertTrue(r2["ok"])
        self.assertEqual(r2["id"], pid)
        self.assertFalse(r2["palco"]["em_progresso"])
        self.assertIn("concluído", r2["palco"]["nota"])

        evs = palco.eventos()
        self.assertEqual(len(evs), 2)
        self.assertEqual(evs[0]["palco"]["id"], evs[1]["palco"]["id"])
        palco.fechar()
        palco.eventos()

    def test_controle_ativo_reentrante_e_ferramentas_ui_emitem_borda_carmesim(self):
        import ferramentas
        import navegador

        eventos = []
        navegador.registrar_ouvinte_controle(eventos.append)
        try:
            with navegador.controle_ativo("ui.externo", "teste"):
                with navegador.controle_ativo("ui.interno", "sub"):
                    self.assertTrue(navegador.estado_controle_ativo()["ativo"])
                # Saiu apenas do interno: continua ativo até sair do externo
                self.assertTrue(navegador.estado_controle_ativo()["ativo"])
            self.assertFalse(navegador.estado_controle_ativo()["ativo"])
            self.assertIs(eventos[-1]["ativo"], False)

            eventos.clear()
            fake_pag = mock.MagicMock()
            with mock.patch.object(ferramentas, "_pag", return_value=fake_pag):
                res = ferramentas.executar("clicar", {"x": 100, "y": 200}, lambda *_a: True, origem="desktop")
            self.assertEqual(res, "Clique feito.")
            self.assertTrue(any(e["ativo"] and e["acao"] == "ui.clicar" for e in eventos))
            self.assertIs(eventos[-1]["ativo"], False)
        finally:
            navegador.remover_ouvinte_controle(eventos.append)

    def test_palco_atualizar_mini_app_preserva_id_e_valida_url(self):
        import palco

        palco.eventos()
        r1 = palco.atualizar_mini_app(None, "Calculadora", etapa="1/2", codigo_parcial="<h1>Calc</h1>", concluido=False)
        pid = r1["id"]
        self.assertTrue(r1["palco"]["em_progresso"])
        self.assertEqual(r1["palco"]["subtipo"], "mini_app")

        r2 = palco.atualizar_mini_app(
            pid,
            "Calculadora",
            etapa="2/2",
            url_sandbox="http://127.0.0.1:54321/?token=segredo123",
            concluido=True,
        )
        self.assertEqual(r2["id"], pid)
        self.assertFalse(r2["palco"]["em_progresso"])
        self.assertEqual(r2["palco"]["url"], "http://127.0.0.1:54321/?token=segredo123")
        self.assertNotIn("segredo123", r2["palco"]["conteudo"])

        # URL pública deve ser descartada pelo validador
        r3 = palco.atualizar_mini_app(pid, "Calculadora", etapa="2/2", url_sandbox="http://8.8.8.8:8080/?token=x", concluido=True)
        self.assertEqual(r3["palco"]["url"], "")
        palco.fechar()
        palco.eventos()

    def test_avaliar_tela_cheia_distingue_jogo_real_de_minimizado_ou_maximizado_comum(self):
        import desktop_runtime

        mon = (0, 0, 1920, 1080)
        work = (0, 0, 1920, 1040)
        # Jogo minimizado não bloqueia o Orbe
        self.assertFalse(desktop_runtime._avaliar_tela_cheia(
            visible=True, iconic=True, cloaked=False, class_name="UnrealWindow",
            title="Rocket League", rect=mon, monitor_rect=mon, work_rect=work, d3d_fullscreen=True,
        ))
        # Janela maximizada comum com barra de título (ex: navegador/IDE) não oculta o Orbe
        self.assertFalse(desktop_runtime._avaliar_tela_cheia(
            visible=True, iconic=False, cloaked=False, class_name="Chrome_WidgetWin_1",
            title="Navegador", rect=mon, monitor_rect=mon, work_rect=work, has_caption=True, zoomed=True,
        ))
        # Shell / Alt+Tab do Windows nunca oculta o Orbe
        self.assertFalse(desktop_runtime._avaliar_tela_cheia(
            visible=True, iconic=False, cloaked=False, class_name="TaskSwitcherWnd",
            title="", rect=mon, monitor_rect=mon, work_rect=work,
        ))
        # Jogo borderless fullscreen real oculta o Orbe
        self.assertTrue(desktop_runtime._avaliar_tela_cheia(
            visible=True, iconic=False, cloaked=False, class_name="UnrealWindow",
            title="Rocket League", rect=mon, monitor_rect=mon, work_rect=work, has_caption=False, zoomed=False,
        ))
        # D3D exclusive fullscreen ativo oculta o Orbe
        self.assertTrue(desktop_runtime._avaliar_tela_cheia(
            visible=True, iconic=False, cloaked=False, class_name="LaunchUnrealUWindowsClient",
            title="Game", rect=(0, 0, 1280, 720), monitor_rect=mon, work_rect=work, d3d_fullscreen=True,
        ))


class TelemetriaEApiTests(unittest.TestCase):
    def test_telemetria_registra_e_agrega_sem_gravar_prompts(self):
        import telemetria

        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "telemetria.db"
            telemetria.registrar_chamada(
                "groq", "gpt-oss-120b",
                tokens_in=120, tokens_out=45, latencia_ms=310.5, ok=True, db_path=db,
            )
            telemetria.registrar_chamada(
                "groq", "gpt-oss-120b",
                latencia_ms=150.0, ok=False, erro_tipo="RateLimitError", rate_limited=True, db_path=db,
            )
            telemetria.registrar_chamada(
                "gemini", "gemini-2.5-flash",
                tokens_in=200, tokens_out=80, latencia_ms=420.0, ok=True, db_path=db,
            )

            res = telemetria.resumo(dias=7, db_path=db)
            self.assertEqual(res["totais"]["chamadas"], 3)
            self.assertEqual(res["totais"]["sucessos"], 2)
            self.assertEqual(res["totais"]["falhas"], 1)
            self.assertEqual(res["totais"]["rate_limits"], 1)
            self.assertEqual(res["totais"]["tokens_in"], 320)
            self.assertEqual(res["totais"]["tokens_out"], 125)

            groq_row = next(p for p in res["provedores"] if p["provedor"] == "groq")
            self.assertEqual(groq_row["ultimo_erro"], "RateLimitError")
            self.assertEqual(groq_row["rate_limits"], 1)

            modelos = res.get("modelos") or []
            self.assertEqual(len(modelos), 2)
            groq_mod = next(m for m in modelos if m["provedor"] == "groq" and m["modelo"] == "gpt-oss-120b")
            self.assertEqual(groq_mod["chamadas"], 2)
            self.assertEqual(groq_mod["rate_limits"], 1)
            self.assertEqual(groq_mod["ultimo_erro"], "RateLimitError")

    def test_rota_api_telemetria_retorna_resumo(self):
        import desktop_api
        import sessao
        sessao.desbloquear("pin")
        self.addCleanup(sessao.bloquear)

        class _FakeRuntime:
            def telemetria_resumo(self):
                return {"dias": 7, "totais": {"chamadas": 5}, "provedores": [], "heartbeat_ativo": True}

        token = "z" * 40
        srv, base_url = desktop_api.create_server(_FakeRuntime(), token, port=0)
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            req = Request(f"{base_url}/api/v1/telemetria", headers={"X-ULTRON-Token": token}, method="GET")
            with urlopen(req, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                dados = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(dados["totais"]["chamadas"], 5)
                self.assertTrue(dados["heartbeat_ativo"])
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
