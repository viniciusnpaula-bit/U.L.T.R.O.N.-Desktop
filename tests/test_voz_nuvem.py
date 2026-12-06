"""Voz clonada na nuvem: usa o Fish quando configurado e sempre cai no Edge se falhar."""
import asyncio
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import config
import personalidade
import voz


class _Communicate:
    """Edge TTS falso: grava um marcador para provar qual motor falou."""

    def __init__(self, texto, voz, **kwargs):
        pass

    async def save(self, arquivo):
        Path(arquivo).write_bytes(b"edge")


def _edge_falso():
    return patch.dict(sys.modules, {"edge_tts": types.SimpleNamespace(Communicate=_Communicate)})


class VozNuvemTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        raiz = Path(self.temp.name)
        for alvo, valor in (
            ("ARQUIVO_PREFERENCIAS", raiz / "voz.json"),
        ):
            p = patch.object(voz, alvo, valor)
            p.start()
            self.addCleanup(p.stop)
        p_pers = patch.object(personalidade, "ARQUIVO", raiz / "personalidade.json")
        p_pers.start()
        self.addCleanup(p_pers.stop)
        for attr in ("VOZ_NUVEM_ID_ULTRON", "VOZ_NUVEM_ID_JARVIS", "VOZ_NUVEM_ID_VISAO"):
            p_cfg = patch.object(config, attr, "")
            p_cfg.start()
            self.addCleanup(p_cfg.stop)

    def test_com_chave_e_id_fala_pela_nuvem(self):
        def nuvem(texto, arquivo):
            Path(arquivo).write_bytes(b"nuvem")

        with tempfile.TemporaryDirectory() as pasta:
            alvo = Path(pasta) / "a.mp3"
            with patch.object(config, "VOZ_NUVEM_CHAVE", "chave"), \
                 patch.object(config, "VOZ_NUVEM_ID", "voz-1"), \
                 patch.object(voz, "_sintetizar_nuvem", nuvem), _edge_falso():
                asyncio.run(voz._sintetizar("olá", alvo))
            self.assertEqual(alvo.read_bytes(), b"nuvem")

    def test_sem_credenciais_usa_edge(self):
        def nuvem(*_a, **_k):
            raise AssertionError("não deveria chamar a nuvem sem credenciais")

        with tempfile.TemporaryDirectory() as pasta:
            alvo = Path(pasta) / "a.mp3"
            with patch.object(config, "VOZ_NUVEM_CHAVE", ""), \
                 patch.object(config, "VOZ_NUVEM_ID", ""), \
                 patch.object(voz, "_sintetizar_nuvem", nuvem), _edge_falso():
                asyncio.run(voz._sintetizar("olá", alvo))
            self.assertEqual(alvo.read_bytes(), b"edge")

    def test_falha_da_nuvem_cai_no_edge(self):
        def nuvem(*_a, **_k):
            raise RuntimeError("sem rede")

        with tempfile.TemporaryDirectory() as pasta:
            alvo = Path(pasta) / "a.mp3"
            with patch.object(config, "VOZ_NUVEM_CHAVE", "chave"), \
                 patch.object(config, "VOZ_NUVEM_ID", "voz-1"), \
                 patch.object(voz, "_sintetizar_nuvem", nuvem), _edge_falso():
                asyncio.run(voz._sintetizar("olá", alvo))
            self.assertEqual(alvo.read_bytes(), b"edge")

    def test_resposta_vazia_cai_no_edge(self):
        with tempfile.TemporaryDirectory() as pasta:
            alvo = Path(pasta) / "a.mp3"
            with patch.object(config, "VOZ_NUVEM_CHAVE", "chave"), \
                 patch.object(config, "VOZ_NUVEM_ID", "voz-1"), \
                 patch.object(voz._sessao_nuvem, "post") as post, _edge_falso():
                post.return_value.content = b""
                asyncio.run(voz._sintetizar("olá", alvo))
            self.assertEqual(alvo.read_bytes(), b"edge")

    def test_requisicao_leva_modelo_e_voz(self):
        with tempfile.TemporaryDirectory() as pasta:
            alvo = Path(pasta) / "a.mp3"
            with patch.object(config, "VOZ_NUVEM_CHAVE", "chave"), \
                 patch.object(config, "VOZ_NUVEM_ID", "voz-1"), \
                 patch.object(config, "VOZ_NUVEM_MODELO", "s2.1-pro-free"), \
                 patch.object(voz._sessao_nuvem, "post") as post:
                post.return_value.content = b"mp3"
                voz._sintetizar_nuvem("olá", alvo)

            self.assertEqual(post.call_args.args[0], voz._URL_VOZ_NUVEM)
            headers = post.call_args.kwargs["headers"]
            self.assertEqual(headers["Authorization"], "Bearer chave")
            self.assertEqual(headers["model"], "s2.1-pro-free")
            self.assertEqual(post.call_args.kwargs["json"],
                             {"text": "olá", "reference_id": "voz-1", "format": "mp3"})
            self.assertEqual(alvo.read_bytes(), b"mp3")

    def test_id_fish_audio_muda_conforme_personalidade_ativa(self):
        with tempfile.TemporaryDirectory() as pasta:
            alvo = Path(pasta) / "a.mp3"
            with patch.object(config, "VOZ_NUVEM_CHAVE", "chave"), \
                 patch.object(config, "VOZ_NUVEM_ID", "voz-padrao"), \
                 patch.object(config, "VOZ_NUVEM_ID_ULTRON", "id-ultron"), \
                 patch.object(config, "VOZ_NUVEM_ID_JARVIS", "id-jarvis"), \
                 patch.object(config, "VOZ_NUVEM_ID_VISAO", "id-visao"), \
                 patch.object(voz._sessao_nuvem, "post") as post:
                post.return_value.content = b"mp3"
                for perfil, esperado in (
                    ("ultron", "id-ultron"),
                    ("jarvis", "id-jarvis"),
                    ("visao", "id-visao"),
                ):
                    personalidade.salvar({"perfil": perfil})
                    voz._sintetizar_nuvem("teste", alvo)
                    self.assertEqual(
                        post.call_args.kwargs["json"]["reference_id"],
                        esperado,
                        perfil,
                    )

    def test_fallback_para_id_padrao_ou_edge_quando_perfil_sem_id(self):
        with tempfile.TemporaryDirectory() as pasta:
            alvo = Path(pasta) / "a.mp3"
            personalidade.salvar({"perfil": "jarvis"})
            with patch.object(config, "VOZ_NUVEM_CHAVE", "chave"), \
                 patch.object(config, "VOZ_NUVEM_ID", "voz-geral"), \
                 patch.object(voz._sessao_nuvem, "post") as post:
                post.return_value.content = b"mp3"
                voz._sintetizar_nuvem("teste", alvo)
                self.assertEqual(post.call_args.kwargs["json"]["reference_id"], "voz-geral")

            with patch.object(config, "VOZ_NUVEM_CHAVE", "chave"), \
                 patch.object(config, "VOZ_NUVEM_ID", ""), \
                 _edge_falso():
                asyncio.run(voz._sintetizar("sem id", alvo))
            self.assertEqual(alvo.read_bytes(), b"edge")

    def test_salvar_preferencias_persiste_ids_por_personalidade_e_expoe_voz_ativa(self):
        personalidade.salvar({"perfil": "visao"})
        salvo = voz.salvar_preferencias({
            "vozes_nuvem": {
                "ultron": "fish-u",
                "jarvis": "fish-j",
                "visao": "fish-v",
            }
        })
        self.assertEqual(salvo["vozes_nuvem"]["visao"], "fish-v")
        self.assertEqual(config.VOZ_NUVEM_ID_JARVIS, "fish-j")
        self.assertEqual(config.VOZ_NUVEM_ID_VISAO, "fish-v")
        self.assertNotIn("edith", voz.preferencias()["vozes_nuvem"])
        with patch.object(config, "VOZ_NUVEM_CHAVE", "chave-fish"):
            ativa = voz.voz_ativa()
        self.assertEqual(ativa["perfil"], "visao")
        self.assertTrue(ativa["nuvem_ativa"])
        self.assertEqual(ativa["nuvem_id"], "fish-v")
        with self.assertRaises(ValueError):
            voz.salvar_preferencias({"vozes_nuvem": {"jarvis": "id com espaco"}})


if __name__ == "__main__":
    unittest.main()
