"""Cliente somente-backend para letras sincronizadas e estáticas via LRCLIB."""
from __future__ import annotations

import re
import threading
import time
from typing import Any

import requests

LRCLIB_URL = "https://lrclib.net/api/get"
USER_AGENT = "ULTRON-Desktop/3.1.0 (https://lrclib.net)"
REQUEST_TIMEOUT = (2.5, 4.0)
TTL_POSITIVO_S = 1800.0
TTL_NEGATIVO_S = 300.0
MAX_CACHE = 128

_LRC_LINE_RE = re.compile(r"^((?:\[\d{1,3}:\d{2}(?:[.,]\d{1,3})?\])+)(.*)$")
_LRC_TAG_RE = re.compile(r"\[(\d{1,3}):(\d{2})(?:[.,](\d{1,3}))?\]")
_PAREN_NOISE_RE = re.compile(
    r"\s*[\(\[]\s*(?:official\s*(?:music\s*)?(?:video|audio|lyric\s*video|visualizer)|"
    r"lyric\s*video|remaster(?:ed)?(?:\s*\d{2,4})?|ao\s*vivo|live(?:\s+at\b[^\)\]]*)?|"
    r"deluxe(?:\s+edition)?|explicit|clean|radio\s*edit|hd|4k|"
    r"(?:feat|ft)\.?\s+[^\)\]]+)\s*[\)\]]",
    re.IGNORECASE,
)
_INLINE_FEAT_RE = re.compile(r"\s+(?:feat|ft)\.?\s+[^-\(\[]+$", re.IGNORECASE)
_TRAILING_REMASTER_RE = re.compile(r"\s+-\s*(?:remaster(?:ed)?(?:\s*\d{2,4})?|ao\s*vivo|live|radio\s*edit)\s*$", re.IGNORECASE)

_CACHE_LOCK = threading.Lock()
_CACHE: dict[tuple[str, str, str], tuple[float, dict]] = {}
_SESSION_LOCK = threading.Lock()
_SESSION: requests.Session | None = None


def _get_session() -> requests.Session:
    global _SESSION
    with _SESSION_LOCK:
        if _SESSION is None:
            s = requests.Session()
            s.headers.update({"User-Agent": USER_AGENT, "Accept": "application/json"})
            _SESSION = s
        return _SESSION


def limpar_cache() -> None:
    with _CACHE_LOCK:
        _CACHE.clear()


def limpar_titulo_faixa(titulo: str) -> str:
    """Remove sufixos comuns de YouTube/Spotify antes da tentativa de fallback no LRCLIB."""
    limpo = str(titulo or "").strip()
    if not limpo:
        return ""
    for _ in range(3):
        prox = _PAREN_NOISE_RE.sub("", limpo).strip()
        prox = _TRAILING_REMASTER_RE.sub("", prox).strip()
        prox = _INLINE_FEAT_RE.sub("", prox).strip()
        if prox == limpo:
            break
        limpo = prox
    return re.sub(r"\s+", " ", limpo).strip(" -")


def parse_lrc(synced_lyrics: str) -> list[dict[str, Any]]:
    """Converte texto LRC (`[mm:ss.xx] linha`) em lista ordenada por `time_ms`."""
    itens: list[dict[str, Any]] = []
    for raw_line in str(synced_lyrics or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        m = _LRC_LINE_RE.match(line)
        if not m:
            continue
        tags_raw, text = m.group(1), m.group(2).strip()
        for mins_s, secs_s, frac_s in _LRC_TAG_RE.findall(tags_raw):
            mins = int(mins_s)
            secs = int(secs_s)
            ms = 0
            if frac_s:
                ms = int(frac_s.ljust(3, "0")[:3])
            time_ms = (mins * 60 + secs) * 1000 + ms
            itens.append({"time_ms": time_ms, "text": text})
    itens.sort(key=lambda item: item["time_ms"])
    return itens


def _resultado_vazio(title: str = "", artist: str = "") -> dict:
    return {
        "found": False,
        "source": "lrclib",
        "title": str(title or "").strip(),
        "artist": str(artist or "").strip(),
        "synced": [],
        "plain": "",
        "cached": False,
    }


def _consultar_lrclib(sess: Any, *, track: str, artist: str, album: str) -> tuple[int, dict | None]:
    params: dict[str, str] = {"track_name": track}
    if artist:
        params["artist_name"] = artist
    if album:
        params["album_name"] = album
    resp = sess.get(
        LRCLIB_URL,
        params=params,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        timeout=REQUEST_TIMEOUT,
    )
    status = int(getattr(resp, "status_code", 0) or 0)
    if status != 200:
        return status, None
    data = resp.json()
    return status, data if isinstance(data, dict) else None


def buscar_letra(
    title: str,
    artist: str = "",
    album: str = "",
    *,
    session: Any = None,
    now_fn=None,
) -> dict:
    """Consulta letras no LRCLIB (exclusivo do backend) com cache TTL e 1 fallback saneado."""
    titulo = str(title or "").strip()
    artista = str(artist or "").strip()
    alb = str(album or "").strip()
    if not titulo:
        return _resultado_vazio("", artista)

    relogio = now_fn or time.monotonic
    agora = float(relogio())
    chave = (titulo.lower(), artista.lower(), alb.lower())

    with _CACHE_LOCK:
        hit = _CACHE.get(chave)
        if hit is not None:
            expira_em, payload = hit
            if agora < expira_em:
                return {**payload, "synced": [dict(x) for x in payload.get("synced", [])], "cached": True}
            _CACHE.pop(chave, None)

    sess = session or _get_session()
    dados: dict | None = None
    try:
        status, dados = _consultar_lrclib(sess, track=titulo, artist=artista, album=alb)
        if status == 404:
            titulo_saneado = limpar_titulo_faixa(titulo)
            if titulo_saneado and titulo_saneado.lower() != titulo.lower():
                _status2, dados2 = _consultar_lrclib(sess, track=titulo_saneado, artist=artista, album="")
                if dados2 is not None:
                    dados = dados2
    except Exception:
        dados = None

    if dados is not None and (dados.get("syncedLyrics") or dados.get("plainLyrics")):
        synced = parse_lrc(str(dados.get("syncedLyrics") or ""))
        plain = str(dados.get("plainLyrics") or "").strip()
        if not plain and synced:
            plain = "\n".join(item["text"] for item in synced if item["text"])
        resultado = {
            "found": True,
            "source": "lrclib",
            "title": str(dados.get("trackName") or titulo).strip(),
            "artist": str(dados.get("artistName") or artista).strip(),
            "synced": synced,
            "plain": plain,
            "cached": False,
        }
        ttl = TTL_POSITIVO_S
    else:
        resultado = _resultado_vazio(titulo, artista)
        ttl = TTL_NEGATIVO_S

    with _CACHE_LOCK:
        if len(_CACHE) >= MAX_CACHE:
            mais_antiga = min(_CACHE.items(), key=lambda item: item[1][0])[0]
            _CACHE.pop(mais_antiga, None)
        _CACHE[chave] = (agora + ttl, {**resultado, "synced": [dict(x) for x in resultado["synced"]]})

    return resultado
