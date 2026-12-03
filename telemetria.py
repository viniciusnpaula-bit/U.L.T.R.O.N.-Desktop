"""Telemetria local de chamadas de IA por provedor e modelo (sem gravar prompts ou segredos)."""
from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path

import config

_LOCK = threading.RLock()


def _caminho_db(db_path: Path | str | None = None) -> Path:
    if db_path is not None:
        return Path(db_path)
    base = getattr(config, "DIR_DADOS", getattr(config, "BASE", Path(__file__).resolve().parent) / "dados")
    return Path(base) / "telemetria.db"


def _conectar(db_path: Path | str | None = None) -> sqlite3.Connection:
    alvo = _caminho_db(db_path)
    alvo.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(alvo), timeout=5.0)
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS chamadas_ia (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts REAL NOT NULL,
            provedor TEXT NOT NULL,
            modelo TEXT NOT NULL,
            tokens_in INTEGER NOT NULL DEFAULT 0,
            tokens_out INTEGER NOT NULL DEFAULT 0,
            latencia_ms REAL NOT NULL DEFAULT 0.0,
            ok INTEGER NOT NULL DEFAULT 1,
            erro_tipo TEXT NOT NULL DEFAULT '',
            rate_limited INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    con.execute("CREATE INDEX IF NOT EXISTS idx_chamadas_ia_ts ON chamadas_ia (ts)")
    return con


def registrar_chamada(
    provedor: str,
    modelo: str,
    *,
    tokens_in: int = 0,
    tokens_out: int = 0,
    latencia_ms: float = 0.0,
    ok: bool = True,
    erro_tipo: str = "",
    rate_limited: bool = False,
    ts: float | None = None,
    db_path: Path | str | None = None,
) -> None:
    """Grava métrica numérica e tipo de erro de uma chamada de IA. Nunca armazena texto livre."""
    prov = str(provedor or "desconhecido").strip().lower()[:40]
    mod = str(modelo or "desconhecido").strip()[:120]
    err = str(erro_tipo or "").strip()[:64]
    tin = max(0, int(tokens_in or 0))
    tout = max(0, int(tokens_out or 0))
    lat = max(0.0, float(latencia_ms or 0.0))
    agora = float(time.time() if ts is None else ts)

    with _LOCK:
        con = _conectar(db_path)
        try:
            with con:
                con.execute(
                    """
                    INSERT INTO chamadas_ia
                    (ts, provedor, modelo, tokens_in, tokens_out, latencia_ms, ok, erro_tipo, rate_limited)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (agora, prov, mod, tin, tout, lat, 1 if ok else 0, err, 1 if rate_limited else 0),
                )
        finally:
            con.close()


def resumo(
    dias: int = 7,
    *,
    agora: float | None = None,
    db_path: Path | str | None = None,
) -> dict:
    """Consolida métricas de chamadas, tokens, latência média e rate-limits por provedor."""
    janela_dias = max(1, min(365, int(dias or 7)))
    ref = float(time.time() if agora is None else agora)
    corte = ref - janela_dias * 86400.0

    with _LOCK:
        con = _conectar(db_path)
        try:
            rows = con.execute(
                """
                SELECT provedor,
                       COUNT(*) AS chamadas,
                       SUM(CASE WHEN ok = 1 THEN 1 ELSE 0 END) AS sucessos,
                       SUM(CASE WHEN ok = 0 THEN 1 ELSE 0 END) AS falhas,
                       SUM(CASE WHEN rate_limited = 1 THEN 1 ELSE 0 END) AS rate_limits,
                       SUM(tokens_in) AS tokens_in,
                       SUM(tokens_out) AS tokens_out,
                       AVG(latencia_ms) AS latencia_media_ms
                FROM chamadas_ia
                WHERE ts >= ?
                GROUP BY provedor
                ORDER BY chamadas DESC, provedor ASC
                """,
                (corte,),
            ).fetchall()

            erros_rows = con.execute(
                """
                SELECT provedor, erro_tipo
                FROM chamadas_ia
                WHERE ts >= ? AND ok = 0 AND erro_tipo != ''
                ORDER BY id DESC
                """,
                (corte,),
            ).fetchall()

            modelos_rows = con.execute(
                """
                SELECT provedor,
                       modelo,
                       COUNT(*) AS chamadas,
                       SUM(CASE WHEN ok = 1 THEN 1 ELSE 0 END) AS sucessos,
                       SUM(CASE WHEN ok = 0 THEN 1 ELSE 0 END) AS falhas,
                       SUM(CASE WHEN rate_limited = 1 THEN 1 ELSE 0 END) AS rate_limits,
                       SUM(tokens_in) AS tokens_in,
                       SUM(tokens_out) AS tokens_out,
                       AVG(latencia_ms) AS latencia_media_ms
                FROM chamadas_ia
                WHERE ts >= ?
                GROUP BY provedor, modelo
                ORDER BY chamadas DESC, provedor ASC, modelo ASC
                """,
                (corte,),
            ).fetchall()

            erros_modelos_rows = con.execute(
                """
                SELECT provedor, modelo, erro_tipo
                FROM chamadas_ia
                WHERE ts >= ? AND ok = 0 AND erro_tipo != ''
                ORDER BY id DESC
                """,
                (corte,),
            ).fetchall()
        finally:
            con.close()

    ultimo_erro_por_prov: dict[str, str] = {}
    for prov, err in erros_rows:
        if prov not in ultimo_erro_por_prov:
            ultimo_erro_por_prov[prov] = err

    ultimo_erro_por_modelo: dict[tuple[str, str], str] = {}
    for prov, mod, err in erros_modelos_rows:
        chave_mod = (prov, mod)
        if chave_mod not in ultimo_erro_por_modelo:
            ultimo_erro_por_modelo[chave_mod] = err

    por_provedor: list[dict] = []
    tot_chamadas = 0
    tot_sucessos = 0
    tot_falhas = 0
    tot_rl = 0
    tot_in = 0
    tot_out = 0

    for prov, ch, suc, fal, rl, tin, tout, lat in rows:
        ch_i = int(ch or 0)
        suc_i = int(suc or 0)
        fal_i = int(fal or 0)
        rl_i = int(rl or 0)
        tin_i = int(tin or 0)
        tout_i = int(tout or 0)
        tot_chamadas += ch_i
        tot_sucessos += suc_i
        tot_falhas += fal_i
        tot_rl += rl_i
        tot_in += tin_i
        tot_out += tout_i
        por_provedor.append({
            "provedor": prov,
            "chamadas": ch_i,
            "sucessos": suc_i,
            "falhas": fal_i,
            "rate_limits": rl_i,
            "tokens_in": tin_i,
            "tokens_out": tout_i,
            "latencia_media_ms": round(float(lat or 0.0), 1),
            "ultimo_erro": ultimo_erro_por_prov.get(prov, ""),
        })

    por_modelo: list[dict] = []
    for prov, mod, ch, suc, fal, rl, tin, tout, lat in modelos_rows:
        por_modelo.append({
            "provedor": prov,
            "modelo": mod,
            "chamadas": int(ch or 0),
            "sucessos": int(suc or 0),
            "falhas": int(fal or 0),
            "rate_limits": int(rl or 0),
            "tokens_in": int(tin or 0),
            "tokens_out": int(tout or 0),
            "latencia_media_ms": round(float(lat or 0.0), 1),
            "ultimo_erro": ultimo_erro_por_modelo.get((prov, mod), ""),
        })

    return {
        "dias": janela_dias,
        "totais": {
            "chamadas": tot_chamadas,
            "sucessos": tot_sucessos,
            "falhas": tot_falhas,
            "rate_limits": tot_rl,
            "tokens_in": tot_in,
            "tokens_out": tot_out,
        },
        "provedores": por_provedor,
        "modelos": por_modelo,
    }
