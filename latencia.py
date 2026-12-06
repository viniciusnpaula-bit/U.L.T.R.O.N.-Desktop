"""Rastreamento leve de waterfall de latência entre threads (VAD -> STT -> LLM -> Tool -> TTS)."""
from __future__ import annotations

import contextvars
import threading
import time
import uuid
from dataclasses import dataclass, field

import seguranca

_CAMPOS_TEMPO = frozenset({
    "t_fim_fala",
    "t_fim_stt",
    "t_inicio_llm",
    "t_primeiro_token",
    "t_fim_tool",
    "t_primeiro_audio",
})
_APENAS_PRIMEIRA = frozenset({"t_primeiro_token", "t_primeiro_audio"})

_ATIVO_LOCK = threading.Lock()
_TURNO_ATIVO: "TraceTurno | None" = None
_CTX_TURNO: contextvars.ContextVar["TraceTurno | None"] = contextvars.ContextVar(
    "ultron_trace_turno", default=None
)


@dataclass
class TraceTurno:
    """Armazena as marcas `time.perf_counter()` de um turno, de forma thread-safe."""

    trace_id: str = field(default_factory=lambda: uuid.uuid4().hex[:6])
    origem: str = "desconhecida"
    provedor: str = "-"
    qtd_tools: int | None = None
    t_fim_fala: float | None = None
    t_fim_stt: float | None = None
    t_inicio_llm: float | None = None
    t_primeiro_token: float | None = None
    t_fim_tool: float | None = None
    t_primeiro_audio: float | None = None
    _logado: bool = False
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False, compare=False)


def resetar() -> None:
    """Limpa o turno ativo (útil em testes unitários)."""
    global _TURNO_ATIVO
    with _ATIVO_LOCK:
        _TURNO_ATIVO = None
    _CTX_TURNO.set(None)


def iniciar_turno(origem: str = "voz") -> TraceTurno:
    """Inicia um novo turno de medição e o registra globalmente para outras threads."""
    global _TURNO_ATIVO
    turno = TraceTurno(origem=str(origem or "voz"))
    with _ATIVO_LOCK:
        _TURNO_ATIVO = turno
    _CTX_TURNO.set(turno)
    return turno


def atual() -> TraceTurno | None:
    """Retorna o turno ativo no momento (prioriza slot cross-thread se ainda não logado)."""
    with _ATIVO_LOCK:
        if _TURNO_ATIVO is not None and not _TURNO_ATIVO._logado:
            return _TURNO_ATIVO
    ctx = _CTX_TURNO.get()
    if ctx is not None and not ctx._logado:
        return ctx
    return None


def garantir_turno(origem: str = "desktop") -> TraceTurno:
    """Retorna o turno ativo aberto ou cria um novo sob demanda."""
    global _TURNO_ATIVO
    with _ATIVO_LOCK:
        if _TURNO_ATIVO is not None and not _TURNO_ATIVO._logado:
            return _TURNO_ATIVO
        ctx = _CTX_TURNO.get()
        if ctx is not None and not ctx._logado:
            _TURNO_ATIVO = ctx
            return ctx
        turno = TraceTurno(origem=str(origem or "desktop"))
        _TURNO_ATIVO = turno
    _CTX_TURNO.set(turno)
    return turno


def marcar(
    campo: str,
    ts: float | None = None,
    *,
    turno: TraceTurno | None = None,
    origem: str | None = None,
    provedor: str | None = None,
    qtd_tools: int | None = None,
) -> TraceTurno:
    """Registra uma marca de `time.perf_counter()` e metadados opcionais no turno ativo."""
    alvo = turno or garantir_turno(origem or "desktop")
    instante = float(time.perf_counter() if ts is None else ts)
    with alvo._lock:
        if campo in _CAMPOS_TEMPO:
            if campo not in _APENAS_PRIMEIRA or getattr(alvo, campo) is None:
                setattr(alvo, campo, instante)
        if origem:
            alvo.origem = str(origem)
        if provedor:
            alvo.provedor = str(provedor)
        if qtd_tools is not None:
            alvo.qtd_tools = int(qtd_tools)
    return alvo


def _delta_ms(fim: float | None, inicio: float | None) -> str:
    if fim is None or inicio is None:
        return "-"
    ms = max(0.0, (fim - inicio) * 1000.0)
    return f"{round(ms)}ms"


def resumo(turno: TraceTurno | None = None) -> str:
    """Formata 1 linha resumida com todos os deltas em ms do waterfall."""
    alvo = turno or atual()
    if alvo is None:
        return ""
    with alvo._lock:
        ancora_prep = alvo.t_fim_stt if alvo.t_fim_stt is not None else alvo.t_fim_fala
        ancora_tool = alvo.t_primeiro_token if alvo.t_primeiro_token is not None else alvo.t_inicio_llm
        ancora_tts = (
            alvo.t_fim_tool
            if alvo.t_fim_tool is not None
            else (alvo.t_primeiro_token if alvo.t_primeiro_token is not None else alvo.t_inicio_llm)
        )
        inicio_total = (
            alvo.t_fim_fala
            if alvo.t_fim_fala is not None
            else (alvo.t_fim_stt if alvo.t_fim_stt is not None else alvo.t_inicio_llm)
        )
        tools_str = "-" if alvo.qtd_tools is None else str(alvo.qtd_tools)
        return (
            f"[LATENCIA] id={alvo.trace_id} origem={alvo.origem} "
            f"provedor={alvo.provedor} tools={tools_str} "
            f"stt={_delta_ms(alvo.t_fim_stt, alvo.t_fim_fala)} "
            f"prep={_delta_ms(alvo.t_inicio_llm, ancora_prep)} "
            f"ttft={_delta_ms(alvo.t_primeiro_token, alvo.t_inicio_llm)} "
            f"tool={_delta_ms(alvo.t_fim_tool, ancora_tool)} "
            f"tts1={_delta_ms(alvo.t_primeiro_audio, ancora_tts)} "
            f"total_audio={_delta_ms(alvo.t_primeiro_audio, inicio_total)}"
        )


def finalizar_e_logar(turno: TraceTurno | None = None, logger=None) -> str | None:
    """Emite a linha `[LATENCIA]` uma única vez para o turno e limpa o slot ativo."""
    global _TURNO_ATIVO
    alvo = turno or atual()
    if alvo is None:
        return None
    with alvo._lock:
        if alvo._logado:
            return None
        alvo._logado = True
    linha = resumo(alvo)
    with _ATIVO_LOCK:
        if _TURNO_ATIVO is alvo:
            _TURNO_ATIVO = None
    if _CTX_TURNO.get() is alvo:
        _CTX_TURNO.set(None)
    destino = logger or getattr(seguranca, "log", None)
    if destino is not None and linha:
        try:
            destino.info(linha)
        except Exception:
            pass
    return linha
