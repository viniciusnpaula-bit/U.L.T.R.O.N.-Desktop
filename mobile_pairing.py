"""Gerenciamento criptografado de pareamento e chaves HMAC para U.L.T.R.O.N. Mobile."""
from __future__ import annotations

import ipaddress
import json
import os
import re
import secrets
import socket
import subprocess
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

import cofre
import config
import mobile_qr

MIN_SECRET_LEN = 16
DEVICE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_FORBIDDEN_SECRETS = frozenset({"ultron_lan_guard", "changeme", "secret", "password"})
_TAILSCALE_NET = ipaddress.ip_network("100.64.0.0/10")
_LOCAL_OR_TS_HOST_RE = re.compile(
    r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:local|ts\.net)$",
    re.IGNORECASE,
)
_BLOCKED_HOSTS = frozenset({"localhost", "localhost.local", "metadata.google.internal"})
_VIRTUAL_IFACE_RE = re.compile(
    r"(?:docker|vethernet|hyper-v|wsl|vmware|vmnet|virtualbox|vbox|"
    r"bluetooth|loopback|teredo|isatap|npcap|tunnel|default switch|"
    r"bridge|hamachi|radmin|zerotier)",
    re.IGNORECASE,
)
_PREFERRED_LAN_IFACE_RE = re.compile(r"(?:wi-?fi|wlan|wireless|ethernet)", re.IGNORECASE)
_trava = threading.Lock()
_fw_cache: dict[str, object] = {"port": None, "at": 0.0, "data": None}


def arquivo_pareamento() -> Path:
    """Caminho do arquivo de pareamento Mobile conforme diretórios ativos."""
    return Path(
        getattr(
            config,
            "ARQUIVO_MOBILE_PAIRING",
            getattr(config, "DIR_DADOS", config.BASE / "dados") / "mobile_pairing.json",
        )
    )


def gerar_segredo() -> str:
    """Gera um segredo HMAC criptograficamente aleatório (zero segredos hardcoded)."""
    return secrets.token_urlsafe(32)


def gerar_device_id(prefixo: str = "ultron-mobile") -> str:
    """Gera um identificador seguro de dispositivo pareado."""
    limpo = re.sub(r"[^A-Za-z0-9._-]+", "-", str(prefixo or "ultron-mobile")).strip(".-_")
    base = (limpo or "ultron-mobile")[:50]
    candidato = f"{base}-{secrets.token_hex(4)}"
    return validar_device_id(candidato)


def validar_device_id(device_id: str) -> str:
    """Valida e normaliza o identificador do dispositivo pareado."""
    if not isinstance(device_id, str):
        raise ValueError("Device ID inválido.")
    limpo = device_id.strip()
    if not DEVICE_ID_RE.fullmatch(limpo):
        raise ValueError("Device ID inválido: use apenas letras, números, '.', '_' ou '-' (1..64).")
    return limpo


def validar_segredo(segredo: str) -> str:
    """Valida entropia mínima e rejeita segredos proibidos/inseguros."""
    if not isinstance(segredo, str):
        raise ValueError("Segredo HMAC inválido.")
    limpo = segredo.strip()
    if not limpo or len(limpo) < MIN_SECRET_LEN:
        raise ValueError(f"Segredo HMAC deve ter pelo menos {MIN_SECRET_LEN} caracteres.")
    if any(ch.isspace() for ch in limpo):
        raise ValueError("Segredo HMAC não pode conter espaços em branco.")
    if limpo.lower() in _FORBIDDEN_SECRETS:
        raise ValueError("Segredo HMAC inseguro ou proibido.")
    return limpo


def _segredo_valido_em_leitura(segredo: str) -> str:
    try:
        return validar_segredo(segredo)
    except ValueError:
        return ""


def is_tailscale_ip(texto_ip: str) -> bool:
    """True apenas para IPv4 CGNAT do Tailscale (100.64.0.0/10)."""
    try:
        ip = ipaddress.ip_address(str(texto_ip).strip())
    except ValueError:
        return False
    return ip.version == 4 and ip in _TAILSCALE_NET


def is_reachable_mobile_ip(texto_ip: str) -> bool:
    """Aceita apenas IPv4 LAN privado real (RFC1918) ou Tailscale (100.64.0.0/10)."""
    return _ip_privado_lan(texto_ip) or is_tailscale_ip(texto_ip)


def is_reachable_mobile_host(host: str) -> bool:
    """Aceita IPv4 LAN privado, Tailscale (100.64.0.0/10) ou hostname .local / *.ts.net."""
    limpo = str(host or "").strip().lower().rstrip(".")
    if not limpo or limpo in _BLOCKED_HOSTS:
        return False
    if is_reachable_mobile_ip(limpo):
        return True
    return bool(_LOCAL_OR_TS_HOST_RE.fullmatch(limpo))


def _ip_privado_lan(texto_ip: str) -> bool:
    try:
        ip = ipaddress.ip_address(str(texto_ip).strip())
    except ValueError:
        return False
    if ip.version != 4:
        return False
    return (
        ip.is_private
        and not ip.is_loopback
        and not ip.is_link_local
        and not ip.is_unspecified
        and not ip.is_multicast
    )


def _nome_interface_virtual(nome: str) -> bool:
    limpo = str(nome or "").strip()
    if not limpo:
        return False
    if "tailscale" in limpo.lower():
        return False
    return bool(_VIRTUAL_IFACE_RE.search(limpo))


def _ip_rota_padrao() -> str:
    for alvo in (("192.0.2.1", 80), ("8.8.8.8", 80), ("1.1.1.1", 80)):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.settimeout(0.2)
            sock.connect(alvo)
            candidato = sock.getsockname()[0]
            if _ip_privado_lan(candidato):
                return candidato
        except OSError:
            pass
        finally:
            try:
                sock.close()
            except OSError:
                pass
    return ""


def _prioridade_lan(nome_iface: str, ip_txt: str, rota_padrao: str) -> tuple[int, int, int, str]:
    iface = str(nome_iface or "").lower()
    if "wi-fi" in iface or "wifi" in iface or "wlan" in iface or "wireless" in iface:
        classe_iface = 0
    elif _PREFERRED_LAN_IFACE_RE.search(iface):
        classe_iface = 1
    else:
        classe_iface = 2
    if ip_txt.startswith("192.168."):
        faixa = 0
    elif ip_txt.startswith("10."):
        faixa = 1
    else:
        faixa = 2
    eh_rota = 0 if (rota_padrao and ip_txt == rota_padrao) else 1
    return (eh_rota, classe_iface, faixa, ip_txt)


def listar_enderecos_alcancaveis(port: int | None = None) -> dict:
    """Lista endpoints LAN (Wi-Fi/Ethernet real) e Tailscale alcançáveis, excluindo localhost e virtuais."""
    porta = int(port if port is not None else getattr(config, "MOBILE_PORT", 8765))
    rota_padrao = _ip_rota_padrao()
    lan_cands: list[tuple[tuple[int, int, int, str], str, str]] = []
    ts_cands: list[tuple[tuple[int, str], str, str]] = []
    vistos: set[str] = set()
    rota_virtual = False

    try:
        import psutil
        addrs_map = psutil.net_if_addrs() or {}
        stats_map = psutil.net_if_stats() or {}
        for iface_name, addr_list in addrs_map.items():
            st = stats_map.get(iface_name)
            if st is not None and not getattr(st, "isup", True):
                continue
            eh_virtual = _nome_interface_virtual(iface_name)
            for item in addr_list:
                if getattr(item, "family", None) != socket.AF_INET:
                    continue
                ip_txt = str(getattr(item, "address", "") or "").strip()
                if not ip_txt or ip_txt in vistos:
                    continue
                if eh_virtual:
                    if ip_txt == rota_padrao:
                        rota_virtual = True
                    continue
                if is_tailscale_ip(ip_txt):
                    vistos.add(ip_txt)
                    ts_prio = (0 if "tailscale" in iface_name.lower() else 1, ip_txt)
                    ts_cands.append((ts_prio, ip_txt, str(iface_name)))
                elif _ip_privado_lan(ip_txt):
                    vistos.add(ip_txt)
                    lan_cands.append((_prioridade_lan(iface_name, ip_txt, rota_padrao), ip_txt, str(iface_name)))
    except Exception:
        pass

    if rota_padrao and not rota_virtual and rota_padrao not in vistos:
        vistos.add(rota_padrao)
        lan_cands.append((_prioridade_lan("", rota_padrao, rota_padrao), rota_padrao, ""))

    if not lan_cands and not ts_cands:
        try:
            for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
                candidato = info[4][0]
                if candidato in vistos:
                    continue
                if is_tailscale_ip(candidato):
                    vistos.add(candidato)
                    ts_cands.append(((1, candidato), candidato, ""))
                elif _ip_privado_lan(candidato):
                    vistos.add(candidato)
                    lan_cands.append((_prioridade_lan("", candidato, rota_padrao), candidato, ""))
        except OSError:
            pass

    lan_cands.sort(key=lambda x: x[0])
    ts_cands.sort(key=lambda x: x[0])

    lan_ip = lan_cands[0][1] if lan_cands else ""
    lan_iface = lan_cands[0][2] if lan_cands else ""
    lan_url = f"http://{lan_ip}:{porta}" if lan_ip else ""

    ts_ip = ts_cands[0][1] if ts_cands else ""
    ts_iface = ts_cands[0][2] if ts_cands else ""
    ts_url = f"http://{ts_ip}:{porta}" if ts_ip else ""

    endpoints: dict[str, dict] = {}
    if lan_ip:
        endpoints["lan"] = {"mode": "lan", "label": "Wi-Fi / LAN", "ip": lan_ip, "interface": lan_iface, "url": lan_url}
    if ts_ip:
        endpoints["tailscale"] = {"mode": "tailscale", "label": "Tailscale", "ip": ts_ip, "interface": ts_iface, "url": ts_url}

    preferred_mode = "lan" if lan_ip else ("tailscale" if ts_ip else "none")
    preferred_ip = lan_ip or ts_ip
    preferred_url = lan_url or ts_url
    return {
        "port": porta,
        "lan_ip": lan_ip,
        "lan_interface": lan_iface,
        "lan_url": lan_url,
        "tailscale_ip": ts_ip,
        "tailscale_interface": ts_iface,
        "tailscale_url": ts_url,
        "preferred_mode": preferred_mode,
        "preferred_ip": preferred_ip,
        "preferred_url": preferred_url,
        "endpoints": endpoints,
    }


def descobrir_ip_lan() -> str:
    """Descobre o IP alcançável prioritário (Wi-Fi/Ethernet real ou Tailscale); nunca 127.0.0.1."""
    return str(listar_enderecos_alcancaveis().get("preferred_ip") or "")


def _ler_raw() -> dict:
    caminho = arquivo_pareamento()
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
        if isinstance(dados, dict):
            return dados
    except (OSError, ValueError):
        pass
    return {"version": 1, "devices": {}}


def _gravar_raw(dados: dict) -> None:
    caminho = arquivo_pareamento()
    caminho.parent.mkdir(parents=True, exist_ok=True)
    tmp = caminho.with_name(caminho.name + f".{secrets.token_hex(4)}.tmp")
    payload = json.dumps(dados, ensure_ascii=False, indent=2)
    try:
        tmp.write_text(payload, encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, caminho)
        try:
            os.chmod(caminho, 0o600)
        except OSError:
            pass
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def _decifrar_opcional(pacote) -> str:
    if not isinstance(pacote, str) or not cofre.parece_cifrado(pacote):
        return ""
    try:
        valor = cofre.decifrar_dados(pacote)
    except Exception:
        return ""
    return _segredo_valido_em_leitura(valor)


def comando_firewall_windows(port: int | None = None) -> str:
    """Comando PowerShell elevado para liberar entrada TCP LAN e Tailscale no Firewall do Windows."""
    porta = int(port if port is not None else getattr(config, "MOBILE_PORT", 8765))
    return (
        f'New-NetFirewallRule -DisplayName "ULTRON Mobile Bridge (TCP {porta})" '
        f'-Direction Inbound -Protocol TCP -LocalPort {porta} '
        f'-RemoteAddress LocalSubnet,100.64.0.0/10 -Action Allow -Profile Any'
    )


def status_firewall_windows(port: int | None = None, *, force_refresh: bool = False) -> dict:
    """Verifica (com cache curto e sem travar) se há regra de entrada no Firewall do Windows."""
    porta = int(port if port is not None else getattr(config, "MOBILE_PORT", 8765))
    regra = f"ULTRON Mobile Bridge (TCP {porta})"
    cmd_ps = comando_firewall_windows(porta)
    if os.name != "nt":
        return {"supported": False, "configured": None, "rule_name": regra, "port": porta, "command": cmd_ps}

    agora = time.monotonic()
    if (
        not force_refresh
        and _fw_cache.get("port") == porta
        and isinstance(_fw_cache.get("data"), dict)
        and (agora - float(_fw_cache.get("at") or 0.0)) < 30.0
    ):
        return dict(_fw_cache["data"])  # type: ignore[arg-type]

    configurada = False
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        res = subprocess.run(
            ["netsh", "advfirewall", "firewall", "show", "rule", f"name={regra}"],
            capture_output=True,
            text=True,
            timeout=1.5,
            creationflags=flags,
        )
        configurada = res.returncode == 0
    except Exception:
        configurada = False

    dados = {
        "supported": True,
        "configured": configurada,
        "rule_name": regra,
        "port": porta,
        "command": cmd_ps,
    }
    _fw_cache["port"] = porta
    _fw_cache["at"] = agora
    _fw_cache["data"] = dict(dados)
    return dados


def garantir_firewall_windows(port: int | None = None) -> dict:
    """Tenta criar a regra de firewall se o processo estiver elevado; nunca dispara UAC."""
    porta = int(port if port is not None else getattr(config, "MOBILE_PORT", 8765))
    atual = status_firewall_windows(porta)
    if os.name != "nt" or atual.get("configured") or os.environ.get("PYTEST_CURRENT_TEST"):
        return atual
    try:
        import seguranca
        if callable(getattr(seguranca, "eh_admin", None)) and seguranca.eh_admin():
            regra = f"ULTRON Mobile Bridge (TCP {porta})"
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            subprocess.run(
                [
                    "netsh", "advfirewall", "firewall", "add", "rule",
                    f"name={regra}", "dir=in", "action=allow", "protocol=TCP",
                    f"localport={porta}", "remoteip=LocalSubnet,100.64.0.0/10",
                    "profile=any",
                ],
                capture_output=True,
                text=True,
                timeout=2.0,
                creationflags=flags,
            )
            return status_firewall_windows(porta, force_refresh=True)
    except Exception:
        pass
    return atual


def _montar_variantes_qr(
    device_id: str,
    shared_secret: str,
    ks_secret_dedicado: str | None,
    port: int,
) -> dict:
    enderecos = listar_enderecos_alcancaveis(port=port)
    endpoints = enderecos.get("endpoints") or {}
    if not endpoints:
        raise ValueError(
            "Nenhum IP alcançável (Wi-Fi/Ethernet ou Tailscale) encontrado para gerar o QR Code. "
            "Conecte o PC à rede local ou ao Tailscale."
        )

    qr_variants: dict[str, dict] = {}
    for modo, ep in endpoints.items():
        url = str(ep["url"])
        uri = gerar_pairing_uri(
            lan_url=url,
            device_id=device_id,
            shared_secret=shared_secret,
            killswitch_secret=ks_secret_dedicado,
        )
        pjson = gerar_pairing_json(
            lan_url=url,
            device_id=device_id,
            shared_secret=shared_secret,
            killswitch_secret=ks_secret_dedicado,
        )
        qr_variants[modo] = {
            "mode": modo,
            "label": ep["label"],
            "ip": ep["ip"],
            "interface": ep.get("interface") or "",
            "url": url,
            "killswitch_url": f"{url}/killswitch",
            "pairing_uri": uri,
            "pairing_json": pjson,
            "qr_data_uri": mobile_qr.render_svg_data_uri(uri),
        }

    pref_mode = enderecos["preferred_mode"] if enderecos["preferred_mode"] in qr_variants else next(iter(qr_variants))
    primario = qr_variants[pref_mode]
    return {
        "lan_ip": primario["ip"],
        "lan_interface": enderecos.get("lan_interface") or "",
        "port": port,
        "lan_url": primario["url"],
        "tailscale_ip": enderecos.get("tailscale_ip") or "",
        "tailscale_interface": enderecos.get("tailscale_interface") or "",
        "tailscale_url": enderecos.get("tailscale_url") or "",
        "preferred_mode": pref_mode,
        "killswitch_url": primario["killswitch_url"],
        "pairing_uri": primario["pairing_uri"],
        "pairing_json": primario["pairing_json"],
        "qr_data_uri": primario["qr_data_uri"],
        "qr_variants": qr_variants,
    }


def criar_ou_rotacionar(
    device_id: str | None = None,
    shared_secret: str | None = None,
    killswitch_secret: str | None = None,
    killswitch_separado: bool = False,
) -> dict:
    """Cria ou rotaciona pareamento Mobile persistido cifrado em disco."""
    dev_id = validar_device_id(device_id) if device_id is not None else gerar_device_id()
    segredo = validar_segredo(shared_secret) if shared_secret is not None else gerar_segredo()

    if killswitch_secret is not None:
        ks_segredo = validar_segredo(killswitch_secret)
        ks_dedicado = True
    elif killswitch_separado:
        ks_segredo = gerar_segredo()
        ks_dedicado = True
    else:
        ks_segredo = ""
        ks_dedicado = False

    porta = int(getattr(config, "MOBILE_PORT", 8765))
    variantes = _montar_variantes_qr(dev_id, segredo, ks_segredo if ks_dedicado else None, porta)

    agora = time.time()
    with _trava:
        dados = _ler_raw()
        devices = dados.get("devices")
        if not isinstance(devices, dict):
            devices = {}
        anterior = devices.get(dev_id) if isinstance(devices.get(dev_id), dict) else None
        criado_em = float(anterior.get("created_at", agora)) if anterior else agora
        devices[dev_id] = {
            "secret_enc": cofre.cifrar_dados(segredo),
            "hint": cofre.mascarar(segredo),
            "created_at": criado_em,
            "rotated_at": agora,
        }
        dados["version"] = 1
        dados["devices"] = devices
        if ks_dedicado:
            dados["killswitch_secret_enc"] = cofre.cifrar_dados(ks_segredo)
            dados["killswitch_hint"] = cofre.mascarar(ks_segredo)
        else:
            dados.pop("killswitch_secret_enc", None)
            dados.pop("killswitch_hint", None)
        _gravar_raw(dados)

    registrar_redacao()
    ks_effective = ks_segredo if ks_dedicado else segredo
    return {
        "device_id": dev_id,
        "shared_secret": segredo,
        "killswitch_secret": ks_effective,
        "killswitch_separado": ks_dedicado,
        "rotated": True,
        **variantes,
    }


def obter_pareamento_ativo_com_qr(
    device_id: str | None = None,
    port: int | None = None,
) -> dict | None:
    """Retorna o pareamento persistido e seu QR Code SEM rotacionar o segredo existente."""
    with _trava:
        dados = _ler_raw()
    devices_raw = dados.get("devices") if isinstance(dados.get("devices"), dict) else {}
    candidatos: list[tuple[float, str, str]] = []
    if device_id is not None and str(device_id).strip():
        dev_id = validar_device_id(str(device_id))
        item = devices_raw.get(dev_id)
        seg = _decifrar_opcional(item.get("secret_enc")) if isinstance(item, dict) else ""
        if seg:
            candidatos.append((float(item.get("rotated_at") or 0.0), dev_id, seg))
    else:
        for dev_id, item in devices_raw.items():
            if not isinstance(item, dict):
                continue
            seg = _decifrar_opcional(item.get("secret_enc"))
            if seg:
                candidatos.append((float(item.get("rotated_at") or item.get("created_at") or 0.0), str(dev_id), seg))
        candidatos.sort(key=lambda t: (t[0], t[1]), reverse=True)

    if not candidatos:
        return None

    _, dev_id, segredo = candidatos[0]
    ks_segredo = _decifrar_opcional(dados.get("killswitch_secret_enc"))
    ks_dedicado = bool(ks_segredo)
    porta = int(port if port is not None else getattr(config, "MOBILE_PORT", 8765))
    variantes = _montar_variantes_qr(dev_id, segredo, ks_segredo if ks_dedicado else None, porta)
    return {
        "device_id": dev_id,
        "shared_secret": segredo,
        "killswitch_secret": ks_segredo if ks_dedicado else segredo,
        "killswitch_separado": ks_dedicado,
        "rotated": False,
        **variantes,
    }


def gerar_pairing_uri(
    *,
    lan_url: str,
    device_id: str,
    shared_secret: str,
    killswitch_secret: str | None = None,
) -> str:
    """Gera URI linkável ultron://pair validando host alcançável (LAN privada, .local ou Tailscale)."""
    partes = urlsplit(str(lan_url or "").strip())
    host = (partes.hostname or "").strip()
    if partes.scheme not in {"http", "https"} or not host or not is_reachable_mobile_host(host):
        raise ValueError(
            "Endereço inválido para QR Code Mobile: use IP/host real da LAN (.local) ou Tailscale (*.ts.net) "
            "(localhost, 127.0.0.1, 0.0.0.0 e IPs públicos são bloqueados)."
        )
    ks_limpo = str(killswitch_secret or "").strip()
    if ks_limpo:
        ks_suffix = f"&ks=1&ks_secret={quote(ks_limpo, safe='')}"
    else:
        ks_suffix = "&ks=same"
    return (
        "ultron://pair"
        f"?url={quote(lan_url, safe=':/')}"
        f"&device={quote(device_id, safe='')}"
        f"&secret={quote(shared_secret, safe='')}"
        f"{ks_suffix}"
    )


def gerar_pairing_json(
    *,
    lan_url: str,
    device_id: str,
    shared_secret: str,
    killswitch_secret: str | None = None,
) -> dict:
    """Gera payload JSON equivalente ao link ultron://pair para pareamento Mobile."""
    url_limpa = str(lan_url or "").strip().rstrip("/")
    partes = urlsplit(url_limpa)
    host = (partes.hostname or "").strip()
    if partes.scheme not in {"http", "https"} or not host or not is_reachable_mobile_host(host):
        raise ValueError(
            "Endereço inválido para payload JSON Mobile: use LAN privada (.local) ou Tailscale (*.ts.net)."
        )
    dev_id = validar_device_id(device_id)
    segredo = validar_segredo(shared_secret)
    ks_limpo = str(killswitch_secret or "").strip()
    if ks_limpo:
        ks_limpo = validar_segredo(ks_limpo)
    return {
        "url": url_limpa,
        "device": dev_id,
        "secret": segredo,
        "ks": "1" if ks_limpo else "same",
        "ks_secret": ks_limpo if ks_limpo else segredo,
    }


def parse_pairing_payload(raw: str) -> dict:
    """Faz parse e validação estrita de URI `ultron://pair` ou JSON equivalente."""
    texto = str(raw or "").strip()
    if not texto:
        raise ValueError("Payload de pareamento vazio.")

    url_raw = ""
    dev_raw = ""
    sec_raw = ""
    ks_raw = ""
    ks_sec_raw = ""

    if texto.startswith("{") and texto.endswith("}"):
        try:
            decoded = json.loads(texto)
        except ValueError as err:
            raise ValueError("JSON de pareamento inválido.") from err
        if not isinstance(decoded, dict):
            raise ValueError("JSON de pareamento deve ser um objeto.")
        url_raw = str(decoded.get("url") or decoded.get("baseUrl") or "").strip()
        dev_raw = str(
            decoded.get("device") or decoded.get("device_id") or decoded.get("deviceId") or ""
        ).strip()
        sec_raw = str(decoded.get("secret") or decoded.get("sharedSecret") or "").strip()
        ks_raw = str(decoded.get("ks") or "").strip().lower()
        ks_sec_raw = str(decoded.get("ks_secret") or "").strip()
    else:
        partes_uri = urlsplit(texto)
        if partes_uri.scheme.lower() != "ultron" or partes_uri.netloc.lower() != "pair":
            raise ValueError("Link inválido: esperado formato ultron://pair?url=...&device=...&secret=...")
        qs = parse_qs(partes_uri.query, keep_blank_values=True)
        url_raw = str((qs.get("url") or [""])[0]).strip()
        dev_raw = str((qs.get("device") or [""])[0]).strip()
        sec_raw = str((qs.get("secret") or [""])[0]).strip()
        ks_raw = str((qs.get("ks") or [""])[0]).strip().lower()
        ks_sec_raw = str((qs.get("ks_secret") or [""])[0]).strip()

    partes_url = urlsplit(url_raw)
    host = (partes_url.hostname or "").strip()
    if partes_url.scheme.lower() not in {"http", "https"} or not host or not is_reachable_mobile_host(host):
        raise ValueError("URL do Desktop inválida ou fora da rede privada/Tailscale.")

    dev_id = validar_device_id(dev_raw)
    segredo = validar_segredo(sec_raw)
    ks_secret_validado = validar_segredo(ks_sec_raw) if ks_sec_raw else ""

    sync_ks = (ks_raw == "same") or bool(ks_secret_validado)
    ks_effective = ks_secret_validado if ks_secret_validado else (segredo if ks_raw == "same" else "")

    return {
        "url": url_raw.rstrip("/"),
        "device": dev_id,
        "secret": segredo,
        "ks": ks_raw or ("1" if ks_secret_validado else ""),
        "ks_secret": ks_effective,
        "sync_killswitch": sync_ks,
    }


def obter_segredo_dispositivo(device_id: str) -> str:
    """Retorna o segredo compartilhado em claro para validação HMAC interna (ou '' se ausente)."""
    try:
        dev_id = validar_device_id(device_id)
    except ValueError:
        return ""
    with _trava:
        dados = _ler_raw()
    devices = dados.get("devices")
    if not isinstance(devices, dict):
        return ""
    item = devices.get(dev_id)
    if not isinstance(item, dict):
        return ""
    return _decifrar_opcional(item.get("secret_enc"))


def obter_segredos_killswitch() -> list[tuple[str, str]]:
    """Lista (identificador, segredo) válidos aceitos pelo endpoint /killswitch."""
    with _trava:
        dados = _ler_raw()
    candidatos: list[tuple[str, str]] = []
    ks = _decifrar_opcional(dados.get("killswitch_secret_enc"))
    if ks:
        candidatos.append(("killswitch", ks))
    devices = dados.get("devices")
    if isinstance(devices, dict):
        for dev_id in sorted(devices):
            item = devices.get(dev_id)
            if not isinstance(item, dict):
                continue
            seg = _decifrar_opcional(item.get("secret_enc"))
            if seg:
                candidatos.append((str(dev_id), seg))
    return candidatos


def tem_pareamento_ativo() -> bool:
    """True apenas quando há pelo menos um segredo ativo e válido (fail-closed)."""
    return bool(obter_segredos_killswitch())


def revogar(device_id: str | None = None) -> dict:
    """Remove um dispositivo específico ou limpa todo o pareamento Mobile."""
    with _trava:
        dados = _ler_raw()
        devices = dados.get("devices") if isinstance(dados.get("devices"), dict) else {}
        if device_id is None:
            removidos = len(devices) + (1 if dados.get("killswitch_secret_enc") else 0)
            dados = {"version": 1, "devices": {}}
        else:
            dev_id = validar_device_id(device_id)
            removidos = 1 if dev_id in devices else 0
            devices.pop(dev_id, None)
            dados["devices"] = devices
            if not devices:
                dados.pop("killswitch_secret_enc", None)
                dados.pop("killswitch_hint", None)
        _gravar_raw(dados)
    registrar_redacao()
    return {"revoked": True, "removed_count": removidos, "configured": tem_pareamento_ativo()}


def status_publico(port: int | None = None) -> dict:
    """Resumo seguro (sem segredos) para exibição em CLI/UI."""
    with _trava:
        dados = _ler_raw()
    devices_raw = dados.get("devices") if isinstance(dados.get("devices"), dict) else {}
    devices = []
    for dev_id in sorted(devices_raw):
        item = devices_raw.get(dev_id)
        if not isinstance(item, dict):
            continue
        if not _decifrar_opcional(item.get("secret_enc")):
            continue
        devices.append({
            "device_id": dev_id,
            "hint": str(item.get("hint") or ""),
            "created_at": item.get("created_at"),
            "rotated_at": item.get("rotated_at"),
        })
    ks_valido = bool(_decifrar_opcional(dados.get("killswitch_secret_enc")))
    porta = int(port if port is not None else getattr(config, "MOBILE_PORT", 8765))
    enderecos = listar_enderecos_alcancaveis(port=porta)
    lan_ip = enderecos.get("lan_ip") or ""
    lan_url = enderecos.get("lan_url") or ""
    ts_url = enderecos.get("tailscale_url") or ""
    pref_url = enderecos.get("preferred_url") or lan_url or ts_url
    return {
        "configured": bool(devices or ks_valido),
        "devices": devices,
        "killswitch_dedicated": ks_valido,
        "killswitch_hint": str(dados.get("killswitch_hint") or "") if ks_valido else "",
        "lan_ip": lan_ip,
        "port": porta,
        "lan_url": lan_url,
        "tailscale_ip": enderecos.get("tailscale_ip") or "",
        "tailscale_url": ts_url,
        "preferred_mode": enderecos.get("preferred_mode") or "none",
        "preferred_url": pref_url,
        "endpoints": enderecos.get("endpoints") or {},
        "firewall": status_firewall_windows(porta),
        "killswitch_url": f"{pref_url}/killswitch" if pref_url else "",
    }


def registrar_redacao() -> None:
    """Registra todos os segredos Mobile ativos no redator de logs de seguranca.py."""
    try:
        import seguranca
        segredos = []
        vistos = set()
        for _label, seg in obter_segredos_killswitch():
            if seg and seg not in vistos:
                vistos.add(seg)
                segredos.append(seg)
        seguranca.SEGREDOS_MOBILE = tuple(segredos)
    except Exception:
        pass
