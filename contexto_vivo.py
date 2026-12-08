"""Contexto situacional vivo: horário do dia, duração de sessão, mídia atual e carga do PC.

Gera um bloco compacto para o prompt com no máximo 1 micro-observação natural por turno
(com cooldown por gatilho) respeitando rigorosamente o tom do perfil ativo (ULTRON/JARVIS/VISÃO).
"""
from __future__ import annotations

import datetime
import threading

_lock = threading.Lock()
_inicio_sessao_ts: float | None = None
_ultima_interacao_ts: float | None = None
_ultima_dica_ts: float | None = None
_cooldowns: dict[str, float] = {}
_MIN_INTERVALO_DICA_S = 15 * 60.0

_DIAS_PT = (
    "segunda-feira",
    "terça-feira",
    "quarta-feira",
    "quinta-feira",
    "sexta-feira",
    "sábado",
    "domingo",
)

_COOLDOWNS_S: dict[str, float] = {
    "madrugada": 75 * 60.0,
    "amanhecer": 180 * 60.0,
    "retorno_longo": 180 * 60.0,
    "sessao_longa": 120 * 60.0,
    "carga_sistema": 30 * 60.0,
    "fim_de_semana": 240 * 60.0,
}

_TOM_PERFIL: dict[str, dict[str, str]] = {
    "ultron": {
        "madrugada": (
            "São {hora_fmt}. Pode soltar um comentário curto e seco (sem usar 'senhor') "
            "notando que já é tarde e sugerindo concluir logo ou descansar."
        ),
        "amanhecer": (
            "São {hora_fmt} da manhã. Um reconhecimento seco de quem acordou cedo é suficiente, sem sermão."
        ),
        "retorno_longo": (
            "Faz {gap_h}h desde a última interação; retome com naturalidade e objetividade."
        ),
        "sessao_longa": (
            "A sessão já passa de {sessao_min} minutos contínuos; se couber na resposta, lembre de fazer uma pausa curta sem soar formal."
        ),
        "carga_sistema": (
            "Alerta situacional discreto: {motivo_carga}. Avise de forma direta e ofereça verificar/fechar o que está pesando."
        ),
        "fim_de_semana": (
            "É {dia_semana} ({periodo}); mantenha o tom afiado e pragmático sem rigidez de expediente."
        ),
    },
    "jarvis": {
        "madrugada": (
            "São {hora_fmt}. Se soar natural ao contexto da fala, faça uma observação breve e elegante "
            "como 'Já não está um pouco tarde, senhor?' sem interromper o que foi pedido."
        ),
        "amanhecer": (
            "São {hora_fmt} da manhã. Cumprimente de forma sutil e polida quem começou cedo, senhor."
        ),
        "retorno_longo": (
            "Faz {gap_h}h desde o último comando; acolha a retomada com discrição e presteza, senhor."
        ),
        "sessao_longa": (
            "O senhor está em atividade contínua há {sessao_min} minutos; sugira brevemente água ou uma pausa se fizer sentido."
        ),
        "carga_sistema": (
            "Nota técnica para mencionar com elegância se oportuno: {motivo_carga}; pergunte se deseja identificar o processo responsável."
        ),
        "fim_de_semana": (
            "Hoje é {dia_semana}; ajuste a cordialidade para um ritmo mais leve de fim de semana."
        ),
    },
    "visao": {
        "madrugada": (
            "São {hora_fmt}. Se apropriado ao diálogo, observe com serenidade que o horário está avançado "
            "e que o descanso preserva a clareza de raciocínio."
        ),
        "amanhecer": (
            "São {hora_fmt}. Reconheça a calma do início da manhã de maneira ponderada."
        ),
        "retorno_longo": (
            "Houve um intervalo de {gap_h}h desde a última conversa; retome com equilíbrio e foco."
        ),
        "sessao_longa": (
            "Esta sessão já soma cerca de {sessao_min} minutos; uma pausa breve pode ajudar a manter o foco estável."
        ),
        "carga_sistema": (
            "Observação objetiva do sistema: {motivo_carga}. Ofereça diagnosticar ou aliviar a carga se o usuário quiser."
        ),
        "fim_de_semana": (
            "É {dia_semana}; adote um ritmo analítico tranquilo."
        ),
    },
}


def resetar_estado() -> None:
    """Limpa o histórico situacional da sessão (útil em testes unitários)."""
    global _inicio_sessao_ts, _ultima_interacao_ts, _ultima_dica_ts
    with _lock:
        _inicio_sessao_ts = None
        _ultima_interacao_ts = None
        _ultima_dica_ts = None
        _cooldowns.clear()


def faixa_horaria(hora: int) -> str:
    """Classifica a hora local (0..23) em um rótulo situacional legível."""
    h = int(hora) % 24
    if h <= 4:
        return "madrugada_tardia"
    if h <= 7:
        return "amanhecer"
    if h <= 11:
        return "manha"
    if h <= 13:
        return "almoco"
    if h <= 17:
        return "tarde"
    if h <= 22:
        return "noite"
    return "fim_de_noite"


def registrar_interacao(agora: datetime.datetime | None = None) -> tuple[float | None, float]:
    """Atualiza início de sessão e último contato; devolve (gap_s_anterior, duracao_sessao_s)."""
    global _inicio_sessao_ts, _ultima_interacao_ts
    dt = agora or datetime.datetime.now()
    ts = dt.timestamp()
    with _lock:
        if _inicio_sessao_ts is None:
            _inicio_sessao_ts = ts
        gap = (ts - _ultima_interacao_ts) if _ultima_interacao_ts is not None else None
        if gap is not None and gap >= 4 * 3600:
            _inicio_sessao_ts = ts
        _ultima_interacao_ts = ts
        duracao = max(0.0, ts - _inicio_sessao_ts)
        return gap, duracao


def _pode_disparar(chave: str, ts: float, *, urgente: bool = False) -> bool:
    global _ultima_dica_ts
    cd = _COOLDOWNS_S.get(chave, 3600.0)
    with _lock:
        if not urgente and _ultima_dica_ts is not None and (ts - _ultima_dica_ts) < _MIN_INTERVALO_DICA_S:
            return False
        ultimo = _cooldowns.get(chave)
        if ultimo is not None and (ts - ultimo) < cd:
            return False
        _cooldowns[chave] = ts
        _ultima_dica_ts = ts
        return True


def _motivo_carga(ram_percent: float | None, cpu_percent: float | None) -> str:
    partes = []
    if ram_percent is not None and ram_percent >= 88:
        partes.append(f"RAM em {int(round(ram_percent))}%")
    if cpu_percent is not None and cpu_percent >= 88:
        partes.append(f"CPU em {int(round(cpu_percent))}%")
    return " e ".join(partes)


def bloco_prompt(
    *,
    perfil_id: str | None = None,
    agora: datetime.datetime | None = None,
    ram_percent: float | None = None,
    cpu_percent: float | None = None,
    midia: dict | None = None,
) -> str:
    """Constrói bloco curto `[CONTEXTO SITUACIONAL]` para injeção no `_contexto()`."""
    dt = agora or datetime.datetime.now()
    ts = dt.timestamp()
    gap_s, sessao_s = registrar_interacao(dt)

    pid = str(perfil_id or "ultron").strip().lower()
    if pid not in _TOM_PERFIL:
        pid = "ultron"

    periodo = faixa_horaria(dt.hour)
    dia_semana = _DIAS_PT[dt.weekday()]
    sessao_min = int(round(sessao_s / 60.0))
    eh_fds = dt.weekday() >= 5 or (dt.weekday() == 4 and dt.hour >= 19)

    linhas = [
        f"Momento local: {dia_semana}, {dt:%H:%M} ({periodo.replace('_', ' ')}). "
        f"Sessão ativa há {sessao_min} min."
    ]
    if isinstance(midia, dict) and midia.get("title"):
        titulo = str(midia.get("title") or "").strip()[:80]
        artista = str(midia.get("artist") or "").strip()[:60]
        estado = "tocando" if midia.get("playing") else "pausada"
        faixa_txt = f"{titulo} — {artista}" if artista else titulo
        linhas.append(f"Mídia no PC ({estado}): {faixa_txt}.")

    # Escolhe no máximo 1 micro-interação natural por turno com cooldown respeitado.
    dica_key = None
    motivo_carga = _motivo_carga(ram_percent, cpu_percent)
    if motivo_carga and _pode_disparar("carga_sistema", ts, urgente=True):
        dica_key = "carga_sistema"
    elif (dt.hour < 5 or (dt.hour == 23 and dt.minute >= 30)) and _pode_disparar("madrugada", ts):
        dica_key = "madrugada"
    elif (dt.hour == 5 or dt.hour == 6 or (dt.hour == 7 and dt.minute <= 15)) and _pode_disparar("amanhecer", ts):
        dica_key = "amanhecer"
    elif gap_s is not None and gap_s >= 4 * 3600 and _pode_disparar("retorno_longo", ts):
        dica_key = "retorno_longo"
    elif sessao_min >= 150 and _pode_disparar("sessao_longa", ts):
        dica_key = "sessao_longa"
    elif eh_fds and _pode_disparar("fim_de_semana", ts):
        dica_key = "fim_de_semana"

    if dica_key:
        template = _TOM_PERFIL[pid][dica_key]
        gap_h = max(1, int(round((gap_s or 0) / 3600.0)))
        linhas.append(
            "Micro-interação sugerida (opcional, só use se encaixar naturalmente na resposta e sem forçar): "
            + template.format(
                hora_fmt=dt.strftime("%H:%M"),
                gap_h=gap_h,
                sessao_min=max(1, sessao_min),
                motivo_carga=motivo_carga,
                dia_semana=dia_semana,
                periodo=periodo.replace("_", " "),
            )
        )

    return "\n[CONTEXTO SITUACIONAL]\n" + "\n".join(linhas)
