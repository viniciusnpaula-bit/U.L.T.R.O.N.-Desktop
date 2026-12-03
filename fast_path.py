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

_REGRAS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"^(?:pausar|pause|pausa|parar)\s+(?:a\s+)?(?:musica|midia|reproducao|som|spotify)$|^pausar$"), "midia:pausar"),
    (re.compile(r"^(?:retomar|retome|continuar|continue|tocar)\s+(?:a\s+)?(?:musica|midia|reproducao)$"), "midia:continuar"),
    (re.compile(r"^(?:proxima|pular|avancar|passar)\s+(?:a\s+)?(?:faixa|musica)$"), "midia:proxima"),
    (re.compile(r"^(?:faixa|musica)\s+anterior$|^(?:voltar|retroceder)\s+(?:a\s+)?(?:faixa|musica)$"), "midia:anterior"),
    (re.compile(r"^(?:aumentar|aumenta|aumente|subir|sobe|elevar)\s+(?:o\s+)?volume(?:\s+do\s+pc)?$"), "midia:volume_mais"),
    (re.compile(r"^(?:diminuir|diminui|diminua|abaixar|abaixa|baixar|reduzir)\s+(?:o\s+)?volume(?:\s+do\s+pc)?$"), "midia:volume_menos"),
    (re.compile(r"^(?:mutar|muda|silenciar|silencie|tirar\s+o\s+som)(?:\s+(?:o\s+)?(?:pc|volume|audio))?$"), "midia:mudo"),
    (re.compile(r"^(?:minimizar|minimize|minimiza|recolher|recolha)\s+(?:tudo|todas(?:\s+as)?\s+janelas)$"), "minimizar"),
    (re.compile(r"^(?:abrir|abra|abre|iniciar|inicie)\s+(?:o\s+)?spotify$"), "abrir_app:Spotify"),
    (re.compile(r"^(?:abrir|abra|abre|iniciar|inicie)\s+(?:o\s+)?(?:navegador|browser)$"), "abrir_app:navegador"),
    (re.compile(r"^(?:abrir|abra|abre|iniciar|inicie)\s+(?:o\s+)?chrome$"), "abrir_app:Chrome"),
    (re.compile(r"^(?:abrir|abra|abre|iniciar|inicie)\s+(?:o\s+)?edge$"), "abrir_app:Edge"),
)


def _normalizar(texto: str) -> str:
    decomposto = unicodedata.normalize("NFD", str(texto or ""))
    sem_acento = "".join(c for c in decomposto if unicodedata.category(c) != "Mn")
    limpo = re.sub(r"[^a-z0-9\s?]+", " ", sem_acento.lower())
    return re.sub(r"\s+", " ", limpo).strip()


def resolver(texto: str) -> str | None:
    """Resolve comandos simples localmente; devolve None para pedidos abertos/complexos."""
    bruto = str(texto or "").strip()
    if not bruto or len(bruto) > 100 or "?" in bruto:
        return None
    norm = _normalizar(bruto)
    if not norm or _RE_BLOQUEIO_COMPOSTO.search(norm):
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
    return None
