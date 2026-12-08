import importlib.util
import json
import tempfile
import unittest
import zipfile
from pathlib import Path


PACKAGE = Path(__file__).resolve().parents[1]
BUILDER = PACKAGE / "tools" / "build_setup.py"
spec = importlib.util.spec_from_file_location("build_setup", BUILDER)
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)

REQUIRED_IN_STAGE = (
    "ULTRON.exe", "desktop.py", "desktop_api.py", "desktop_runtime.py", "microphone_devices.py",
    "cerebro.py", "ferramentas.py", "seguranca.py", "agendador.py", "fluxos.py", "skills.py",
    "memoria.py", "cofre.py", "launcher.py", "requirements.txt", "permissoes.json", "LEIA-ME.txt",
    "electron/package.json", "electron/assets/ULTRON.ico",
    "runtime/python/python.exe", "electron/win-unpacked/U.L.T.R.O.N. Desktop.exe",
    "RELEASE_MANIFEST.json",
)
FORBIDDEN_IN_ZIP = (
    ".env", "venv/", "node_modules/", "dados/", "logs/", "__pycache__/",
    "build/", ".pytest_cache/", "setup.log", "ultron.db", "aplicar_nesta_pc.py",
    ".internal/", ".beads/", ".agents/", ".claude/", ".codex/", ".cursor/",
)


class PackageBuilderTests(unittest.TestCase):
    def test_stage_and_portable_zip_ship_required_files_and_never_leak_local_state(self):
        with tempfile.TemporaryDirectory() as temp:
            tmp = Path(temp)
            fake_launcher = tmp / "ULTRON.exe"
            fake_launcher.write_bytes(b"MZ")
            fake_rt = tmp / "rt"
            fake_rt.mkdir()
            (fake_rt / "python.exe").write_bytes(b"MZ")
            (fake_rt / "RUNTIME_INFO.json").write_text(json.dumps({"python_version": "3.14.10"}), encoding="utf-8")
            (fake_rt / "Lib" / "encodings").mkdir(parents=True)
            (fake_rt / "Lib" / "encodings" / "__init__.pyc").write_bytes(b"pyc")
            fake_el = tmp / "el"
            (fake_el / "resources").mkdir(parents=True)
            (fake_el / "U.L.T.R.O.N. Desktop.exe").write_bytes(b"MZ")
            (fake_el / "resources" / "app.asar").write_bytes(b"asar")

            old_stage = builder.STAGE_APP
            old_dist = builder.DIST
            builder.STAGE_APP = tmp / "stage" / "app"
            builder.DIST = tmp / "dist"
            try:
                stage = builder.stage_canonical_app(fake_launcher, fake_rt, fake_el)
                archive = builder.build_portable_zip(stage)
                self.assertTrue(archive.is_file())
                with zipfile.ZipFile(archive) as zip_file:
                    names = zip_file.namelist()
                    self.assertIsNone(zip_file.testzip())
                    self.assertIn(".portable", names)
                    self.assertIn("runtime/python/Lib/encodings/__init__.pyc", names)
                    for required in REQUIRED_IN_STAGE:
                        self.assertIn(required, names)
                    for forbidden in FORBIDDEN_IN_ZIP:
                        if forbidden.endswith("/"):
                            hits = [name for name in names if name.startswith(forbidden) or ("/" + forbidden) in name]
                        else:
                            hits = [name for name in names if name == forbidden or name.endswith("/" + forbidden)]
                        self.assertFalse(hits, f"{forbidden} não deveria estar no pacote: {hits[:3]}")
                    self.assertFalse(any(Path(n).name.startswith("test_") for n in names))
            finally:
                builder.STAGE_APP = old_stage
                builder.DIST = old_dist

    def test_icon_has_the_sizes_windows_asks_for(self):
        self.assertTrue(builder.ROOT.joinpath("electron", "assets", "ULTRON.ico").is_file())
        import struct
        payload = (PACKAGE / "electron" / "assets" / "ULTRON.ico").read_bytes()
        reserved, kind, count = struct.unpack("<HHH", payload[:6])
        self.assertEqual((reserved, kind), (0, 1))
        offset = 6
        sizes = []
        for _ in range(count):
            width = payload[offset] or 256
            sizes.append(width)
            offset += 16
        for expected in (16, 32, 48, 256):
            self.assertIn(expected, sizes)


if __name__ == "__main__":
    unittest.main()
