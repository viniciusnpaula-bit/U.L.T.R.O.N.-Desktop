"""Adaptador de Git Worktree isolado para tarefas de desenvolvimento em `/modo dev`.

Garantias de segurança (fail-closed):
- Só aceita repositórios Git válidos dentro de diretórios permitidos (nunca áreas
  protegidas do sistema como Windows, AppData ou `.ssh`).
- Cria worktrees efêmeros em `DIR_DADOS/worktrees/wt-<task_id>` na branch dedicada
  `ultron/dev-<task_id>`, preservando a branch principal e o diretório original intactos.
- Executa verificações apenas por allowlist estrita de runners (`pytest`, `npm_test`,
  `flutter_test`), sempre com `shell=False`.
- Nunca executa `git merge` na `main` nem `git push`.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import config
import seguranca

_TASK_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{4,24}$")
_REF_RE = re.compile(r"^[a-zA-Z0-9._/-]{1,80}$")
_MODELO_OLLAMA_RE = re.compile(r"^[a-zA-Z0-9._:/-]{1,64}$")

COMANDOS_TESTE_PERMITIDOS: dict[str, tuple[list[str], str]] = {
    "pytest": ([sys.executable, "-m", "pytest", "-q", "--tb=short"], "."),
    "npm_test": (["npm.cmd" if os.name == "nt" else "npm", "test"], "."),
    "flutter_test": (["flutter.bat" if os.name == "nt" else "flutter", "test"], "."),
}

AGENTES_CLI_PERMITIDOS: dict[str, tuple[str, list[str]]] = {
    "claude": ("claude", ["-p", "{prompt}"]),
    "codex": ("codex", ["exec", "{prompt}"]),
    "gemini": ("gemini", ["-p", "{prompt}"]),
    "opencode": ("opencode", ["run", "{prompt}"]),
    "ollama": ("ollama", ["run", "{modelo}", "{prompt}"]),
}


def _ocultar_janela_kwargs() -> dict:
    if os.name == "nt":
        return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)}
    return {}


def _git(repo_ou_wt: Path, args: list[str], timeout: float = 30.0) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(repo_ou_wt), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        shell=False,
        **_ocultar_janela_kwargs(),
    )


def validar_repositorio(repo_path: str | Path) -> Path:
    """Valida que `repo_path` é um repositório Git acessível e fora de áreas protegidas."""
    bruto = str(repo_path or "").strip()
    if not bruto:
        raise ValueError("Informe o caminho do repositório Git.")
    alvo = Path(os.path.expandvars(bruto)).expanduser().resolve()
    if not alvo.is_dir():
        raise FileNotFoundError(f"Repositório não encontrado: {alvo}")

    import ferramentas
    if hasattr(ferramentas, "_protegido") and ferramentas._protegido(str(alvo)):
        raise PermissionError("Acesso negado: repositório em área protegida do sistema.")

    if not (alvo / ".git").exists():
        res = _git(alvo, ["rev-parse", "--git-dir"], timeout=10.0)
        if res.returncode != 0:
            raise ValueError(f"Diretório não é um repositório Git válido: {alvo}")
    return alvo


def criar_worktree(
    repo_path: str | Path,
    task_id: str,
    *,
    base_ref: str = "HEAD",
    dir_base: Path | None = None,
) -> dict:
    """Cria um worktree isolado em `ultron/dev-<task_id>` sem alterar o working tree original."""
    tid = str(task_id or "").strip()
    if not _TASK_ID_RE.fullmatch(tid):
        raise ValueError("Identificador de tarefa inválido para worktree.")
    ref = str(base_ref or "HEAD").strip()
    if not _REF_RE.fullmatch(ref) or ref.startswith("-") or ".." in ref:
        raise ValueError("Referência base do Git inválida.")

    repo = validar_repositorio(repo_path)
    base_dir = (
        Path(dir_base).resolve()
        if dir_base is not None
        else getattr(config, "DIR_DADOS", config.BASE / "dados") / "worktrees"
    )
    base_dir.mkdir(parents=True, exist_ok=True)
    wt_path = (base_dir / f"wt-{tid}").resolve()
    branch = f"ultron/dev-{tid}"

    if wt_path.exists():
        shutil.rmtree(wt_path, ignore_errors=True)

    res = _git(repo, ["worktree", "add", "-B", branch, str(wt_path), ref], timeout=45.0)
    if res.returncode != 0:
        detalhe = seguranca.redigir(res.stderr or res.stdout or "erro ao criar worktree")[:240]
        raise RuntimeError(f"Falha ao criar git worktree: {detalhe}")

    return {
        "repo": str(repo),
        "worktree": str(wt_path),
        "branch": branch,
        "base_ref": ref,
    }


def executar_verificacao(
    worktree_path: str | Path,
    runner: str = "pytest",
    *,
    timeout_seg: float = 120.0,
) -> dict:
    """Executa uma suíte permitida dentro do worktree isolado (sem shell=True)."""
    chave = str(runner or "pytest").strip().lower()
    spec = COMANDOS_TESTE_PERMITIDOS.get(chave)
    if spec is None:
        permitidos = ", ".join(sorted(COMANDOS_TESTE_PERMITIDOS))
        raise ValueError(f"Runner '{runner}' não permitido. Use: {permitidos}")

    wt = Path(worktree_path).resolve()
    if not wt.is_dir():
        raise FileNotFoundError(f"Worktree não encontrado: {wt}")

    cmd, rel_cwd = spec
    cwd = (wt / rel_cwd).resolve()
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=max(5.0, float(timeout_seg)),
            shell=False,
            **_ocultar_janela_kwargs(),
        )
        return {
            "ok": proc.returncode == 0,
            "runner": chave,
            "returncode": proc.returncode,
            "stdout": seguranca.redigir(proc.stdout or "")[-4000:],
            "stderr": seguranca.redigir(proc.stderr or "")[-2000:],
        }
    except FileNotFoundError:
        return {
            "ok": False,
            "runner": chave,
            "returncode": 127,
            "stdout": "",
            "stderr": f"Executável não encontrado para runner '{chave}'.",
        }
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "runner": chave,
            "returncode": 124,
            "stdout": "",
            "stderr": f"Verificação '{chave}' excedeu {int(timeout_seg)}s.",
        }


def coletar_diff(worktree_path: str | Path, base_ref: str = "HEAD") -> dict:
    """Retorna status curto, estatística e diff limitado para revisão humana."""
    wt = Path(worktree_path).resolve()
    if not wt.is_dir():
        raise FileNotFoundError(f"Worktree não encontrado: {wt}")
    ref = str(base_ref or "HEAD").strip()
    if not _REF_RE.fullmatch(ref) or ref.startswith("-") or ".." in ref:
        ref = "HEAD"

    st = _git(wt, ["status", "--short"], timeout=15.0)
    stat = _git(wt, ["diff", "--stat", ref], timeout=15.0)
    diff = _git(wt, ["diff", ref], timeout=20.0)
    return {
        "status_short": seguranca.redigir(st.stdout or "").strip()[:3000],
        "diff_stat": seguranca.redigir(stat.stdout or "").strip()[:3000],
        "diff": seguranca.redigir(diff.stdout or "")[:12000],
    }


def remover_worktree(
    repo_path: str | Path,
    worktree_path: str | Path,
    *,
    branch: str = "",
) -> bool:
    """Remove o worktree isolado (e opcionalmente a branch efêmera `ultron/dev-*`)."""
    repo = Path(repo_path).resolve()
    wt = Path(worktree_path).resolve()
    ok = True
    try:
        res = _git(repo, ["worktree", "remove", "--force", str(wt)], timeout=20.0)
        if res.returncode != 0 and wt.exists():
            shutil.rmtree(wt, ignore_errors=True)
            _git(repo, ["worktree", "prune"], timeout=10.0)
    except Exception:
        ok = False
        if wt.exists():
            shutil.rmtree(wt, ignore_errors=True)

    br = str(branch or "").strip()
    if br.startswith("ultron/dev-") and _REF_RE.fullmatch(br):
        try:
            _git(repo, ["branch", "-D", br], timeout=10.0)
        except Exception:
            pass
    return ok


def listar_agentes_cli() -> list[dict]:
    """Lista os adaptadores CLI externos permitidos e se o binário está no PATH."""
    saida: list[dict] = []
    for agente_id, (binario, _) in AGENTES_CLI_PERMITIDOS.items():
        saida.append({
            "id": agente_id,
            "binario": binario,
            "disponivel": bool(shutil.which(binario)),
        })
    return saida


def executar_agente_cli(
    worktree_path: str | Path,
    agente: str,
    prompt: str,
    *,
    modelo: str = "",
    timeout_seg: float = 180.0,
    runner_fn=None,
) -> dict:
    """Executa um agente CLI da allowlist exclusivamente dentro de um git worktree isolado."""
    chave = str(agente or "").strip().lower()
    spec = AGENTES_CLI_PERMITIDOS.get(chave)
    if spec is None:
        permitidos = ", ".join(sorted(AGENTES_CLI_PERMITIDOS))
        raise ValueError(f"Agente CLI '{agente}' não permitido. Use: {permitidos}")

    prompt_limpo = str(prompt or "").replace("\x00", "").strip()[:4000]
    if not prompt_limpo:
        raise ValueError("Prompt vazio para agente CLI.")

    wt = Path(worktree_path).resolve()
    if not wt.is_dir():
        raise FileNotFoundError(f"Worktree não encontrado: {wt}")
    import ferramentas
    if hasattr(ferramentas, "_protegido") and ferramentas._protegido(str(wt)):
        raise PermissionError("Acesso negado: worktree em área protegida do sistema.")
    if not (wt / ".git").exists():
        raise ValueError(f"Diretório não é um worktree Git isolado válido: {wt}")

    binario, template = spec
    modelo_limpo = str(modelo or getattr(config, "OLLAMA_MODEL", "llama3.2") or "llama3.2").strip()
    if chave == "ollama" and not _MODELO_OLLAMA_RE.fullmatch(modelo_limpo):
        raise ValueError("Nome de modelo Ollama inválido.")

    cmd = [
        binario,
        *[
            prompt_limpo if parte == "{prompt}" else (modelo_limpo if parte == "{modelo}" else parte)
            for parte in template
        ],
    ]
    executavel = shutil.which(binario) if runner_fn is None else binario
    if not executavel:
        return {
            "ok": False,
            "agente": chave,
            "disponivel": False,
            "returncode": 127,
            "stdout": "",
            "stderr": f"Agente CLI '{binario}' não instalado neste ambiente.",
        }

    try:
        timeout = max(5.0, float(timeout_seg))
        if callable(runner_fn):
            res = runner_fn(cmd, str(wt), timeout)
            if isinstance(res, dict):
                rc = int(res.get("returncode", 0))
                out = str(res.get("stdout") or "")
                err = str(res.get("stderr") or "")
            else:
                rc = int(getattr(res, "returncode", 0))
                out = str(getattr(res, "stdout", "") or "")
                err = str(getattr(res, "stderr", "") or "")
        else:
            proc = subprocess.run(
                cmd,
                cwd=str(wt),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                shell=False,
                **_ocultar_janela_kwargs(),
            )
            rc = proc.returncode
            out = proc.stdout or ""
            err = proc.stderr or ""
        return {
            "ok": rc == 0,
            "agente": chave,
            "disponivel": True,
            "returncode": rc,
            "stdout": seguranca.redigir(out)[-4000:],
            "stderr": seguranca.redigir(err)[-2000:],
        }
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "agente": chave,
            "disponivel": True,
            "returncode": 124,
            "stdout": "",
            "stderr": f"Agente CLI '{chave}' excedeu {int(timeout_seg)}s.",
        }
