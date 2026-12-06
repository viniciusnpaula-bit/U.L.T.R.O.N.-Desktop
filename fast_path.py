"""Via Expressa Local (Fast-Path < 150ms): roteia comandos diretos sem chamar LLM."""
from __future__ import annotations

import re
import unicodedata

_RE_BLOQUEIO_COMPOSTO = re.compile(
    r"\?|\b(?:e\s+(?:tambem|depois|explique|me\s+diga|responda|pesquise|fale|resuma|toque)|"
    r"porque|por\s+que|como\s+funciona|qual\s+e|quais|me\s+explique)\b"
)
_RE_DESPERTAR = re.compile(r"^(?:(?:ei|ok|ola|hey)\s+)?(?:ultron|jarvis|visao|vision)\s+")

_RE_TROCAR_PERFIL = re.compile(
    r"^(?:(?:trocar|mudar|alternar|ativar|usar|colocar|mude|troque|ative)\s+"
    r"(?:para\s+(?:o\s+|a\s+)?)?(?:perfil|modo|voz|personalidade)?\s*|perfil\s+)"
    r"(ultron|jarvis|visao|vision)$"
)

_RE_STATUS_PC = re.compile(
    r"^(?:quanto de (?:cpu|ram|memoria)(?:\s+(?:eu\s+)?estou usando|\s+esta usando|\s+tem)?|"
    r"uso\s+de\s+(?:cpu|ram|memoria)|como\s+esta\s+(?:a\s+)?(?:cpu|ram|memoria)|"
    r"status\s+do\s+(?:pc|sistema))$"
)

_ALIASES_APPS_FASTPATH: dict[str, str] = {
    "spotify": "Spotify",
    "navegador": "navegador",
    "browser": "navegador",
    "chrome": "Chrome",
    "google chrome": "Chrome",
    "edge": "Edge",
    "microsoft edge": "Edge",
    "discord": "Discord",
    "calculadora": "calculadora",
    "bloco de notas": "Bloco de Notas",
    "notepad": "Notepad",
    "paint": "Paint",
    "word": "Word",
    "excel": "Excel",
    "explorer": "explorador",
    "explorador": "explorador",
    "steam": "Steam",
    "whatsapp": "WhatsApp",
    "telegram": "Telegram",
    "vscode": "Visual Studio Code",
    "vs code": "Visual Studio Code",
    "code": "Visual Studio Code",
    "rocket league": "Rocket League",
    "configuracoes": "configurações",
}

_RE_ABRIR_APP = re.compile(r"^(?:abrir|abra|abre|iniciar|inicie)\s+(?:o\s+|a\s+)?([a-z0-9\s._-]{2,40})$")
_RE_FECHAR_APP = re.compile(r"^(?:fechar|feche|fecha|encerrar|encerre|encerra)\s+(?:o\s+|a\s+)?([a-z0-9\s._-]{2,40})$")
_RE_VOLUME_EXATO = re.compile(
    r"^(?:coloque|coloca|colocar|ajuste|ajusta|ajustar|deixe|deixa|deixar|defina|definir|mude|mudar)\s+"
    r"(?:o\s+)?volume(?:\s+do\s+pc|\s+mestre|\s+geral)?\s+(?:em|para|a)\s+(\d{1,3})\s*(?:por\s*cento)?$"
)
_RE_VOLUME_APP_SET = re.compile(
    r"^(?:coloque|coloca|colocar|ajuste|ajusta|ajustar|deixe|deixa|deixar|defina|definir|mude|mudar)\s+"
    r"(?:o\s+)?(?:volume|som)\s+(?:do|da|de)\s+([a-z0-9\s]{2,28}?)\s+(?:em|para|a)\s+(\d{1,3})\s*(?:por\s*cento)?$"
)
_RE_VOLUME_APP_PASSO = re.compile(
    r"^(aumente|aumenta|aumentar|suba|sube|subir|diminua|diminui|diminuir|abaixe|abaixa|abaixar|baixe|baixa|baixar|reduza|reduz|reduzir)\s+"
    r"(?:o\s+)?(?:volume|som)\s+(?:do|da|de)\s+([a-z0-9\s]{2,28})$"
)
_RE_VOLUME_APP_MUDO = re.compile(
    r"^(mute|mutar|silencie|silenciar|desmute|desmutar)\s+(?:o\s+|a\s+)?([a-z0-9\s]{2,28})$"
)
_RE_BRILHO_SET = re.compile(
    r"^(?:coloque|coloca|colocar|ajuste|ajusta|ajustar|defina|definir|deixe|deixa)\s+"
    r"(?:o\s+)?brilho(?:\s+da\s+tela)?\s+(?:em|para|a)\s+(\d{1,3})\s*(?:por\s*cento)?$"
)
_RE_BRILHO_PASSO = re.compile(
    r"^(aumentar|aumenta|aumente|subir|sobe|diminuir|diminui|diminua|abaixar|abaixa|baixar|reduzir)\s+"
    r"(?:o\s+)?brilho(?:\s+da\s+tela)?$"
)
_RE_LEMBRETE_EM = re.compile(
    r"^(?:me\s+)?(?:lembre|lembrar|avise|avisar)\s+(?:em|daqui(?:\s+a)?)\s+(\d{1,4})\s+"
    r"(minuto|minutos|min|hora|horas)\s+(?:de|para|que)\s+(.+)$"
)
_RE_TIMER_DE = re.compile(
    r"^(?:crie|cria|criar|coloque|coloca|inicie|iniciar)\s+(?:um\s+)?"
    r"(timer|temporizador|lembrete|alarme)\s+(?:de|para(?:\s+daqui\s+a)?)\s+(\d{1,4})\s+"
    r"(minuto|minutos|min|hora|horas)(?:\s+(?:de|para)\s+(.+))?$"
)

_REGRAS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"^(?:pausar|pause|pausa|parar)\s+(?:a\s+)?(?:musica|midia|reproducao|som|spotify)$|^pausar$"), "midia:pausar"),
    (re.compile(r"^(?:retomar|retome|continuar|continue|tocar)\s+(?:a\s+)?(?:musica|midia|reproducao)$"), "midia:continuar"),
    (re.compile(r"^(?:proxima|pular|avancar|passar)\s+(?:a\s+)?(?:faixa|musica)$"), "midia:proxima"),
    (re.compile(r"^(?:faixa|musica)\s+anterior$|^(?:voltar|retroceder)\s+(?:a\s+)?(?:faixa|musica)$"), "midia:anterior"),
    (re.compile(r"^(?:aumentar|aumenta|aumente|subir|sobe|elevar)\s+(?:o\s+)?volume(?:\s+do\s+pc)?$"), "midia:volume_mais"),
    (re.compile(r"^(?:diminuir|diminui|diminua|abaixar|abaixa|baixar|reduzir)\s+(?:o\s+)?volume(?:\s+do\s+pc)?$"), "midia:volume_menos"),
    (re.compile(r"^(?:mutar|muda|silenciar|silencie|tirar\s+o\s+som)(?:\s+(?:o\s+)?(?:pc|volume|audio))?$"), "midia:mudo"),
    (re.compile(r"^(?:minimizar|minimize|minimiza|recolher|recolha)\s+(?:tudo|todas(?:\s+as)?\s+janelas)$"), "minimizar"),
    (re.compile(r"^(?:bloqueie|bloqueia|bloquear|trave|trava|travar)\s+(?:a\s+tela|o\s+pc|o\s+computador)$"), "bloquear_tela"),
    (re.compile(r"^(?:ative|ativa|ativar|ligue|liga|ligar|coloque|coloca)\s+(?:o\s+)?modo\s+escuro$"), "modo_escuro:ligar"),
    (re.compile(r"^(?:desative|desativa|desativar|desligue|desliga|desligar)\s+(?:o\s+)?modo\s+escuro$|^(?:ative|ativa|ativar|coloque|coloca)\s+(?:o\s+)?modo\s+claro$"), "modo_escuro:desligar"),
    (re.compile(r"^(?:alterne|alterna|alternar)\s+(?:o\s+)?modo\s+escuro$"), "modo_escuro:alternar"),
)


def _normalizar(texto: str) -> str:
    decomposto = unicodedata.normalize("NFKD", str(texto or ""))
    sem_acento = "".join(c for c in decomposto if unicodedata.category(c) != "Mn")
    limpo = re.sub(r"[^a-z0-9\s?]+", " ", sem_acento.lower())
    return re.sub(r"\s+", " ", limpo).strip()


def _resolver_app_somente_memoria(alvo: str) -> str | None:
    """Resolve app conhecido ou presente no cache aquecido sem nunca rodar subprocessos."""
    chave = re.sub(r"\s+", " ", alvo.strip())
    if chave in _ALIASES_APPS_FASTPATH:
        return _ALIASES_APPS_FASTPATH[chave]
    try:
        import ferramentas_apps
        item, score = ferramentas_apps.buscar_no_cache(chave)
        if item and score >= 0.9:
            return str(item[0])
    except Exception:
        pass
    return None


def resolver(texto: str) -> str | None:
    """Resolve comandos simples localmente; devolve None para pedidos abertos/complexos."""
    bruto = str(texto or "").strip()
    if not bruto or len(bruto) > 100:
        return None
    norm = _normalizar(bruto)
    if not norm:
        return None

    sem_wake = _RE_DESPERTAR.sub("", norm.rstrip("?").strip()).strip()
    if sem_wake and _RE_STATUS_PC.match(sem_wake) and not re.search(r"\b(?:e\s+|porque|por\s+que|como\s+funciona)\b", sem_wake):
        return "status_pc"

    if "?" in bruto or _RE_BLOQUEIO_COMPOSTO.search(norm):
        return None
    norm = _RE_DESPERTAR.sub("", norm).strip()
    if not norm:
        return None

    m_perfil = _RE_TROCAR_PERFIL.match(norm)
    if m_perfil:
        alvo = m_perfil.group(1)
        pid = "visao" if alvo in ("visao", "vision") else alvo
        return f"trocar_perfil:{pid}"

    for padrao, acao in _REGRAS:
        if padrao.match(norm):
            return acao

    m_vol_ex = _RE_VOLUME_EXATO.match(norm)
    if m_vol_ex:
        nivel = max(0, min(100, int(m_vol_ex.group(1))))
        return f"volume_exato:{nivel}"

    m_vapp_set = _RE_VOLUME_APP_SET.match(norm)
    if m_vapp_set:
        app_alvo = m_vapp_set.group(1).strip()
        if app_alvo in ("pc", "computador", "geral", "mestre"):
            return f"volume_exato:{max(0, min(100, int(m_vapp_set.group(2))))}"
        return f"volume_app:{app_alvo}:definir:{max(0, min(100, int(m_vapp_set.group(2))))}"

    m_vapp_passo = _RE_VOLUME_APP_PASSO.match(norm)
    if m_vapp_passo:
        verbo, app_alvo = m_vapp_passo.group(1), m_vapp_passo.group(2).strip()
        if app_alvo not in ("pc", "computador"):
            acao_v = "aumentar" if verbo.startswith(("aument", "sub")) else "diminuir"
            return f"volume_app:{app_alvo}:{acao_v}:-1"

    m_vapp_mudo = _RE_VOLUME_APP_MUDO.match(norm)
    if m_vapp_mudo:
        verbo, app_alvo = m_vapp_mudo.group(1), m_vapp_mudo.group(2).strip()
        if app_alvo not in ("pc", "computador", "tudo", "audio", "volume", "som"):
            acao_m = "desmutar" if verbo.startswith("desmut") else "mutar"
            return f"volume_app:{app_alvo}:{acao_m}:-1"

    m_brilho = _RE_BRILHO_SET.match(norm)
    if m_brilho:
        return f"brilho:{max(0, min(100, int(m_brilho.group(1))))}"
    m_brilho_p = _RE_BRILHO_PASSO.match(norm)
    if m_brilho_p:
        return f"brilho:{80 if m_brilho_p.group(1).startswith(('aument', 'sub')) else 40}"

    m_lemb = _RE_LEMBRETE_EM.match(norm)
    if m_lemb:
        qtd = int(m_lemb.group(1))
        unidade = m_lemb.group(2)
        minutos = qtd * 60 if unidade.startswith("hora") else qtd
        msg_l = m_lemb.group(3).strip()
        if 0 < minutos <= 1440 and msg_l:
            return f"lembrete_rapido:{minutos}|{msg_l}"

    m_timer = _RE_TIMER_DE.match(norm)
    if m_timer:
        tipo_t = m_timer.group(1)
        qtd = int(m_timer.group(2))
        unidade = m_timer.group(3)
        minutos = qtd * 60 if unidade.startswith("hora") else qtd
        msg_t = (m_timer.group(4) or "").strip() or f"{tipo_t} de {qtd} {unidade}"
        if 0 < minutos <= 1440:
            return f"lembrete_rapido:{minutos}|{msg_t}"

    m_abrir = _RE_ABRIR_APP.match(norm)
    if m_abrir:
        app_nome = _resolver_app_somente_memoria(m_abrir.group(1))
        if app_nome:
            return f"abrir_app:{app_nome}"

    m_fechar = _RE_FECHAR_APP.match(norm)
    if m_fechar:
        alvo_f = m_fechar.group(1).strip()
        if alvo_f not in ("tudo", "janela", "janelas", "navegador"):
            canon = _ALIASES_APPS_FASTPATH.get(alvo_f, m_fechar.group(1).strip())
            return f"fechar_app:{canon}"

    return None
