"""Atualização do ULTRON a partir do GitHub, verificada e com reversão.

Fluxo (tudo em loopback/local, sem privilégio de administrador):

    GET  /api/v1/update/check     -> consulta o Release mais recente e compara versões
    POST /api/v1/update/apply     -> baixa o ZIP, confere o SHA-256 publicado,
                                     guarda um backup e agenda a troca de arquivos
    POST /api/v1/update/restart   -> reabre o ULTRON com a versão nova
    POST /api/v1/update/rollback  -> volta para o backup anterior (se a troca já ocorreu)

Decisões de segurança:
  * só HTTPS e só hosts do GitHub (api.github.com e o domínio de download de assets);
  * o ZIP só é aplicado se o SHA-256 bater com o `SHA256SUMS.txt` do Release;
  * arquivos de dados (.env, dados/, logs/, venv/, electron/node_modules) nunca são
    tocados na troca — só código e assets do pacote;
  * a troca acontece por um script externo (.bat) que espera o processo terminar,
    porque o Windows não deixa substituir um .exe/.pyc em uso;
  * se algo falhar, a versão anterior continua no backup e o rollback é automático.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path, PureWindowsPath

APP_NAME = "U.L.T.R.O.N."

# Chave pública Ed25519 que assina o SHA256SUMS.txt de cada Release.
# Gerada por tools/gerar_chaves.py; a privada fica fora do repositório.
# É IMUTÁVEL de propósito: aceitar override por variável de ambiente permitiria que
# qualquer processo (ou um .env adulterado) trocasse a chave e assinasse um pacote falso.
# Enquanto estiver vazia, o app recusa atualizações (não há como provar autenticidade).
CHAVE_PUBLICA_ATUALIZACAO = "NCth8nDKGIOqL0hkMMTrNoySPmgXJYbmPMkgowaK4RE="
DEFAULT_REPO = "viniciusnpaula-bit/U.L.T.R.O.N.-Desktop"
ALLOWED_HOSTS = {"api.github.com", "objects.githubusercontent.com", "github.com",
                 "release-assets.githubusercontent.com"}
MAX_DOWNLOAD_BYTES = 700 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 1500 * 1024 * 1024
MAX_ZIP_FILES = 25000
MAX_PORTABLE_MARKER_BYTES = 256
MAX_BACKUPS_RETAINED = 2
_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
PROTECTED = (".env", ".portable", "dados", "logs", "venv", ".venv", ".git", ".ultron-state.json")
PROTECAO_PASTAS = {"venv", ".venv", "node_modules", "dados", "logs", ".git", "build", "__pycache__"}
# Nunca sobrescreve nada fora destes tipos na raiz; subpastas do pacote compilado
# (runtime/python e electron/win-unpacked) são validadas contra o manifesto SHA-256.
ALLOWED_SUFFIXES = {
    ".py", ".pyi", ".pyx", ".pxd", ".pth", ".js", ".mjs", ".cjs", ".json", ".html", ".css",
    ".svg", ".png", ".ico", ".md", ".txt", ".bat", ".ps1", ".yml", ".yaml", ".toml", ".cfg",
    ".exe", ".dll", ".pyd", ".so", ".lib", ".asar", ".pak", ".bin", ".dat", ".node",
    ".woff", ".woff2", ".ttf", ".otf", ".pem", ".crt", ".typed", ".template",
}
STATE_NAME = ".ultron-state.json"


class UpdateError(RuntimeError):
    """Falha segura: nada foi alterado no disco."""


def _version_tuple(value: str) -> tuple[int, ...]:
    parts = re.findall(r"\d+", str(value or ""))
    return tuple(int(part) for part in parts[:4]) or (0,)


def _current_version(root: Path) -> str:
    try:
        package = json.loads((root / "electron" / "package.json").read_text(encoding="utf-8"))
        return str(package.get("version") or "0.0.0")
    except (OSError, ValueError):
        return "0.0.0"


def _url_permitida(url: str, allowed_hosts: set[str]) -> str:
    """Valida esquema e host de uma URL de atualização.

    Também rejeita credenciais embutidas (`https://api.github.com@evil.com`), que
    passariam por uma checagem ingênua de `hostname`.
    """
    try:
        parsed = urllib.parse.urlsplit(url)
    except ValueError as error:
        raise UpdateError("Endereço de atualização inválido.") from error
    if parsed.scheme != "https":
        raise UpdateError("A atualização exige HTTPS.")
    if parsed.username or parsed.password:
        raise UpdateError("Endereço de atualização inválido.")
    if (parsed.hostname or "").lower() not in {h.lower() for h in allowed_hosts}:
        raise UpdateError("O host de atualização não é permitido.")
    return url


class _RedirectSeguro(urllib.request.HTTPRedirectHandler):
    """Confere o host de CADA redirecionamento antes de segui-lo.

    `urlopen` segue redirects sozinho; sem isto, uma URL do GitHub poderia
    redirecionar para um servidor arbitrário e o `sha256sums`/`zip` viriam de lá.
    """

    def __init__(self, allowed_hosts: set[str]) -> None:
        super().__init__()
        self._allowed_hosts = set(allowed_hosts)

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _url_permitida(newurl, self._allowed_hosts)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _abrir(request: urllib.request.Request, allowed_hosts: set[str], timeout: float):
    """Abre a URL validando a origem inicial, cada redirect e a URL final."""
    _url_permitida(request.full_url, allowed_hosts)
    opener = urllib.request.build_opener(_RedirectSeguro(allowed_hosts))
    response = opener.open(request, timeout=timeout)
    try:
        _url_permitida(response.geturl(), allowed_hosts)
    except UpdateError:
        response.close()
        raise
    return response


def _request(url: str, *, timeout: float = 15.0, accept: str = "application/vnd.github+json",
             limit: int = 2 * 1024 * 1024) -> bytes:
    request = urllib.request.Request(url, headers={"Accept": accept, "User-Agent": "ULTRON-Desktop"})
    with _abrir(request, ALLOWED_HOSTS, timeout) as response:
        chunks, total = [], 0
        while True:
            chunk = response.read(64 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > limit:
                raise UpdateError("Resposta do GitHub maior que o esperado.")
            chunks.append(chunk)
    return b"".join(chunks)


def _download(url: str, destino: Path, allowed_hosts: set[str]) -> tuple[int, str]:
    request = urllib.request.Request(url, headers={"User-Agent": "ULTRON-Desktop"})
    digest = hashlib.sha256()
    total = 0
    with _abrir(request, allowed_hosts, 60) as response, destino.open("wb") as handle:
        while True:
            chunk = response.read(256 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_DOWNLOAD_BYTES:
                raise UpdateError("O pacote de atualização é grande demais.")
            digest.update(chunk)
            handle.write(chunk)
    return total, digest.hexdigest()


class UpdateManager:
    def __init__(self, root: Path, repo: str | None = None, log=None) -> None:
        self.root = Path(root).resolve()
        self.repo = (repo or DEFAULT_REPO).strip()
        self.log = log or (lambda _msg: None)
        self._lock = threading.Lock()
        self._job: dict | None = None
        self._state_path = self.root / STATE_NAME

    # ------------------------------------------------------------- estado
    @property
    def current_version(self) -> str:
        return _current_version(self.root)

    def _state(self) -> dict:
        if getattr(self, "_state_cache", None) is not None:
            return dict(self._state_cache)
        try:
            self._state_cache = json.loads(self._state_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self._state_cache = {}
        return dict(self._state_cache)

    def _save_state(self, **values) -> dict:
        state = {**self._state(), **values, "updated_at": time.time()}
        self._state_cache = dict(state)
        tmp_path = self._state_path.with_suffix(".tmp")
        try:
            self._state_path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path.write_text(json.dumps(state, indent=2), encoding="utf-8")
            tmp_path.replace(self._state_path)
        except OSError:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
        return state

    def describe(self) -> dict:
        state = self._state()
        last = state.get("last_check") or {}
        return {
            "current_version": self.current_version,
            "repo": self.repo,
            "auto_check": state.get("auto_check", True),
            "last_check": last or None,
            "job": self._job,
            "needs_restart": bool((self._job or {}).get("needs_restart")),
            "pending_version": state.get("pending_version"),
        }

    # ------------------------------------------------------------- consulta
    def check(self, *, timeout: float = 15.0) -> dict:
        """Compara a versão instalada com o último Release publicado."""
        with self._lock:
            try:
                raw = _request(f"https://api.github.com/repos/{self.repo}/releases/latest", timeout=timeout)
            except urllib.error.HTTPError as error:
                if error.code in (403, 404):
                    alternativa = self._check_from_list(timeout)
                    if alternativa is not None:
                        return alternativa
                if error.code == 404:
                    resultado = {"status": "sem_release", "current_version": self.current_version,
                                 "repo": self.repo, "message": "Ainda não há release publicado neste repositório."}
                else:
                    resultado = {"status": "erro", "current_version": self.current_version, "repo": self.repo,
                                 "message": f"O GitHub respondeu {error.code}."}
                self._save_state(last_check={**resultado, "at": time.time()})
                return resultado
            except (urllib.error.URLError, OSError, UpdateError) as error:
                resultado = {"status": "erro", "current_version": self.current_version, "repo": self.repo,
                             "message": f"Sem acesso ao GitHub ({type(error).__name__})."}
                self._save_state(last_check={**resultado, "at": time.time()})
                return resultado

            try:
                release = json.loads(raw.decode("utf-8"))
            except ValueError:
                raise UpdateError("Resposta do GitHub inválida.") from None
            tag = str(release.get("tag_name") or release.get("name") or "").strip()
            latest = tag.lstrip("vV")
            assets = release.get("assets") or []
            zip_asset = next(
                (a for a in assets if str(a.get("name", "")).lower().endswith("-portable.zip")),
                next((a for a in assets if str(a.get("name", "")).lower().endswith(".zip")), None),
            )
            sums_asset = next((a for a in assets if str(a.get("name", "")).lower() == "sha256sums.txt"), None)
            sig_asset = next((a for a in assets if str(a.get("name", "")).lower() == "sha256sums.txt.sig"), None)
            resultado = {
                "status": "ok",
                "current_version": self.current_version,
                "latest_version": latest or self.current_version,
                "tag": tag,
                "repo": self.repo,
                "update_available": _version_tuple(latest) > _version_tuple(self.current_version),
                "notes": str(release.get("body") or "")[:4000],
                "published_at": release.get("published_at"),
                "html_url": release.get("html_url"),
                "asset": {"name": zip_asset.get("name"), "size": zip_asset.get("size"),
                          "url": zip_asset.get("browser_download_url")} if zip_asset else None,
                "checksums": sums_asset.get("browser_download_url") if sums_asset else None,
                "assinatura": sig_asset.get("browser_download_url") if sig_asset else None,
            }
            self._save_state(last_check={**resultado, "at": time.time()})
            self.log(f"Atualização: instalada {resultado['current_version']} / publicada {resultado['latest_version']}")
            return resultado

    def _check_from_list(self, timeout: float) -> dict | None:
        """Fallback quando /releases/latest não existe: pega o Release estável mais recente."""
        try:
            raw = _request(f"https://api.github.com/repos/{self.repo}/releases", timeout=timeout)
            releases = json.loads(raw.decode("utf-8"))
        except Exception:
            return None
        if not isinstance(releases, list) or not releases:
            return None
        estaveis = [r for r in releases if not r.get("draft") and not r.get("prerelease")]
        if not estaveis:
            return None
        release = max(estaveis, key=lambda r: _version_tuple(str(r.get("tag_name", "")).lstrip("vV")))
        tag = str(release.get("tag_name") or "")
        latest = tag.lstrip("vV")
        assets = release.get("assets") or []
        zip_asset = next(
            (a for a in assets if str(a.get("name", "")).lower().endswith("-portable.zip")),
            next((a for a in assets if str(a.get("name", "")).lower().endswith(".zip")), None),
        )
        sums_asset = next((a for a in assets if str(a.get("name", "")).lower() == "sha256sums.txt"), None)
        sig_asset = next((a for a in assets if str(a.get("name", "")).lower() == "sha256sums.txt.sig"), None)
        resultado = {
            "status": "ok",
            "current_version": self.current_version,
            "latest_version": latest or self.current_version,
            "tag": tag,
            "repo": self.repo,
            "update_available": _version_tuple(latest) > _version_tuple(self.current_version),
            "notes": str(release.get("body") or "")[:4000],
            "published_at": release.get("published_at"),
            "html_url": release.get("html_url"),
            "asset": {"name": zip_asset.get("name"), "size": zip_asset.get("size"),
                      "url": zip_asset.get("browser_download_url")} if zip_asset else None,
            "checksums": sums_asset.get("browser_download_url") if sums_asset else None,
            "assinatura": sig_asset.get("browser_download_url") if sig_asset else None,
        }
        self._save_state(last_check={**resultado, "at": time.time()})
        return resultado

    def set_auto_check(self, enabled: bool) -> bool:
        self._save_state(auto_check=bool(enabled))
        return bool(enabled)

    # ------------------------------------------------------------- aplicação
    def apply(self, *, restart_after: bool = False) -> dict:
        """Prepara a atualização em staging: baixa, confere assinatura Ed25519 + SHA-256
        e gera o script transacional sem sobrescrever arquivos em uso.

        A execução do atualizador ocorre exclusivamente via launch_apply() (rota CRITICO + PIN).
        Roda em thread; o progresso fica em self._job."""
        _ = restart_after
        if self._job and self._job.get("status") in {"baixando", "aplicando", "pronto"}:
            return self._job
        self._job = {"status": "baixando", "percent": 0, "message": "Consultando o GitHub…",
                     "started_at": time.time(), "needs_restart": False}
        thread = threading.Thread(target=self._apply_worker, args=(False,),
                                  name="ultron-update", daemon=True)
        thread.start()
        return self._job

    def _set_job(self, **values) -> None:
        if self._job is not None:
            self._job = {**self._job, **values}

    def _apply_worker(self, restart_after: bool) -> None:
        work: Path | None = None
        sucesso_staging = False
        try:
            info = self.check()
            if info.get("status") != "ok":
                self._set_job(status="erro", message=info.get("message") or "Não foi possível verificar.")
                return
            if not info.get("update_available"):
                self._set_job(status="atualizado", percent=100, message="Você já está na versão mais recente.")
                return
            asset = info.get("asset")
            if not asset or not asset.get("url"):
                self._set_job(status="erro", message="O Release não tem um pacote .zip para baixar.")
                return
            if not info.get("checksums"):
                self._set_job(status="erro", message="O Release não publica SHA256SUMS.txt; atualização recusada.")
                return

            target_version = str(info.get("latest_version") or "").strip()
            safe_ver = re.sub(r"[^0-9A-Za-z._-]+", "_", target_version) or "unknown"
            self._set_job(status="baixando", percent=5, message=f"Baixando {asset['name']}…")
            work = self._updates_root() / f"staging-{safe_ver}-{secrets.token_hex(6)}"
            work.mkdir(parents=True, exist_ok=False)
            destino = work / Path(str(asset["name"])).name
            allowed = set(ALLOWED_HOSTS)
            _, digest = _download(str(asset["url"]), destino, allowed)

            self._set_job(percent=40, message="Conferindo a assinatura do pacote (Ed25519)…")
            try:
                sums_bytes = _request(str(info["checksums"]), accept="text/plain", limit=512 * 1024)
            except (urllib.error.URLError, OSError, UpdateError):
                self._set_job(status="erro", message="Não consegui baixar o SHA256SUMS.txt do Release.")
                return
            if not self._assinatura_confere(info, sums_bytes):
                self.log("Atualização recusada: assinatura do SHA256SUMS.txt inválida ou ausente.")
                self._set_job(status="erro", needs_restart=False,
                              message=("Assinatura da atualização inválida ou ausente. "
                                       "Por segurança o pacote foi descartado. "
                                       f"Baixe o Release manualmente em https://github.com/{self.repo}/releases"))
                return

            self._set_job(percent=45, message="Conferindo o SHA-256 do pacote…")
            brutos = sums_bytes.decode("utf-8", "replace")
            esperado = ""
            for linha in brutos.splitlines():
                partes = linha.split()
                if len(partes) >= 2 and partes[-1].lstrip("*") == Path(str(asset["name"])).name:
                    esperado = partes[0].lower()
                    break
            if not esperado:
                self._set_job(status="erro", message="O pacote não está listado no SHA256SUMS.txt.")
                return
            if esperado != digest:
                self._set_job(status="erro", message="SHA-256 não confere: o download foi descartado.")
                self.log("Atualização recusada: hash diferente.")
                return

            self._set_job(status="aplicando", percent=60, message="Preparando os arquivos…")
            staging = work / "staging"
            staging.mkdir()
            arquivos_preparados = self._extrair_zip_seguro(destino, staging)

            if not (staging / "electron" / "package.json").is_file():
                raise UpdateError("O pacote não parece ser do ULTRON (sem electron/package.json).")

            self._validar_release_manifest(staging, target_version=target_version)
            destino.unlink(missing_ok=True)

            backup = self._updates_root() / f"backup-{self.current_version}-{time.strftime('%Y%m%d-%H%M%S')}"
            self._set_job(percent=75, message="Preparando pacote verificado em staging…")
            self._save_state(
                last_backup=str(backup),
                pending_version=target_version,
                applied_manifest=self._manifest(staging),
                pending_version_files=arquivos_preparados,
                restart_after=False,
            )

            script = self._write_apply_script(staging, backup, target_version=target_version)
            self._limpar_artefatos_antigos(manter_staging=work, manter_script=script)
            sucesso_staging = True
            self._set_job(
                status="pronto",
                percent=100,
                needs_restart=True,
                message=(
                    f"{target_version} preparada em staging. "
                    "Execute a atualização com confirmação e PIN para aplicar e reiniciar."
                ),
                script=str(script),
                backup=str(backup),
                version=target_version,
                applied=0,
                pending=max(1, len(arquivos_preparados)),
            )
            self.log(
                f"Atualização {target_version} preparada em staging "
                f"({len(arquivos_preparados)} arquivo(s)); aguardando execução explícita."
            )
        except UpdateError as error:
            self._set_job(status="erro", message=str(error))
            self.log(f"Atualização falhou: {error}")
        except Exception as error:  # noqa: BLE001 - nunca deixa a thread morrer em silêncio
            self._set_job(status="erro", message=f"Falha inesperada na atualização ({type(error).__name__}).")
            self.log(f"Atualização falhou: {type(error).__name__}")
        finally:
            if not sucesso_staging and work is not None and work.exists():
                shutil.rmtree(work, ignore_errors=True)

    def _assinatura_confere(self, info: dict, sums_bytes: bytes) -> bool:
        """Confere SHA256SUMS.txt.sig (Ed25519) com a chave pública embutida.

        Regra dura: sem assinatura válida, nada é aplicado. O SHA-256 sozinho só
        provaria que o arquivo não corrompeu no download, não que veio de nós.
        """
        assinatura_url = info.get("assinatura")
        if not assinatura_url:
            self.log("Release sem SHA256SUMS.txt.sig.")
            return False
        if not CHAVE_PUBLICA_ATUALIZACAO:
            self.log("App sem chave pública embutida: atualização recusada por padrão.")
            return False
        try:
            assinatura_bytes = _request(str(assinatura_url), accept="application/octet-stream",
                                        limit=4096)
        except (urllib.error.URLError, OSError, UpdateError) as erro:
            self.log(f"Falha ao baixar a assinatura ({type(erro).__name__}).")
            return False
        try:
            import assinatura
            publica = assinatura.carregar_publica_base64(CHAVE_PUBLICA_ATUALIZACAO)
            return assinatura.verificar(sums_bytes, assinatura_bytes, publica)
        except Exception as erro:  # chave malformada, base64 inválido, etc.
            self.log(f"Assinatura não pôde ser verificada ({type(erro).__name__}).")
            return False

    # ------------------------------------------------------------- aplicação imediata
    def _apply_now(self, staging: Path) -> tuple[list[str], list[str], Path]:
        """Copia da área de preparo para a instalação.

        Arquivos em uso no Windows (o .exe e a interface carregada) dão PermissionError;
        esses ficam para o script de reinício. Tudo o mais é aplicado na hora — assim
        uma atualização que só mexe em Python já vale no próximo comando, sem reiniciar.

        Devolve (aplicados, pendentes, backup_pre): o backup contém exatamente os
        arquivos que existiam antes e foram sobrescritos, para rollback confiável.
        """
        aplicados, pendentes = [], []
        backup = self._backup_root() / f"pre-apply-{time.strftime('%Y%m%d-%H%M%S')}"
        for arquivo in staging.rglob("*"):
            if not arquivo.is_file():
                continue
            relativo = arquivo.relative_to(staging)
            relativo_lower = [p.lower() for p in relativo.parts]
            if relativo_lower[0] in PROTECTED or any(parte in PROTECAO_PASTAS for parte in relativo_lower):
                continue
            destino = self.root / relativo
            destino.parent.mkdir(parents=True, exist_ok=True)
            try:
                if destino.is_file():
                    alvo_backup = backup / relativo
                    alvo_backup.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(destino, alvo_backup)
                shutil.copy2(arquivo, destino)
                aplicados.append(relativo.as_posix())
            except (PermissionError, OSError):
                pendentes.append(relativo.as_posix())
        return aplicados, pendentes, backup

    # ------------------------------------------------------------- apoio
    def _updates_root(self) -> Path:
        if (self.root / ".portable").is_file():
            destino = self.root / "dados" / "updates"
        else:
            base = os.environ.get("LOCALAPPDATA") or str(Path.home())
            destino = Path(base) / "ULTRON" / "updates"
        destino.mkdir(parents=True, exist_ok=True)
        return destino

    def _backup_root(self) -> Path:
        return self._updates_root()

    def _limpar_artefatos_antigos(
        self,
        *,
        manter_staging: Path | None = None,
        manter_script: Path | None = None,
        proteger_backups: set[Path] | None = None,
    ) -> None:
        raiz = self._updates_root().resolve()
        protegidos: set[Path] = set()
        for item in (proteger_backups or set()):
            try:
                protegidos.add(Path(item).resolve())
            except OSError:
                pass
        estado = self._state()
        for chave in ("last_backup", "pending_backup"):
            val = estado.get(chave)
            if isinstance(val, str) and val.strip():
                try:
                    protegidos.add(Path(val).resolve())
                except OSError:
                    pass
        pv_path = self._pending_verify_path()
        if pv_path.is_file():
            try:
                pv = json.loads(pv_path.read_text(encoding="utf-8", errors="replace"))
                if isinstance(pv, dict) and pv.get("state") in {"pending", "rolling_back", "rollback_failed"}:
                    bkp = pv.get("backup")
                    if isinstance(bkp, str) and bkp.strip():
                        protegidos.add(Path(bkp).resolve())
            except (OSError, ValueError):
                pass

        manter_staging_res = manter_staging.resolve() if manter_staging else None
        manter_script_res = manter_script.resolve() if manter_script else None

        for cand in raiz.glob("staging-*"):
            if cand.is_dir():
                try:
                    if manter_staging_res is not None and cand.resolve() == manter_staging_res:
                        continue
                except OSError:
                    continue
                shutil.rmtree(cand, ignore_errors=True)

        for cand in raiz.glob("apply-update-*.ps1"):
            if cand.is_file():
                try:
                    if manter_script_res is not None and cand.resolve() == manter_script_res:
                        continue
                except OSError:
                    continue
                try:
                    cand.unlink(missing_ok=True)
                except OSError:
                    pass

        backups = [p for p in raiz.glob("backup-*") if p.is_dir()]
        backups.sort(key=lambda p: (p.stat().st_mtime, p.name), reverse=True)
        mantidos = 0
        for bkp in backups:
            try:
                bkp_res = bkp.resolve()
            except OSError:
                continue
            if bkp_res in protegidos:
                continue
            if mantidos < MAX_BACKUPS_RETAINED:
                mantidos += 1
                continue
            shutil.rmtree(bkp, ignore_errors=True)

    def _extrair_zip_seguro(self, zip_path: Path, staging: Path) -> list[str]:
        """Extrai o pacote ZIP para staging com defesas contra Zip Bomb, symlinks,
        path traversal, drive-relative paths e rejeição fail-closed de caminhos protegidos."""
        staging_resolved = staging.resolve()
        total_files = 0
        total_bytes = 0
        extraidos: list[str] = []

        with zipfile.ZipFile(zip_path) as archive:
            if archive.testzip() is not None:
                raise UpdateError("O ZIP está corrompido.")
            for item in archive.infolist():
                raw_name = item.filename
                if "\x00" in raw_name:
                    raise UpdateError("O ZIP contém caminho inseguro.")
                nome = raw_name.replace("\\", "/")
                if item.is_dir() or nome.endswith("/"):
                    continue

                mode = (item.external_attr >> 16) & 0o170000
                if mode != 0 and mode not in (stat.S_IFREG, stat.S_IFDIR):
                    raise UpdateError("O ZIP contém link simbólico ou entrada especial não permitida.")

                if (
                    nome.startswith("/")
                    or PureWindowsPath(raw_name).is_absolute()
                    or PureWindowsPath(raw_name).drive
                    or Path(nome).is_absolute()
                    or Path(nome).drive
                ):
                    raise UpdateError("O ZIP contém caminho inseguro.")

                partes = Path(nome).parts
                if not partes or any(parte in {"", ".", ".."} or ":" in parte for parte in partes):
                    raise UpdateError("O ZIP contém caminho inseguro.")

                if len(partes) == 1 and partes[0].lower() == ".portable":
                    with archive.open(item) as origem:
                        marker = origem.read(MAX_PORTABLE_MARKER_BYTES + 1)
                    if len(marker) > MAX_PORTABLE_MARKER_BYTES:
                        raise UpdateError("Marcador .portable inválido ou grande demais.")
                    continue

                partes_lower = [p.lower() for p in partes]
                if partes_lower[0] in PROTECTED or any(parte in PROTECAO_PASTAS for parte in partes_lower):
                    raise UpdateError(f"O ZIP contém caminho protegido não permitido: {nome}")

                total_files += 1
                if total_files > MAX_ZIP_FILES:
                    raise UpdateError("O pacote excede o limite máximo de arquivos permitidos.")

                alvo = staging.joinpath(*partes)
                try:
                    alvo_resolved = alvo.resolve()
                except OSError as err:
                    raise UpdateError("O ZIP contém caminho inseguro.") from err
                if not alvo_resolved.is_relative_to(staging_resolved):
                    raise UpdateError("O ZIP contém caminho inseguro.")

                alvo.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(item) as origem, alvo.open("wb") as saida:
                    while True:
                        chunk = origem.read(64 * 1024)
                        if not chunk:
                            break
                        total_bytes += len(chunk)
                        if total_bytes > MAX_UNCOMPRESSED_BYTES:
                            raise UpdateError("O pacote excede o limite máximo de tamanho descompactado.")
                        saida.write(chunk)
                extraidos.append(alvo.relative_to(staging).as_posix())

        return sorted(extraidos)

    def _manifest(self, folder: Path) -> dict[str, str]:
        manifesto = {}
        for arquivo in folder.rglob("*"):
            if arquivo.is_file():
                manifesto[arquivo.relative_to(folder).as_posix()] = hashlib.sha256(arquivo.read_bytes()).hexdigest()
        return manifesto

    def _validar_release_manifest(self, staging: Path, target_version: str | None = None) -> dict:
        """Valida RELEASE_MANIFEST.json de forma estrita e fail-closed."""
        staging_resolved = staging.resolve()
        manifest_path = staging / "RELEASE_MANIFEST.json"
        if not manifest_path.is_file() or manifest_path.is_symlink():
            raise UpdateError("RELEASE_MANIFEST.json ausente: atualização recusada.")
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as err:
            raise UpdateError(f"RELEASE_MANIFEST.json ilegível: {type(err).__name__}") from err
        if not isinstance(manifest, dict):
            raise UpdateError("RELEASE_MANIFEST.json inválido.")
        if manifest.get("schema") != 1:
            raise UpdateError("Versão de schema do RELEASE_MANIFEST.json não suportada.")
        if str(manifest.get("arch") or "").strip().lower() != "win-x64":
            raise UpdateError("Arquitetura do RELEASE_MANIFEST.json incompatível.")

        manifest_ver = str(manifest.get("version") or "").strip()
        if not manifest_ver:
            raise UpdateError("RELEASE_MANIFEST.json sem versão declarada.")

        pkg_path = staging / "electron" / "package.json"
        if not pkg_path.is_file() or pkg_path.is_symlink():
            raise UpdateError("electron/package.json ausente no pacote.")
        try:
            pkg_data = json.loads(pkg_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as err:
            raise UpdateError(f"electron/package.json ilegível: {type(err).__name__}") from err
        pkg_ver = str((pkg_data if isinstance(pkg_data, dict) else {}).get("version") or "").strip()
        if pkg_ver != manifest_ver:
            raise UpdateError("Versão divergente entre RELEASE_MANIFEST.json e electron/package.json.")

        if target_version is not None and str(target_version).strip():
            if manifest_ver != str(target_version).strip():
                raise UpdateError("Versão do pacote diverge da versão do Release.")

        if _version_tuple(manifest_ver) <= _version_tuple(self.current_version):
            raise UpdateError("Downgrade ou replay de versão recusado.")

        files_map = manifest.get("files")
        if not isinstance(files_map, dict) or not files_map:
            raise UpdateError("RELEASE_MANIFEST.json inválido ou vazio.")

        declarados: set[str] = set()
        for rel_posix, meta in files_map.items():
            if not isinstance(rel_posix, str) or not rel_posix or rel_posix != rel_posix.strip():
                raise UpdateError("Entrada de caminho inválida no RELEASE_MANIFEST.json.")
            if "\x00" in rel_posix or "\\" in rel_posix or rel_posix.startswith("/"):
                raise UpdateError(f"Caminho inválido no RELEASE_MANIFEST.json: {rel_posix}")
            if PureWindowsPath(rel_posix).is_absolute() or PureWindowsPath(rel_posix).drive:
                raise UpdateError(f"Caminho inválido no RELEASE_MANIFEST.json: {rel_posix}")
            partes = Path(rel_posix).parts
            if not partes or any(p in {"", ".", ".."} or ":" in p for p in partes):
                raise UpdateError(f"Caminho inseguro no RELEASE_MANIFEST.json: {rel_posix}")
            partes_lower = [p.lower() for p in partes]
            if partes_lower[0] in PROTECTED or any(p in PROTECAO_PASTAS for p in partes_lower):
                raise UpdateError(f"RELEASE_MANIFEST.json referencia caminho protegido: {rel_posix}")
            if rel_posix == "RELEASE_MANIFEST.json":
                raise UpdateError("RELEASE_MANIFEST.json não pode declarar a si próprio.")
            if not isinstance(meta, dict):
                raise UpdateError(f"Metadados inválidos no manifesto para {rel_posix}.")

            candidato = staging.joinpath(*partes)
            try:
                cand_res = candidato.resolve()
            except OSError as err:
                raise UpdateError(f"Caminho inválido no manifesto: {rel_posix}") from err
            if not cand_res.is_relative_to(staging_resolved):
                raise UpdateError(f"Caminho fora do staging no manifesto: {rel_posix}")
            if not candidato.is_file() or candidato.is_symlink():
                raise UpdateError(f"Arquivo ausente do pacote conforme RELEASE_MANIFEST.json: {rel_posix}")

            esperado = str(meta.get("sha256") or "").strip().lower()
            if not _SHA256_HEX_RE.fullmatch(esperado):
                raise UpdateError(f"SHA-256 ausente ou inválido no manifesto para {rel_posix}.")
            if "size" in meta:
                esperado_tam = meta["size"]
                if not isinstance(esperado_tam, int) or isinstance(esperado_tam, bool):
                    raise UpdateError(f"Tamanho inválido no manifesto para {rel_posix}.")
                if candidato.stat().st_size != esperado_tam:
                    raise UpdateError(f"Tamanho divergente em {rel_posix}.")

            digest = hashlib.sha256()
            with candidato.open("rb") as fh:
                while True:
                    bloco = fh.read(65536)
                    if not bloco:
                        break
                    digest.update(bloco)
            if digest.hexdigest().lower() != esperado:
                raise UpdateError(f"Integridade falhou em {rel_posix} (SHA-256 divergente).")
            declarados.add(candidato.relative_to(staging).as_posix())

        reais = {p.relative_to(staging).as_posix() for p in staging.rglob("*") if p.is_file()}
        esperados = declarados | {"RELEASE_MANIFEST.json"}
        extras = sorted(reais - esperados)
        if extras:
            raise UpdateError(f"Arquivo extra não declarado no RELEASE_MANIFEST.json: {extras[0]}")
        faltantes = sorted(esperados - reais)
        if faltantes:
            raise UpdateError(f"Arquivo ausente em staging: {faltantes[0]}")
        return manifest

    def _pending_verify_path(self) -> Path:
        try:
            import config
            return Path(getattr(config, "DIR_DADOS", self.root / "dados")) / "pending_verify.json"
        except Exception:
            return self.root / "dados" / "pending_verify.json"

    def _write_apply_script(self, staging: Path, backup: Path, target_version: str = "") -> Path:
        """Script PowerShell transacional que aguarda processos, faz backup, aplica runtime+app.asar e reabre."""
        destino = self._backup_root() / f"apply-update-{int(time.time())}.ps1"
        reabrir = self.root / "ULTRON.exe"
        verify_path = self._pending_verify_path()
        verify_path.parent.mkdir(parents=True, exist_ok=True)
        root_ps = str(self.root).replace("'", "''")
        staging_ps = str(staging).replace("'", "''")
        backup_ps = str(backup).replace("'", "''")
        reabrir_ps = str(reabrir).replace("'", "''")
        verify_ps = str(verify_path).replace("'", "''")
        from_ver = self.current_version.replace("'", "''")
        to_ver = str(target_version or "").replace("'", "''")

        script = f"""$ErrorActionPreference = 'Stop'
$Root = '{root_ps}'
$Staging = '{staging_ps}'
$Backup = '{backup_ps}'
$Launcher = '{reabrir_ps}'
$PendingVerify = '{verify_ps}'

$targets = @('ULTRON', 'U.L.T.R.O.N. Desktop', 'python', 'pythonw')
for ($i = 0; $i -lt 60; $i++) {{
    $alive = Get-Process -ErrorAction SilentlyContinue | Where-Object {{
        $targets -contains $_.ProcessName -and $_.Path -and $_.Path.StartsWith($Root, [StringComparison]::OrdinalIgnoreCase)
    }}
    if (-not $alive) {{ break }}
    Start-Sleep -Milliseconds 500
}}

New-Item -ItemType Directory -Force -Path $Backup | Out-Null
& robocopy $Root $Backup /E /NFL /NDL /NJH /NJS /NP /XD venv .venv node_modules __pycache__ dados logs .git build /XF *.log .env .ultron-state.json | Out-Null
if ($LASTEXITCODE -ge 8) {{ throw "Backup falhou com codigo $LASTEXITCODE" }}

try {{
    & robocopy $Staging $Root /E /IS /IT /NFL /NDL /NJH /NJS /NP /XD venv .venv node_modules __pycache__ dados logs .git build /XF *.log .env .ultron-state.json | Out-Null
    if ($LASTEXITCODE -ge 8) {{ throw "Copia falhou com codigo $LASTEXITCODE" }}
    $verifyPayload = @{{ from_version = '{from_ver}'; to_version = '{to_ver}'; backup = $Backup; verified = $false }} | ConvertTo-Json -Compress
    Set-Content -Path $PendingVerify -Value $verifyPayload -Encoding UTF8
    if (Test-Path $Launcher) {{ Start-Process -FilePath $Launcher -WorkingDirectory $Root }}
    exit 0
}} catch {{
    & robocopy $Backup $Root /E /IS /IT /NFL /NDL /NJH /NJS /NP /XD venv .venv node_modules __pycache__ dados logs .git build /XF *.log .env .ultron-state.json | Out-Null
    if (Test-Path $Launcher) {{ Start-Process -FilePath $Launcher -WorkingDirectory $Root }}
    exit 1
}}
"""
        destino.write_text(script, encoding="utf-8", newline="\r\n")
        return destino

    def launch_apply(self) -> bool:
        """Inicia o script PowerShell transacional de atualização após o encerramento."""
        job = self._job or {}
        script = job.get("script")
        if not script or not Path(script).is_file():
            return False
        try:
            if str(script).lower().endswith(".ps1"):
                subprocess.Popen(
                    ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)],
                    cwd=str(self.root),
                )
            else:
                subprocess.Popen(["cmd", "/c", "start", "", "cmd", "/c", str(script)], cwd=str(self.root))
            return True
        except OSError:
            return False

    def rollback(self) -> bool:
        """Restaura o backup guardado pela última atualização aplicada."""
        backup = self._state().get("pending_backup")
        if not backup:
            return False
        origem = Path(backup)
        if not origem.is_dir():
            return False
        for arquivo in origem.rglob("*"):
            if not arquivo.is_file():
                continue
            relativo = arquivo.relative_to(origem)
            relativo_lower = [p.lower() for p in relativo.parts]
            if relativo_lower[0] in PROTECTED or any(parte in PROTECAO_PASTAS for parte in relativo_lower):
                continue
            destino = self.root / relativo
            destino.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(arquivo, destino)
        self._save_state(rolled_back_at=time.time())
        self.log("Rollback aplicado a partir do backup.")
        return True


def default_manager(root: Path, log=None) -> UpdateManager:
    return UpdateManager(root, log=log)


if __name__ == "__main__":  # utilidade de linha de comando
    raiz = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent
    print(json.dumps(UpdateManager(raiz).check(), indent=2, ensure_ascii=False))
