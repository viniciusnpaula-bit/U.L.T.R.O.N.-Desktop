"""Descoberta e lançamento de programas e jogos instalados no Windows."""
from __future__ import annotations

import difflib
import json
import os
import re
import subprocess
import threading
import time
import unicodedata
from pathlib import Path

import config
import seguranca

ARQUIVO_APPS_USUARIO = config.DIR_DADOS / "programas_usuario.json"
_EXECUTAVEIS_BLOQUEADOS = {
    "cmd.exe", "powershell.exe", "powershell_ise.exe", "pwsh.exe",
    "wscript.exe", "cscript.exe", "mshta.exe", "regedit.exe", "reg.exe",
    "rundll32.exe", "msiexec.exe", "certutil.exe", "bitsadmin.exe",
    "schtasks.exe", "wmic.exe", "forfiles.exe", "msdt.exe",
    "bash.exe", "wsl.exe", "explorer.exe",
}
_ESQUEMAS_URI_PERMITIDOS = {"steam", "com.epicgames.launcher", "spotify", "ms-settings"}
_IGNORAR_EXE_TERMOS = (
    "uninstall", "unins", "crash", "reporter", "prereq",
    "redist", "vc_redist", "setup", "updater", "helper", "anticheat",
)
_EXTENSOES_ARQUIVO = {".exe", ".lnk"}

_cache_apps = {"t": 0.0, "dados": {}}
_cache_lock = threading.Lock()
_aquecimento_em_curso = False
_IGNORAR_APPS = ("uninstall", "desinstal", "redistributable", "steamworks", "readme", "leia-me", "leiame")


def _norm(s):
    s = unicodedata.normalize("NFD", s.lower())
    return re.sub(r"[^a-z0-9]", "", "".join(c for c in s if unicodedata.category(c) != "Mn"))


def _apps_menu_iniciar():
    """Apps do Menu Iniciar (inclui Microsoft Store) via PowerShell Get-StartApps."""
    cmd = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"
    r = subprocess.run(
        ["powershell", "-NoProfile", "-Command", cmd],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=25,
        creationflags=0x08000000,
    )
    dados = json.loads(r.stdout or "[]")
    if isinstance(dados, dict):
        dados = [dados]
    return {d["Name"]: ("appid", d["AppID"]) for d in dados if d.get("Name") and d.get("AppID")}


def _atalhos_arquivos():
    """Atalhos (.lnk/.url) do Menu Iniciar e da Área de Trabalho."""
    pastas = [
        os.path.expandvars(r"%ProgramData%\Microsoft\Windows\Start Menu\Programs"),
        os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs"),
        os.path.expandvars(r"%PUBLIC%\Desktop"),
        str(Path.home() / "Desktop"),
        str(Path.home() / "OneDrive" / "Desktop"),
    ]
    achados = {}
    for pasta in pastas:
        p = Path(pasta)
        if not p.is_dir():
            continue
        for ext in ("*.lnk",):
            for f in p.rglob(ext):
                achados[f.stem] = ("arquivo", str(f))
    return achados


def _jogos_steam(base=None):
    jogos = {}
    if base is None:
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
                base = Path(winreg.QueryValueEx(k, "SteamPath")[0])
        except Exception:
            base = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Steam"
    bibliotecas = {Path(base)}
    try:
        txt = (Path(base) / "steamapps" / "libraryfolders.vdf").read_text(encoding="utf-8", errors="replace")
        for m in re.finditer(r'"path"\s+"([^"]+)"', txt):
            bibliotecas.add(Path(m.group(1).replace("\\\\", "\\")))
    except Exception:
        pass
    for lib in bibliotecas:
        for acf in (lib / "steamapps").glob("appmanifest_*.acf"):
            try:
                t = acf.read_text(encoding="utf-8", errors="replace")
                a = re.search(r'"appid"\s+"(\d+)"', t)
                n = re.search(r'"name"\s+"([^"]+)"', t)
                if a and n:
                    jogos[n.group(1)] = ("uri", f"steam://rungameid/{a.group(1)}")
            except Exception:
                continue
    return jogos


def _jogos_epic(pasta=None):
    jogos = {}
    pasta = Path(pasta or os.path.expandvars(r"%ProgramData%\Epic\EpicGamesLauncher\Data\Manifests"))
    for item in pasta.glob("*.item"):
        try:
            d = json.loads(item.read_text(encoding="utf-8", errors="replace"))
            nome = d.get("DisplayName")
            if not nome:
                continue
            inst = d.get("InstallLocation")
            launch_rel = d.get("LaunchExecutable")
            if inst and launch_rel:
                exe = Path(inst) / launch_rel
                if exe.is_file():
                    jogos[nome] = ("arquivo", str(exe))
                    continue
            if d.get("CatalogNamespace") and d.get("CatalogItemId") and d.get("AppName"):
                jogos[nome] = (
                    "uri",
                    f"com.epicgames.launcher://apps/{d['CatalogNamespace']}%3A"
                    f"{d['CatalogItemId']}%3A{d['AppName']}?action=launch&silent=true",
                )
        except Exception:
            continue
    return jogos


def _formatar_nome_limpo(texto: str) -> str:
    limpo = str(texto or "").strip()
    if " " not in limpo and "-" not in limpo and "_" not in limpo:
        separado = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", limpo)
        return separado.strip() or limpo
    return re.sub(r"[_-]+", " ", limpo).strip()


def _nome_exibicao_pasta(pasta: Path, exe: Path) -> str:
    stem = exe.stem.strip()
    if _norm(stem) == _norm(pasta.name) and len(_norm(stem)) >= 3:
        return _formatar_nome_limpo(stem)
    if len(_norm(pasta.name)) >= 3:
        return _formatar_nome_limpo(pasta.name)
    return _formatar_nome_limpo(stem)


def _exe_direto_valido(exe: Path, raiz: Path) -> bool:
    low_name = exe.name.lower()
    if any(termo in low_name for termo in _IGNORAR_EXE_TERMOS):
        return False
    if low_name in _EXECUTAVEIS_BLOQUEADOS or not _norm(exe.stem):
        return False
    try:
        rel_parts = [part.lower() for part in exe.relative_to(raiz).parts[:-1]]
    except ValueError:
        rel_parts = []
    return "engine" not in rel_parts


def resolver_executavel_em_pasta(caminho: str | Path, nome_hint: str = "") -> Path | None:
    alvo = Path(str(caminho).strip()).expanduser()
    if not str(alvo):
        return None
    if alvo.is_file():
        return alvo if alvo.suffix.lower() in _EXTENSOES_ARQUIVO else None
    if not alvo.is_dir():
        return None

    hint_norm = _norm(nome_hint)
    pasta_norm = _norm(alvo.name)
    candidatos: dict[Path, int] = {}

    padroes = [
        ("*.exe", 35),
        ("Binaries/Win64/*.exe", 45),
        ("Binaries/Win32/*.exe", 30),
        ("*/Binaries/Win64/*.exe", 40),
    ]
    for padrao, bonus in padroes:
        try:
            for p in alvo.glob(padrao):
                if p.is_file():
                    candidatos[p] = max(candidatos.get(p, -999), bonus)
        except OSError:
            continue

    # Só faz walk até profundidade 3 se os globs diretos não acharem executável válido fora de Engine
    if not any(_exe_direto_valido(p, alvo) for p in candidatos):
        ignorar_dirs = {".egstore", "extras", "prerequisites", "redist", "__pycache__", "node_modules", "content"}
        pilha: list[tuple[Path, int]] = [(alvo, 0)]
        while pilha:
            atual, prof = pilha.pop()
            if prof >= 3:
                continue
            try:
                entries = list(atual.iterdir())
            except OSError:
                continue
            for entry in entries:
                low = entry.name.lower()
                if entry.is_dir():
                    if low in ignorar_dirs or (low == "binaries" and atual.name.lower() == "engine"):
                        continue
                    pilha.append((entry, prof + 1))
                elif entry.is_file() and entry.suffix.lower() == ".exe":
                    candidatos.setdefault(entry, 0)

    melhor: Path | None = None
    melhor_score = -10**9
    tem_nao_engine = any("engine" not in [part.lower() for part in p.relative_to(alvo).parts[:-1]] for p in candidatos)

    for exe, base_bonus in candidatos.items():
        low_name = exe.name.lower()
        if any(termo in low_name for termo in _IGNORAR_EXE_TERMOS):
            continue
        if low_name in _EXECUTAVEIS_BLOQUEADOS:
            continue
        stem_norm = _norm(exe.stem)
        if not stem_norm:
            continue
        try:
            rel_parts = [part.lower() for part in exe.relative_to(alvo).parts[:-1]]
        except ValueError:
            rel_parts = []
        if tem_nao_engine and "engine" in rel_parts:
            continue

        score = base_bonus
        if hint_norm:
            if stem_norm == hint_norm:
                score += 120
            elif hint_norm in stem_norm or stem_norm in hint_norm:
                score += 65
        if pasta_norm:
            if stem_norm == pasta_norm:
                score += 100
            elif pasta_norm in stem_norm or stem_norm in pasta_norm:
                score += 55
        if "binaries" in rel_parts and "win64" in rel_parts:
            score += 20
        if any(suf in low_name for suf in ("_eac", "_be", "eos")):
            score -= 35
        if any(suf in low_name for suf in ("bootstrapper", "launcher", "shipping")):
            score -= 20
        if "engine" in rel_parts:
            score -= 40

        if score > melhor_score or (score == melhor_score and melhor is not None and len(exe.name) < len(melhor.name)):
            melhor_score = score
            melhor = exe

    return melhor


def _drives_fixos_windows() -> list[Path]:
    if os.name != "nt":
        return []
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        mask = int(kernel32.GetLogicalDrives())
        drives: list[Path] = []
        for idx in range(26):
            if not (mask & (1 << idx)):
                continue
            raiz = f"{chr(65 + idx)}:\\"
            if int(kernel32.GetDriveTypeW(raiz)) == 3:  # DRIVE_FIXED
                drives.append(Path(raiz))
        return drives
    except Exception:
        return []


def _jogos_epic_locais(raizes=None) -> dict[str, tuple[str, str]]:
    """Varredura rasa por pastas com .egstore (Epic Games movidos entre drives)."""
    jogos: dict[str, tuple[str, str]] = {}
    bases = [Path(r) for r in raizes] if raizes is not None else _drives_fixos_windows()
    subpastas_padrao = ("Games", "Jogos", "Epic Games", r"Program Files\Epic Games", r"Program Files (x86)\Epic Games")
    locais_busca: list[Path] = []
    vistos: set[Path] = set()

    for raiz in bases:
        if not raiz.is_dir():
            continue
        for candidato_base in (raiz, *(raiz / sub for sub in subpastas_padrao)):
            if candidato_base in vistos or not candidato_base.is_dir():
                continue
            vistos.add(candidato_base)
            locais_busca.append(candidato_base)

    for base in locais_busca:
        try:
            subdirs = [d for d in base.iterdir() if d.is_dir()]
        except OSError:
            continue
        for pasta in subdirs:
            try:
                if not (pasta / ".egstore").is_dir():
                    continue
            except OSError:
                continue
            exe = resolver_executavel_em_pasta(pasta, pasta.name)
            if exe is not None:
                jogos[_nome_exibicao_pasta(pasta, exe)] = ("arquivo", str(exe))
    return jogos


def _arquivo_usuario(arquivo=None) -> Path:
    return Path(arquivo) if arquivo is not None else ARQUIVO_APPS_USUARIO


def _ler_apps_usuario_raw(arquivo=None) -> dict[str, dict]:
    arq = _arquivo_usuario(arquivo)
    if not arq.is_file():
        return {}
    try:
        dados = json.loads(arq.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return {}
    if not isinstance(dados, dict):
        return {}
    saida: dict[str, dict] = {}
    for k, v in dados.items():
        if not isinstance(v, dict):
            continue
        nome = str(v.get("nome") or k or "").strip()
        tipo = str(v.get("tipo") or "").strip()
        valor = str(v.get("valor") or "").strip()
        if _norm(nome) and tipo in {"arquivo", "uri", "appid"} and valor:
            saida[_norm(nome)] = {"nome": nome, "tipo": tipo, "valor": valor, "origem_pasta": str(v.get("origem_pasta") or "")}
    return saida


def _programas_usuario(arquivo=None) -> dict[str, tuple[str, str]]:
    itens = _ler_apps_usuario_raw(arquivo=arquivo)
    return {meta["nome"]: (meta["tipo"], meta["valor"]) for meta in itens.values()}


def _resolver_destino_lnk(caminho: Path) -> Path | None:
    """Resolve o destino real de um atalho .lnk no Windows sem executá-lo."""
    if os.name != "nt" or caminho.suffix.lower() != ".lnk":
        return None
    try:
        import win32com.client  # type: ignore

        shell = win32com.client.Dispatch("WScript.Shell")
        shortcut = shell.CreateShortCut(str(caminho))
        target = str(getattr(shortcut, "Targetpath", "") or "").strip()
        return Path(target).resolve() if target else None
    except Exception:
        return None


def _eh_uri_sintaxe(texto: str) -> bool:
    return bool(re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]{1,}:(?://|[^\\/])", texto)) and not re.match(
        r"^[a-zA-Z]:[\\/]", texto
    )


def validar_alvo_execucao(caminho: str | Path, nome_hint: str = "") -> tuple[str, str, str]:
    """Valida alvo de execução (exe, lnk ou URI na allowlist) retornando (tipo, valor, origem_pasta)."""
    caminho_limpo = str(caminho or "").strip().strip('"').strip("'")
    if not caminho_limpo:
        raise ValueError("Informe o caminho da pasta, executável ou URI.")
    if seguranca.comando_bloqueado(caminho_limpo):
        raise PermissionError("Caminho ou comando bloqueado pela política de segurança.")

    if _eh_uri_sintaxe(caminho_limpo):
        esquema = caminho_limpo.split(":", 1)[0].strip().lower()
        if esquema not in _ESQUEMAS_URI_PERMITIDOS:
            raise PermissionError(f"Esquema URI não permitido por segurança: {esquema}:")
        if any(ch in caminho_limpo for ch in ('"', "'", "`", "|", "&", ";", "<", ">", "\r", "\n")):
            raise PermissionError("URI contém caracteres proibidos pela política de segurança.")
        return "uri", caminho_limpo, ""

    alvo = Path(caminho_limpo).expanduser()
    if not alvo.exists():
        raise FileNotFoundError(f"Caminho não encontrado: {caminho_limpo}")
    origem_pasta = ""
    if alvo.is_dir():
        origem_pasta = str(alvo.resolve())
        exe = resolver_executavel_em_pasta(alvo, nome_hint)
        if exe is None:
            raise FileNotFoundError(f"Nenhum executável válido encontrado dentro de {caminho_limpo}")
        alvo_final = exe.resolve()
    else:
        if alvo.suffix.lower() not in _EXTENSOES_ARQUIVO:
            raise PermissionError(f"Tipo de arquivo não suportado para execução: {alvo.name}")
        alvo_final = alvo.resolve()
        if alvo_final.suffix.lower() == ".lnk":
            destino = _resolver_destino_lnk(alvo_final)
            if destino is not None:
                if seguranca.comando_bloqueado(str(destino)):
                    raise PermissionError("Destino do atalho bloqueado pela política de segurança.")
                if destino.suffix.lower() != ".exe":
                    raise PermissionError(f"Atalho aponta para tipo não permitido: {destino.name}")
                if destino.name.lower() in _EXECUTAVEIS_BLOQUEADOS:
                    raise PermissionError(f"Atalho aponta para executável bloqueado: {destino.name}")

    if alvo_final.name.lower() in _EXECUTAVEIS_BLOQUEADOS:
        raise PermissionError(f"Executável bloqueado por segurança: {alvo_final.name}")
    if seguranca.comando_bloqueado(str(alvo_final)):
        raise PermissionError("Caminho ou comando bloqueado pela política de segurança.")
    return "arquivo", str(alvo_final), origem_pasta


def registrar_programa_usuario(nome: str, caminho: str, *, arquivo=None) -> dict:
    """Valida, resolve pasta->exe e persiste caminho personalizado de um programa/jogo."""
    nome_limpo = str(nome or "").strip()
    if not _norm(nome_limpo):
        raise ValueError("Informe o nome do programa ou jogo.")
    tipo, valor, origem_pasta = validar_alvo_execucao(caminho, nome_hint=nome_limpo)

    arq = _arquivo_usuario(arquivo)
    chave = _norm(nome_limpo)
    registro = {
        "nome": nome_limpo,
        "tipo": tipo,
        "valor": valor,
        "origem_pasta": origem_pasta,
    }
    with _cache_lock:
        atual = _ler_apps_usuario_raw(arquivo=arq)
        atual[chave] = registro
        arq.parent.mkdir(parents=True, exist_ok=True)
        tmp = arq.with_suffix(".tmp")
        tmp.write_text(json.dumps(atual, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, arq)
        _cache_apps["t"] = 0.0
        _cache_apps["dados"] = {}
    seguranca.log.info(f"Programa personalizado registrado: {nome_limpo} -> {valor}")
    return registro


def _catalogo(forcar=False):
    """Lista de tudo que dá para abrir: {nome_normalizado: (nome, tipo, valor)}."""
    with _cache_lock:
        if not forcar and _cache_apps["dados"] and time.time() - _cache_apps["t"] < 600:
            return _cache_apps["dados"]
    cat = {}
    for fonte in (
        _apps_menu_iniciar,
        _atalhos_arquivos,
        _jogos_steam,
        _jogos_epic,
        _jogos_epic_locais,
        _programas_usuario,
    ):
        try:
            eh_usuario = fonte is _programas_usuario
            for nome, (tipo, valor) in fonte().items():
                if not eh_usuario and any(x in nome.lower() for x in _IGNORAR_APPS):
                    continue
                cat[_norm(nome)] = (nome, tipo, valor)
        except Exception as e:
            seguranca.log.warning(f"Catálogo de apps ({fonte.__name__}): {e}")
    cat.pop("", None)
    with _cache_lock:
        _cache_apps.update(t=time.time(), dados=cat)
    seguranca.log.info(f"Catálogo de apps carregado: {len(cat)} itens")
    return cat


def buscar_no_cache(nome: str):
    """Consulta apenas o cache em memória já aquecido (nunca dispara subprocesso)."""
    with _cache_lock:
        dados = dict(_cache_apps.get("dados") or {})
    if not dados:
        return None, 0.0
    return _buscar(dados, nome)


def aquecer_catalogo_background() -> bool:
    """Pré-aquece o catálogo de apps em thread daemon sem bloquear o boot."""
    global _aquecimento_em_curso
    with _cache_lock:
        if (_cache_apps["dados"] and time.time() - _cache_apps["t"] < 600) or _aquecimento_em_curso:
            return False
        _aquecimento_em_curso = True

    def _run():
        global _aquecimento_em_curso
        try:
            _catalogo()
        except Exception:
            pass
        finally:
            with _cache_lock:
                _aquecimento_em_curso = False

    threading.Thread(target=_run, name="ultron-apps-warmup", daemon=True).start()
    return True


def _buscar(cat, nome):
    n = _norm(nome)
    if not n:
        return None, 0.0
    if n in cat:
        return cat[n], 1.0
    contem = [k for k in cat if n in k or (len(k) >= 4 and k in n)]
    if contem:
        return cat[min(contem, key=len)], 0.9
    prox = difflib.get_close_matches(n, list(cat), n=1, cutoff=0.7)
    return (cat[prox[0]], 0.75) if prox else (None, 0.0)


def _resolver_app(nome, catalog_fn=None):
    obter_cat = catalog_fn or _catalogo
    item, score = _buscar(obter_cat(), nome)
    if not item and time.time() - _cache_apps["t"] > 30:   # talvez tenha acabado de instalar
        item, score = _buscar(obter_cat(forcar=True), nome)
    return item, score


def _lancar(item):
    nome, tipo, valor = item
    if tipo == "appid":
        proc = subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{valor}"])
        time.sleep(0.05)
        rc = proc.poll()
        if rc not in (None, 0):
            raise RuntimeError(f"Falha ao abrir aplicativo Store/UWP (código {rc}).")
    elif tipo == "arquivo" and str(valor).lower().endswith(".exe"):
        _, validado, _ = validar_alvo_execucao(valor, nome_hint=nome)
        exe = Path(validado)
        if not exe.is_file():
            raise FileNotFoundError(f"Executável não encontrado: {exe}")
        proc = subprocess.Popen([str(exe)], cwd=str(exe.parent))
        time.sleep(0.05)
        rc = proc.poll()
        if rc not in (None, 0):
            raise RuntimeError(f"Processo {exe.name} encerrou imediatamente (código {rc}).")
    elif tipo == "arquivo":
        _, validado, _ = validar_alvo_execucao(valor, nome_hint=nome)
        os.startfile(validado)
    elif tipo == "uri":
        _, validado, _ = validar_alvo_execucao(valor, nome_hint=nome)
        os.startfile(validado)
    else:
        raise PermissionError(f"Tipo de lançamento não permitido: {tipo}")
