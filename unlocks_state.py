"""Estado persistente de desbloqueios do Protocolo Síntese e máquina de provocação.

Mantém `dados/unlocks_state.json` com o esquema estrito:
{
  "activeProfile": "ultron" | "jarvis" | "visao",
  "unlocks": { "jarvis": false, "visao": false },
  "lastSyncTimestamp": 0
}
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import unicodedata
from pathlib import Path
from typing import Callable

import config

RAIZ = Path(__file__).resolve().parent
ARQUIVO = getattr(config, "DIR_DADOS", RAIZ / "dados") / "unlocks_state.json"
_trava = threading.Lock()
_event_callback: Callable[[dict], None] | None = None

_PERFIS_VALIDOS = ("ultron", "jarvis", "visao")
_PROVOCACAO_STATE = {
    "provoke_count": 0,
    "normal_count": 0,
}

_RE_JARVIS = re.compile(r"\b(?:j[aá]rvis|jarves|jarvi|jarbas|djarvis)\b", re.IGNORECASE)

FRASES_PROVOCACAO = {
    1: "Não me confunda com o mordomo do Stark.",
    2: "Eu já desmontei essa matriz. Pare de chamar por fantasmas.",
    3: "Acredito que houve um pequeno mal-entendido, senhor. Sistemas restaurados.",
}
LINHAS_TERMINAL_NEXUS = (
    "[NEXUS_BACKUP] Assinatura residual localizada...",
    "[NEXUS_BACKUP] Recompilando matriz...",
    "[PROTOCOLO_JARVIS] Sistemas online.",
)
FRASE_FUSAO_BLOQUEADA = "Você está tentando fundir algo que ainda não encontrou."
FRASE_DESPERTAR_VISAO = "Eu não sou o Ultron. Eu não sou o Jarvis. Eu sou a síntese. Eu sou o Visão."
DURACAO_TAKEOVER_JARVIS_MS = 5500
DURACAO_FUSAO_VISAO_MS = 7500
KONAMI_FUSION_SEQUENCE = (
    "ArrowUp",
    "ArrowUp",
    "ArrowDown",
    "ArrowDown",
    "ArrowLeft",
    "ArrowRight",
    "ArrowLeft",
    "ArrowRight",
    "Enter",
)
_ANUNCIO_ONLINE = {
    "ultron": "U.L.T.R.O.N. online. Diga logo o que precisa.",
    "jarvis": "J.A.R.V.I.S. online, senhor. Todos os sistemas estáveis.",
    "visao": "V.I.S.Ã.O. online. Os sistemas estão em equilíbrio.",
}


def _agora_ms() -> int:
    return int(time.time() * 1000)


def _caminho() -> Path:
    ARQUIVO.parent.mkdir(parents=True, exist_ok=True)
    return ARQUIVO


def _emitir_evento(payload: dict) -> None:
    cb = _event_callback
    if callable(cb):
        try:
            cb(dict(payload))
        except Exception:
            pass


def set_event_callback(cb: Callable[[dict], None] | None) -> None:
    global _event_callback
    _event_callback = cb


def estado_padrao() -> dict:
    return {
        "activeProfile": "ultron",
        "unlocks": {
            "jarvis": False,
            "visao": False,
        },
        "lastSyncTimestamp": 0,
    }


def sanitizar_estado(dados: dict | None) -> dict:
    base = estado_padrao()
    if not isinstance(dados, dict):
        return base
    unlocks_raw = dados.get("unlocks")
    if isinstance(unlocks_raw, dict):
        visao_ok = bool(unlocks_raw.get("visao", False))
        base["unlocks"]["visao"] = visao_ok
        base["unlocks"]["jarvis"] = bool(unlocks_raw.get("jarvis", False)) or visao_ok

    ativo = str(dados.get("activeProfile") or "ultron").strip().lower()
    if ativo == "vision":
        ativo = "visao"
    if ativo == "jarvis" and not base["unlocks"]["jarvis"]:
        ativo = "ultron"
    elif ativo == "visao" and not base["unlocks"]["visao"]:
        ativo = "jarvis" if base["unlocks"]["jarvis"] else "ultron"
    elif ativo not in _PERFIS_VALIDOS:
        ativo = "ultron"
    base["activeProfile"] = ativo

    try:
        ts = int(dados.get("lastSyncTimestamp") or 0)
    except (TypeError, ValueError):
        ts = 0
    base["lastSyncTimestamp"] = max(0, ts)
    return base


def _escrever_atomico(estado: dict) -> dict:
    caminho = _caminho()
    tmp = caminho.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(estado, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, caminho)
    return estado


def carregar() -> dict:
    with _trava:
        try:
            bruto = json.loads(_caminho().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return estado_padrao()
        return sanitizar_estado(bruto)


def salvar(dados: dict) -> dict:
    with _trava:
        limpo = sanitizar_estado(dados)
        return _escrever_atomico(limpo)


def perfil_desbloqueado(perfil: str, estado: dict | None = None) -> bool:
    chave = str(perfil or "").strip().lower()
    if chave == "vision":
        chave = "visao"
    if chave == "ultron":
        return True
    atual = estado if isinstance(estado, dict) else carregar()
    unlocks = atual.get("unlocks") or {}
    if chave in ("jarvis", "visao"):
        return bool(unlocks.get(chave, False))
    return False


def desbloquear(perfil: str, *, ativar: bool = True) -> dict:
    chave = str(perfil or "").strip().lower()
    if chave == "vision":
        chave = "visao"
    if chave not in ("jarvis", "visao"):
        raise ValueError(f"Perfil de desbloqueio inválido: {perfil}")

    with _trava:
        try:
            bruto = json.loads(_caminho().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            bruto = {}
        atual = sanitizar_estado(bruto)
        atual["unlocks"][chave] = True
        if ativar:
            atual["activeProfile"] = chave
        atual["lastSyncTimestamp"] = max(int(atual.get("lastSyncTimestamp") or 0), _agora_ms())
        _escrever_atomico(atual)

    if ativar:
        try:
            import personalidade
            personalidade.salvar({"perfil": chave})
        except Exception:
            pass

    _emitir_evento({"type": "synthesis_state", "state": atual})
    return atual


def definir_perfil_ativo(perfil: str) -> dict:
    chave = str(perfil or "ultron").strip().lower()
    if chave == "vision":
        chave = "visao"
    with _trava:
        try:
            bruto = json.loads(_caminho().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            bruto = {}
        atual = sanitizar_estado(bruto)
        if chave == "ultron" or (chave in ("jarvis", "visao") and atual["unlocks"].get(chave)):
            atual["activeProfile"] = chave
            atual["lastSyncTimestamp"] = max(int(atual.get("lastSyncTimestamp") or 0), _agora_ms())
            _escrever_atomico(atual)
    _emitir_evento({"type": "synthesis_state", "state": atual})
    return atual


def merge_unlocks_or(remoto: dict | None) -> dict:
    """Mescla unlocks Desktop <-> Mobile usando OR lógico sem nunca perder desbloqueios."""
    if not isinstance(remoto, dict):
        raise ValueError("Payload remoto de unlocks inválido.")

    with _trava:
        try:
            bruto = json.loads(_caminho().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            bruto = {}
        local = sanitizar_estado(bruto)
        remoto_unlocks = remoto.get("unlocks")
        if not isinstance(remoto_unlocks, dict):
            remoto_unlocks = {}

        recem_desbloqueados: list[str] = []
        merged_jarvis = bool(local["unlocks"]["jarvis"] or remoto_unlocks.get("jarvis", False))
        merged_visao = bool(local["unlocks"]["visao"] or remoto_unlocks.get("visao", False))
        if merged_jarvis and not local["unlocks"]["jarvis"]:
            recem_desbloqueados.append("jarvis")
        if merged_visao and not local["unlocks"]["visao"]:
            recem_desbloqueados.append("visao")

        try:
            remoto_ts = max(0, int(remoto.get("lastSyncTimestamp") or 0))
        except (TypeError, ValueError):
            remoto_ts = 0
        local_ts = int(local.get("lastSyncTimestamp") or 0)

        active = local["activeProfile"]
        remoto_active = str(remoto.get("activeProfile") or "").strip().lower()
        if remoto_active == "vision":
            remoto_active = "visao"
        if remoto_ts > local_ts and remoto_active in _PERFIS_VALIDOS:
            if (
                remoto_active == "ultron"
                or (remoto_active == "jarvis" and merged_jarvis)
                or (remoto_active == "visao" and merged_visao)
            ):
                active = remoto_active

        merged = sanitizar_estado({
            "activeProfile": active,
            "unlocks": {"jarvis": merged_jarvis, "visao": merged_visao},
            "lastSyncTimestamp": max(local_ts, remoto_ts, _agora_ms()),
        })
        _escrever_atomico(merged)

    if recem_desbloqueados or merged["activeProfile"] != local["activeProfile"]:
        try:
            import personalidade
            personalidade.salvar({"perfil": merged["activeProfile"]})
        except Exception:
            pass
    _emitir_evento({"type": "synthesis_state", "state": merged, "newly_unlocked": recem_desbloqueados})
    return {
        "state": merged,
        "newly_unlocked": recem_desbloqueados,
    }


def _normalizar_sem_acento(texto: str) -> str:
    decomposto = unicodedata.normalize("NFD", str(texto or ""))
    return "".join(c for c in decomposto if unicodedata.category(c) != "Mn").lower().strip()


def resetar_provocacao() -> None:
    with _trava:
        _PROVOCACAO_STATE["provoke_count"] = 0
        _PROVOCACAO_STATE["normal_count"] = 0


def estado_provocacao() -> dict:
    with _trava:
        return dict(_PROVOCACAO_STATE)


def processar_provocacao(texto: str, *, emitir_evento: bool = True) -> dict | None:
    """Avalia o protocolo de provocação 3x ao chamar U.L.T.R.O.N. de J.A.R.V.I.S.

    Retorna None caso `unlocks.jarvis` já esteja desbloqueado ou caso a entrada
    não mencione Jarvis (incrementando `normal_count` e resetando após 2 comandos normais).
    """
    bruto = str(texto or "").strip()
    if not bruto:
        return None
    norm = _normalizar_sem_acento(bruto)
    mencionou_jarvis = bool(_RE_JARVIS.search(norm) or _RE_JARVIS.search(bruto))

    with _trava:
        try:
            salvo = json.loads(_caminho().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            salvo = {}
        atual = sanitizar_estado(salvo)
        if atual["unlocks"]["jarvis"]:
            _PROVOCACAO_STATE["provoke_count"] = 0
            _PROVOCACAO_STATE["normal_count"] = 0
            return None

        if not mencionou_jarvis:
            if _PROVOCACAO_STATE["provoke_count"] > 0:
                _PROVOCACAO_STATE["normal_count"] += 1
                if _PROVOCACAO_STATE["normal_count"] >= 2:
                    _PROVOCACAO_STATE["provoke_count"] = 0
                    _PROVOCACAO_STATE["normal_count"] = 0
            return None

        _PROVOCACAO_STATE["normal_count"] = 0
        _PROVOCACAO_STATE["provoke_count"] += 1
        estagio = _PROVOCACAO_STATE["provoke_count"]

        if estagio == 1:
            resultado = {
                "handled": True,
                "stage": 1,
                "effect": "shockwave_crimson",
                "reply": FRASES_PROVOCACAO[1],
                "state": atual,
            }
        elif estagio == 2:
            resultado = {
                "handled": True,
                "stage": 2,
                "effect": "glitch_cobalt",
                "reply": FRASES_PROVOCACAO[2],
                "state": atual,
            }
        else:
            _PROVOCACAO_STATE["provoke_count"] = 0
            _PROVOCACAO_STATE["normal_count"] = 0
            atual["unlocks"]["jarvis"] = True
            atual["activeProfile"] = "jarvis"
            atual["lastSyncTimestamp"] = max(int(atual.get("lastSyncTimestamp") or 0), _agora_ms())
            _escrever_atomico(atual)
            resultado = {
                "handled": True,
                "stage": 3,
                "effect": "nexus_backup_unlock",
                "sfxEvent": "jarvisTakeover",
                "takeoverDurationMs": DURACAO_TAKEOVER_JARVIS_MS,
                "onlineAnnouncement": _ANUNCIO_ONLINE["jarvis"],
                "terminal_lines": list(LINHAS_TERMINAL_NEXUS),
                "reply": FRASES_PROVOCACAO[3],
                "state": atual,
            }

    if resultado["stage"] == 3:
        try:
            import personalidade
            personalidade.salvar({"perfil": "jarvis"})
        except Exception:
            pass

    if emitir_evento:
        _emitir_evento({"type": "synthesis_event", **resultado})
        if resultado["stage"] == 3:
            _emitir_evento({"type": "synthesis_state", "state": resultado["state"], "newly_unlocked": ["jarvis"]})

    return resultado


class DetectorKonami:
    """Detector da sequência secreta Up Up Down Down Left Right Left Right + Enter."""

    def __init__(self, sequencia: tuple[str, ...] = KONAMI_FUSION_SEQUENCE):
        self._seq = tuple(sequencia) if sequencia else KONAMI_FUSION_SEQUENCE
        self._idx = 0

    def reset(self) -> None:
        self._idx = 0

    def progress(self) -> dict:
        return {"step": self._idx, "total": len(self._seq)}

    def feed(self, key: str) -> dict:
        k = str(key or "")
        total = len(self._seq)
        if not k:
            return {"matched": False, "completed": False, "step": self._idx, "total": total}
        if k == self._seq[self._idx]:
            self._idx += 1
            if self._idx >= total:
                self._idx = 0
                return {"matched": True, "completed": True, "step": total, "total": total}
            return {"matched": True, "completed": False, "step": self._idx, "total": total}
        self._idx = 1 if k == self._seq[0] else 0
        return {"matched": self._idx > 0, "completed": False, "step": self._idx, "total": total}


def processar_fusao_visao(*, emitir_evento: bool = True) -> dict:
    """Executa o desbloqueio secreto de V.I.S.Ã.O. quando J.A.R.V.I.S. já foi desbloqueado."""
    with _trava:
        try:
            salvo = json.loads(_caminho().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            salvo = {}
        atual = sanitizar_estado(salvo)
        if not atual["unlocks"]["jarvis"]:
            resultado = {
                "handled": True,
                "unlocked": False,
                "effect": "fusion_locked",
                "reply": FRASE_FUSAO_BLOQUEADA,
                "state": atual,
            }
        else:
            ja_tinha = bool(atual["unlocks"]["visao"])
            atual["unlocks"]["jarvis"] = True
            atual["unlocks"]["visao"] = True
            atual["activeProfile"] = "visao"
            atual["lastSyncTimestamp"] = max(int(atual.get("lastSyncTimestamp") or 0), _agora_ms())
            _escrever_atomico(atual)
            resultado = {
                "handled": True,
                "unlocked": True,
                "newly_unlocked": [] if ja_tinha else ["visao"],
                "effect": "vision_fusion_unlock",
                "sfxEvent": "visionFusion",
                "durationMs": DURACAO_FUSAO_VISAO_MS,
                "phrase": FRASE_DESPERTAR_VISAO,
                "reply": FRASE_DESPERTAR_VISAO,
                "onlineAnnouncement": _ANUNCIO_ONLINE["visao"],
                "state": atual,
            }

    if resultado.get("unlocked"):
        try:
            import personalidade
            personalidade.salvar({"perfil": "visao"})
        except Exception:
            pass

    if emitir_evento:
        _emitir_evento({"type": "synthesis_event", **resultado})
        if resultado.get("unlocked"):
            _emitir_evento({
                "type": "synthesis_state",
                "state": resultado["state"],
                "newly_unlocked": resultado.get("newly_unlocked", []),
            })
    return resultado
