"""Skill nativa 'Permutação do Fone' (permutacao_do_fone) para Attack Shark L30 Pro.

Controla o dongle USB 2.4GHz no Windows (pnputil / Get-PnpDevice) e coordena o
handoff bidirecional com o U.L.T.R.O.N. Mobile + Spotify Connect sem loops.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
from pathlib import Path

import config
import seguranca

SKILL_ID = "permutacao_do_fone"
SKILL_TITLE = "Permutação do Fone"
SKILL_DESCRIPTION = (
    "Desconecta/reconecta o dongle USB 2.4GHz do Attack Shark L30 Pro no Windows "
    "e coordena o handoff com o celular + Spotify Connect."
)
DEFAULT_HEADSET_NAME = "Attack Shark L30 Pro"
_DEFAULT_MATCHES = ("Attack Shark", "L30", "2.4G", "Wireless Gaming Headset")
_CLASS_PRIORITY = {"USB": 0, "MEDIA": 1, "AudioEndpoint": 2, "HIDClass": 3}


def _arquivo_config() -> Path:
    return getattr(config, "DIR_DADOS", config.BASE / "dados") / "headset_handoff.json"


def _carregar_config() -> dict:
    caminho = _arquivo_config()
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
        if isinstance(dados, dict):
            return dados
    except (OSError, ValueError):
        pass
    return {}


def _salvar_config(dados: dict) -> None:
    caminho = _arquivo_config()
    try:
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


def normalizar_direcao(raw: str | None) -> str:
    """Normaliza direção para 'to_mobile', 'to_desktop' ou 'auto'."""
    limpo = seguranca.normalizar(str(raw or "")).strip()
    if any(tok in limpo for tok in ("mobile", "celular", "telefone", "bluetooth")) or limpo == "bt":
        return "to_mobile"
    if any(tok in limpo for tok in ("desktop", "pc", "computador", "dongle", "windows")):
        return "to_desktop"
    return "auto"


def _default_runner(cmd: list[str], timeout: float = 8.0) -> subprocess.CompletedProcess:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        shell=False,
        creationflags=flags,
    )


def _padroes_match(headset_name: str) -> list[str]:
    padroes: list[str] = []
    env_match = str(os.environ.get("HEADSET_DONGLE_MATCH") or "").strip()
    if env_match:
        for parte in re.split(r"[,;|]+", env_match):
            limpo = parte.strip()
            if limpo:
                padroes.append(limpo.lower())
    nome_limpo = str(headset_name or "").strip()
    if nome_limpo and nome_limpo.lower() not in padroes:
        padroes.append(nome_limpo.lower())
    for item in _DEFAULT_MATCHES:
        low = item.lower()
        if low not in padroes:
            padroes.append(low)
    return padroes


def _validar_instance_id(instance_id: str) -> str:
    limpo = str(instance_id or "").strip()
    if not limpo or len(limpo) > 260 or any(ch in limpo for ch in ("\r", "\n", "\x00", '"', "'")):
        return ""
    return limpo


def descobrir_dongle(headset_name: str = DEFAULT_HEADSET_NAME, *, runner=None) -> dict | None:
    """Localiza o dispositivo PnP do dongle USB/áudio do headset no Windows."""
    exec_fn = runner or _default_runner
    if os.name != "nt" and runner is None:
        cfg = _carregar_config()
        cached_id = _validar_instance_id(cfg.get("instance_id", ""))
        if cached_id:
            return {
                "instance_id": cached_id,
                "friendly_name": str(cfg.get("friendly_name") or headset_name),
                "status": str(cfg.get("status") or "Unknown"),
                "class": str(cfg.get("class") or "USB"),
            }
        return None

    ps_script = (
        "Get-PnpDevice -Class MEDIA,AudioEndpoint,HIDClass,USB -ErrorAction SilentlyContinue "
        "| Select-Object InstanceId,FriendlyName,Status,Class "
        "| ConvertTo-Json -Compress"
    )
    itens: list[dict] = []
    try:
        res = exec_fn(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script],
            8.0,
        )
        raw_out = (getattr(res, "stdout", "") or "").strip()
        if getattr(res, "returncode", 1) == 0 and raw_out:
            parsed = json.loads(raw_out)
            if isinstance(parsed, dict):
                itens = [parsed]
            elif isinstance(parsed, list):
                itens = [it for it in parsed if isinstance(it, dict)]
    except Exception:
        itens = []

    padroes = _padroes_match(headset_name)
    candidatos: list[tuple[int, dict]] = []
    for it in itens:
        iid = _validar_instance_id(it.get("InstanceId") or it.get("instance_id") or "")
        fname = str(it.get("FriendlyName") or it.get("friendly_name") or "").strip()
        if not iid or not fname:
            continue
        fname_low = fname.lower()
        if any(p in fname_low for p in padroes):
            cls = str(it.get("Class") or it.get("class") or "USB").strip()
            prio = _CLASS_PRIORITY.get(cls, 9)
            candidatos.append((
                prio,
                {
                    "instance_id": iid,
                    "friendly_name": fname,
                    "status": str(it.get("Status") or it.get("status") or "Unknown").strip(),
                    "class": cls,
                },
            ))

    if candidatos:
        candidatos.sort(key=lambda pair: pair[0])
        escolhido = candidatos[0][1]
        cfg = _carregar_config()
        cfg.update(escolhido)
        _salvar_config(cfg)
        return escolhido

    cfg = _carregar_config()
    cached_id = _validar_instance_id(cfg.get("instance_id", ""))
    if cached_id:
        return {
            "instance_id": cached_id,
            "friendly_name": str(cfg.get("friendly_name") or headset_name),
            "status": str(cfg.get("status") or "Unknown"),
            "class": str(cfg.get("class") or "USB"),
        }
    return None


def _alterar_estado_dongle(instance_id: str, habilitar: bool, *, runner=None) -> tuple[bool, bool, str]:
    """Desabilita ou habilita o dongle via pnputil com fallback Disable/Enable-PnpDevice."""
    exec_fn = runner or _default_runner
    iid = _validar_instance_id(instance_id)
    if not iid:
        return False, False, "InstanceId do dongle inválido."
    if os.name != "nt" and runner is None:
        return False, False, "Controle PnP do dongle disponível apenas no Windows."

    verbo_pnp = "/enable-device" if habilitar else "/disable-device"
    ps_cmdlet = "Enable-PnpDevice" if habilitar else "Disable-PnpDevice"
    ultimo_erro = ""

    for cmd in (
        ["pnputil", verbo_pnp, iid],
        [
            "powershell",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            f'{ps_cmdlet} -InstanceId "{iid}" -Confirm:$false',
        ],
    ):
        try:
            res = exec_fn(cmd, 8.0)
            if getattr(res, "returncode", 1) == 0:
                return True, False, ""
            stderr = (getattr(res, "stderr", "") or getattr(res, "stdout", "") or "").strip()
            ultimo_erro = stderr or f"returncode={getattr(res, 'returncode', 1)}"
        except Exception as err:
            ultimo_erro = str(err)

    low_err = ultimo_erro.lower()
    req_admin = any(
        tok in low_err
        for tok in ("access is denied", "acesso negado", "administrator", "administrador", "elevat", "privilege")
    )
    return False, req_admin, ultimo_erro


def executar_permutacao(
    direction: str = "auto",
    headset: str = DEFAULT_HEADSET_NAME,
    *,
    origem: str = "desktop",
    runner=None,
    bridge=None,
    settle_s: float = 1.5,
) -> dict:
    """Executa a permutação do fone entre PC (Dongle 2.4GHz) e Celular (Bluetooth + Spotify)."""
    nome_headset = str(headset or "").strip() or DEFAULT_HEADSET_NAME
    direcao_pedida = normalizar_direcao(direction)
    dongle = descobrir_dongle(nome_headset, runner=runner)

    if direcao_pedida == "auto":
        status_dongle = str((dongle or {}).get("status") or "").strip().upper()
        direcao = "to_desktop" if (dongle is not None and status_dongle != "OK") else "to_mobile"
    else:
        direcao = direcao_pedida

    instance_id = str((dongle or {}).get("instance_id") or "")
    friendly_name = str((dongle or {}).get("friendly_name") or nome_headset)

    if direcao == "to_mobile":
        dongle_disabled = False
        requires_admin = False
        erro_dongle = ""
        if instance_id:
            dongle_disabled, requires_admin, erro_dongle = _alterar_estado_dongle(
                instance_id, False, runner=runner
            )
            if dongle_disabled:
                cfg = _carregar_config()
                cfg["instance_id"] = instance_id
                cfg["friendly_name"] = friendly_name
                cfg["status"] = "Error"
                _salvar_config(cfg)

        mobile_notified = False
        mobile_detail = ""
        if str(origem or "").strip().lower() != "mobile":
            try:
                import mobile_bridge
                br = bridge if bridge is not None else mobile_bridge.get_bridge()
                res_m = br.enqueue_and_wait(
                    "HEADSET_HANDOFF",
                    {"direction": "to_mobile", "headset": nome_headset},
                )
                mobile_notified = bool(res_m.get("ok"))
                mobile_detail = str(res_m.get("message") or "")
            except Exception as err:
                mobile_detail = str(err)

        if dongle_disabled:
            msg = (
                "Dongle 2.4GHz desconectado. Dê dois cliques no botão Power do fone para ativar "
                "o Bluetooth; o celular continuará o Spotify automaticamente."
            )
        elif requires_admin:
            msg = (
                "Não foi possível desabilitar o dongle USB sem privilégio de Administrador. "
                "Execute o U.L.T.R.O.N. como Administrador ou alterne a saída manualmente."
            )
        elif not instance_id:
            msg = (
                f"Dongle de '{nome_headset}' não encontrado no Windows. "
                "Dê dois cliques no botão Power do fone para ativar o Bluetooth no celular."
            )
        else:
            msg = f"Falha ao desabilitar o dongle ({erro_dongle or 'erro desconhecido'})."

        seguranca.log_seg(
            origem or "desktop",
            SKILL_ID,
            seguranca.BAIXO,
            seguranca.ALLOW,
            "to_mobile",
            {"dongle_disabled": dongle_disabled, "mobile_notified": mobile_notified},
        )
        return {
            "ok": True,
            "skill": SKILL_ID,
            "direction": "to_mobile",
            "headset": nome_headset,
            "friendly_name": friendly_name,
            "instance_id": instance_id,
            "dongle_disabled": dongle_disabled,
            "mobile_notified": mobile_notified,
            "mobile_detail": mobile_detail,
            "requires_admin": requires_admin,
            "message": msg,
        }

    # to_desktop
    dongle_enabled = False
    requires_admin = False
    erro_dongle = ""
    if instance_id:
        dongle_enabled, requires_admin, erro_dongle = _alterar_estado_dongle(
            instance_id, True, runner=runner
        )
        if dongle_enabled:
            cfg = _carregar_config()
            cfg["instance_id"] = instance_id
            cfg["friendly_name"] = friendly_name
            cfg["status"] = "OK"
            _salvar_config(cfg)
            if settle_s and settle_s > 0:
                time.sleep(min(float(settle_s), 3.0))

    spotify_transferred = False
    spotify_device = ""
    try:
        import spotify
        if spotify.configurado():
            tr = spotify.transferir_reproducao("Computer", tocar_agora=True)
            spotify_transferred = bool(tr.get("ok"))
            spotify_device = str(tr.get("device_name") or "")
    except Exception:
        pass

    if dongle_enabled:
        msg = (
            f"Dongle 2.4GHz ({friendly_name}) reabilitado no PC"
            + (f" e Spotify transferido para {spotify_device}." if spotify_transferred and spotify_device else ".")
        )
    elif requires_admin:
        msg = "Não foi possível reabilitar o dongle USB sem privilégio de Administrador."
    elif not instance_id:
        msg = f"Dongle de '{nome_headset}' não encontrado no Windows."
    else:
        msg = f"Falha ao reabilitar o dongle ({erro_dongle or 'erro desconhecido'})."

    seguranca.log_seg(
        origem or "desktop",
        SKILL_ID,
        seguranca.BAIXO,
        seguranca.ALLOW,
        "to_desktop",
        {"dongle_enabled": dongle_enabled, "spotify_transferred": spotify_transferred},
    )
    return {
        "ok": True,
        "skill": SKILL_ID,
        "direction": "to_desktop",
        "headset": nome_headset,
        "friendly_name": friendly_name,
        "instance_id": instance_id,
        "dongle_enabled": dongle_enabled,
        "spotify_transferred": spotify_transferred,
        "spotify_device": spotify_device,
        "requires_admin": requires_admin,
        "message": msg,
    }
