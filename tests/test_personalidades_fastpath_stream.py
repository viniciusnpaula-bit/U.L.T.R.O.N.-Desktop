import queue
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cerebro
import fast_path
import personalidade
import voz


class PersonalidadeAntiChatbotTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.arq = Path(self.tmp.name) / "personalidade.json"
        self.patch = patch.object(personalidade, "ARQUIVO", self.arq)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def test_system_prompt_contem_regras_anti_chatbot_e_perfis_distintos(self):
        personalidade.salvar({"perfil": "ultron"})
        sys_ultron = personalidade.frase_do_sistema()
        self.assertIn("REGRAS GLOBAIS DE RESPOSTA", sys_ultron)
        self.assertIn("[PERFIL: ULTRON]", sys_ultron)
        self.assertNotIn('Trate o usuário por "senhor"', sys_ultron)

        personalidade.salvar({"perfil": "jarvis"})
        sys_jarvis = personalidade.frase_do_sistema()
        self.assertIn("[PERFIL: JARVIS]", sys_jarvis)
        self.assertIn("senhor", sys_jarvis.lower())

        personalidade.salvar({"perfil": "visao"})
        sys_visao = personalidade.frase_do_sistema()
        self.assertIn("[PERFIL: VISAO]", sys_visao)
        self.assertNotIn('Trate o usuário por "senhor"', sys_visao)
        self.assertNotIn("edith", personalidade.PERFIS)

    def test_saudacoes_e_confirmacoes_por_perfil(self):
        personalidade.salvar({"perfil": "ultron"})
        self.assertEqual(personalidade.frase_saudacao(), "Ultron online. Sistemas prontos.")
        self.assertNotIn("senhor", personalidade.confirmacao_perfil("parada").lower())

        personalidade.salvar({"perfil": "jarvis"})
        self.assertEqual(personalidade.frase_saudacao(), "JARVIS online. À sua disposição, senhor.")
        self.assertIn("senhor", personalidade.confirmacao_perfil("parada").lower())

        personalidade.salvar({"perfil": "visao"})
        self.assertTrue(personalidade.frase_saudacao().startswith("VISÃO online."))


class FastPathTests(unittest.TestCase):
    def test_roteador_intercepta_comandos_rapidos_e_ignora_perguntas_abertas(self):
        t0 = time.perf_counter()
        self.assertEqual(fast_path.resolver("pausar música"), "midia:pausar")
        self.assertEqual(fast_path.resolver("próxima faixa"), "midia:proxima")
        self.assertEqual(fast_path.resolver("aumentar volume"), "midia:volume_mais")
        self.assertEqual(fast_path.resolver("diminuir volume"), "midia:volume_menos")
        self.assertEqual(fast_path.resolver("mutar"), "midia:mudo")
        self.assertEqual(fast_path.resolver("minimizar tudo"), "minimizar")
        self.assertEqual(fast_path.resolver("abrir Spotify"), "abrir_app:Spotify")
        self.assertEqual(fast_path.resolver("abrir navegador"), "abrir_app:navegador")
        self.assertEqual(fast_path.resolver("trocar para Jarvis"), "trocar_perfil:jarvis")
        self.assertEqual(fast_path.resolver("mudar para Visão"), "trocar_perfil:visao")
        elapsed_ms = (time.perf_counter() - t0) * 1000
        self.assertLess(elapsed_ms, 50.0)

        self.assertIsNone(fast_path.resolver("por que o céu é azul?"))
        self.assertIsNone(fast_path.resolver("abrir navegador e explique como funciona a arquitetura"))

    def test_cerebro_troca_perfil_e_executa_fast_path_sem_chamar_llm(self):
        import unlocks_state
        with tempfile.TemporaryDirectory() as tmp:
            arq = Path(tmp) / "personalidade.json"
            arq_u = Path(tmp) / "unlocks_state.json"
            with patch.object(personalidade, "ARQUIVO", arq), \
                 patch.object(unlocks_state, "ARQUIVO", arq_u), \
                 patch.object(cerebro, "_loop", side_effect=AssertionError("LLM não deve ser chamado")), \
                 patch.object(cerebro.memoria, "salvar_msg"), \
                 patch.object(cerebro.ferramentas, "executar", return_value="Feito.") as mock_exec:
                unlocks_state.desbloquear("jarvis", ativar=False)
                resp_perfil = cerebro.processar("trocar para Jarvis", lambda *_: True, "desktop")
                self.assertIn("J.A.R.V.I.S.", resp_perfil)
                self.assertEqual(personalidade.carregar()["perfil"], "jarvis")

                resp_vol = cerebro.processar("aumentar volume", lambda *_: True, "desktop")
                self.assertTrue(len(resp_vol) > 0)
                mock_exec.assert_called()


class DesktopStreamingTests(unittest.TestCase):
    def test_testar_voz_usa_perfil_ativo_quando_texto_omitido(self):
        with tempfile.TemporaryDirectory() as tmp:
            arq = Path(tmp) / "personalidade.json"
            with patch.object(personalidade, "ARQUIVO", arq), \
                 patch.object(voz, "falar") as mock_falar, \
                 patch.object(voz, "voz_ativa", return_value="AntonioNeural"):
                personalidade.salvar({"perfil": "jarvis"})
                res = voz.testar_voz()
                self.assertTrue(res["ok"])
                mock_falar.assert_called_once_with("JARVIS, testes de voz concluídos.", eco=0)

    def test_desktop_runtime_consome_streaming_incremental(self):
        import desktop_runtime

        rt = object.__new__(desktop_runtime.DesktopRuntime)
        rt._commands = queue.Queue()
        rt._stop = threading.Event()
        rt._events = queue.Queue()
        rt._workflow_lock = threading.Lock()
        rt._workflow_pending = {}
        rt._security = SimpleNamespace(log=SimpleNamespace(warning=lambda *_: None, error=lambda *_: None))
        rt._confirmar = lambda *_: True
        rt._voz_habilitada = lambda notificacao=False: True
        rt._registrar_conversa = lambda *a, **kw: None
        rt._registrar_falha = lambda *a, **kw: None
        agendadas = []
        rt._agendar_fala = lambda txt, **kw: agendadas.append(txt)

        class FakeStream:
            registro = "neutro"
            resposta_pos_stream = False

            def __iter__(self):
                yield "Primeira frase."
                yield "Segunda frase."

        stream_obj = FakeStream()
        rt._cerebro = SimpleNamespace(
            processar_stream=lambda texto, confirmar, origem: (stream_obj, lambda: "Primeira frase. Segunda frase."),
            processar=lambda *a: (_ for _ in ()).throw(AssertionError("Não deveria usar processar não-stream")),
        )

        faladas = []

        def fake_falar_partes(partes, eco=0.2):
            for p in partes:
                faladas.append(p)
            return " ".join(faladas)

        rt._commands.put(("op-stream-1", "comando", "fale algo rápido"))
        rt._commands.put(None)

        with patch.object(voz, "falar_partes", side_effect=fake_falar_partes):
            rt._command_loop()

        self.assertEqual(faladas, ["Primeira frase.", "Segunda frase."])
        self.assertEqual(agendadas, [])
        ev = rt._events.get_nowait()
        self.assertEqual(ev["response"], "Primeira frase. Segunda frase.")


if __name__ == "__main__":
    unittest.main()
