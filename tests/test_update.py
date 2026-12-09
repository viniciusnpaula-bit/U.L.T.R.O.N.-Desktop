import hashlib
import io
import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import atualizacao


def release_fake(tag="v9.9.9", nome_zip="ULTRON-Desktop-v9.9.9.zip", com_checksums=True, com_assinatura=True):
    assets = [{"name": nome_zip, "size": 1024, "browser_download_url": "https://github.com/x/y/releases/a.zip"}]
    if com_checksums:
        assets.append({"name": "SHA256SUMS.txt", "size": 80,
                       "browser_download_url": "https://github.com/x/y/releases/SHA256SUMS.txt"})
    if com_assinatura:
        assets.append({"name": "SHA256SUMS.txt.sig", "size": 64,
                       "browser_download_url": "https://github.com/x/y/releases/SHA256SUMS.txt.sig"})
    return json.dumps({"tag_name": tag, "body": "novidades", "assets": assets,
                       "html_url": "https://github.com/x/y/releases"}).encode()


def zip_valido(
    versao="9.9.9",
    *,
    incluir_manifesto=True,
    incluir_portable=True,
    arquivos_extras=None,
    corromper_hash=False,
    manifest_version=None,
    manifest_arch="win-x64",
    hash_vazio=False,
    incluir_protegidos=False,
):
    payloads = {
        "electron/package.json": json.dumps({"version": versao}).encode("utf-8"),
        "electron/site/index.html": b"<html></html>",
        "cerebro.py": b"print('oi')",
        "ULTRON.exe": b"MZnovo",
    }
    manifest_files = {}
    for rel, raw in payloads.items():
        digest = "" if hash_vazio else hashlib.sha256(raw).hexdigest()
        if corromper_hash and rel == "cerebro.py":
            digest = "0" * 64
        manifest_files[rel] = {"sha256": digest, "size": len(raw)}

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for rel, raw in payloads.items():
            archive.writestr(rel, raw)
        if incluir_portable:
            archive.writestr(".portable", f"ULTRON Portable v{versao}\n".encode("utf-8"))
        if incluir_protegidos:
            archive.writestr("dados/ultron.db", b"nao pode entrar")
            archive.writestr(".env", "GEMINI_API_KEY=nao pode entrar")
        for extra_rel, extra_raw in (arquivos_extras or {}).items():
            archive.writestr(extra_rel, extra_raw)
        if incluir_manifesto:
            manifest = {
                "schema": 1,
                "app": "U.L.T.R.O.N. Desktop",
                "version": versao if manifest_version is None else manifest_version,
                "arch": manifest_arch,
                "files": manifest_files,
            }
            archive.writestr("RELEASE_MANIFEST.json", json.dumps(manifest).encode("utf-8"))
    return buffer.getvalue()


def par_de_chaves():
    """Par Ed25519 descartável, gerado no próprio teste."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    chave = Ed25519PrivateKey.generate()
    publica = chave.public_key().public_bytes(
        encoding=serialization.Encoding.Raw, format=serialization.PublicFormat.Raw)
    import base64
    return chave, base64.b64encode(publica).decode("ascii")


class UpdateManagerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "ultron"
        (self.root / "electron").mkdir(parents=True)
        (self.root / "electron" / "package.json").write_text(json.dumps({"version": "1.9.4"}), encoding="utf-8")
        (self.root / "ULTRON.exe").write_bytes(b"MZ")
        self._orig_localappdata = os.environ.get("LOCALAPPDATA")
        os.environ["LOCALAPPDATA"] = str(Path(self.temp.name) / "AppData")
        self.manager = atualizacao.UpdateManager(self.root)

    def tearDown(self):
        os.environ.pop("ULTRON_UPDATE_ALLOW_HTTP", None)
        if self._orig_localappdata is None:
            os.environ.pop("LOCALAPPDATA", None)
        else:
            os.environ["LOCALAPPDATA"] = self._orig_localappdata
        self.temp.cleanup()

    def test_version_compare_only_offers_newer_releases(self):
        self.assertGreater(atualizacao._version_tuple("1.9.10"), atualizacao._version_tuple("1.9.9"))
        self.assertFalse(atualizacao._version_tuple("1.9.4") > atualizacao._version_tuple("1.9.4"))

    def test_check_reports_update_available(self):
        with patch.object(atualizacao, "_request", return_value=release_fake()):
            info = self.manager.check()
        self.assertEqual(info["status"], "ok")
        self.assertEqual(info["current_version"], "1.9.4")
        self.assertEqual(info["latest_version"], "9.9.9")
        self.assertTrue(info["update_available"])

    def test_check_without_release_is_not_an_error(self):
        import urllib.error
        erro = urllib.error.HTTPError("u", 404, "not found", {}, None)
        with patch.object(atualizacao, "_request", side_effect=erro):
            info = self.manager.check()
        self.assertEqual(info["status"], "sem_release")

    def test_hosts_outside_github_are_refused(self):
        with self.assertRaises(atualizacao.UpdateError):
            atualizacao._request("https://exemplo-malicioso.com/release.json")
        with self.assertRaises(atualizacao.UpdateError):
            atualizacao._request("http://api.github.com/repos/x/y")   # sem HTTPS
        with self.assertRaises(atualizacao.UpdateError):
            atualizacao._download("https://exemplo-malicioso.com/pacote.zip",
                                  Path(self.temp.name) / "x.zip", atualizacao.ALLOWED_HOSTS)

    def test_url_with_embedded_credentials_is_refused(self):
        with self.assertRaises(atualizacao.UpdateError):
            atualizacao._url_permitida("https://api.github.com@evil.example/x", atualizacao.ALLOWED_HOSTS)
        with self.assertRaises(atualizacao.UpdateError):
            atualizacao._url_permitida("https://evil.example/x", atualizacao.ALLOWED_HOSTS)

    def test_redirect_to_foreign_host_is_refused(self):
        handler = atualizacao._RedirectSeguro(atualizacao.ALLOWED_HOSTS)
        with self.assertRaises(atualizacao.UpdateError):
            handler.redirect_request(None, None, 302, "Found", {}, "https://evil.example/payload.zip")

    def test_public_key_cannot_be_overridden_by_environment(self):
        import inspect
        self.assertNotIn("ULTRON_UPDATE_PUBKEY", inspect.getsource(atualizacao))
        with patch.dict(os.environ, {"ULTRON_UPDATE_PUBKEY": "AAAA"}):
            self.assertNotEqual(atualizacao.CHAVE_PUBLICA_ATUALIZACAO, "AAAA")

    def test_pre_apply_backup_allows_rollback_and_skips_protected_dirs(self):
        (self.root / "cerebro.py").write_text("antigo", encoding="utf-8")
        staging = Path(self.temp.name) / "staging"
        (staging / ".venv" / "Lib").mkdir(parents=True)
        (staging / ".venv" / "Lib" / "evil.py").write_text("x", encoding="utf-8")
        (staging / "cerebro.py").write_text("novo", encoding="utf-8")

        aplicados, pendentes, backup = self.manager._apply_now(staging)

        self.assertIn("cerebro.py", aplicados)
        self.assertEqual(pendentes, [])
        self.assertEqual((self.root / "cerebro.py").read_text(encoding="utf-8"), "novo")
        self.assertFalse((self.root / ".venv").exists())
        self.assertEqual((backup / "cerebro.py").read_text(encoding="utf-8"), "antigo")

        self.manager._save_state(pending_backup=str(backup))
        self.assertTrue(self.manager.rollback())
        self.assertEqual((self.root / "cerebro.py").read_text(encoding="utf-8"), "antigo")

    def _aplicar(self, conteudo=None, checksums_top="sha256-ok", assinatura="valida", adulterar_sums=False):
        pacote = zip_valido() if conteudo is None else conteudo
        digest = hashlib.sha256(pacote).hexdigest()
        destino = Path(self.temp.name) / "pacote.zip"
        destino.write_bytes(pacote)

        def download(_url, alvo, _hosts):
            alvo.write_bytes(pacote)
            return len(pacote), digest

        privada, publica = par_de_chaves()
        texto = f"{digest if checksums_top == 'sha256-ok' else '0'*64}  ULTRON-Desktop-v9.9.9.zip\n"
        assinado = texto.encode()
        if adulterar_sums:
            # o SUMS muda depois de assinado (ataque clássico)
            assinado = assinado + b"0000000000000000000000000000000000000000000000000000000000000000  outro.zip\n"
        if assinatura == "valida":
            assinatura_bytes = privada.sign(texto.encode())
        elif assinatura == "invalida":
            assinatura_bytes = par_de_chaves()[0].sign(texto.encode())   # outra chave
        else:
            assinatura_bytes = b""

        def request(url, **_kwargs):
            if "sig" in str(url) or str(url).endswith(".sig"):
                if assinatura == "ausente":
                    raise atualizacao.UpdateError("sem assinatura")
                return assinatura_bytes
            if "releases/latest" in str(url) or str(url).endswith("/releases"):
                return release_fake(com_assinatura=assinatura != "ausente")
            return assinado

        with patch.object(atualizacao, "CHAVE_PUBLICA_ATUALIZACAO", publica), \
             patch.object(atualizacao, "_request", side_effect=request), \
             patch.object(atualizacao, "_download", side_effect=download):
            self.manager.apply()
            for _ in range(100):
                if self.manager._job["status"] in {"pronto", "erro", "atualizado"}:
                    break
                import time
                time.sleep(0.02)
        return self.manager._job

    def test_apply_rejects_wrong_hash(self):
        job = self._aplicar(zip_valido(), checksums_top="sha256-errado")
        self.assertEqual(job["status"], "erro")
        self.assertIn("SHA-256", job["message"])

    def test_apply_applies_what_it_can_and_never_touches_user_data(self):
        job = self._aplicar(zip_valido())
        self.assertEqual(job["status"], "pronto", job.get("message"))
        # Fase de preparo nunca sobrescreve a instalação ativa nem copia dados do usuário
        self.assertFalse((self.root / "cerebro.py").exists())
        self.assertFalse((self.root / "dados" / "ultron.db").exists())
        self.assertFalse((self.root / ".env").exists())
        self.assertFalse((self.root / ".portable").exists())
        self.assertEqual(job["applied"], 0)
        self.assertGreaterEqual(job["pending"], 1)
        self.assertTrue(job["needs_restart"])
        # Staging fica sob _updates_root() e não extrai .portable
        stagings = list(self.manager._updates_root().glob("staging-*"))
        self.assertEqual(len(stagings), 1)
        self.assertFalse((stagings[0] / "staging" / ".portable").exists())
        script = Path(job["script"]).read_text(encoding="utf-8")
        self.assertIn("Get-Process", script)
        self.assertIn("Start-Process", script)
        self.assertIn("pending_verify.json", script)
        for pasta in ("venv", ".venv", "node_modules", "__pycache__", "dados", "logs", ".git", "build"):
            self.assertIn(pasta, script)

    def test_extrair_zip_rejeita_zip_bomb_tamanho_e_contagem(self):
        zip_bytes = zip_valido()
        zpath = Path(self.temp.name) / "bomb.zip"
        zpath.write_bytes(zip_bytes)

        staging1 = Path(self.temp.name) / "st1"
        staging1.mkdir()
        with patch.object(atualizacao, "MAX_UNCOMPRESSED_BYTES", 10):
            with self.assertRaises(atualizacao.UpdateError):
                self.manager._extrair_zip_seguro(zpath, staging1)

        staging2 = Path(self.temp.name) / "st2"
        staging2.mkdir()
        with patch.object(atualizacao, "MAX_ZIP_FILES", 2):
            with self.assertRaises(atualizacao.UpdateError):
                self.manager._extrair_zip_seguro(zpath, staging2)

    def test_extrair_zip_rejeita_symlink_traversal_e_drive_relative(self):
        import stat
        casos = [
            ("../evil.py", b"x", 0),
            ("/abs/evil.py", b"x", 0),
            ("C:evil.py", b"x", 0),
            ("foo:stream.py", b"x", 0),
            ("link.py", b"/etc/passwd", (stat.S_IFLNK | 0o777) << 16),
        ]
        for idx, (nome, conteudo, ext_attr) in enumerate(casos):
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as arc:
                info = zipfile.ZipInfo(nome)
                if ext_attr:
                    info.external_attr = ext_attr
                arc.writestr(info, conteudo)
            zp = Path(self.temp.name) / f"bad-{idx}.zip"
            zp.write_bytes(buf.getvalue())
            st = Path(self.temp.name) / f"st-bad-{idx}"
            st.mkdir()
            with self.assertRaises(atualizacao.UpdateError, msg=f"Deveria rejeitar {nome}"):
                self.manager._extrair_zip_seguro(zp, st)

    def test_extrair_zip_aceita_apenas_portable_raiz_e_rejeita_protegidos_e_extras(self):
        # .portable grande demais na raiz é rejeitado
        job_port_big = self._aplicar(
            zip_valido(incluir_portable=False, arquivos_extras={".portable": b"X" * 300})
        )
        self.assertEqual(job_port_big["status"], "erro")

        # .env ou dados/ no ZIP são rejeitados (fail-closed)
        job_prot = self._aplicar(zip_valido(incluir_protegidos=True))
        self.assertEqual(job_prot["status"], "erro")
        self.assertIn("protegido", job_prot["message"].lower())

        # Arquivo extra não declarado no manifesto é rejeitado
        job_extra = self._aplicar(zip_valido(arquivos_extras={"notas.exe": b"MZ"}))
        self.assertEqual(job_extra["status"], "erro")
        self.assertIn("extra", job_extra["message"].lower())

    def test_manifesto_obrigatorio_rejeita_ausente_corrompido_hash_vazio_divergente_e_arquivo_extra(self):
        for label, pkg in (
            ("ausente", zip_valido(incluir_manifesto=False)),
            ("corrompido_json", zip_valido(incluir_manifesto=False, arquivos_extras={"RELEASE_MANIFEST.json": b"{invalid"})),
            ("arch_invalida", zip_valido(manifest_arch="linux-x64")),
            ("hash_vazio", zip_valido(hash_vazio=True)),
            ("hash_divergente", zip_valido(corromper_hash=True)),
            ("arquivo_extra", zip_valido(arquivos_extras={"nao_declarado.py": b"print(1)"})),
        ):
            mgr = atualizacao.UpdateManager(self.root)
            self.manager = mgr
            job = self._aplicar(pkg)
            self.assertEqual(job["status"], "erro", f"Caso {label} deveria falhar, obteve: {job}")

    def test_anti_downgrade_e_version_binding_rejeitam_versao_igual_menor_ou_divergente(self):
        # Tentativa de replay/downgrade: root já em 1.9.4
        for versao_alvo in ("1.9.4", "1.0.0"):
            st_dir = Path(self.temp.name) / f"downgrade-{versao_alvo}"
            st_dir.mkdir()
            with zipfile.ZipFile(io.BytesIO(zip_valido(versao=versao_alvo))) as arc:
                arc.extractall(st_dir)
            with self.assertRaises(atualizacao.UpdateError):
                self.manager._validar_release_manifest(st_dir, target_version=versao_alvo)

        # Divergência entre tag do release e manifesto
        job_div_tag = self._aplicar(zip_valido(versao="9.9.9", manifest_version="9.9.8"))
        self.assertEqual(job_div_tag["status"], "erro")

        # Divergência entre manifesto e electron/package.json
        st_div = Path(self.temp.name) / "div-pkg"
        st_div.mkdir()
        with zipfile.ZipFile(io.BytesIO(zip_valido(versao="9.9.9", manifest_version="9.9.8"))) as arc:
            arc.extractall(st_div)
        with self.assertRaises(atualizacao.UpdateError):
            self.manager._validar_release_manifest(st_div, target_version="9.9.8")

    def test_overrides_http_e_repo_por_ambiente_sao_ignorados(self):
        with patch.dict(
            os.environ,
            {"ULTRON_UPDATE_ALLOW_HTTP": "1", "ULTRON_UPDATE_REPO": "atacante/evil"},
        ):
            mgr = atualizacao.UpdateManager(self.root)
            self.assertEqual(mgr.repo, atualizacao.DEFAULT_REPO)
            with self.assertRaises(atualizacao.UpdateError):
                atualizacao._url_permitida("http://api.github.com/repos/x/y", atualizacao.ALLOWED_HOSTS)

    def test_staging_controlado_limpo_em_erro_e_retencao_backups(self):
        job_err = self._aplicar(zip_valido(corromper_hash=True))
        self.assertEqual(job_err["status"], "erro")
        self.assertEqual(list(self.manager._updates_root().glob("staging-*")), [])

        upd = self.manager._updates_root()
        bkps = []
        for idx in range(4):
            b = upd / f"backup-1.9.{idx}-20261208-01000{idx}"
            b.mkdir(parents=True)
            (b / "cerebro.py").write_text(str(idx), encoding="utf-8")
            os.utime(b, (1000 + idx * 10, 1000 + idx * 10))
            bkps.append(b)

        # Protege o backup mais antigo via pending_verify em rollback_failed
        pv = self.manager._pending_verify_path()
        pv.parent.mkdir(parents=True, exist_ok=True)
        pv.write_text(json.dumps({"state": "rollback_failed", "backup": str(bkps[0])}), encoding="utf-8")

        self.manager._limpar_artefatos_antigos()
        restantes = sorted(p.name for p in upd.glob("backup-*"))
        self.assertEqual(restantes, sorted([bkps[0].name, bkps[2].name, bkps[3].name]))

    def test_restart_is_only_requested_when_a_file_is_locked(self):
        # Preparação em staging sempre exige execução explícita via script transacional, sem tocar ULTRON.exe
        job = self._aplicar(zip_valido())
        self.assertEqual(job["status"], "pronto")
        self.assertTrue(job["needs_restart"])
        self.assertTrue(job.get("script"))
        self.assertEqual((self.root / "ULTRON.exe").read_bytes(), b"MZ")

    def test_signed_sums_is_required(self):
        job = self._aplicar(zip_valido(), assinatura="ausente")
        self.assertEqual(job["status"], "erro")
        self.assertIn("Assinatura", job["message"])

    def test_wrong_signature_is_refused(self):
        job = self._aplicar(zip_valido(), assinatura="invalida")
        self.assertEqual(job["status"], "erro")
        self.assertIn("Assinatura", job["message"])

    def test_tampered_sums_is_refused(self):
        job = self._aplicar(zip_valido(), adulterar_sums=True)
        self.assertEqual(job["status"], "erro")
        self.assertIn("Assinatura", job["message"])

    def test_app_without_public_key_refuses_everything(self):
        # sem chave embutida não há como provar autenticidade: recusa antes de tudo
        def request(url, **_kwargs):
            if str(url).endswith(".sig"):
                raise atualizacao.UpdateError("sem assinatura")
            if "releases" in str(url):
                return release_fake()
            return b""

        with patch.object(atualizacao, "CHAVE_PUBLICA_ATUALIZACAO", ""), \
             patch.object(atualizacao, "_request", side_effect=request), \
             patch.object(atualizacao, "_download", side_effect=lambda _u, alvo, _h: (alvo.write_bytes(b"x"), (1, "0" * 64))[1]):
            self.manager.apply()
            for _ in range(200):
                if self.manager._job["status"] in {"pronto", "erro", "atualizado"}:
                    break
                import time
                time.sleep(0.02)
        self.assertEqual(self.manager._job["status"], "erro")
        self.assertIn("Assinatura", self.manager._job["message"])

    def test_release_without_checksums_is_refused(self):
        with patch.object(atualizacao, "_request", return_value=release_fake(com_checksums=False)):
            self.manager.apply()
            for _ in range(100):
                if self.manager._job["status"] in {"pronto", "erro", "atualizado"}:
                    break
                import time
                time.sleep(0.02)
        self.assertEqual(self.manager._job["status"], "erro")
        self.assertIn("SHA256SUMS", self.manager._job["message"])

    def test_runtime_and_app_asar_are_updated_transactionally(self):
        (self.root / "runtime" / "python").mkdir(parents=True)
        (self.root / "runtime" / "python" / "python.exe").write_bytes(b"old-runtime")
        (self.root / "electron" / "win-unpacked" / "resources").mkdir(parents=True)
        (self.root / "electron" / "win-unpacked" / "resources" / "app.asar").write_bytes(b"old-asar")

        staging = Path(self.temp.name) / "staging"
        (staging / "runtime" / "python").mkdir(parents=True)
        (staging / "runtime" / "python" / "python.exe").write_bytes(b"new-runtime")
        (staging / "electron" / "win-unpacked" / "resources").mkdir(parents=True)
        (staging / "electron" / "win-unpacked" / "resources" / "app.asar").write_bytes(b"new-asar")
        (staging / "cerebro.py").write_text("atualizado", encoding="utf-8")

        aplicados, _pendentes, backup = self.manager._apply_now(staging)
        self.assertIn("cerebro.py", aplicados)
        self.assertIn("runtime/python/python.exe", aplicados)
        self.assertIn("electron/win-unpacked/resources/app.asar", aplicados)

        script_path = self.manager._write_apply_script(staging, backup, target_version="9.9.9")
        conteudo = script_path.read_text(encoding="utf-8")
        self.assertNotIn("/XD runtime", conteudo)
        self.assertTrue(str(script_path).endswith(".ps1"))
        self.assertIn("U.L.T.R.O.N. Desktop", conteudo)
        self.assertIn("pending_verify.json", conteudo)

    def test_desktop_runtime_separa_preparo_alto_de_execucao_critica_com_pin(self):
        import config
        import desktop_runtime
        import seguranca
        import sessao
        import threading

        orig_hash = getattr(config, "PIN_HASH", "")
        config.PIN_HASH = seguranca.gerar_pin_hash("739150")
        sessao.desbloquear("pin")
        self.addCleanup(sessao.bloquear)
        self.addCleanup(setattr, config, "PIN_HASH", orig_hash)

        rt = desktop_runtime.DesktopRuntime(start_voice=False)
        chamadas = {"apply": 0, "launch": 0, "rollback": 0, "shutdown": 0}

        class FakeUpdater:
            def __init__(self):
                self._job = None

            def apply(self, *, restart_after: bool = False):
                chamadas["apply"] += 1
                self._job = {"status": "pronto", "needs_restart": True, "version": "9.9.9"}
                return dict(self._job)

            def launch_apply(self):
                chamadas["launch"] += 1
                return True

            def rollback(self):
                chamadas["rollback"] += 1
                return True

        rt._updater = FakeUpdater()
        rt.request_shutdown = lambda: chamadas.__setitem__("shutdown", chamadas["shutdown"] + 1)

        parar = threading.Event()
        self.addCleanup(parar.set)

        def responder(aprovado: bool, pin: str | None = None):
            while not parar.is_set():
                for ev in rt.poll_events():
                    if ev.get("type") == "confirmation_request":
                        rt.answer_confirmation(
                            ev["request_id"],
                            aprovado,
                            pin=pin,
                            operation_digest=ev.get("operation_digest"),
                        )
                        return
                parar.wait(0.01)

        # Sem aprovação -> preparo negado e nada executa
        t0 = threading.Thread(target=responder, args=(False, None), daemon=True)
        t0.start()
        with self.assertRaises(PermissionError):
            rt.update_and_restart()
        t0.join(timeout=2)
        self.assertEqual(chamadas, {"apply": 0, "launch": 0, "rollback": 0, "shutdown": 0})

        # Aprovado preparo (ALTO sem PIN), mesmo chamado 2x com status=pronto, NUNCA dispara launch nem shutdown
        t1 = threading.Thread(target=responder, args=(True, None), daemon=True)
        t1.start()
        res1 = rt.update_and_restart()
        t1.join(timeout=2)
        self.assertEqual(res1["status"], "baixando")

        t2 = threading.Thread(target=responder, args=(True, None), daemon=True)
        t2.start()
        res2 = rt.update_and_restart()
        t2.join(timeout=2)
        self.assertEqual(res2["status"], "pronto")
        self.assertEqual(chamadas["launch"], 0)
        self.assertEqual(chamadas["shutdown"], 0)

        # Execução (CRITICO) falha sem PIN / com PIN errado e só dispara com PIN PBKDF2 válido
        with patch.object(desktop_runtime, "ARQUIVO_SESSAO", Path(self.temp.name) / "sessao.json"):
            t3 = threading.Thread(target=responder, args=(True, "000000"), daemon=True)
            t3.start()
            with self.assertRaises(PermissionError):
                rt.launch_update()
            t3.join(timeout=2)
            self.assertEqual(chamadas["launch"], 0)

            t4 = threading.Thread(target=responder, args=(True, "739150"), daemon=True)
            t4.start()
            self.assertTrue(rt.launch_update())
            t4.join(timeout=2)
            self.assertEqual(chamadas["launch"], 1)
            self.assertEqual(chamadas["shutdown"], 1)

            # Rollback (CRITICO) exige PIN válido
            t5 = threading.Thread(target=responder, args=(True, None), daemon=True)
            t5.start()
            with self.assertRaises(PermissionError):
                rt.rollback_update()
            t5.join(timeout=2)
            self.assertEqual(chamadas["rollback"], 0)

            t6 = threading.Thread(target=responder, args=(True, "739150"), daemon=True)
            t6.start()
            self.assertTrue(rt.rollback_update())
            t6.join(timeout=2)
            self.assertEqual(chamadas["rollback"], 1)

    def test_migracao_permissoes_legada_sem_defaults_preserva_sem_inferir(self):
        pasta = Path(self.temp.name) / "legacy_perms"
        pasta.mkdir()
        user_p = pasta / "permissoes.json"
        original = {"allowlist": {"operacoes": ["arquivo.criar"]}}
        user_p.write_text(json.dumps(original), encoding="utf-8")
        new_def = pasta / "new.defaults.json"
        new_def.write_text(json.dumps({"allowlist": {"operacoes": ["arquivo.criar", "nova.op"]}}), encoding="utf-8")

        res = atualizacao.calcular_revisao_permissoes(
            user_p,
            pasta / "nao_existe.defaults.json",
            new_def,
            from_version="3.1.0",
            to_version="3.5.0",
        )
        self.assertIsNone(res)
        self.assertEqual(json.loads(user_p.read_text(encoding="utf-8")), original)

    def test_launch_apply_rejeita_toctou_em_staging_e_script_e_lanca_desacoplado(self):
        job = self._aplicar(zip_valido())
        self.assertEqual(job["status"], "pronto", job.get("message"))
        prepared = self.manager._state()["prepared_update"]
        stg_file = Path(prepared["staging"]) / "cerebro.py"
        script_file = Path(prepared["script"])

        # 1) Alteração pós-staging no payload -> launch_apply recusa antes de iniciar processo
        orig_bytes = stg_file.read_bytes()
        stg_file.write_bytes(orig_bytes + b"\n# adulterado\n")
        with patch("atualizacao.subprocess.Popen") as m_popen:
            self.assertFalse(self.manager.launch_apply())
            self.assertEqual(m_popen.call_count, 0)
        stg_file.write_bytes(orig_bytes)

        # 2) Alteração pós-preparo no script .ps1 -> launch_apply recusa
        orig_script = script_file.read_bytes()
        script_file.write_bytes(orig_script + b"\r\n# adulterado\r\n")
        with patch("atualizacao.subprocess.Popen") as m_popen:
            self.assertFalse(self.manager.launch_apply())
            self.assertEqual(m_popen.call_count, 0)
        script_file.write_bytes(orig_script)

        # 3) Íntegro -> dispara powershell desacoplado com flags corretas
        with patch("atualizacao.subprocess.Popen") as m_popen:
            self.assertTrue(self.manager.launch_apply())
            self.assertEqual(m_popen.call_count, 1)
            cmd, kwargs = m_popen.call_args.args[0], m_popen.call_args.kwargs
            self.assertEqual(cmd[0], "powershell")
            self.assertIn("-NoProfile", cmd)
            self.assertIn("-ExecutionPolicy", cmd)
            self.assertIn("Bypass", cmd)
            self.assertTrue(kwargs.get("close_fds"))
            if os.name == "nt":
                self.assertEqual(kwargs.get("creationflags") & 0x00000208, 0x00000208)

    def test_script_transacional_real_com_acento_remove_obsoletos_preserva_permissoes_e_gera_backup_manifest(self):
        import subprocess

        root_acento = Path(self.temp.name) / "Pasta Padrão Ação"
        (root_acento / "electron").mkdir(parents=True)
        (root_acento / "dados").mkdir(parents=True)
        (root_acento / "electron" / "package.json").write_text(json.dumps({"version": "1.9.4"}), encoding="utf-8")
        (root_acento / "cerebro.py").write_text("# v1.9.4\n", encoding="utf-8")
        (root_acento / "obsoleto.py").write_text("# deve sair\n", encoding="utf-8")
        (root_acento / ".env").write_text("GEMINI_API_KEY=segredo_real\n", encoding="utf-8")
        (root_acento / ".portable").write_text("portable\n", encoding="utf-8")
        (root_acento / "dados" / "ultron.db").write_bytes(b"SQLITE_USER_DATA")

        user_perms = {
            "confirmacao": {"baixo": False, "medio": "sempre", "alto": True, "critico": True},
            "allowlist": {"operacoes": ["arquivo.criar"], "teclas_seguras": ["playpause"], "comandos": ["ping"]},
        }
        old_defaults = {
            "allowlist": {"operacoes": ["arquivo.criar", "pasta.criar"], "teclas_seguras": ["playpause"], "comandos": ["ping"]},
        }
        new_defaults = {
            "allowlist": {
                "operacoes": ["arquivo.criar", "pasta.criar", "nova.operacao.teste"],
                "teclas_seguras": ["playpause"],
                "comandos": ["ping"],
            },
        }
        (root_acento / "permissoes.json").write_text(json.dumps(user_perms), encoding="utf-8")
        (root_acento / "permissoes.defaults.json").write_text(json.dumps(old_defaults), encoding="utf-8")
        old_manifest = {
            "schema": 1,
            "version": "1.9.4",
            "arch": "win-x64",
            "files": {
                "electron/package.json": {"sha256": "a" * 64, "size": 1},
                "cerebro.py": {"sha256": "b" * 64, "size": 1},
                "obsoleto.py": {"sha256": "c" * 64, "size": 1},
                "permissoes.defaults.json": {"sha256": "d" * 64, "size": 1},
            },
        }
        (root_acento / "RELEASE_MANIFEST.json").write_text(json.dumps(old_manifest), encoding="utf-8")

        staging = Path(self.temp.name) / "Staging Padrão"
        (staging / "electron").mkdir(parents=True)
        (staging / "electron" / "package.json").write_text(json.dumps({"version": "9.9.9"}), encoding="utf-8")
        (staging / "cerebro.py").write_text("# v9.9.9\n", encoding="utf-8")
        (staging / "novo_modulo.py").write_text("# novo\n", encoding="utf-8")
        (staging / "permissoes.json").write_text(json.dumps(new_defaults), encoding="utf-8")
        (staging / "permissoes.defaults.json").write_text(json.dumps(new_defaults), encoding="utf-8")
        new_manifest_files = {}
        for p in sorted(staging.rglob("*")):
            if p.is_file():
                rel = p.relative_to(staging).as_posix()
                new_manifest_files[rel] = {"sha256": atualizacao._sha256_file(p), "size": p.stat().st_size}
        new_manifest = {"schema": 1, "version": "9.9.9", "arch": "win-x64", "files": new_manifest_files}
        (staging / "RELEASE_MANIFEST.json").write_text(json.dumps(new_manifest), encoding="utf-8")

        mgr = atualizacao.UpdateManager(root_acento)
        obsoletos, adicionados = mgr._calcular_diff_arquivos(staging, new_manifest)
        self.assertEqual(obsoletos, ["obsoleto.py"])
        self.assertEqual(adicionados, ["novo_modulo.py"])

        review = atualizacao.calcular_revisao_permissoes(
            root_acento / "permissoes.json",
            root_acento / "permissoes.defaults.json",
            staging / "permissoes.defaults.json",
            from_version="1.9.4",
            to_version="9.9.9",
        )
        self.assertIsNotNone(review)
        backup = mgr._updates_root() / "backup-acento-test"
        script = mgr._write_apply_script(
            staging,
            backup,
            target_version="9.9.9",
            obsolete_files=obsoletos,
            added_files=adicionados,
            pending_review=review,
            wait_iterations=2,
            wait_sleep_ms=50,
            launch_after=False,
        )

        res = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(res.returncode, 0, res.stdout + "\n" + res.stderr)
        self.assertEqual((root_acento / "cerebro.py").read_text(encoding="utf-8"), "# v9.9.9\n")
        self.assertTrue((root_acento / "novo_modulo.py").is_file())
        self.assertFalse((root_acento / "obsoleto.py").exists())
        self.assertEqual((root_acento / ".env").read_text(encoding="utf-8"), "GEMINI_API_KEY=segredo_real\n")
        self.assertEqual((root_acento / ".portable").read_text(encoding="utf-8"), "portable\n")
        self.assertEqual((root_acento / "dados" / "ultron.db").read_bytes(), b"SQLITE_USER_DATA")

        # permissoes.json NÃO sofre ampliação nem reativação automática
        perms_finais = json.loads((root_acento / "permissoes.json").read_text(encoding="utf-8"))
        self.assertEqual(perms_finais, user_perms)
        self.assertNotIn("nova.operacao.teste", perms_finais["allowlist"]["operacoes"])
        self.assertNotIn("pasta.criar", perms_finais["allowlist"]["operacoes"])

        rev_path = mgr._pending_permissions_review_path()
        self.assertTrue(rev_path.is_file())
        rev_data = json.loads(rev_path.read_text(encoding="utf-8"))
        self.assertFalse(rev_data["acknowledged"])
        self.assertEqual(rev_data["pending_allowlist"]["operacoes"], ["nova.operacao.teste"])

        pv = json.loads(mgr._pending_verify_path().read_text(encoding="utf-8"))
        self.assertEqual(pv["state"], "pending")
        self.assertFalse(pv["verified"])
        bkp_manifest = backup / "BACKUP_MANIFEST.json"
        self.assertTrue(bkp_manifest.is_file())
        self.assertEqual(pv["backup_manifest_sha256"], atualizacao._sha256_file(bkp_manifest))

    def test_script_transacional_aborta_sem_mutar_quando_processo_residual_ativo(self):
        import shutil
        import subprocess

        ping_exe = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "ping.exe"
        if not ping_exe.is_file():
            self.skipTest("ping.exe ausente para simular processo residual")

        root_proc = Path(self.temp.name) / "proc_ativo"
        (root_proc / "electron").mkdir(parents=True)
        (root_proc / "electron" / "package.json").write_text(json.dumps({"version": "1.9.4"}), encoding="utf-8")
        (root_proc / "cerebro.py").write_text("# intacto\n", encoding="utf-8")
        shutil.copy2(ping_exe, root_proc / "ULTRON.exe")

        staging = Path(self.temp.name) / "stg_proc"
        (staging / "electron").mkdir(parents=True)
        (staging / "electron" / "package.json").write_text(json.dumps({"version": "9.9.9"}), encoding="utf-8")
        (staging / "cerebro.py").write_text("# novo\n", encoding="utf-8")

        mgr = atualizacao.UpdateManager(root_proc)
        backup = mgr._updates_root() / "backup-proc-abort"
        script = mgr._write_apply_script(
            staging,
            backup,
            target_version="9.9.9",
            wait_iterations=2,
            wait_sleep_ms=50,
            launch_after=False,
        )

        proc = subprocess.Popen(
            [str(root_proc / "ULTRON.exe"), "127.0.0.1", "-n", "15"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            res = subprocess.run(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)],
                capture_output=True,
                text=True,
                timeout=20,
            )
        finally:
            proc.terminate()
            proc.wait(timeout=5)

        self.assertEqual(res.returncode, 2, res.stdout + "\n" + res.stderr)
        self.assertFalse(backup.exists())
        self.assertEqual((root_proc / "cerebro.py").read_text(encoding="utf-8"), "# intacto\n")

    def test_script_transacional_falha_copia_faz_rollback_verificado_e_rollback_failed(self):
        import ctypes
        import subprocess

        # Parte A: cópia parcial (copia parcial_novo.py mas falha ao ler cerebro.py travado no staging)
        # -> catch restaura backup, remove parcial_novo.py e verifica SHA-256 -> exit 1
        root_ok = Path(self.temp.name) / "rb_ok"
        (root_ok / "electron").mkdir(parents=True)
        (root_ok / "electron" / "package.json").write_text(json.dumps({"version": "1.9.4"}), encoding="utf-8")
        (root_ok / "cerebro.py").write_text("# v1.9.4\n", encoding="utf-8")

        stg_ok = Path(self.temp.name) / "stg_rb_ok"
        (stg_ok / "electron").mkdir(parents=True)
        (stg_ok / "electron" / "package.json").write_text(json.dumps({"version": "9.9.9"}), encoding="utf-8")
        (stg_ok / "parcial_novo.py").write_text("# copiado antes da falha\n", encoding="utf-8")
        stg_locked = stg_ok / "cerebro.py"
        stg_locked.write_text("# v9.9.9\n", encoding="utf-8")

        mgr_ok = atualizacao.UpdateManager(root_ok)
        bkp_ok = mgr_ok._updates_root() / "backup-rb-ok"
        script_ok = mgr_ok._write_apply_script(
            stg_ok,
            bkp_ok,
            target_version="9.9.9",
            added_files=["parcial_novo.py"],
            wait_iterations=1,
            wait_sleep_ms=20,
            launch_after=False,
        )
        # dwShareMode=0 bloqueia leitura pelo robocopy apenas em stg_ok\cerebro.py
        h_stg = ctypes.windll.kernel32.CreateFileW(
            str(stg_locked), 0x80000000 | 0x40000000, 0, None, 3, 0x80, None
        )
        self.assertNotEqual(h_stg, -1)
        try:
            res_ok = subprocess.run(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script_ok)],
                capture_output=True,
                text=True,
                timeout=30,
            )
        finally:
            ctypes.windll.kernel32.CloseHandle(h_stg)

        self.assertEqual(res_ok.returncode, 1, res_ok.stdout + "\n" + res_ok.stderr)
        self.assertFalse((root_ok / "parcial_novo.py").exists())
        self.assertEqual((root_ok / "cerebro.py").read_text(encoding="utf-8"), "# v1.9.4\n")
        pv_ok = json.loads(mgr_ok._pending_verify_path().read_text(encoding="utf-8"))
        self.assertEqual(pv_ok["state"], "rolled_back")
        self.assertTrue(pv_ok["verified"])

        # Parte B: arquivo bloqueado impede restauração Backup->Root -> rollback_failed e backup preservado -> exit 3
        root_fail = Path(self.temp.name) / "rb_fail"
        (root_fail / "electron").mkdir(parents=True)
        (root_fail / "electron" / "package.json").write_text(json.dumps({"version": "1.9.4"}), encoding="utf-8")
        locked_target = root_fail / "cerebro.py"
        locked_target.write_text("# travado para escrita\n", encoding="utf-8")

        mgr_fail = atualizacao.UpdateManager(root_fail)
        bkp_fail = mgr_fail._updates_root() / "backup-rb-fail"
        script_fail = mgr_fail._write_apply_script(
            Path(self.temp.name) / "staging_inexistente_b",
            bkp_fail,
            target_version="9.9.9",
            added_files=[],
            wait_iterations=1,
            wait_sleep_ms=20,
            launch_after=False,
        )

        # FILE_SHARE_READ (1): robocopy lê para backup, mas restauração /IS /IT em Root falha ao sobrescrever
        handle = ctypes.windll.kernel32.CreateFileW(
            str(locked_target), 0x80000000 | 0x40000000, 1, None, 3, 0x80, None
        )
        self.assertNotEqual(handle, -1)
        try:
            res_fail = subprocess.run(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script_fail)],
                capture_output=True,
                text=True,
                timeout=30,
            )
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)

        self.assertEqual(res_fail.returncode, 3, res_fail.stdout + "\n" + res_fail.stderr)
        self.assertTrue(bkp_fail.is_dir())
        self.assertTrue((bkp_fail / "BACKUP_MANIFEST.json").is_file())
        pv_fail = json.loads(mgr_fail._pending_verify_path().read_text(encoding="utf-8"))
        self.assertEqual(pv_fail["state"], "rollback_failed")
        self.assertFalse(pv_fail["verified"])


if __name__ == "__main__":
    unittest.main()
