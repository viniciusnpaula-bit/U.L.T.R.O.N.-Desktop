"""Pipeline único e oficial de build e empacotamento do U.L.T.R.O.N. Desktop (Windows x64).

Gera a partir de um único staging canônico (`build/stage/app/`):
  - `build/dist/ULTRON-Desktop-v<VER>-win-x64-Setup.exe` (Instalador Inno Setup por usuário)
  - `build/dist/ULTRON-Desktop-v<VER>-win-x64-Portable.zip` (Pacote Portátil com marcador `.portable`)
  - `build/dist/SHA256SUMS.txt` (+ `SHA256SUMS.txt.sig` se chave Ed25519 disponível)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
BUILD = ROOT / "build"
STAGE_ROOT = BUILD / "stage"
STAGE_APP = STAGE_ROOT / "app"
DIST = BUILD / "dist"

IGNORED_STAGE_PY = {"conftest.py", "testes_seguranca.py"}
IGNORED_TOOLS_PY = {"aplicar_nesta_pc.py"}
ROOT_DATA_FILES = (
    ".env.example",
    "permissoes.json",
    "registros_emocionais.json",
    "requirements.txt",
    "LEIA-ME.txt",
    "README.md",
    "LICENSE",
    "SECURITY.md",
    "U.L.T.R.O.N.-Logo.png",
)


def step(title: str) -> None:
    print(f"\n== {title}", flush=True)


def run(command: list[str], cwd: Path | None = None) -> None:
    print("$", " ".join(command), flush=True)
    completed = subprocess.run(command, cwd=str(cwd) if cwd else None)
    if completed.returncode != 0:
        raise SystemExit(f"comando falhou ({completed.returncode}): {command[0]}")


def python_exe() -> str:
    return sys.executable


def _product_version() -> tuple[str, str, str]:
    product_version = json.loads((ROOT / "electron" / "package.json").read_text(encoding="utf-8"))["version"]
    major, minor, patch = (product_version.split(".") + ["0", "0"])[:3]
    return product_version, f"{major}.{minor}.{patch}.0", f"{major}, {minor}, {patch}, 0"


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(65536):
            h.update(chunk)
    return h.hexdigest()


def ensure_icon() -> None:
    step("Gerando e validando ícone oficial")
    run([python_exe(), str(TOOLS / "make_icon.py")])
    run([python_exe(), str(TOOLS / "make_icon.py"), "--check"])


def find_csc() -> Path | None:
    windir = Path(os.environ.get("WINDIR") or r"C:\Windows")
    for rel in (
        r"Microsoft.NET\Framework64\v4.0.30319\csc.exe",
        r"Microsoft.NET\Framework\v4.0.30319\csc.exe",
    ):
        cand = windir / rel
        if cand.is_file():
            return cand
    found = shutil.which("csc")
    return Path(found) if found else None


def find_inno_compiler() -> Path | None:
    candidates = [
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe",
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Inno Setup 6" / "ISCC.exe",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Inno Setup 6" / "ISCC.exe",
    ]
    for cand in candidates:
        if str(cand) and cand.is_file():
            return cand
    found = shutil.which("iscc")
    return Path(found) if found else None


def find_npm() -> str:
    found = shutil.which("npm") or shutil.which("npm.cmd")
    if found:
        return found
    raise SystemExit("npm não encontrado no PATH para empacotar a camada Electron.")


def sign_if_configured(paths: list[Path]) -> None:
    pfx = (os.environ.get("ULTRON_SIGN_PFX") or "").strip()
    if not pfx:
        return
    signtool = shutil.which("signtool")
    if not signtool:
        print("  (aviso: ULTRON_SIGN_PFX definido, mas signtool.exe não encontrado no PATH)")
        return
    step("Assinando binários com Authenticode")
    password = os.environ.get("ULTRON_SIGN_PASSWORD", "")
    ts_url = os.environ.get("ULTRON_SIGN_TIMESTAMP_URL", "http://timestamp.digicert.com")
    for path in paths:
        if not path.is_file():
            continue
        cmd = [signtool, "sign", "/fd", "SHA256", "/f", pfx, "/tr", ts_url, "/td", "SHA256"]
        if password:
            cmd.extend(["/p", password])
        cmd.append(str(path))
        run(cmd)


def build_native_launcher(name: str = "ULTRON") -> Path:
    """Compila launcher nativo PE x64 em C# (sem PyInstaller)."""
    csc = find_csc()
    source = TOOLS / "ultron_launcher.cs"
    if not csc or not source.is_file():
        raise SystemExit("Compilador C# (csc.exe) ou tools/ultron_launcher.cs indisponível.")

    step(f"Compilando launcher nativo x64 {name}.exe")
    DIST.mkdir(parents=True, exist_ok=True)
    BUILD.mkdir(parents=True, exist_ok=True)
    product_version, version_4, _ = _product_version()
    assembly_info = BUILD / f"AssemblyInfo_{name}.cs"
    assembly_info.write_text(
        f"""using System.Reflection;

[assembly: AssemblyTitle("U.L.T.R.O.N. Desktop")]
[assembly: AssemblyDescription("Launcher oficial do U.L.T.R.O.N. Desktop")]
[assembly: AssemblyCompany("ULTRON")]
[assembly: AssemblyProduct("U.L.T.R.O.N. Desktop")]
[assembly: AssemblyCopyright("Copyright (C) 2026 ULTRON")]
[assembly: AssemblyVersion("{version_4}")]
[assembly: AssemblyFileVersion("{version_4}")]
[assembly: AssemblyInformationalVersion("{product_version}")]
""",
        encoding="utf-8",
    )
    out_exe = DIST / f"{name}.exe"
    icon = ROOT / "electron" / "assets" / "ULTRON.ico"
    run([
        str(csc),
        "/nologo",
        "/target:winexe",
        "/platform:x64",
        "/optimize+",
        f"/win32icon:{icon}",
        f"/out:{out_exe}",
        "/reference:System.Windows.Forms.dll",
        str(source),
        str(assembly_info),
    ])
    if not out_exe.is_file():
        raise SystemExit(f"{name}.exe não foi gerado")
    shutil.copyfile(out_exe, ROOT / f"{name}.exe")
    return out_exe


def ensure_embedded_runtime(*, clean: bool = False) -> Path:
    runtime_dir = ROOT / "runtime" / "python"
    info_file = runtime_dir / "RUNTIME_INFO.json"
    if clean or not (runtime_dir / "python.exe").is_file() or not info_file.is_file():
        step("Construindo runtime Python 3.14.10 Embedded")
        cmd = [python_exe(), str(TOOLS / "build_python_runtime.py")]
        if clean:
            cmd.append("--clean")
        run(cmd, cwd=ROOT)
    return runtime_dir


def ensure_electron_unpacked(*, clean: bool = False) -> Path:
    electron_dir = ROOT / "electron"
    dist_unpacked = electron_dir / "dist" / "win-unpacked"
    win_unpacked = electron_dir / "win-unpacked"
    if clean or not (dist_unpacked / "U.L.T.R.O.N. Desktop.exe").is_file():
        step("Empacotando camada Electron (win-unpacked + app.asar)")
        npm_cmd = find_npm()
        if not (electron_dir / "node_modules").is_dir():
            run([npm_cmd, "ci"], cwd=electron_dir)
        run([npm_cmd, "run", "build"], cwd=electron_dir)
    if (dist_unpacked / "U.L.T.R.O.N. Desktop.exe").is_file():
        return dist_unpacked
    if (win_unpacked / "U.L.T.R.O.N. Desktop.exe").is_file():
        return win_unpacked
    raise SystemExit("Pacote unpacked do Electron não encontrado após build.")


def stage_canonical_app(launcher_exe: Path, runtime_dir: Path, electron_unpacked: Path) -> Path:
    step("Montando staging canônico em build/stage/app")
    if STAGE_APP.exists():
        shutil.rmtree(STAGE_APP)
    STAGE_APP.mkdir(parents=True, exist_ok=True)

    # 1. Launcher oficial
    shutil.copy2(launcher_exe, STAGE_APP / "ULTRON.exe")

    # 2. Módulos Python raiz (layout flat, excluindo testes e arquivos de desenvolvimento)
    for py_file in sorted(ROOT.glob("*.py")):
        if py_file.name.startswith("test_") or py_file.name in IGNORED_STAGE_PY:
            continue
        shutil.copy2(py_file, STAGE_APP / py_file.name)

    # 3. Ferramentas não-dev
    tools_dest = STAGE_APP / "tools"
    tools_dest.mkdir(parents=True, exist_ok=True)
    for py_file in sorted(TOOLS.glob("*.py")):
        if py_file.name in IGNORED_TOOLS_PY:
            continue
        shutil.copy2(py_file, tools_dest / py_file.name)
    lock_file = TOOLS / "requirements-lock-win-py314.txt"
    if lock_file.is_file():
        shutil.copy2(lock_file, tools_dest / lock_file.name)

    # 4. Metadados e docs
    product_version, _, _ = _product_version()
    for rel_name in ROOT_DATA_FILES:
        src = ROOT / rel_name
        if src.is_file():
            shutil.copy2(src, STAGE_APP / rel_name)

    perm_src = ROOT / "permissoes.json"
    if perm_src.is_file():
        perm_data = json.loads(perm_src.read_text(encoding="utf-8"))
        if isinstance(perm_data, dict):
            defaults_payload = {"_defaults_version": product_version, **perm_data}
            (STAGE_APP / "permissoes.defaults.json").write_text(
                json.dumps(defaults_payload, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )

    # 5. Runtime Python Embedded (preserva stdlib .pyc extraída de python314.zip; exclui backups e __pycache__)
    rt_dest = STAGE_APP / "runtime" / "python"
    shutil.copytree(
        runtime_dir,
        rt_dest,
        ignore=shutil.ignore_patterns("__pycache__", "*.backup_*"),
    )

    # 6. Camada Electron compilada (win-unpacked + package.json + ícone)
    el_dest = STAGE_APP / "electron"
    el_dest.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "electron" / "package.json", el_dest / "package.json")
    (el_dest / "assets").mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "electron" / "assets" / "ULTRON.ico", el_dest / "assets" / "ULTRON.ico")
    shutil.copytree(electron_unpacked, el_dest / "win-unpacked")

    # 7. Manifesto canônico de integridade da release
    rt_meta = {}
    rt_info_path = rt_dest / "RUNTIME_INFO.json"
    if rt_info_path.is_file():
        rt_meta = json.loads(rt_info_path.read_text(encoding="utf-8", errors="replace"))

    files_index: dict[str, dict[str, object]] = {}
    for item in sorted(STAGE_APP.rglob("*")):
        if item.is_file():
            rel = item.relative_to(STAGE_APP).as_posix()
            files_index[rel] = {
                "sha256": _sha256_file(item),
                "size": item.stat().st_size,
            }

    manifest = {
        "schema": 1,
        "app": "U.L.T.R.O.N. Desktop",
        "version": product_version,
        "arch": "win-x64",
        "python_version": rt_meta.get("python_version", "3.14.10"),
        "built_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "files": files_index,
    }
    (STAGE_APP / "RELEASE_MANIFEST.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"  stage pronto: {len(files_index) + 1} arquivos em {STAGE_APP}")
    return STAGE_APP


def verify_staged_runtime(stage_dir: Path) -> None:
    """Valida em ambiente isolado (sem Python/Node do host) que o runtime staged inicia."""
    step("Validando runtime staged em ambiente isolado (PATH sanitizado)")
    py_exe = stage_dir / "runtime" / "python" / "python.exe"
    launcher_py = stage_dir / "launcher.py"
    if not py_exe.is_file():
        raise SystemExit(f"python.exe ausente no staging: {py_exe}")
    sys_root = os.environ.get("SystemRoot") or r"C:\Windows"
    iso_env = {
        "SystemRoot": sys_root,
        "WINDIR": sys_root,
        "PATH": f"{sys_root}\\System32;{sys_root}",
        "PYTHONNOUSERSITE": "1",
        "OPENBLAS_NUM_THREADS": "1",
        "TEMP": os.environ.get("TEMP", str(BUILD)),
        "TMP": os.environ.get("TMP", str(BUILD)),
    }
    for key in ("USERPROFILE", "LOCALAPPDATA", "APPDATA", "HOMEDRIVE", "HOMEPATH"):
        val = os.environ.get(key)
        if val:
            iso_env[key] = val
    for label, cmd in (
        ("imports", [str(py_exe), "-c", "import encodings, config, cerebro, seguranca"]),
        ("doctor", [str(py_exe), str(launcher_py), "--doctor"]),
    ):
        res = subprocess.run(cmd, cwd=stage_dir, env=iso_env, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if res.returncode != 0:
            raise SystemExit(
                f"Falha na validação '{label}' do runtime staged (exit={res.returncode}):\n"
                f"{res.stdout}\n{res.stderr}"
            )
    print("  runtime staged validado com sucesso (imports + --doctor).")


def build_portable_zip(stage_dir: Path) -> Path:
    step("Gerando pacote Portátil Windows x64 (.zip)")
    product_version, _, _ = _product_version()
    DIST.mkdir(parents=True, exist_ok=True)
    output = DIST / f"ULTRON-Desktop-v{product_version}-win-x64-Portable.zip"
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for item in sorted(stage_dir.rglob("*")):
            if item.is_file():
                archive.write(item, item.relative_to(stage_dir).as_posix())
        # Marcador que instrui config.py a usar dados/ e logs/ locais na pasta portátil
        archive.writestr(".portable", f"ULTRON Portable v{product_version}\n")
    size_mb = output.stat().st_size / (1024 * 1024)
    print(f"  {output} ({size_mb:.1f} MB)")
    return output


def build_inno_installer() -> Path:
    iscc = find_inno_compiler()
    iss = ROOT / "installer" / "ultron_setup.iss"
    if not iscc or not iss.is_file():
        raise SystemExit("Inno Setup Compiler (ISCC.exe) ou installer/ultron_setup.iss não encontrado.")
    step("Compilando instalador oficial por usuário (Inno Setup x64)")
    product_version, _, _ = _product_version()
    DIST.mkdir(parents=True, exist_ok=True)
    run([str(iscc), f"/DMyAppVersion={product_version}", str(iss)])
    out = DIST / f"ULTRON-Desktop-v{product_version}-win-x64-Setup.exe"
    if not out.is_file():
        raise SystemExit(f"Instalador Inno Setup não foi gerado em {out}")
    return out


def write_checksums(paths: list[Path]) -> tuple[Path, Path | None]:
    target = DIST / "SHA256SUMS.txt"
    lines = []
    for path in paths:
        if not path.is_file():
            continue
        digest = _sha256_file(path)
        lines.append(f"{digest}  {path.name}")
        print(f"  sha256 {path.name}: {digest}")
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")

    sig_path: Path | None = None
    try:
        sys.path.insert(0, str(ROOT))
        import assinatura
        priv = assinatura.caminho_privada()
        if priv.is_file():
            sig_path = assinatura.assinar_arquivo(target)
            print(f"  assinatura Ed25519: {sig_path.name}")
    except Exception:
        sig_path = None
    return target, sig_path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clean", action="store_true", help="Reconstruir staging, runtime e Electron do zero")
    parser.add_argument("--icon-only", action="store_true", help="Apenas gerar e validar o ícone")
    parser.add_argument("--launcher-only", action="store_true", help="Apenas compilar o launcher nativo ULTRON.exe")
    parser.add_argument("--skip-runtime", action="store_true", help="Reutilizar runtime/python existente")
    parser.add_argument("--skip-electron", action="store_true", help="Reutilizar electron win-unpacked existente")
    parser.add_argument("--skip-inno", action="store_true", help="Não compilar instalador Inno Setup")
    args = parser.parse_args()

    ensure_icon()
    if args.icon_only:
        return 0

    launcher_exe = build_native_launcher(name="ULTRON")
    sign_if_configured([launcher_exe])
    if args.launcher_only:
        write_checksums([launcher_exe])
        print("\nPronto:", launcher_exe)
        return 0

    runtime_dir = ensure_embedded_runtime(clean=args.clean and not args.skip_runtime)
    electron_unpacked = ensure_electron_unpacked(clean=args.clean and not args.skip_electron)
    stage_dir = stage_canonical_app(launcher_exe, runtime_dir, electron_unpacked)
    verify_staged_runtime(stage_dir)

    artifacts: list[Path] = []
    portable_zip = build_portable_zip(stage_dir)
    artifacts.append(portable_zip)

    if not args.skip_inno:
        inno_exe = build_inno_installer()
        sign_if_configured([inno_exe])
        artifacts.append(inno_exe)

    sums_path, sig_path = write_checksums(artifacts)
    artifacts.append(sums_path)
    if sig_path is not None:
        artifacts.append(sig_path)

    print("\nPronto:", ", ".join(str(p) for p in artifacts))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
