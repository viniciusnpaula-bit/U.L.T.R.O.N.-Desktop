"""Palco: mostra vídeo, imagem, PDF, site ou texto dentro da interface.

O palco não abre nada sozinho: quem pede é o núcleo, por uma ferramenta. Aqui
ficam só as decisões de segurança e o estado que a interface desenha.

Segurança:
  * arquivo local precisa existir, ter extensão de mídia e não estar em área
    protegida (Windows, AppData, .ssh, o próprio ULTRON);
  * site/vídeo remoto só em http/https, sem usuário/senha na URL e sem
    localhost/rede privada (a mesma checagem do navegador controlado);
  * a interface recebe um id opaco, nunca o caminho absoluto do arquivo;
  * texto é texto: a interface usa textContent, então nada vira HTML.
"""
from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import queue
import re
import secrets
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import config

PALCO_DIR = getattr(config, "DIR_DADOS", config.BASE / "dados") / "palco"
MANIFEST = PALCO_DIR / "manifest.json"

_MAX_TEXTO = 20_000
_MAX_ENTRADAS = 40
_TTL = 12 * 3600
_ID = re.compile(r"^[a-f0-9]{32}$")
_EXT = {
    "video": {".mp4", ".webm", ".mkv", ".mov", ".m4v", ".ogv"},
    "imagem": {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp"},
    "pdf": {".pdf"},
}
_MIME = {
    ".mp4": "video/mp4", ".webm": "video/webm", ".mkv": "video/x-matroska",
    ".mov": "video/quicktime", ".m4v": "video/x-m4v", ".ogv": "video/ogg",
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
    ".gif": "image/gif", ".webp": "image/webp", ".bmp": "image/bmp",
    ".pdf": "application/pdf",
}

_eventos: "queue.Queue[dict]" = queue.Queue()
_trava = threading.Lock()
_atual: dict | None = None


def _erro(mensagem: str) -> dict:
    return {"ok": False, "erro": mensagem}


def _texto_limpo(valor: str) -> str:
    """Remove caracteres de controle, preservando quebras de linha e tabulação."""
    return "".join(c for c in str(valor or "") if c in "\n\t" or ord(c) >= 32)[:_MAX_TEXTO]


def _titulo_limpo(valor: str, padrao: str = "") -> str:
    """Título em uma linha: sem controles, sem espaços repetidos."""
    texto = " ".join(_texto_limpo(valor).split())
    return (texto or padrao)[:120]


def _caminho(alvo: str) -> Path:
    """Resolve o caminho do mesmo jeito que as ferramentas de arquivo."""
    import ferramentas  # import tardio: evita ciclo na carga do módulo
    return ferramentas._caminho(alvo)


def _protegido(alvo: str) -> bool:
    import ferramentas
    return ferramentas._protegido(alvo)


def _ler_manifest() -> dict:
    try:
        dados = json.loads(MANIFEST.read_text(encoding="utf-8"))
        return dados if isinstance(dados, dict) else {}
    except Exception:
        return {}


def _gravar_manifest(dados: dict) -> None:
    PALCO_DIR.mkdir(parents=True, exist_ok=True)
    temporario = MANIFEST.with_suffix(".tmp")
    temporario.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporario, MANIFEST)


def _podar(dados: dict) -> dict:
    agora = time.time()
    limpos = {
        chave: valor for chave, valor in dados.items()
        if isinstance(valor, dict) and float(valor.get("expira") or 0) > agora
    }
    if len(limpos) > _MAX_ENTRADAS:
        ordenados = sorted(limpos.items(), key=lambda item: float(item[1].get("criado") or 0))
        limpos = dict(ordenados[-_MAX_ENTRADAS:])
    return limpos


def _registrar(caminho: Path, tipo: str) -> str:
    identificador = secrets.token_hex(16)
    with _trava:
        dados = _podar(_ler_manifest())
        dados[identificador] = {
            "caminho": str(caminho),
            "tipo": tipo,
            "criado": time.time(),
            "expira": time.time() + _TTL,
        }
        _gravar_manifest(dados)
    return identificador


def _emitir(evento: dict) -> None:
    """Entrega um evento à interface sem deixar a fila crescer sem limite.

    Fora do Desktop ninguém consome esta fila; o teto evita que um uso longo do
    modo console acumule estado antigo indefinidamente.
    """
    while _eventos.qsize() > 32:
        try:
            _eventos.get_nowait()
        except queue.Empty:
            break
    _eventos.put(evento)


def _publicar(dados: dict) -> dict:
    global _atual
    with _trava:
        _atual = dados
    _emitir({"type": "palco_show", "palco": dict(dados)})
    return {"ok": True, "palco": dict(dados)}


def estado() -> dict | None:
    """Estado atual do palco (a interface usa para restaurar depois de um reload)."""
    with _trava:
        return dict(_atual) if _atual else None


def eventos() -> list[dict]:
    """Eventos pendentes para o runtime entregar à interface."""
    saida: list[dict] = []
    while True:
        try:
            saida.append(_eventos.get_nowait())
        except queue.Empty:
            return saida


def fechar() -> dict:
    global _atual
    with _trava:
        _atual = None
    _emitir({"type": "palco_hide"})
    return {"ok": True, "mensagem": "Palco fechado."}


def atualizar_progresso(
    palco_id: str | None,
    titulo: str,
    conteudo: str,
    *,
    etapa: str = "",
    concluido: bool = False,
) -> dict:
    """Atualiza texto no palco mantendo o mesmo `id` estável durante entregas progressivas."""
    texto = _texto_limpo(conteudo)
    if not texto.strip():
        return _erro("Não há conteúdo para exibir no palco.")
    pid = str(palco_id).strip() if (isinstance(palco_id, str) and _ID.fullmatch(palco_id.strip())) else secrets.token_hex(16)
    etapa_limpa = _titulo_limpo(etapa, "processando")[:80]
    nota = f"concluído · {etapa_limpa}" if concluido else f"em progresso · {etapa_limpa}"
    dados = {
        "id": pid,
        "tipo": "texto",
        "titulo": _titulo_limpo(titulo, "progresso"),
        "fonte": "",
        "url": "",
        "embed": False,
        "conteudo": texto,
        "em_progresso": not bool(concluido),
        "nota": nota,
    }
    _publicar(dados)
    return {"ok": True, "id": pid, "palco": dados}


def _validar_url_sandbox(url_sandbox: str) -> str:
    bruta = str(url_sandbox or "").strip()
    if not bruta:
        return ""
    try:
        p = urlparse(bruta)
    except Exception:
        return ""
    if p.scheme.lower() != "http" or p.username or p.password or not p.hostname or p.port is None:
        return ""
    try:
        ip = ipaddress.ip_address(p.hostname)
    except ValueError:
        return ""
    tailscale = ipaddress.ip_network("100.64.0.0/10")
    permitido = ip.is_loopback or ip.is_private or (isinstance(ip, ipaddress.IPv4Address) and ip in tailscale)
    if not permitido:
        return ""
    return bruta


def atualizar_mini_app(
    palco_id: str | None,
    titulo: str,
    *,
    etapa: str,
    codigo_parcial: str = "",
    url_sandbox: str = "",
    concluido: bool = False,
) -> dict:
    """Renderiza prévia incremental segura de mini-app no palco mantendo `id` estável."""
    pid = str(palco_id).strip() if (isinstance(palco_id, str) and _ID.fullmatch(palco_id.strip())) else secrets.token_hex(16)
    titulo_limpo = _titulo_limpo(titulo, "Mini-App ULTRON")
    etapa_limpa = _titulo_limpo(etapa, "construindo")[:80]
    url_validada = _validar_url_sandbox(url_sandbox)

    partes = [f"# {titulo_limpo}", "", f"- **Etapa:** {etapa_limpa}"]
    if url_validada:
        url_sem_query = url_validada.split("?", 1)[0]
        partes.append(f"- **Endpoint sandbox:** `{url_sem_query}` (token efêmero ativo)")
    if codigo_parcial:
        trecho = _texto_limpo(codigo_parcial)[:6000]
        partes.extend(["", "## Prévia do código", "```html", trecho, "```"])

    nota = f"mini-app · {'pronto' if concluido else 'em construção'} · {etapa_limpa}"
    dados = {
        "id": pid,
        "tipo": "texto",
        "subtipo": "mini_app",
        "titulo": titulo_limpo,
        "fonte": "",
        "url": url_validada,
        "embed": False,
        "conteudo": "\n".join(partes)[:_MAX_TEXTO],
        "em_progresso": not bool(concluido),
        "nota": nota,
    }
    _publicar(dados)
    return {"ok": True, "id": pid, "palco": dados}


def _youtube_id(url: str) -> str:
    partes = urlparse(url)
    host = (partes.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    if host == "youtu.be":
        candidato = partes.path.strip("/").split("/")[0]
    elif host in {"youtube.com", "youtube-nocookie.com", "m.youtube.com"}:
        if partes.path == "/watch":
            candidato = (parse_qs(partes.query).get("v") or [""])[0]
        else:
            candidato = ""
            for prefixo in ("/embed/", "/shorts/", "/live/"):
                if partes.path.startswith(prefixo):
                    candidato = partes.path[len(prefixo):].split("/")[0]
                    break
    else:
        candidato = ""
    return candidato if re.fullmatch(r"[A-Za-z0-9_-]{6,20}", candidato or "") else ""


def _vimeo_id(url: str) -> str:
    partes = urlparse(url)
    host = (partes.hostname or "").lower()
    if host not in {"vimeo.com", "www.vimeo.com", "player.vimeo.com"}:
        return ""
    achado = re.search(r"/(\d{4,12})(?:$|[/?#])", partes.path + "/")
    return achado.group(1) if achado else ""


def _url_remota(alvo: str) -> str:
    """Valida uma URL com a mesma régua do navegador controlado."""
    import navegador
    return navegador.validar_url(alvo)


def _tipo_por_extensao(caminho: Path) -> str:
    extensao = caminho.suffix.lower()
    for tipo, extensoes in _EXT.items():
        if extensao in extensoes:
            return tipo
    return ""


def _midia_mais_recente(pasta: Path, tipo: str = "") -> tuple[str, Path] | None:
    """Escolhe o arquivo de mídia mais recente da pasta, sem entrar em subpastas."""
    tipos = {tipo: _EXT[tipo]} if tipo in _EXT else _EXT
    melhor = None
    try:
        for item in pasta.iterdir():
            try:
                if not item.is_file() or item.is_symlink():
                    continue
                extensao = item.suffix.lower()
                achado = next((nome for nome, exts in tipos.items() if extensao in exts), "")
                if not achado:
                    continue
                chave = (item.stat().st_mtime, item.name.lower())
                if melhor is None or chave > melhor[0]:
                    melhor = (chave, achado, item)
            except OSError:
                continue
    except OSError:
        return None
    return (melhor[1], melhor[2]) if melhor else None


def _mostrar_local(tipo: str, alvo: str, titulo: str) -> dict:
    try:
        caminho = _caminho(alvo)
    except Exception:
        return _erro("Não consegui entender esse caminho.")
    if _protegido(str(caminho)):
        return _erro("Não mostro arquivos de uma área protegida do sistema.")
    de_pasta = caminho.is_dir()
    if de_pasta:
        achado = _midia_mais_recente(caminho, tipo)
        if not achado:
            if tipo in _EXT:
                return _erro(f"Não encontrei nenhum {tipo} na pasta {caminho}.")
            return _erro(f"Não encontrei vídeo, imagem ou PDF na pasta {caminho}.")
        tipo, caminho = achado
    elif tipo not in _EXT:
        return _erro("Não reconheci o tipo. Diga vídeo, imagem, pdf, site ou texto.")
    if not caminho.is_file():
        return _erro(f"Arquivo não encontrado: {caminho}")
    if _protegido(str(caminho)):
        return _erro("Não mostro arquivos de uma área protegida do sistema.")
    extensao = caminho.suffix.lower()
    if extensao not in _EXT.get(tipo, set()):
        return _erro(f"Esse arquivo não é um {tipo} que eu saiba mostrar.")
    identificador = _registrar(caminho, tipo)
    dados = {
        "id": identificador,
        "tipo": tipo,
        "titulo": _titulo_limpo(titulo, caminho.name),
        "fonte": f"ultron-palco://media/{identificador}",
        "url": "",
        "embed": False,
        "nota": "arquivo local — nada saiu do computador",
    }
    if tipo == "video":
        dados["mudo"] = True
        dados["nota"] = "arquivo local, sem som até você pedir — nada saiu do computador"
    _publicar(dados)
    if de_pasta:
        mensagem = f"Mostrando o {tipo} mais recente da pasta: '{dados['titulo']}' no palco."
    else:
        mensagem = f"Mostrando {tipo} '{dados['titulo']}' no palco."
    return {"ok": True, "mensagem": mensagem, "palco": dados}


def _normalizar_noticias(alvo: str, titulo: str) -> dict | None:
    """Converte payload JSON (ou lista de manchetes) em estado estruturado de notícias para o palco."""
    bruto = str(alvo or "").strip()
    if bruto.startswith("[PALCO_NOTICIAS]"):
        bruto = bruto[len("[PALCO_NOTICIAS]"):].strip()
    tema = ""
    itens_brutos = []
    if bruto.startswith(("{", "[")):
        try:
            carregado = json.loads(bruto)
            if isinstance(carregado, dict):
                tema = _titulo_limpo(carregado.get("tema") or "", "")
                itens_brutos = carregado.get("itens") or []
            elif isinstance(carregado, list):
                itens_brutos = carregado
        except Exception:
            itens_brutos = []
    if not isinstance(itens_brutos, list) or not itens_brutos:
        for linha in bruto.splitlines():
            limpa = linha.lstrip("-• ").strip()
            if limpa:
                itens_brutos.append({"titulo": limpa})

    itens = []
    imagens_vistas: set[str] = set()
    for entry in itens_brutos[:8]:
        if isinstance(entry, str):
            entry = {"titulo": entry}
        if not isinstance(entry, dict):
            continue
        titulo_item = _titulo_limpo(entry.get("titulo") or "")
        if not titulo_item:
            continue
        resumo = _texto_limpo(entry.get("resumo") or "")[:240].strip()
        url_item = ""
        url_raw = str(entry.get("url") or "").strip()
        if url_raw.lower().startswith(("http://", "https://")):
            try:
                url_item = _url_remota(url_raw)
            except Exception:
                url_item = ""
        img_item = ""
        img_raw = str(entry.get("imagem") or "").strip()
        if img_raw.lower().startswith(("http://", "https://")):
            try:
                img_segura = _url_remota(img_raw)
                if img_segura not in imagens_vistas:
                    imagens_vistas.add(img_segura)
                    img_item = img_segura
            except Exception:
                img_item = ""
        fonte_item = _titulo_limpo(entry.get("fonte") or "", "")
        if not fonte_item and url_item:
            host = (urlparse(url_item).hostname or "").lower()
            fonte_item = host[4:] if host.startswith("www.") else host
        publicado = _titulo_limpo(entry.get("publicado") or "", "")
        itens.append({
            "titulo": titulo_item,
            "resumo": resumo,
            "imagem": img_item,
            "url": url_item,
            "fonte": fonte_item,
            "publicado": publicado,
        })

    if not itens:
        return None
    titulo_palco = _titulo_limpo(titulo, f"Notícias · {tema}" if tema else "Notícias")
    return {
        "id": secrets.token_hex(16),
        "tipo": "noticias",
        "titulo": titulo_palco,
        "tema": tema or "geral",
        "itens": itens,
        "fonte": "",
        "url": itens[0]["url"],
        "embed": False,
        "nota": f"{len(itens)} matéria(s) · selecione um cartão para trocar",
    }


def _num_finito(valor, casas: int = 1):
    try:
        n = float(valor)
    except (TypeError, ValueError):
        return None
    if not (n == n and abs(n) != float("inf")):
        return None
    return round(n, casas) if casas > 0 else round(n)


def _int_finito(valor, default: int = 0) -> int:
    try:
        return int(round(float(valor)))
    except (TypeError, ValueError):
        return default


def _normalizar_clima(alvo, titulo: str = "") -> dict | None:
    raw = alvo
    if isinstance(raw, str):
        bruto = raw.strip()
        if not bruto:
            return None
        try:
            raw = json.loads(bruto)
        except Exception:
            return None
    if not isinstance(raw, dict):
        return None

    cidade = _titulo_limpo(raw.get("cidade") or titulo, "Clima")
    regiao = _titulo_limpo(raw.get("regiao") or "")
    try:
        dia_foco = max(0, min(4, int(raw.get("dia_foco") or 0)))
    except (TypeError, ValueError):
        dia_foco = 0

    atual_raw = raw.get("atual") if isinstance(raw.get("atual"), dict) else {}
    atual = None
    if atual_raw:
        temp_a = _num_finito(atual_raw.get("temp"), 1)
        sens_a = _num_finito(atual_raw.get("sensacao"), 1)
        umid_a = _num_finito(atual_raw.get("umidade"), 0)
        vent_a = _num_finito(atual_raw.get("vento"), 1)
        cond_a = _titulo_limpo(atual_raw.get("condicao") or "tempo variável")
        wmo_a = _int_finito(atual_raw.get("codigo_wmo"), 0)
        eh_dia = bool(atual_raw.get("eh_dia", True))
        if temp_a is not None:
            atual = {
                "temp": temp_a,
                "sensacao": sens_a if sens_a is not None else temp_a,
                "umidade": int(umid_a) if umid_a is not None else 0,
                "vento": vent_a if vent_a is not None else 0.0,
                "condicao": cond_a,
                "codigo_wmo": wmo_a,
                "eh_dia": eh_dia,
            }

    dias: list[dict] = []
    for idx, d in enumerate((raw.get("dias") or [])[:5]):
        if not isinstance(d, dict):
            continue
        t_min = _num_finito(d.get("min"), 1)
        t_max = _num_finito(d.get("max"), 1)
        if t_min is None or t_max is None:
            continue
        chuva_d = max(0, min(100, _int_finito(d.get("chuva_prob"), 0)))
        wmo_d = _int_finito(d.get("codigo_wmo"), 0)
        dias.append({
            "rotulo": _titulo_limpo(d.get("rotulo") or f"Dia {idx + 1}")[:24],
            "data": _titulo_limpo(d.get("data") or "")[:16],
            "min": t_min,
            "max": t_max,
            "chuva_prob": chuva_d,
            "codigo_wmo": wmo_d,
            "condicao": _titulo_limpo(d.get("condicao") or "tempo variável")[:48],
        })

    horas: list[dict] = []
    for h in (raw.get("horas") or [])[:48]:
        if not isinstance(h, dict):
            continue
        temp_h = _num_finito(h.get("temp"), 1)
        if temp_h is None:
            continue
        dia_idx = max(0, min(4, _int_finito(h.get("dia_idx"), 0)))
        chuva_h = max(0, min(100, _int_finito(h.get("chuva_prob"), 0)))
        wmo_h = _int_finito(h.get("codigo_wmo"), 0)
        horas.append({
            "hora": _titulo_limpo(h.get("hora") or "00h")[:12],
            "dia_idx": dia_idx,
            "temp": temp_h,
            "chuva_prob": chuva_h,
            "codigo_wmo": wmo_h,
        })

    if atual is None and not dias:
        return None
    if dia_foco >= max(1, len(dias)):
        dia_foco = 0

    titulo_palco = _titulo_limpo(titulo, f"Clima · {cidade}")
    return {
        "id": secrets.token_hex(16),
        "tipo": "clima",
        "titulo": titulo_palco,
        "cidade": cidade,
        "regiao": regiao,
        "dia_foco": dia_foco,
        "atual": atual,
        "horas": horas,
        "dias": dias,
        "fonte": "",
        "url": "",
        "embed": False,
        "nota": _titulo_limpo(raw.get("nota") or "Open-Meteo · previsão interativa"),
    }


def _normalizar_painel(alvo, titulo: str = "") -> dict | None:
    raw = alvo
    if isinstance(raw, str):
        bruto = raw.strip()
        if not bruto:
            return None
        try:
            raw = json.loads(bruto)
        except Exception:
            return None
    if not isinstance(raw, dict):
        return None

    metricas: list[dict] = []
    for m in (raw.get("metricas") or [])[:6]:
        if not isinstance(m, dict):
            continue
        rot = _titulo_limpo(m.get("rotulo") or "")[:40]
        val = _titulo_limpo(m.get("valor") or "")[:48]
        if not rot or not val:
            continue
        metricas.append({
            "rotulo": rot,
            "valor": val,
            "detalhe": _titulo_limpo(m.get("detalhe") or "")[:64],
            "destaque": bool(m.get("destaque")),
        })

    grafico = None
    g_raw = raw.get("grafico") if isinstance(raw.get("grafico"), dict) else None
    if g_raw:
        g_tipo = str(g_raw.get("tipo") or "barra").strip().lower()
        if g_tipo not in {"barra", "linha", "progresso"}:
            g_tipo = "barra"
        series: list[dict] = []
        for pt in (g_raw.get("series") or [])[:24]:
            if not isinstance(pt, dict):
                continue
            val_num = _num_finito(pt.get("valor"), 2)
            if val_num is None:
                continue
            item_pt: dict = {
                "rotulo": _titulo_limpo(pt.get("rotulo") or "-")[:28],
                "valor": val_num,
                "destaque": bool(pt.get("destaque")),
            }
            vmin = _num_finito(pt.get("valor_min"), 2)
            if vmin is not None:
                item_pt["valor_min"] = vmin
            vsec = _num_finito(pt.get("secundario"), 2)
            if vsec is not None:
                item_pt["secundario"] = vsec
            series.append(item_pt)
        if series:
            grafico = {
                "tipo": g_tipo,
                "titulo": _titulo_limpo(g_raw.get("titulo") or "")[:80],
                "unidade": _titulo_limpo(g_raw.get("unidade") or "")[:16],
                "series": series,
            }

    itens: list[dict] = []
    for it in (raw.get("itens") or [])[:12]:
        if isinstance(it, str):
            it = {"titulo": it}
        if not isinstance(it, dict):
            continue
        t_it = _titulo_limpo(it.get("titulo") or "")[:120]
        if not t_it:
            continue
        itens.append({
            "titulo": t_it,
            "detalhe": _texto_limpo(it.get("detalhe") or "")[:240].strip(),
            "tag": _titulo_limpo(it.get("tag") or "")[:24],
            "tempo": _titulo_limpo(it.get("tempo") or "")[:32],
        })

    if not metricas and grafico is None and not itens:
        return None

    badge = _titulo_limpo(raw.get("badge") or "DADOS")[:24].upper()
    titulo_final = _titulo_limpo(titulo or raw.get("titulo") or "", "Painel visual")
    return {
        "id": secrets.token_hex(16),
        "tipo": "painel",
        "titulo": titulo_final,
        "subtitulo": _titulo_limpo(raw.get("subtitulo") or "")[:120],
        "badge": badge,
        "metricas": metricas,
        "grafico": grafico,
        "itens": itens,
        "fonte": "",
        "url": "",
        "embed": False,
        "nota": _titulo_limpo(raw.get("nota") or "projeção visual do núcleo"),
    }


def mostrar_clima(dados: dict | str, titulo: str = "") -> dict:
    """Publica cartão interativo de clima com curvas horárias e previsão de 5 dias."""
    normalizado = _normalizar_clima(dados, titulo)
    if not normalizado:
        return _erro("Dados de clima inválidos ou vazios para exibir no palco.")
    _publicar(normalizado)
    return {"ok": True, "mensagem": f"Previsão visual de {normalizado['cidade']} exibida no palco.", "palco": normalizado}


def mostrar_painel(dados: dict | str, titulo: str = "") -> dict:
    """Publica painel visual estruturado (KPIs, gráficos SVG e listas) no palco."""
    normalizado = _normalizar_painel(dados, titulo)
    if not normalizado:
        return _erro("Dados do painel inválidos ou vazios para exibir no palco.")
    _publicar(normalizado)
    return {"ok": True, "mensagem": f"Painel '{normalizado['titulo']}' exibido no palco.", "palco": normalizado}


def mostrar(tipo: str = "auto", alvo: str = "", titulo: str = "") -> dict:
    """Mostra algo no palco. Devolve um dicionário com ok/mensagem/erro."""
    tipo = str(tipo or "auto").strip().lower()
    alvo_raw = alvo
    alvo = str(alvo or "").strip() if not isinstance(alvo, dict) else ""
    titulo = _titulo_limpo(titulo)

    if tipo in {"fechar", "fechar_palco", "limpar"}:
        return fechar()
    if tipo == "clima":
        return mostrar_clima(alvo_raw, titulo)
    if tipo in {"painel", "grafico", "dashboard"}:
        return mostrar_painel(alvo_raw, titulo)
    if tipo in {"noticias", "noticia"}:
        dados = _normalizar_noticias(alvo, titulo)
        if not dados:
            return _erro("Não encontrei notícias válidas para mostrar no palco.")
        _publicar(dados)
        return {"ok": True, "mensagem": f"{len(dados['itens'])} notícias exibidas no palco.", "palco": dados}
    if tipo == "texto":
        conteudo = _texto_limpo(alvo)
        if not conteudo.strip():
            return _erro("Não há texto para mostrar.")
        dados = {
            "id": secrets.token_hex(16),
            "tipo": "texto",
            "titulo": titulo or "texto",
            "fonte": "",
            "url": "",
            "embed": False,
            "conteudo": conteudo,
            "nota": "texto do núcleo",
        }
        _publicar(dados)
        return {"ok": True, "mensagem": "Texto mostrado no palco.", "palco": dados}
    if not alvo:
        return _erro("Faltou o que mostrar (caminho, URL ou texto).")

    remoto = alvo.lower().startswith(("http://", "https://"))
    if tipo == "auto":
        if remoto:
            tipo = "video" if (_youtube_id(alvo) or _vimeo_id(alvo)) else "site"
        else:
            try:
                caminho_alvo = _caminho(alvo)
            except Exception:
                return _erro("Não consegui entender esse caminho.")
            if caminho_alvo.is_dir():
                tipo = ""   # _mostrar_local escolhe pelo conteúdo da pasta
            else:
                tipo = _tipo_por_extensao(caminho_alvo)
                if not tipo:
                    return _erro("Não reconheci o tipo. Diga vídeo, imagem, pdf, site ou texto.")

    if tipo == "site" and remoto and (_youtube_id(alvo) or _vimeo_id(alvo)):
        tipo = "video"

    if tipo == "site":
        try:
            url = _url_remota(alvo)
        except Exception as erro:
            return _erro(str(erro))
        dados = {
            "id": secrets.token_hex(16),
            "tipo": "site",
            "titulo": titulo or (urlparse(url).hostname or "site"),
            "fonte": url,
            "url": url,
            "embed": False,
            "nota": "site externo em área isolada; ele pode recusar exibição embutida",
        }
        _publicar(dados)
        return {"ok": True, "mensagem": f"Mostrando o site {url} no palco.", "palco": dados}

    if tipo in {"", "video", "imagem", "pdf"}:
        if remoto:
            try:
                url = _url_remota(alvo)
            except Exception as erro:
                return _erro(str(erro))
            if tipo == "video":
                video_id = _youtube_id(url)
                if video_id:
                    # Começa mudo: o Chromium só garante autoplay sem som, e o
                    # usuário liga o áudio quando quiser (botão do palco).
                    # origin= satisfaz a checagem do YouTube quando a página é file://
                    # (build empacotado), onde o Referer sai vazio.
                    origem = "https%3A%2F%2Fwww.youtube-nocookie.com"
                    embed = f"https://www.youtube-nocookie.com/embed/{video_id}?autoplay=1&mute=1&rel=0&origin={origem}"
                    dados = {
                        "id": secrets.token_hex(16), "tipo": "video",
                        "titulo": titulo or "vídeo do YouTube", "fonte": embed,
                        "fonte_com_som": f"https://www.youtube-nocookie.com/embed/{video_id}?autoplay=1&rel=0&origin={origem}",
                        "url": url, "embed": True, "mudo": True,
                        "nota": "YouTube em modo de privacidade (youtube-nocookie), sem som até você pedir",
                    }
                    _publicar(dados)
                    return {"ok": True, "mensagem": "Vídeo do YouTube no palco, no mudo.", "palco": dados}
                vimeo_id = _vimeo_id(url)
                if vimeo_id:
                    embed = f"https://player.vimeo.com/video/{vimeo_id}?autoplay=1&muted=1"
                    dados = {
                        "id": secrets.token_hex(16), "tipo": "video",
                        "titulo": titulo or "vídeo do Vimeo", "fonte": embed,
                        "fonte_com_som": f"https://player.vimeo.com/video/{vimeo_id}?autoplay=1",
                        "url": url, "embed": True, "mudo": True,
                        "nota": "Vimeo em área isolada, sem som até você pedir",
                    }
                    _publicar(dados)
                    return {"ok": True, "mensagem": "Vídeo do Vimeo no palco, no mudo.", "palco": dados}
                if Path(urlparse(url).path).suffix.lower() in _EXT["video"]:
                    dados = {
                        "id": secrets.token_hex(16), "tipo": "video",
                        "titulo": titulo or "vídeo", "fonte": url,
                        "url": url, "embed": False, "mudo": True,
                        "nota": "vídeo externo, sem som até você pedir",
                    }
                    _publicar(dados)
                    return {"ok": True, "mensagem": "Vídeo externo no palco.", "palco": dados}
                return _erro("Para vídeo externo, use YouTube, Vimeo ou um link direto .mp4/.webm.")
            if tipo == "imagem":
                dados = {
                    "id": secrets.token_hex(16), "tipo": "imagem",
                    "titulo": titulo or "imagem", "fonte": url,
                    "url": url, "embed": False,
                    "nota": "imagem externa",
                }
                _publicar(dados)
                return {"ok": True, "mensagem": "Imagem no palco.", "palco": dados}
            dados = {
                "id": secrets.token_hex(16), "tipo": "pdf",
                "titulo": titulo or "PDF", "fonte": url,
                "url": url, "embed": False,
                "nota": "PDF externo",
            }
            _publicar(dados)
            return {"ok": True, "mensagem": "PDF no palco.", "palco": dados}
        return _mostrar_local(tipo, alvo, titulo)

    return _erro("Tipo desconhecido. Use vídeo, imagem, pdf, site, texto ou fechar.")
