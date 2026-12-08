"""Testes de integridade de empacotamento, distribuição e atualização segura (Etapa 9 e 9.1)."""
from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class TestEtapa9Empacotamento(unittest.TestCase):
    def test_electron_build_files_contains_all_core_assets(self):
        """Valida se o manifesto do Electron empacota todos os componentes do frontend."""
        pkg_path = ROOT / "electron" / "package.json"
        self.assertTrue(pkg_path.is_file(), "electron/package.json não encontrado")
        pkg_data = json.loads(pkg_path.read_text(encoding="utf-8"))
        files = pkg_data.get("build", {}).get("files", [])

        expected_files = [
            "main.js",
            "preload.js",
            "api.js",
            "site/index.html",
            "site/app.js",
            "site/src/orb.js",
            "site/src/real.js",
            "site/src/skills.js",
            "site/src/unlock.js",
            "site/src/onboarding.js",
            "assets/ULTRON.ico",
        ]
        for expected in expected_files:
            self.assertIn(expected, files, f"Arquivo obrigatório ausente em build.files: {expected}")

    def test_build_setup_canonical_staging_excludes_sensitive_and_dev_artifacts(self):
        """Valida se o staging canônico e o ZIP portátil não vazam .env, bancos, logs ou testes."""
        import importlib.util
        builder_path = ROOT / "tools" / "build_setup.py"
        spec = importlib.util.spec_from_file_location("build_setup_module", builder_path)
        builder = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(builder)

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fake_launcher = tmp / "ULTRON.exe"
            fake_launcher.write_bytes(b"MZ")
            fake_rt = tmp / "rt"
            fake_rt.mkdir()
            (fake_rt / "python.exe").write_bytes(b"MZ")
            (fake_rt / "RUNTIME_INFO.json").write_text(json.dumps({"python_version": "3.14.10"}), encoding="utf-8")
            fake_el = tmp / "el"
            (fake_el / "resources").mkdir(parents=True)
            (fake_el / "U.L.T.R.O.N. Desktop.exe").write_bytes(b"MZ")
            (fake_el / "resources" / "app.asar").write_bytes(b"asar")

            old_stage, old_dist = builder.STAGE_APP, builder.DIST
            builder.STAGE_APP = tmp / "stage" / "app"
            builder.DIST = tmp / "dist"
            try:
                stage = builder.stage_canonical_app(fake_launcher, fake_rt, fake_el)
                archive = builder.build_portable_zip(stage)
                self.assertTrue(archive.is_file())
                with zipfile.ZipFile(archive) as z:
                    names = z.namelist()
                    self.assertIn(".portable", names)
                    self.assertIn("RELEASE_MANIFEST.json", names)
                    for name in names:
                        self.assertFalse(name == ".env" or name.endswith("/.env"), f".env vazou no pacote: {name}")
                        self.assertFalse(name.endswith((".db", ".sqlite", ".sqlite3")), f"Banco vazou: {name}")
                        self.assertFalse(name.startswith("venv/") or name.startswith(".venv/"), f"Venv vazou: {name}")
                        self.assertFalse("electron/node_modules" in name, f"node_modules vazou: {name}")
                        self.assertFalse(name.endswith(".log"), f"Log vazou: {name}")
            finally:
                builder.STAGE_APP = old_stage
                builder.DIST = old_dist

    def test_atualizacao_apply_now_preserves_user_data_and_supports_rollback(self):
        """Valida se _apply_now protege arquivos sensíveis (.env, dados) e suporta rollback fiel."""
        import atualizacao

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir) / "ultron"
            root.mkdir()
            (root / "electron").mkdir(parents=True)
            (root / "electron" / "package.json").write_text(json.dumps({"version": "2.1.0"}), encoding="utf-8")
            (root / "cerebro.py").write_text("# versao original", encoding="utf-8")
            (root / ".env").write_text("API_KEY=minha-chave-secreta\n", encoding="utf-8")
            (root / "dados").mkdir(parents=True)
            (root / "dados" / "memoria.db").write_text("banco de dados do usuario", encoding="utf-8")

            mgr = atualizacao.UpdateManager(root)

            # Prepara staging com nova versão de código e tentativa de sobrescrita de .env e dados
            staging = Path(tmpdir) / "staging"
            staging.mkdir()
            (staging / "cerebro.py").write_text("# versao atualizada 2.1.1", encoding="utf-8")
            (staging / ".env").write_text("API_KEY=tentativa-de-sobrescrever\n", encoding="utf-8")
            (staging / "dados").mkdir(parents=True)
            (staging / "dados" / "memoria.db").write_text("tentativa-banco-falso", encoding="utf-8")

            aplicados, pendentes, backup = mgr._apply_now(staging)

            # Verifica que cerebro.py foi atualizado
            self.assertIn("cerebro.py", aplicados)
            self.assertEqual((root / "cerebro.py").read_text(encoding="utf-8"), "# versao atualizada 2.1.1")

            # Verifica que .env e dados NUNCA foram sobrescritos
            self.assertEqual((root / ".env").read_text(encoding="utf-8"), "API_KEY=minha-chave-secreta\n")
            self.assertEqual((root / "dados" / "memoria.db").read_text(encoding="utf-8"), "banco de dados do usuario")

            # Executa rollback e verifica restauração da versão original
            mgr._save_state(pending_backup=str(backup))
            sucesso_rollback = mgr.rollback()
            self.assertTrue(sucesso_rollback)
            self.assertEqual((root / "cerebro.py").read_text(encoding="utf-8"), "# versao original")
            self.assertEqual((root / ".env").read_text(encoding="utf-8"), "API_KEY=minha-chave-secreta\n")

    def test_case_insensitive_ntfs_protection(self):
        """Valida se tentativas de sobrescrever arquivos protegidos com variações de maiúsculas falham (NTFS)."""
        import atualizacao

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir) / "ultron"
            root.mkdir()
            (root / "electron").mkdir(parents=True)
            (root / "electron" / "package.json").write_text(json.dumps({"version": "2.1.0"}), encoding="utf-8")
            (root / ".env").write_text("SEGREDO=real\n", encoding="utf-8")
            (root / "dados").mkdir(parents=True)
            (root / "dados" / "memoria.db").write_text("db real", encoding="utf-8")

            mgr = atualizacao.UpdateManager(root)
            staging = Path(tmpdir) / "staging"
            staging.mkdir()
            # Tenta injetar .ENV e DADOS/ com maiúsculas
            (staging / ".ENV").write_text("SEGREDO=falso\n", encoding="utf-8")
            (staging / "DADOS").mkdir(parents=True)
            (staging / "DADOS" / "memoria.db").write_text("db falso", encoding="utf-8")

            aplicados, pendentes, backup = mgr._apply_now(staging)
            self.assertNotIn(".ENV", aplicados)
            self.assertEqual((root / ".env").read_text(encoding="utf-8"), "SEGREDO=real\n")

    def test_apply_script_excludes_environment_and_state(self):
        """Valida se o script PowerShell transacional exclui estritamente .env, dados e .ultron-state.json."""
        import atualizacao

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir) / "ultron"
            root.mkdir()
            (root / "electron").mkdir(parents=True)
            (root / "electron" / "package.json").write_text(json.dumps({"version": "2.1.0"}), encoding="utf-8")
            mgr = atualizacao.UpdateManager(root)

            staging = Path(tmpdir) / "staging"
            staging.mkdir()
            backup = Path(tmpdir) / "backup"
            backup.mkdir()

            script_path = mgr._write_apply_script(staging, backup, target_version="3.1.1")
            self.assertTrue(script_path.is_file())
            self.assertTrue(str(script_path).endswith(".ps1"))
            conteudo = script_path.read_text(encoding="utf-8")
            self.assertIn("/XF *.log .env .ultron-state.json", conteudo)
            self.assertIn("pending_verify.json", conteudo)


if __name__ == "__main__":
    unittest.main()
