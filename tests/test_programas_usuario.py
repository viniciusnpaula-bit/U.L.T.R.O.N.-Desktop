import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cerebro
import ferramentas
import ferramentas_apps
import seguranca


class ProgramasUsuarioTests(unittest.TestCase):
    def setUp(self):
        ferramentas.resetar_ultimo_dominio()
        ferramentas_apps._cache_apps["t"] = 0.0
        ferramentas_apps._cache_apps["dados"] = {}

    def tearDown(self):
        ferramentas.resetar_ultimo_dominio()
        ferramentas_apps._cache_apps["t"] = 0.0
        ferramentas_apps._cache_apps["dados"] = {}

    def test_resolver_executavel_em_pasta_prefere_exe_principal_sobre_eac(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "rocketleague"
            win64 = root / "Binaries" / "Win64"
            win64.mkdir(parents=True)
            (win64 / "RocketLeague_EAC.exe").write_bytes(b"MZ")
            principal = win64 / "RocketLeague.exe"
            principal.write_bytes(b"MZ")
            eng = root / "Engine" / "Binaries" / "Win64"
            eng.mkdir(parents=True)
            (eng / "CrashReportClient.exe").write_bytes(b"MZ")

            achado = ferramentas_apps.resolver_executavel_em_pasta(root, "Rocket League")
            self.assertEqual(achado, principal)

    def test_jogos_epic_locais_descobre_pasta_com_egstore(self):
        with tempfile.TemporaryDirectory() as tmp:
            drive = Path(tmp)
            rl = drive / "rocketleague"
            (rl / ".egstore").mkdir(parents=True)
            win64 = rl / "Binaries" / "Win64"
            win64.mkdir(parents=True)
            exe = win64 / "RocketLeague.exe"
            exe.write_bytes(b"MZ")
            (win64 / "RocketLeague_EAC.exe").write_bytes(b"MZ")

            fortnite = drive / "Fortnite"
            (fortnite / ".egstore").mkdir(parents=True)
            fn_w64 = fortnite / "FortniteGame" / "Binaries" / "Win64"
            fn_w64.mkdir(parents=True)
            (fn_w64 / "FortniteBootstrapper.exe").write_bytes(b"MZ")

            valorant = drive / "VALORANT"
            (valorant / ".egstore").mkdir(parents=True)
            (valorant / "Live.exe").write_bytes(b"MZ")

            jogos = ferramentas_apps._jogos_epic_locais(raizes=[drive])
            self.assertEqual(set(jogos.keys()), {"Rocket League", "Fortnite", "VALORANT"})
            self.assertEqual(jogos["Rocket League"], ("arquivo", str(exe)))

    def test_registrar_programa_persiste_invalida_cache_e_libera_classificacao(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rl = root / "rocketleague"
            win64 = rl / "Binaries" / "Win64"
            win64.mkdir(parents=True)
            exe = win64 / "RocketLeague.exe"
            exe.write_bytes(b"MZ")
            arq_usuario = root / "programas_usuario.json"

            fake_cmd = root / "cmd.exe"
            fake_cmd.write_bytes(b"MZ")
            fake_ps = root / "powershell.exe"
            fake_ps.write_bytes(b"MZ")

            with patch.object(ferramentas_apps, "ARQUIVO_APPS_USUARIO", arq_usuario), \
                 patch.object(ferramentas_apps, "_apps_menu_iniciar", return_value={}), \
                 patch.object(ferramentas_apps, "_atalhos_arquivos", return_value={}), \
                 patch.object(ferramentas_apps, "_jogos_steam", return_value={}), \
                 patch.object(ferramentas_apps, "_jogos_epic", return_value={}), \
                 patch.object(ferramentas_apps, "_jogos_epic_locais", return_value={}):
                with self.assertRaises(PermissionError):
                    ferramentas_apps.registrar_programa_usuario("cmd", str(fake_cmd))
                with self.assertRaises(PermissionError):
                    ferramentas_apps.registrar_programa_usuario("ps", str(fake_ps))

                negado = ferramentas.executar(
                    "registrar_programa",
                    {"nome": "Rocket League", "caminho": str(rl)},
                    None,
                    "teste",
                )
                self.assertIn("Confirmação", negado)

                msg = ferramentas.executar(
                    "registrar_programa",
                    {"nome": "Rocket League", "caminho": str(rl)},
                    lambda *_a: True,
                    "teste",
                )
                self.assertIn("RocketLeague.exe", msg)

                salvo = json.loads(arq_usuario.read_text(encoding="utf-8"))
                self.assertIn("rocketleague", salvo)
                self.assertEqual(salvo["rocketleague"]["valor"], str(exe.resolve()))

                cls = ferramentas._cls_programa("Rocket League")
                self.assertEqual(cls.risco, seguranca.BAIXO)
                self.assertTrue(cls.na_allowlist)

    def test_roteador_contextual_respostas_curtas_e_aviso_sem_ferramentas(self):
        tools1, doms1 = ferramentas.rotear_ferramentas(
            "Sim, por favor.",
            contexto_anterior="Encontrado: D:\\rocketleague. Deseja definir este caminho como novo diretório do Rocket League?",
            agora=2000.0,
        )
        nomes1 = {t["function"]["name"] for t in tools1}
        self.assertIn("sistema_apps", doms1)
        self.assertIn("registrar_programa", nomes1)

        ferramentas.resetar_ultimo_dominio()
        tools2, doms2 = ferramentas.rotear_ferramentas(
            "Está em D.",
            contexto_anterior="Onde está a pasta agora? D:\\, C:\\ ou outro diretório?",
            agora=3000.0,
        )
        self.assertTrue(tools2)
        self.assertIn("arquivos", doms2)

        sp = cerebro._system(dominios=[])
        self.assertIn("Neste turno nenhuma ferramenta está conectada", sp)
        self.assertIn("nunca afirme ter atualizado caminhos", sp)


if __name__ == "__main__":
    unittest.main()
