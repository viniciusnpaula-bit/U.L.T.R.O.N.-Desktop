"""Testes da Fase 1 de redução de latência: waterfall cross-thread, roteador Zero-LLM e failover."""
from __future__ import annotations

import logging
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cerebro
import ferramentas
import latencia
import personalidade
import transcricao
import unlocks_state
import voz


class _LoggerCaptura(logging.Handler):
    def __init__(self):
        super().__init__()
        self.mensagens: list[str] = []

    def emit(self, record):
        self.mensagens.append(self.format(record))


class Fase1RoteadorFerramentasTests(unittest.TestCase):
    def setUp(self):
        ferramentas.resetar_ultimo_dominio()

    def test_cobertura_124_de_124_sem_duplicatas(self):
        todas = set(ferramentas.FERRAMENTAS.keys())
        listadas: list[str] = []
        for itens in ferramentas.DOMINIOS_FERRAMENTAS.values():
            listadas.extend(itens)
        self.assertEqual(len(listadas), len(set(listadas)), "Ferramenta duplicada entre domínios")
        self.assertEqual(set(listadas), todas)
        self.assertGreaterEqual(len(todas), 125)

    def test_conversa_pura_retorna_zero_schemas_e_omite_tools_na_api(self):
        chamadas = []

        class _FakeCompletions:
            def create(self, **kwargs):
                chamadas.append(kwargs)
                return iter([
                    SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="Tudo ótimo.", tool_calls=None))]),
                ])

        fake_cliente = SimpleNamespace(chat=SimpleNamespace(completions=_FakeCompletions()))
        tools, doms = ferramentas.rotear_ferramentas("Oi, tudo bem por aí hoje?")
        self.assertEqual(tools, [])
        self.assertEqual(doms, [])

        with patch.object(cerebro, "_provedores_com_chave", return_value=["groq"]), \
             patch.object(cerebro, "_cliente", return_value=fake_cliente), \
             patch.object(cerebro.memoria, "historico", return_value=[]), \
             patch.object(cerebro.memoria, "compactar_historico", return_value=[]), \
             patch.object(cerebro.memoria, "salvar_msg"), \
             patch.object(cerebro, "_contexto", return_value=""):
            frases, finalizar = cerebro.processar_stream(
                "Qual é a capital da França?",
                lambda *_a: True,
                origem="teste",
            )
            saida = list(frases)
            finalizar()

        self.assertTrue(saida)
        self.assertEqual(len(chamadas), 1)
        self.assertNotIn("tools", chamadas[0])
        self.assertNotIn("tool_choice", chamadas[0])

    def test_normalizacao_nfkd_de_acentos(self):
        for frase, dom_esperado in (
            ("aumenta o audio", "midia_audio"),
            ("toca musica agora", "midia_audio"),
            ("abre meu diario no vault", "obsidian_memoria"),
            ("verifica se ha noticias de tecnologia", "web_info"),
        ):
            tools, doms = ferramentas.rotear_ferramentas(frase)
            self.assertIn(dom_esperado, doms, frase)
            self.assertTrue(1 <= len(tools) <= 15, frase)

    def test_intercalacao_no_teto_15_para_multiplos_dominios(self):
        tools, doms = ferramentas.rotear_ferramentas(
            "abre o Spotify e coloca o volume em 40",
            agora=100.0,
        )
        self.assertIn("sistema_apps", doms)
        self.assertIn("midia_audio", doms)
        self.assertLessEqual(len(tools), 15)
        nomes = {t["function"]["name"] for t in tools}
        self.assertTrue(nomes & set(ferramentas.DOMINIOS_FERRAMENTAS["sistema_apps"]))
        self.assertTrue(nomes & set(ferramentas.DOMINIOS_FERRAMENTAS["midia_audio"]))
        self.assertIn("abrir_programa", nomes)
        self.assertIn("ajustar_volume", nomes)

    def test_memoria_curta_30s_para_followup(self):
        _, doms1 = ferramentas.rotear_ferramentas("coloca o volume em 50", agora=1000.0)
        self.assertEqual(doms1, ["midia_audio"])

        tools2, doms2 = ferramentas.rotear_ferramentas("aumenta mais", agora=1015.0)
        self.assertEqual(doms2, ["midia_audio"])
        self.assertTrue(tools2)

        tools3, doms3 = ferramentas.rotear_ferramentas("aumenta mais", agora=1050.0)
        self.assertEqual(doms3, [])
        self.assertEqual(tools3, [])

    def test_preserva_identidade_dos_3_perfis_no_system_prompt(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        orig_pers = personalidade.ARQUIVO
        orig_unl = unlocks_state.ARQUIVO
        personalidade.ARQUIVO = Path(tmp.name) / "pers.json"
        unlocks_state.ARQUIVO = Path(tmp.name) / "unlocks.json"
        try:
            for perfil, esperado in (
                ("ultron", "[PERFIL: ULTRON]"),
                ("jarvis", "[PERFIL: JARVIS]"),
                ("visao", "[PERFIL: VISAO]"),
            ):
                personalidade.salvar({"perfil": perfil})
                sp = cerebro._system(dominios=[])
                self.assertIn(esperado, sp)
                self.assertIn(personalidade.frase_do_sistema(), sp)
        finally:
            personalidade.ARQUIVO = orig_pers
            unlocks_state.ARQUIVO = orig_unl


class Fase1FailoverSessionLatenciaTests(unittest.TestCase):
    def test_failover_nao_repete_provedor_que_falhou_no_stream(self):
        tentativas_provedores = []

        class _FakeClient:
            def __init__(self, nome):
                self.nome = nome
                self.chat = SimpleNamespace(completions=self)

            def create(self, **kwargs):
                tentativas_provedores.append((self.nome, bool(kwargs.get("stream"))))
                if self.nome == "groq":
                    raise RuntimeError("falha simulada no groq")
                return SimpleNamespace(
                    choices=[SimpleNamespace(message=SimpleNamespace(content="Respondido pelo gemini.", tool_calls=None))],
                    usage=None,
                )

        clientes = {"groq": _FakeClient("groq"), "gemini": _FakeClient("gemini")}
        with patch.object(cerebro, "_provedores_com_chave", return_value=["groq", "gemini"]), \
             patch.object(cerebro, "_cliente", side_effect=lambda p: clientes[p]), \
             patch.object(cerebro.config, "IA_TENTATIVAS", 1), \
             patch.object(cerebro.memoria, "historico", return_value=[]), \
             patch.object(cerebro.memoria, "compactar_historico", return_value=[]), \
             patch.object(cerebro.memoria, "salvar_msg"), \
             patch.object(cerebro, "_contexto", return_value=""):
            frases, finalizar = cerebro.processar_stream("Oi, tudo bem?", lambda *_a: True, origem="teste")
            list(frases)
            resp = finalizar()

        self.assertEqual(resp, "Respondido pelo gemini.")
        # Stream tentou groq; fallback não repetiu groq e foi direto para gemini
        self.assertEqual(tentativas_provedores, [("groq", True), ("gemini", False)])

    def test_waterfall_cross_thread_emite_linha_unica_completa(self):
        latencia.resetar()
        logger = logging.getLogger("test.latencia.fase1")
        logger.setLevel(logging.INFO)
        handler = _LoggerCaptura()
        logger.addHandler(handler)
        self.addCleanup(lambda: logger.removeHandler(handler))

        # Thread A (VAD)
        t_a = threading.Thread(
            target=lambda: latencia.marcar("t_fim_fala", ts=10.000, turno=latencia.iniciar_turno("voz"))
        )
        t_a.start()
        t_a.join()

        # Thread B (STT -> LLM -> Tool)
        def _worker_llm():
            latencia.marcar("t_fim_stt", ts=10.250)
            latencia.marcar("t_inicio_llm", ts=10.300, provedor="groq", qtd_tools=8)
            latencia.marcar("t_primeiro_token", ts=10.700)
            latencia.marcar("t_fim_tool", ts=10.820)

        t_b = threading.Thread(target=_worker_llm)
        t_b.start()
        t_b.join()

        # Thread C (TTS)
        turno_tts = latencia.atual()
        linhas = []

        def _worker_tts():
            latencia.marcar("t_primeiro_audio", ts=11.050, turno=turno_tts)
            linhas.append(latencia.finalizar_e_logar(turno_tts, logger=logger))
            linhas.append(latencia.finalizar_e_logar(turno_tts, logger=logger))  # 2a vez não duplica

        t_c = threading.Thread(target=_worker_tts)
        t_c.start()
        t_c.join()

        self.assertEqual(len(handler.mensagens), 1)
        linha = handler.mensagens[0]
        self.assertIsNotNone(linhas[0])
        self.assertIsNone(linhas[1])
        self.assertIn("[LATENCIA]", linha)
        self.assertIn("origem=voz provedor=groq tools=8", linha)
        self.assertIn("stt=250ms prep=50ms ttft=400ms tool=120ms tts1=230ms total_audio=1050ms", linha)

    def test_sessions_http_persistentes_sem_mutar_headers(self):
        self.assertIsInstance(transcricao._sessao, requests.Session)
        self.assertIsInstance(voz._sessao_nuvem, requests.Session)
        self.assertNotIn("Authorization", transcricao._sessao.headers)
        self.assertNotIn("Authorization", voz._sessao_nuvem.headers)
        self.assertNotIn("model", voz._sessao_nuvem.headers)


if __name__ == "__main__":
    unittest.main()
