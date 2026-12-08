"""Segurança do Ultron: níveis de risco, allowlist, autorizador central, confirmações e logs de segurança.

Fluxo (ferramentas.executar é o único portão):
  ferramenta -> classificação (risco + operação + alvo) -> autorizar() -> ALLOW | CONFIRM | DENY -> log -> execução
"""
import base64
from contextlib import contextmanager
import contextvars
import copy
import ctypes
import hashlib
import hmac
import json
import logging
from logging.handlers import RotatingFileHandler
import os
import re
import secrets
import subprocess
import threading
import time
from typing import Callable, Iterator, Literal
import unicodedata
import uuid
from dataclasses import dataclass
from pathlib import Path

import config
import sessao
from config import BASE

# ====================== LOGS (com redação de segredos) ======================
# Preenchido por cofre.aplicar_na_config(): chaves guardadas cifradas também são mascaradas
SEGREDOS_COFRE = ()
# Preenchido por mobile_pairing.registrar_redacao(): segredos HMAC de pareamento Mobile
SEGREDOS_MOBILE = ()

_SEGREDOS = re.compile(r"(?:gsk_|AIza|sk-|ghp_|xox[bap]-)[A-Za-z0-9_\-]{8,}|\b\d{8,10}:[A-Za-z0-9_\-]{30,}\b")


def redigir(texto):
    """Troca por *** qualquer chave de API, token ou PIN que apareça em um texto."""
    t = str(texto)
    for s in (*config.CHAVES.values(), config.TELEGRAM_TOKEN, config.PIN,
              getattr(config, "PIN_HASH", ""), *SEGREDOS_COFRE, *SEGREDOS_MOBILE):
        if s and len(s) >= 4:
            t = t.replace(s, "***")
    return _SEGREDOS.sub("***", t)


class _Redator(logging.Filter):
    def filter(self, record):
        try:
            record.msg = redigir(record.getMessage())
            record.args = ()
        except Exception:
            pass
        return True


# Rotação: 5 MB por arquivo, 3 backups (ultron.log.1..3, seguranca.log.1..3).
_ROTACAO = {"maxBytes": 5 * 1024 * 1024, "backupCount": 3, "encoding": "utf-8"}

_dir_logs = getattr(config, "DIR_LOGS", BASE / "logs")
try:
    _dir_logs.mkdir(parents=True, exist_ok=True)
except OSError:
    pass

_h_ultron = RotatingFileHandler(str(_dir_logs / "ultron.log"), **_ROTACAO)
_h_ultron.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(message)s"))
_h_ultron.addFilter(_Redator())
logging.basicConfig(level=logging.INFO, handlers=[_h_ultron])
if not any(isinstance(h, RotatingFileHandler) for h in logging.root.handlers):
    logging.root.addHandler(_h_ultron)
for _h in logging.root.handlers:
    _h.addFilter(_Redator())
log = logging.getLogger("ultron")

_log_seg = logging.getLogger("ultron.seguranca")
_log_seg.setLevel(logging.INFO)
_hseg = RotatingFileHandler(str(_dir_logs / "seguranca.log"), **_ROTACAO)
_hseg.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
_hseg.addFilter(_Redator())
_log_seg.addHandler(_hseg)

_SENSIVEIS = re.compile(r"(key|token|senha|password|pin|secret|segredo)", re.I)
_SO_TAMANHO = {"texto", "text", "conteudo", "destino", "target", "number", "consulta", "busca", "url", "caminho", "nome", "cidade", "tema", "pergunta", "comando", "fato", "trecho", "origem", "valor", "campo"}  # conteúdo livre: só registra o tamanho


def sanitizar_args(args):
    saida = {}
    for k, v in (args or {}).items():
        if _SENSIVEIS.search(str(k)):
            saida[k] = "***"
        elif k in _SO_TAMANHO:
            saida[k] = f"<{len(str(v))} caracteres>"
        else:
            saida[k] = redigir(str(v))[:120]
    return saida


def _sanitizar_usuario_log(usuario) -> str:
    limpo = re.sub(r"[\r\n\t\x00-\x1f\x7f]+", " ", str(usuario or "")).strip()
    return redigir(limpo)[:64] or "local"


def log_seg(origem, acao, risco, decisao, motivo, args=None, resultado=None, usuario=None):
    user_label = _sanitizar_usuario_log(usuario) if usuario else (
        config.TELEGRAM_USER_ID if origem == "telegram" else "local"
    )
    partes = [f"[SECURITY] origem={origem}", f"usuario={user_label}", f"action={acao}", f"risk={risco}",
              f"decision={decisao}", f"reason={motivo}"]
    if args is not None:
        partes.append("args=" + json.dumps(sanitizar_args(args), ensure_ascii=False))
    if resultado:
        partes.append(f"result={resultado}")
    _log_seg.info(" ".join(partes))


_RASTREIO_ORIGENS = {"voz", "voz_live", "desktop", "telegram", "mobile", "terminal", "chat", "hud", "subagente", "heartbeat", "desconhecida"}
_RASTREIO_EVENTOS = {"intent_selected", "tool_selected", "tool_finished", "step_started", "step_finished"}
_RASTREIO_ACOES = {
    "rocket", "modo_jogo", "minimizar", "hora", "spotify", "conversa",
    "clima", "noticias", "pesquisar_web", "youtube", "abrir_site", "fechar_aplicativo",
    "abrir_programa", "listar_jogos", "minimizar_janelas", "listar_pasta", "ler_arquivo",
    "criar_arquivo", "criar_pasta", "mover_arquivo", "procurar_arquivo", "apagar_arquivo",
    "digitar_texto", "pressionar_tecla", "clicar", "ver_tela", "ajustar_volume",
    "controlar_midia", "info_sistema", "bloquear_tela", "executar_comando", "desligar_pc",
    "reiniciar_pc", "cancelar_desligamento", "lembrar_fato", "esquecer_fato",
    "criar_lembrete", "listar_lembretes", "desfazer",
    "celular_status", "celular_consultar", "celular_controlar", "celular_acao_sensivel",
    "spotify_adicionar_playlist", "spotify_listar_playlists",
    "delegar_tarefa", "listar_tarefas", "consultar_tarefa", "cancelar_tarefa",
    "verificar_protecao_termica",
    "preparar_worktree_dev", "obsidian_okf_status", "resumo_telemetria_ia", "create_mini_app",
}
_RASTREIO_ETAPAS = {"-", "intent", "tool_call", "rocket_league", "spotify", "minimizar_janelas", "desfazer"}
_RASTREIO_ESTADOS = {"selected", "started", "success", "failure", "denied", "cancelled", "returned"}


def log_rastreamento(origem, evento, acao, etapa="", estado=""):
    """Registra somente rótulos internos permitidos; nunca recebe ou guarda a fala do usuário."""
    def validar(valor, permitidos):
        if valor == "" and "-" in permitidos:
            return "-"
        return valor if isinstance(valor, str) and valor in permitidos else "omitido"

    log.info("[TRACE] origem=%s evento=%s acao=%s etapa=%s estado=%s",
             validar(origem, _RASTREIO_ORIGENS), validar(evento, _RASTREIO_EVENTOS),
             validar(acao, _RASTREIO_ACOES), validar(etapa, _RASTREIO_ETAPAS),
             validar(estado, _RASTREIO_ESTADOS))


# ====================== PARADA DE EMERGÊNCIA ======================
parada = threading.Event()   # ligado = tudo deve parar
ganchos_parada = []          # funções chamadas na parada (ex: calar a voz)

FRASES_PARADA = {"para", "parar", "pare", "parar tudo", "para tudo", "pare tudo",
                 "cala a boca", "cancela tudo", "cancelar tudo", "chega"}


def normalizar(texto):
    t = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def eh_parada(texto):
    n = re.sub(r"[^\w\s]", "", normalizar(texto)).replace("ultron", "").strip()
    return n in FRASES_PARADA


def parar_tudo():
    parada.set()
    for g in ganchos_parada:
        try:
            g()
        except Exception:
            pass
    try:
        subprocess.run(["shutdown", "/a"], capture_output=True)  # cancela desligamento agendado
    except Exception:
        pass
    log_seg("local", "parar_tudo", "-", "ALLOW", "emergency_stop")


# ====================== NÍVEIS DE RISCO E CLASSIFICAÇÃO ======================
BAIXO, MEDIO, ALTO, CRITICO = "BAIXO", "MEDIO", "ALTO", "CRITICO"
ALLOW, DENY, CONFIRM = "ALLOW", "DENY", "CONFIRM"

# ====================== SESSÃO LOCAL (Desktop) ======================
# Ações que nunca ganham o atalho do desbloqueio: continuam consultando.
IRREVERSIVEIS = frozenset({
    "executar_comando", "rodar_codigo", "desligar_pc", "reiniciar_pc",
    "apagar_arquivo", "enviar_formulario", "celular_acao_sensivel",
    "corrigir_permissoes_pasta", "limpar_disco", "limpar_duplicados",
    "extrair_e_limpar_instalador", "arquivar_projetos_antigos",
    "ejetar_usb_ocioso", "encerrar_apps_travados",
    "gerenciar_inicializacao_sistema", "create_mini_app",
    "registrar_programa",
})
# ALTO e reversíveis, mas capturam imagem, áudio/visão ou tomam o ponteiro: confirmam sempre.
SEMPRE_CONFIRMAR = frozenset({
    "ver_tela", "webcam_foto", "controlar_mouse_com_gesto",
    "detectar_objetos", "detectar_gestos_mao",
})
# Só canais que existem de verdade ganham o atalho; telegram/fluxo/teste ficam fora.
ORIGENS_LOCAIS = frozenset({"desktop", "voz", "voz_live", "terminal"})
ORIGENS_ADMIN = frozenset({"desktop", "voz", "terminal", "bloco1", "bloco2", "agendado", "fluxo"})


def _checar_admin() -> bool:
    if os.name == "nt":
        try:
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            return False
    return False


def eh_admin() -> bool:
    """Retorna True se o processo do Ultron foi iniciado como Administrador no Windows (apenas informativo)."""
    return _checar_admin()


def modo_admin_ativo(origem: str = "desktop") -> bool:
    """Desativado por política P0.3: elevação administrativa nunca dispensa confirmação ou PIN."""
    _ = origem
    return False


@dataclass
class Classificacao:
    risco: str
    operacao: str = ""          # ex.: "arquivo.criar" (é o que a allowlist autoriza)
    na_allowlist: bool = True   # o alvo (pasta, programa...) está autorizado?
    negar: str = ""             # se preenchido: DENY imediato com este motivo
    resumo: str = ""            # frase humana para a pergunta de confirmação


# ====================== PERMISSÕES / ALLOWLIST ======================
ARQUIVO_PERMISSOES = BASE / "permissoes.json"

_PADRAO = {
    "confirmacao": {"baixo": False, "medio": "fora_da_allowlist", "alto": True, "critico": True},
    "timeouts": {"confirmacao_voz": 6, "confirmacao_teclado": 20, "confirmacao_telegram": 60},
    "allowlist": {
        "programas": {},
        "aceitar_apps_instalados": True,
        "diretorios": [],
        "operacoes": [
            "arquivo.criar", "pasta.criar", "arquivo.mover", "arquivo.compactar",
            "site.criar", "skill.criar", "skill.descartar",
            "mobile.power_plan", "mobile.kill_frozen", "mobile.backup",
            "mobile.clean_disk.temp", "mobile.clean_disk.cache",
            "mobile.eject_usb", "mobile.create_mini_app",
            "shelf.analyze", "shelf.obsidian", "shelf.mobile",
            "sistema.keep_awake", "bloco1.config", "bloco2.config",
            "mobile.md_sync.escrever", "memoria.fato.alterar",
            "onboarding.provider.setup", "onboarding.pin.setup",
            "conversa.limpar", "mobile.island.push", "microphone.select",
        ],
        "teclas_seguras": ["playpause", "nexttrack", "prevtrack", "volumemute", "volumeup", "volumedown",
                           "up", "down", "left", "right", "pageup", "pagedown", "home", "end", "esc"],
        "comandos": ["ipconfig", "ping", "tasklist", "systeminfo", "whoami", "hostname",
                     "nslookup", "tracert", "netstat", "where"],
    },
    "criticas": {"permitir_shell_arbitrario": False},
}


def _fundir(base, extra):
    for k, v in extra.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _fundir(base[k], v)
        else:
            base[k] = v


def permissoes():
    """Lê o permissoes.json a cada chamada (você pode editar com o Ultron ligado). Aceita o formato antigo."""
    try:
        dados = json.loads(ARQUIVO_PERMISSOES.read_text(encoding="utf-8"))
    except Exception as e:
        log.warning(f"permissoes.json ilegível ({e}); usando padrões restritivos")
        dados = {}
    cfg = copy.deepcopy(_PADRAO)
    al = cfg["allowlist"]
    if "programas" in dados:                      # formato antigo
        al["programas"] = dados["programas"]
    if "pastas" in dados:
        al["diretorios"] = dados["pastas"]
    if dados.get("input_livre"):
        al["operacoes"] = al["operacoes"] + ["input.digitar", "input.tecla", "input.clicar"]
    _fundir(cfg, {k: v for k, v in dados.items() if k in ("confirmacao", "timeouts", "allowlist", "criticas")})
    # pisos de segurança: o arquivo NÃO consegue afrouxar estes três
    cfg["confirmacao"].update(baixo=False, alto=True, critico=True)
    return cfg


def allowlist(chave, padrao=None):
    return permissoes()["allowlist"].get(chave, padrao)


def timeout(nome):
    return permissoes()["timeouts"].get(nome, 60)


def permitir_shell_arbitrario():
    return bool(permissoes()["criticas"].get("permitir_shell_arbitrario", False))


# ====================== POLÍTICA RUNTIME E CONTEXTO INTERNO ======================
class AcaoNegadaError(PermissionError):
    """Erro estruturado quando a política central bloqueia ou cancela uma ação."""

    def __init__(self, motivo: str, mensagem: str = "") -> None:
        self.motivo = str(motivo or "action_denied")
        super().__init__(mensagem or f"Ação negada pela política de segurança ({self.motivo}).")


_PROCESS_CAPABILITY_SEAL: bytes = secrets.token_bytes(16)
_RISCO_ORDEM: dict[str, int] = {BAIXO: 0, MEDIO: 1, ALTO: 2, CRITICO: 3}


@dataclass(frozen=True, slots=True)
class AuthContext:
    kind: Literal["derived", "system"]
    root_action: str
    root_risk: str
    allowed_derived: frozenset[str]
    session_epoch: str
    origem: str
    _seal: bytes


_AUTH_CTX: contextvars.ContextVar[AuthContext | None] = contextvars.ContextVar("ultron_auth_ctx", default=None)

_ROTINAS_SISTEMA: dict[str, frozenset[str]] = {
    "desktop_startup": frozenset({"sistema.lifecycle.iniciar"}),
    "graceful_shutdown": frozenset({"sistema.lifecycle.encerrar", "sistema.keep_awake.liberar"}),
    "monitoring_readonly": frozenset(),
}

_RUNTIME_FIXAS: dict[str, tuple[str, str, bool, str]] = {
    # ALTO (confirmação obrigatória)
    "sistema.autostart": (ALTO, "sistema.autostart", False, "alterar a inicialização automática com o Windows"),
    "cofre.guardar": (ALTO, "cofre.guardar", False, "salvar credencial no cofre"),
    "cofre.remover": (ALTO, "cofre.remover", False, "remover credencial do cofre"),
    "skill.aprovar": (ALTO, "skill.aprovar", False, "aprovar skill pendente"),
    "sistema.update.preparar": (ALTO, "sistema.update.preparar", False, "baixar e preparar atualização do ULTRON"),
    "mobile.pairing.rotacionar": (ALTO, "mobile.pairing.rotacionar", False, "criar ou rotacionar pareamento do ULTRON Mobile"),
    "mobile.pairing.revogar": (ALTO, "mobile.pairing.revogar", False, "revogar pareamento do ULTRON Mobile"),
    "mobile.firewall": (ALTO, "mobile.firewall", False, "configurar regra de firewall para o ULTRON Mobile"),
    # CRITICO (confirmação + PIN obrigatório)
    "sistema.update.executar": (CRITICO, "sistema.update.executar", False, "executar atualização preparada e reiniciar o ULTRON"),
    "sistema.update.rollback": (CRITICO, "sistema.update.rollback", False, "restaurar backup anterior do ULTRON"),
    "cofre.alterar_pin": (CRITICO, "cofre.alterar_pin", False, "alterar o PIN de segurança"),
    # MEDIO na allowlist
    "skill.descartar": (MEDIO, "skill.descartar", True, "descartar skill pendente"),
    "sistema.keep_awake": (MEDIO, "sistema.keep_awake", True, "alterar modo manter tela ativa"),
    "bloco1.config": (MEDIO, "bloco1.config", True, "atualizar configuração do Bloco 1"),
    "bloco2.config": (MEDIO, "bloco2.config", True, "atualizar configuração do Bloco 2"),
    "memoria.fato.alterar": (MEDIO, "memoria.fato.alterar", True, "alterar ou remover fato salvo na memória"),
    "conversa.limpar": (MEDIO, "conversa.limpar", True, "limpar histórico da conversa atual"),
    "mobile.island.push": (MEDIO, "mobile.island.push", True, "enviar notificação à ilha do dispositivo móvel"),
    "microphone.select": (MEDIO, "microphone.select", True, "selecionar dispositivo de microfone"),
    # BAIXO na allowlist
    "audio.mixer": (BAIXO, "audio.mixer", True, "ajustar volume ou mudo de aplicativo"),
    "tarefa.cancelar": (BAIXO, "tarefa.cancelar", True, "cancelar tarefa em andamento"),
    "tarefa.recusar": (BAIXO, "tarefa.recusar", True, "recusar tarefa pendente"),
    "onboarding.complete": (BAIXO, "onboarding.complete", True, "concluir assistente de configuração inicial"),
    "onboarding.reopen": (BAIXO, "onboarding.reopen", True, "reabrir assistente de configuração"),
    "onboarding.test_ai": (BAIXO, "onboarding.test_ai", True, "testar conectividade do provedor de IA"),
    "cofre.testar": (BAIXO, "cofre.testar", True, "testar credencial do cofre"),
    "agenda.criar": (BAIXO, "agenda.criar", True, "criar evento na agenda"),
    "agenda.cancelar": (BAIXO, "agenda.cancelar", True, "cancelar evento da agenda"),
    "lembrete.cancelar": (BAIXO, "lembrete.cancelar", True, "cancelar lembrete"),
    "voz.config": (BAIXO, "voz.config", True, "atualizar configurações de voz"),
    "voz.restaurar": (BAIXO, "voz.restaurar", True, "restaurar configurações padrão de voz"),
    "voz.testar": (BAIXO, "voz.testar", True, "testar síntese de voz"),
    "microphone.test": (BAIXO, "microphone.test", True, "testar captura do microfone"),
    "microphone.pause": (BAIXO, "microphone.pause", True, "pausar ou retomar captura do microfone"),
    "personalidade.config": (BAIXO, "personalidade.config", True, "atualizar configurações de personalidade"),
    "personalidade.restaurar": (BAIXO, "personalidade.restaurar", True, "restaurar personalidade padrão"),
    "synthesis.config": (BAIXO, "synthesis.config", True, "atualizar estado de síntese de perfis"),
    "synthesis.provoke": (BAIXO, "synthesis.provoke", True, "processar interação de síntese de perfil"),
    "palco.fechar": (BAIXO, "palco.fechar", True, "fechar palco ativo"),
    "island.visibility": (BAIXO, "island.visibility", True, "atualizar visibilidade da Ilha Dinâmica"),
    "mobile.telemetry": (BAIXO, "mobile.telemetry", True, "gerenciar assinatura de telemetria Mobile"),
    "sistema.lifecycle.iniciar": (BAIXO, "sistema.lifecycle.iniciar", True, "iniciar componentes do ciclo de vida"),
    "sistema.lifecycle.encerrar": (BAIXO, "sistema.lifecycle.encerrar", True, "encerrar componentes do ciclo de vida"),
    "sistema.keep_awake.liberar": (BAIXO, "sistema.keep_awake.liberar", True, "liberar modo manter tela ativa no encerramento"),
}


def classificar_acao_runtime(acao: str, contexto: dict | None = None) -> Classificacao:
    """Classifica ações do DesktopRuntime de forma fail-closed usando seguranca.Classificacao."""
    if not isinstance(acao, str):
        return Classificacao(ALTO, operacao="desconhecida.vazia", na_allowlist=False, negar="unknown_runtime_action", resumo="")
    nome = acao.strip()
    if not nome:
        return Classificacao(ALTO, operacao="desconhecida.vazia", na_allowlist=False, negar="unknown_runtime_action", resumo="")
    ctx = contexto if isinstance(contexto, dict) else {}

    if nome == "tarefa.aprovar":
        if bool(ctx.get("aprovada", True)):
            return Classificacao(ALTO, "tarefa.aprovar", False, resumo="aprovar execução de tarefa em andamento")
        return Classificacao(BAIXO, "tarefa.recusar", True, resumo="recusar tarefa pendente")

    if nome == "onboarding.provider":
        tem_chave = bool(ctx.get("tem_chave", False))
        contexto_setup = bool(ctx.get("contexto_setup", False))
        if not tem_chave:
            return Classificacao(BAIXO, "onboarding.provider.primary", True, resumo="alterar provedor de IA primário")
        if contexto_setup:
            return Classificacao(MEDIO, "onboarding.provider.setup", True, resumo="salvar chave inicial de IA no cofre")
        return Classificacao(ALTO, "cofre.guardar", False, resumo="salvar chave de IA no cofre")

    if nome == "onboarding.pin":
        ja_configurado = bool(ctx.get("pin_configurado", False))
        contexto_setup = bool(ctx.get("contexto_setup", False))
        if ja_configurado:
            return Classificacao(CRITICO, "cofre.alterar_pin", False, resumo="alterar o PIN de segurança")
        if contexto_setup:
            return Classificacao(MEDIO, "onboarding.pin.setup", True, resumo="definir PIN inicial de segurança")
        return Classificacao(ALTO, "cofre.definir_pin", False, resumo="definir PIN de segurança")

    if nome == "mobile.md_sync":
        op = str(ctx.get("op") or "").strip().lower()
        if op == "push":
            return Classificacao(MEDIO, "mobile.md_sync.escrever", True, resumo="sincronizar escrita de nota Markdown do Mobile")
        return Classificacao(BAIXO, "mobile.md_sync.ler", True, resumo="consultar sincronização Markdown do Mobile")

    fixa = _RUNTIME_FIXAS.get(nome)
    if fixa is not None:
        risco, operacao, na_allowlist, resumo = fixa
        return Classificacao(risco, operacao, na_allowlist, resumo=resumo)

    return Classificacao(ALTO, operacao=f"desconhecida.{nome}", na_allowlist=False, negar="unknown_runtime_action", resumo="")


# ====================== AUTORIZADOR CENTRAL ======================
def autorizar(cls, ferramenta="", origem="desconhecida"):
    """Decide ALLOW / CONFIRM / DENY para uma ação já classificada. Devolve (decisão, motivo)."""
    if cls.negar:
        return DENY, cls.negar
    if str(origem or "").startswith("subagente"):
        # Subagentes em segundo plano são fail-closed: só risco BAIXO na allowlist.
        if cls.risco != BAIXO:
            return DENY, "subagent_risk_not_allowed"
        if not cls.na_allowlist:
            return DENY, "subagent_outside_allowlist"
        return ALLOW, "subagent_low_risk_allowed"
    if origem in ("heartbeat", "vigilancia") or str(origem or "").startswith(("heartbeat:", "vigilancia:")):
        # Heartbeats e vigilância são estritamente somente-leitura e nunca executam mutações sem PIN/confirmação.
        bloqueados_prefixos = (
            "arquivo.apagar", "arquivo.mover", "arquivo.criar", "arquivo.escrever", "arquivo.organizar",
            "arquivo.limpar", "arquivo.desfazer", "nota.", "diario.",
            "comando.", "sistema.", "input.", "obsidian.criar", "obsidian.anexar", "obsidian.diario",
            "dev.", "processo.", "miniapp.", "disco.", "imagem.", "projeto.", "backup.", "desktop.",
            "permissao.", "usb.", "bloco1.", "bloco2.", "energia.", "memoria.purgar", "bluetooth.",
            "subagente.delegar", "subagente.cancelar", "programa.",
        )
        if cls.risco != BAIXO or not cls.na_allowlist or str(cls.operacao or "").startswith(bloqueados_prefixos):
            return DENY, "heartbeat_readonly_blocked"
        return ALLOW, "heartbeat_readonly_allowed"
    if cls.risco == BAIXO:
        return ALLOW, "allowlisted_low_risk"
    if cls.risco == MEDIO:
        cfg = permissoes()
        modo = str(cfg["confirmacao"].get("medio", "fora_da_allowlist")).lower()
        if modo == "sempre":
            return CONFIRM, "medium_risk_config_always_confirm"
        if modo == "nunca" and cls.na_allowlist:
            return ALLOW, "medium_risk_confirmation_disabled_by_config"
        if modo != "nunca" and cls.na_allowlist and cls.operacao in cfg["allowlist"]["operacoes"]:
            return ALLOW, "medium_risk_operation_allowlisted"
        return CONFIRM, "medium_risk_not_allowlisted"
    if cls.risco == ALTO:
        return CONFIRM, "high_risk_action"
    if cls.risco == CRITICO:
        return CONFIRM, "critical_risk_action"
    return DENY, "unknown_risk_level"


def exigir_autorizacao(
    cls,
    ferramenta: str,
    args=None,
    confirmar=None,
    origem: str = "desconhecida",
) -> tuple[bool, str]:
    """Portão unificado de decisão, auditoria e confirmação para rotas e agentes."""
    args_dict = args if isinstance(args, dict) else {}
    args_s = sanitizar_args(args_dict)
    risco = getattr(cls, "risco", ALTO)

    ctx = _AUTH_CTX.get()
    if isinstance(ctx, AuthContext):
        selo_ok = isinstance(ctx._seal, bytes) and hmac.compare_digest(ctx._seal, _PROCESS_CAPABILITY_SEAL)
        if not selo_ok:
            log_seg(origem, ferramenta, risco, DENY, "invalid_auth_context_seal", args_s)
            return False, "invalid_auth_context_seal"
        if ctx.kind == "system":
            if getattr(cls, "negar", ""):
                log_seg(ctx.origem, ferramenta, risco, DENY, cls.negar, args_s)
                return False, cls.negar
            if risco in {ALTO, CRITICO}:
                log_seg(ctx.origem, ferramenta, risco, DENY, "system_scope_risk_not_allowed", args_s)
                return False, "system_scope_risk_not_allowed"
            if ferramenta not in ctx.allowed_derived:
                log_seg(ctx.origem, ferramenta, risco, DENY, "system_scope_operation_not_allowed", args_s)
                return False, "system_scope_operation_not_allowed"
            if risco == MEDIO and not (
                getattr(cls, "na_allowlist", False)
                and getattr(cls, "operacao", "") in permissoes()["allowlist"]["operacoes"]
            ):
                log_seg(ctx.origem, ferramenta, risco, DENY, "system_scope_not_allowlisted", args_s)
                return False, "system_scope_not_allowlisted"
            motivo_sys = f"system_routine:{ctx.root_action}"
            log_seg(ctx.origem, ferramenta, risco, ALLOW, motivo_sys, args_s)
            return True, motivo_sys
        if ctx.kind == "derived":
            epoch_atual = sessao.epoch_atual() if hasattr(sessao, "epoch_atual") else ""
            epoch_ok = (not ctx.session_epoch) or (ctx.session_epoch == epoch_atual)
            risco_ok = _RISCO_ORDEM.get(risco, 99) <= _RISCO_ORDEM.get(ctx.root_risk, -1)
            if not getattr(cls, "negar", "") and ferramenta in ctx.allowed_derived and risco_ok and epoch_ok:
                motivo_der = f"derived_from:{ctx.root_action}"
                log_seg(origem, ferramenta, risco, ALLOW, motivo_der, args_s)
                return True, motivo_der

    decisao, motivo = autorizar(cls, ferramenta, origem)
    if decisao == DENY:
        log_seg(origem, ferramenta, risco, DENY, motivo, args_s)
        return False, motivo
    if decisao == ALLOW:
        log_seg(origem, ferramenta, risco, ALLOW, motivo, args_s)
        return True, motivo
    log_seg(origem, ferramenta, risco, CONFIRM, motivo, args_s)
    if not callable(confirmar):
        log_seg(origem, ferramenta, risco, "CANCELLED", "no_confirmation_channel")
        return False, "no_confirmation_channel"
    pedido = novo_pedido(ferramenta, args_dict, cls, origem)
    ok = bool(pedir_confirmacao(confirmar, pedido))
    return ok, "confirmed" if ok else "user_cancelled"


@contextmanager
def autorizar_escopo(
    cls: Classificacao,
    ferramenta: str,
    args: dict | None = None,
    confirmar: Callable[[str, dict], bool | None] | None = None,
    origem: str = "desconhecida",
    *,
    derivar: frozenset[str] = frozenset(),
) -> Iterator[None]:
    """Autoriza uma operação via exigir_autorizacao() e abre escopo derivado opcional."""
    ok, motivo = exigir_autorizacao(cls, ferramenta, args=args, confirmar=confirmar, origem=origem)
    if not ok:
        raise AcaoNegadaError(motivo)
    derivar_seguro = frozenset(
        op.strip() for op in (derivar or ()) if isinstance(op, str) and op.strip() and op.strip() != "*"
    )
    if not derivar_seguro:
        yield
        return
    epoch = sessao.epoch_atual() if hasattr(sessao, "epoch_atual") else ""
    ctx = AuthContext(
        kind="derived",
        root_action=str(ferramenta or ""),
        root_risk=str(getattr(cls, "risco", ALTO)),
        allowed_derived=derivar_seguro,
        session_epoch=str(epoch or ""),
        origem=str(origem or "desconhecida"),
        _seal=_PROCESS_CAPABILITY_SEAL,
    )
    token = _AUTH_CTX.set(ctx)
    try:
        yield
    finally:
        _AUTH_CTX.reset(token)


@contextmanager
def escopo_sistema(rotina: str) -> Iterator[None]:
    """Abre escopo restrito às rotinas estáticas de ciclo de vida/monitoramento."""
    chave = str(rotina or "").strip()
    if chave not in _ROTINAS_SISTEMA:
        log_seg("sistema", chave or "desconhecida", ALTO, DENY, "unknown_system_routine")
        raise AcaoNegadaError("unknown_system_routine")
    ctx = AuthContext(
        kind="system",
        root_action=chave,
        root_risk=BAIXO,
        allowed_derived=_ROTINAS_SISTEMA[chave],
        session_epoch="",
        origem=f"sistema:{chave}",
        _seal=_PROCESS_CAPABILITY_SEAL,
    )
    token = _AUTH_CTX.set(ctx)
    try:
        yield
    finally:
        _AUTH_CTX.reset(token)


PIN_ITERACOES_MIN = 260_000
PIN_FALHAS_MAX = 5
PIN_LOCKOUT_S = 30.0
_PIN_LOCK = threading.Lock()


def gerar_pin_hash(pin: str, iteracoes: int = PIN_ITERACOES_MIN) -> str:
    """Gera hash PBKDF2-SHA256 ('pbkdf2_sha256$iteracoes$salt$hash') com salt aleatório."""
    texto = str(pin or "").strip()
    if not (4 <= len(texto) <= 64):
        raise ValueError("O PIN deve ter de 4 a 64 caracteres.")
    it = max(PIN_ITERACOES_MIN, int(iteracoes))
    salt = secrets.token_bytes(16)
    chave = hashlib.pbkdf2_hmac("sha256", texto.encode("utf-8"), salt, it)
    s_b64 = base64.urlsafe_b64encode(salt).decode("ascii").rstrip("=")
    h_b64 = base64.urlsafe_b64encode(chave).decode("ascii").rstrip("=")
    return f"pbkdf2_sha256${it}${s_b64}${h_b64}"


def pin_configurado():
    """True apenas quando há hash PBKDF2-SHA256 utilizável (nunca aceita texto plano)."""
    return bool(getattr(config, "PIN_HASH", ""))


def _pin_por_hash(texto, guardado):
    """Confere o PIN contra 'pbkdf2_sha256$iteracoes$salt$hash' (base64 urlsafe)."""
    try:
        esquema, iteracoes, salt_b64, hash_b64 = guardado.split("$")
        if esquema != "pbkdf2_sha256":
            return False
        it = int(iteracoes)
        if it < PIN_ITERACOES_MIN:
            return False
        salt = base64.urlsafe_b64decode(salt_b64 + "=" * (-len(salt_b64) % 4))
        esperado = base64.urlsafe_b64decode(hash_b64 + "=" * (-len(hash_b64) % 4))
        calculado = hashlib.pbkdf2_hmac("sha256", texto.encode(), salt, it)
        return hmac.compare_digest(calculado, esperado)
    except (ValueError, TypeError):
        return False


def pin_valido(texto):
    """Valida o PIN estritamente contra PBKDF2-SHA256 (zero fallback em texto claro)."""
    texto = str(texto or "").strip()
    if not texto:
        return False
    guardado = getattr(config, "PIN_HASH", "")
    if guardado:
        return _pin_por_hash(texto, guardado)
    return False


def _lockout_sig_path(arquivo: Path) -> Path:
    return arquivo.with_name(arquivo.name + ".sig")


def _ler_estado_pin_unlocked(arquivo: Path | None = None) -> tuple[int, float, bool]:
    alvo = Path(arquivo) if arquivo is not None else Path(getattr(config, "ARQUIVO_SESSAO", BASE / "dados" / "sessao.json"))
    sig_path = _lockout_sig_path(alvo)
    try:
        raw = alvo.read_bytes()
    except OSError:
        if sig_path.is_file():
            # Selo existe sem sessao.json -> possível remoção forçada do arquivo de lockout.
            return 0, time.time() + PIN_LOCKOUT_S, True
        return 0, 0.0, False
    if sig_path.is_file():
        try:
            import cofre
            selo = sig_path.read_text(encoding="utf-8").strip()
            if not cofre.verificar_selo_hmac(raw, selo):
                return 0, time.time() + PIN_LOCKOUT_S, True
        except Exception:
            return 0, time.time() + PIN_LOCKOUT_S, True
    try:
        value = json.loads(raw.decode("utf-8"))
        falhas = int(value.get("unlock_falhas", 0))
        espera = float(value.get("unlock_espera_ate", 0.0))
        return max(0, falhas), max(0.0, espera), False
    except (UnicodeDecodeError, ValueError, TypeError, AttributeError):
        return 0, 0.0, False


def _gravar_estado_pin_unlocked(falhas: int, espera_ate: float, arquivo: Path | None = None) -> None:
    alvo = Path(arquivo) if arquivo is not None else Path(getattr(config, "ARQUIVO_SESSAO", BASE / "dados" / "sessao.json"))
    sig_path = _lockout_sig_path(alvo)
    try:
        alvo.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps({"unlock_falhas": int(falhas), "unlock_espera_ate": float(espera_ate)}).encode("utf-8")
        tmp = alvo.with_suffix(".tmp")
        tmp.write_bytes(payload)
        tmp.replace(alvo)
        try:
            import cofre
            selo = cofre.selo_hmac(payload)
            tmp_sig = sig_path.with_suffix(".sig.tmp")
            tmp_sig.write_text(selo, encoding="utf-8")
            tmp_sig.replace(sig_path)
        except Exception:
            pass
    except OSError:
        pass


def pin_lockout_ativo(arquivo: Path | None = None) -> tuple[bool, float]:
    with _PIN_LOCK:
        _falhas, espera_ate, adulterado = _ler_estado_pin_unlocked(arquivo)
        agora = time.time()
        if adulterado:
            _gravar_estado_pin_unlocked(0, espera_ate, arquivo)
            return True, espera_ate
        return (agora < espera_ate), espera_ate


def registrar_falha_pin(arquivo: Path | None = None) -> tuple[bool, int, float]:
    with _PIN_LOCK:
        falhas, espera_ate, adulterado = _ler_estado_pin_unlocked(arquivo)
        agora = time.time()
        if adulterado or agora < espera_ate:
            if adulterado:
                _gravar_estado_pin_unlocked(0, espera_ate, arquivo)
            return True, falhas, espera_ate
        falhas += 1
        bloqueado = falhas >= PIN_FALHAS_MAX
        if bloqueado:
            falhas = 0
            espera_ate = agora + PIN_LOCKOUT_S
        else:
            espera_ate = 0.0
        _gravar_estado_pin_unlocked(falhas, espera_ate, arquivo)
        return bloqueado, falhas, espera_ate


def limpar_falhas_pin(arquivo: Path | None = None) -> None:
    with _PIN_LOCK:
        _gravar_estado_pin_unlocked(0, 0.0, arquivo)


def verificar_pin_com_lockout(pin: str | None, arquivo: Path | None = None) -> tuple[bool, str]:
    """Valida PIN via PBKDF2-SHA256 sob lock atômico com lockout e selo HMAC."""
    try:
        with _PIN_LOCK:
            falhas, espera_ate, adulterado = _ler_estado_pin_unlocked(arquivo)
            agora = time.time()
            if adulterado or agora < espera_ate:
                if adulterado:
                    _gravar_estado_pin_unlocked(0, espera_ate, arquivo)
                return False, "pin_locked_out"
            if not pin_configurado():
                return False, "no_method_configured"
            try:
                valido = bool(pin) and bool(pin_valido(pin))
            except Exception:
                valido = False
            if valido:
                _gravar_estado_pin_unlocked(0, 0.0, arquivo)
                return True, "ok"
            novas_falhas = falhas + 1
            if novas_falhas >= PIN_FALHAS_MAX:
                _gravar_estado_pin_unlocked(0, agora + PIN_LOCKOUT_S, arquivo)
                return False, "pin_locked_out"
            _gravar_estado_pin_unlocked(novas_falhas, 0.0, arquivo)
            return False, "pin_invalid_or_missing"
    finally:
        pin = None


def calcular_operation_digest(ferramenta: str, args_sanitizados: dict, cls, origem: str, epoch: str) -> str:
    corpo = json.dumps(
        {
            "acao": str(ferramenta or ""),
            "args": args_sanitizados if isinstance(args_sanitizados, dict) else {},
            "risco": str(getattr(cls, "risco", "")),
            "operacao": str(getattr(cls, "operacao", "")),
            "origem": str(origem or ""),
            "epoch": str(epoch or ""),
        },
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(corpo).hexdigest()


def novo_pedido(ferramenta, args, cls, origem):
    """Cria um pedido de confirmação único (id, digest, expiração) para ser aprovado em um canal."""
    agora = time.time()
    args_s = sanitizar_args(args)
    valores = ", ".join(str(v) for v in args_s.values())[:90]
    resumo = cls.resumo or (f"executar {ferramenta.replace('_', ' ')}" + (f" com {valores}" if valores else ""))
    aviso = {ALTO: "Ação de risco alto. ", CRITICO: "Ação de risco crítico. "}.get(cls.risco, "")
    epoch = sessao.epoch_atual() if hasattr(sessao, "epoch_atual") else ""
    digest = calcular_operation_digest(ferramenta, args_s, cls, origem, epoch)
    return {
        "id": uuid.uuid4().hex[:12],
        "acao": ferramenta,
        "risco": cls.risco,
        "origem": origem,
        "args": args_s,
        "ts": agora,
        "expira": agora + timeout("confirmacao_telegram"),
        "exige_pin": cls.risco == CRITICO and pin_configurado(),
        "operation_digest": digest,
        "session_epoch": epoch,
        "mensagem": f"{aviso}Posso {resumo}? Confirma?",
    }


def pedir_confirmacao(confirmar, pedido):
    """Pergunta ao usuário pelo canal. SÓ devolve True se o canal respondeu True; qualquer falha cancela."""
    log_seg(pedido["origem"], pedido["acao"], pedido["risco"], "CONFIRM_REQUESTED", f"id={pedido['id']}")
    try:
        r = confirmar(pedido["mensagem"], pedido)
    except Exception as e:
        log.warning(f"Falha no canal de confirmação: {e}")
        r = None
    if r is True:
        log_seg(pedido["origem"], pedido["acao"], pedido["risco"], "CONFIRMED", "user_confirmed")
        return True
    log_seg(pedido["origem"], pedido["acao"], pedido["risco"], "CANCELLED",
            "user_denied" if r is False else "no_response_or_channel_error")
    return False


# ====================== COMANDOS (defesa em profundidade) ======================
BLOQUEADOS = [
    r"\bformat\b", r"rm\s+-rf", r"\bdel\b.*(/s|/q)", r"\brd\s+/s", r"\brmdir\s+/s",
    r"system32", r"\breg\s+(delete|add)", r"\bdiskpart\b", r"\bbcdedit\b",
    r"remove-item.*-recurse", r"\bcipher\s+/w", r"vssadmin", r"\bnet\s+user",
    r"\\windows\\", r"\btakeown\b", r"\bicacls\b",
]


def comando_bloqueado(cmd):
    c = cmd.lower()
    return any(re.search(p, c) for p in BLOQUEADOS)


# ====================== INTERPRETAÇÃO LOCAL DE SIM / NÃO ======================
SIM = {"sim", "sin", "cim", "confirmo", "confirmado", "autorizo", "autorizado", "positivo"}
# De propósito curto: "ok", "isso", "vai", "faz", "pode" e "confirma" (eco da própria pergunta) saíam de TV/ruído.
NAO = {"nao", "nem", "cancela", "cancelar", "cancelado", "negativo", "pare", "parar", "deixa", "esquece", "jamais"}


def _palavras(texto):
    return set(re.sub(r"[^\w\s]", " ", normalizar(texto)).split())


def afirmativo(texto):
    return bool(_palavras(texto) & SIM)


def negativo(texto):
    return bool(_palavras(texto) & NAO)


def confirmado(texto):
    return afirmativo(texto) and not negativo(texto)


def decisao(alternativas):
    """Interpretações do reconhecimento de voz (melhor primeiro). True=sim, False=não, None=não entendi.
    Totalmente local: nenhuma chamada ao LLM. 'não pode' / 'não faça' contêm 'não' e por isso negam."""
    for a in alternativas or []:
        if negativo(a):
            return False
        if afirmativo(a):
            return True
    return None
