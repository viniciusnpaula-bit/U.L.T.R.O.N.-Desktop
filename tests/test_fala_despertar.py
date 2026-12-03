"""Testes da normalização do despertar: o Whisper gruda ou come o 'Ei, ULTRON'."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import fala


class NormalizarDespertarTests(unittest.TestCase):
    def setUp(self):
        from unittest.mock import patch
        import personalidade
        p = patch.object(personalidade, "carregar", return_value={"perfil": "ultron"})
        p.start()
        self.addCleanup(p.stop)

    def test_grudado_sem_l(self):
        self.assertEqual(
            fala.normalizar_despertar("EIUTRON, aumentar o volume em 20%."),
            "Ei, ULTRON, aumentar o volume em 20%.")

    def test_grudado_com_l(self):
        self.assertEqual(
            fala.normalizar_despertar("EIULTRON. Aumentar o volume em 20%."),
            "Ei, ULTRON. Aumentar o volume em 20%.")

    def test_e_ultron_sem_ei(self):
        self.assertEqual(
            fala.normalizar_despertar("E ULTRON, fechar o Spotify."),
            "Ei, ULTRON, fechar o Spotify.")

    def test_despertar_correto_fica_igual(self):
        for frase in ("Ei, ULTRON, abrir o Chrome!",
                      "Ei Ultron, abrir o Chrome.",
                      "EI, ULTRON, que horas são?"):
            self.assertEqual(fala.normalizar_despertar(frase), frase)

    def test_sem_despertar_nao_mexe(self):
        for frase in ("aumentar o volume em 20%.", "qual é a previsão do tempo?",
                      "o ultron é um assistente"):
            self.assertEqual(fala.normalizar_despertar(frase), frase)

    def test_despertar_sozinho_no_inicio(self):
        self.assertEqual(
            fala.normalizar_despertar("ULTRON, que horas são?"),
            "Ei, ULTRON, que horas são?")

    def test_variantes_conhecidas(self):
        for entrada in ("ULTROM, abrir o Chrome", "ALTRON, abrir o Chrome",
                        "ultra on, abrir o Chrome"):
            self.assertTrue(
                fala.normalizar_despertar(entrada).startswith("Ei, ULTRON"),
                entrada)

    def test_idempotente(self):
        uma = fala.normalizar_despertar("EIULTRON, abrir o Chrome")
        self.assertEqual(fala.normalizar_despertar(uma), uma)

    def test_despertar_dinamico_por_identidade(self):
        from unittest.mock import patch

        casos = [
            ("jarvis", "jarvis, que horas são?", "Ei, JARVIS, que horas são?", "ei jarvis", "ei ultron"),
            ("visao", "visão, qual a previsão?", "Ei, VISÃO, qual a previsão?", "ei visao", "ei ultron"),
        ]
        for pid, entrada, esperado, wake_ok, wake_outro in casos:
            with patch.object(fala, "perfil_despertar_ativo", return_value=pid):
                self.assertEqual(fala.normalizar_despertar(entrada), esperado)
                rx = fala.regex_wake()
                self.assertIsNotNone(rx.search(wake_ok))
                self.assertIsNone(rx.search(wake_outro))

    def test_perfil_despertar_ativo_le_chave_perfil_real_e_classifica_kws(self):
        from unittest.mock import patch
        import afe
        import personalidade

        casos = [
            ("ultron", "ei ultron", "ultron, abrir", "Ei, ULTRON, abrir"),
            ("jarvis", "ei jarvis", "jarvis, abrir", "Ei, JARVIS, abrir"),
            ("visao", "ei visão", "visão, abrir", "Ei, VISÃO, abrir"),
        ]
        for pid, kws_txt, cru, frase in casos:
            with patch.object(personalidade, "carregar", return_value={"perfil": pid}):
                self.assertEqual(fala.perfil_despertar_ativo(), pid)
                self.assertEqual(afe._classificar_kws(kws_txt), "wake")
                self.assertIsNotNone(fala.regex_wake().search(kws_txt.upper()))
                self.assertEqual(fala.normalizar_despertar(cru), frase)


if __name__ == "__main__":
    unittest.main()
