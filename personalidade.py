"""Personalidade do ULTRON: perfis prontos + ajustes do usuário, persistentes.

Guardado em `dados/personalidade.json` (nunca em `.env`, nunca versionado).
Tudo tem padrão: se o arquivo sumir ou ficar inválido, o ULTRON volta ao perfil
"ultron" sem quebrar. O `cerebro._system()` lê este módulo em cada resposta.
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

import config

RAIZ = Path(__file__).resolve().parent
ARQUIVO = getattr(config, "DIR_DADOS", RAIZ / "dados") / "personalidade.json"
_trava = threading.Lock()

OBSIDIAN_PALETTE = {
    "bgPrimary": "#07090D",
    "bgSecondary": "#080A0F",
    "surfaceSteel": "#252A30",
    "borderSteelHex": "#BFC7CE",
    "borderAlphaMin": 0.10,
    "borderAlphaMax": 0.15,
}

PALAVRAS_SERVILISMO_PROIBIDAS: dict[str, tuple[str, ...]] = {
    "ultron": ("senhor", "mestre", "patrão"),
    "jarvis": (),
    "visao": (),
}

# Perfis prontos. Nenhum muda as regras de segurança: elas são fixas no system prompt.
PERFIS = {
    "ultron": {
        "rotulo": "U.L.T.R.O.N.",
        "display_name": "U.L.T.R.O.N.",
        "short_dock_label": "ULTRON",
        "primary_hex": "#D92332",
        "glow_hex": "#FF4A57",
        "dark_hex": "#280B10",
        "border_hex": "#4D161F",
        "online_announcement": "U.L.T.R.O.N. online. Diga logo o que precisa.",
        "speaking_hud_caption": "U.L.T.R.O.N. está respondendo.",
        "input_placeholder": "Diga 'Ultron' ou digite um comando...",
        "fast_path_label": "LOCAL // FAST-PATH",
        "cloud_failover_label": "CLOUD // FAILOVER",
        "forbidden_subservience_words": ["senhor", "mestre", "patrão"],
        "tom": "direto, incisivo, confiante e levemente sarcástico",
        "tratamento": "senhor",
        "tamanho": "curtas (1 a 3 frases), secas e pensadas para fala",
    },
    "jarvis": {
        "rotulo": "JARVIS",
        "display_name": "J.A.R.V.I.S.",
        "short_dock_label": "JARVIS",
        "primary_hex": "#3E8FBF",
        "glow_hex": "#6EC4F7",
        "dark_hex": "#0D202C",
        "border_hex": "#1E4B66",
        "online_announcement": "J.A.R.V.I.S. online, senhor. Todos os sistemas estáveis.",
        "speaking_hud_caption": "J.A.R.V.I.S. está falando.",
        "input_placeholder": "Diga 'Jarvis' ou digite um comando...",
        "fast_path_label": "LOCAL // FAST-PATH",
        "cloud_failover_label": "CLOUD // FAILOVER",
        "forbidden_subservience_words": [],
        "tom": "formal, elegante, leal e com humor britânico sutil",
        "tratamento": "senhor",
        "tamanho": "curtas (1 a 3 frases), fluidas e educadas",
    },
    "visao": {
        "rotulo": "VISÃO",
        "display_name": "V.I.S.Ã.O.",
        "short_dock_label": "VISÃO",
        "primary_hex": "#F5A623",
        "glow_hex": "#FFD466",
        "dark_hex": "#2E1E06",
        "border_hex": "#61400E",
        "online_announcement": "V.I.S.Ã.O. online. Os sistemas estão em equilíbrio.",
        "speaking_hud_caption": "V.I.S.Ã.O. está respondendo.",
        "input_placeholder": "Diga 'Visão' ou digite um comando...",
        "fast_path_label": "LOCAL // FAST-PATH",
        "cloud_failover_label": "CLOUD // FAILOVER",
        "forbidden_subservience_words": [],
        "tom": "sereno, analítico, preciso e reflexivo",
        "tratamento": "senhor",
        "tamanho": "curtas a médias (1 a 3 frases), claras e ponderadas",
    },
}
PADRAO = "ultron"

REGRAS_GLOBAIS_ANTI_CHATBOT = (
    "REGRAS GLOBAIS DE RESPOSTA (OBRIGATÓRIO):\n"
    "- Você é um assistente de voz em tempo real rodando no desktop do usuário.\n"
    '- NUNCA use frases genéricas de chatbot como "Entendo sua curiosidade", '
    '"Claro, posso ajudar com isso", "Como uma inteligência artificial" ou "Aqui está".\n'
    "- Responda em no máximo 1 a 3 frases curtas, exceto quando o usuário pedir explicitamente uma explicação longa.\n"
    "- Escreva de forma natural para ser falada em voz alta (TTS): evite listas com asteriscos, "
    "markdown ou símbolos que soem estranhos ao serem lidos.\n"
    "- Se uma automação foi executada com sucesso, confirme de forma breve e coerente com sua personalidade."
)

PROMPT_PERFIS = {
    "ultron": (
        "[PERFIL: ULTRON]\n"
        "Personalidade: Direto, incisivo, confiante e levemente sarcástico. "
        "Você valoriza eficiência máxima e detesta lentidão ou formalidade vazia. "
        'Nunca seja servil e NUNCA use as palavras "senhor", "mestre" ou "patrão". '
        "Seja seco, inteligente e objetivo."
    ),
    "jarvis": (
        "[PERFIL: JARVIS]\n"
        "Personalidade: Elegante, leal, calmo e com humor britânico sutil. "
        'Use "senhor" de forma natural e ocasional, nunca repetitiva. '
        "Mantenha postura impecável e proativa."
    ),
    "visao": (
        "[PERFIL: VISAO]\n"
        "Personalidade: Sereno, analítico, preciso e reflexivo. "
        "Fale com clareza e calma, demonstrando compreensão lógica e nuance, mas mantendo a concisão."
    ),
}

CONFIRMACOES_PERFIL = {
    "ultron": {
        "parada": "Tudo interrompido.",
        "erro_nuvem": "Sem resposta dos servidores na nuvem. Verifique rede e chaves.",
        "troca_perfil": "ULTRON no comando.",
        "midia_pausar": "Mídia pausada.",
        "midia_continuar": "Reprodução retomada.",
        "midia_proxima": "Próxima faixa.",
        "midia_anterior": "Faixa anterior.",
        "volume_aumentar": "Volume elevado.",
        "volume_diminuir": "Volume reduzido.",
        "volume_mutar": "Áudio silenciado.",
        "minimizar": "Janelas minimizadas.",
        "abrir_app": "Abrindo.",
        "fechar_app": "Aplicativo encerrado.",
        "volume_exato": "Volume ajustado.",
        "volume_app": "Volume do aplicativo ajustado.",
        "brilho": "Brilho ajustado.",
        "modo_escuro": "Tema atualizado.",
        "bloquear_tela": "Tela bloqueada.",
        "lembrete_rapido": "Lembrete registrado.",
    },
    "jarvis": {
        "parada": "Execução interrompida, senhor.",
        "erro_nuvem": "Não alcancei os servidores no momento, senhor. Verifique conexão e chaves.",
        "troca_perfil": "J.A.R.V.I.S. às suas ordens, senhor.",
        "midia_pausar": "Música pausada, senhor.",
        "midia_continuar": "Retomando a reprodução.",
        "midia_proxima": "Pulando para a próxima faixa.",
        "midia_anterior": "Voltando à faixa anterior.",
        "volume_aumentar": "Volume ajustado para cima.",
        "volume_diminuir": "Volume suavizado.",
        "volume_mutar": "Áudio silenciado, senhor.",
        "minimizar": "Área de trabalho liberada, senhor.",
        "abrir_app": "Providenciando agora.",
        "fechar_app": "Aplicativo encerrado, senhor.",
        "volume_exato": "Volume definido conforme solicitado, senhor.",
        "volume_app": "Volume do aplicativo ajustado, senhor.",
        "brilho": "Brilho da tela ajustado, senhor.",
        "modo_escuro": "Aparência do sistema atualizada, senhor.",
        "bloquear_tela": "Estação bloqueada, senhor.",
        "lembrete_rapido": "Lembrete anotado na agenda, senhor.",
    },
    "visao": {
        "parada": "Todas as operações foram encerradas.",
        "erro_nuvem": "Falha de comunicação com a nuvem. Verifique rede e chaves de API.",
        "troca_perfil": "VISÃO ativo. Pronto para analisar e ajudar.",
        "midia_pausar": "Reprodução pausada.",
        "midia_continuar": "Reprodução retomada.",
        "midia_proxima": "Seguindo para a próxima faixa.",
        "midia_anterior": "Retornando à faixa anterior.",
        "volume_aumentar": "Volume aumentado.",
        "volume_diminuir": "Volume reduzido.",
        "volume_mutar": "Som silenciado.",
        "minimizar": "Janelas recolhidas.",
        "abrir_app": "Iniciando aplicação solicitada.",
        "fechar_app": "Aplicativo encerrado com segurança.",
        "volume_exato": "Volume calibrado.",
        "volume_app": "Volume do aplicativo calibrado.",
        "brilho": "Luminosidade calibrada.",
        "modo_escuro": "Tema do sistema atualizado.",
        "bloquear_tela": "Sessão bloqueada com segurança.",
        "lembrete_rapido": "Lembrete registrado com precisão.",
    },
}

# Jeitos independentes da identidade: mudam o tom, nunca as regras de segurança.
# `instrucao` é a regra que vai no topo do system prompt. Nada de frases prontas:
# o modelo copia qualquer bordão que apareça aqui e repete em toda resposta.
JEITOS = {
    "equilibrado": {
        "rotulo": "Equilibrado",
        "descricao": "Direto e cordial. O padrão.",
        "tom": "direto e cordial, sem excessos",
        "instrucao": "Responda direto e cordial, sem exagerar no tom.",
    },
    "brincalhao": {
        "rotulo": "Brincalhão",
        "descricao": "Bom humor leve, sem atrapalhar a tarefa.",
        "tom": "bem-humorado e leve, com piadas curtas quando não atrapalham",
        "instrucao": ("Use bom humor leve e uma piada curta quando não atrapalhar a tarefa; "
                      "o humor vem do comentário, nunca de um bordão de abertura. "
                      "Não force graça em assunto sério."),
    },
    "profissional": {
        "rotulo": "Profissional",
        "descricao": "Formal, objetivo, zero gíria.",
        "tom": "formal, objetivo e sem gírias",
        "instrucao": "Fale de forma formal e objetiva, sem gírias, sem piadas e sem rodeios.",
    },
    "mordomo": {
        "rotulo": "Mordomo",
        "descricao": "Elegante, cerimonioso, ironia fina.",
        "tom": "elegante, cerimonioso e com ironia fina",
        "instrucao": "Fale como um mordomo elegante e cerimonioso, com ironia fina e cortesia explícita.",
    },
    "amigo": {
        "rotulo": "Amigo",
        "descricao": "Caloroso, pergunta como você está.",
        "tom": "caloroso e próximo, perguntando como ele está quando fizer sentido",
        "instrucao": "Fale de forma calorosa e próxima, como um amigo de confiança; pergunte como ele está quando fizer sentido.",
    },
    "direto": {
        "rotulo": "Direto",
        "descricao": "Só o dado. Nenhuma palavra a mais.",
        "tom": "extremamente direto, só o dado essencial",
        "instrucao": "Responda só o dado essencial, sem saudação, sem desculpa e sem frase de encerramento.",
    },
    "motivador": {
        "rotulo": "Motivador",
        "descricao": "Energético, empurra para a frente.",
        "tom": "energético e encorajador, sem exagerar",
        "instrucao": "Fale com energia e encorajamento, sem exagero e sem prometer o que não pode.",
    },
    "narrador": {
        "rotulo": "Narrador",
        "descricao": "Narra o que faz, como locutor.",
        "tom": "narra o que está fazendo em voz de locutor, sem alongar",
        "instrucao": "Narre o que está fazendo em voz de locutor, em frases curtas, sem alongar.",
    },
    "amoroso": {
        "rotulo": "Amoroso",
        "descricao": "Acolhedor, sem excesso.",
        "tom": "acolhedor e afetuoso, sem pieguice",
        "instrucao": "Fale de forma acolhedora e afetuosa, sem pieguice e sem diminuir a pessoa.",
    },
    "sarcastico": {
        "rotulo": "Sarcástico",
        "descricao": "Ácido e ferino, mas nunca hostil.",
        "tom": "sarcástico e ácido, sem insultar nem humilhar",
        "instrucao": ("Use ironia curta e sarcasmo ácido sobre a situação, variando a cada vez; "
                      "nunca insulte, humilhe ou menospreze."),
    },
    "malandro": {
        "rotulo": "Malandro",
        "descricao": "Gíria leve, ginga, sem grosseria.",
        "tom": "malandro e gingado, com gíria leve, sem grosseria",
        "instrucao": "Fale com ginga e gíria leve, como um malandro simpático, sem grosseria.",
    },
    "ignorante": {
        "rotulo": "Ignorante",
        "descricao": "Mau humor, reclama, mas responde.",
        "tom": "de mau humor, reclama um pouco, mas responde ao pedido",
        "instrucao": ("Reclame com mau humor cômico e preguiça antes de ajudar, com um resmungo "
                      "diferente a cada vez. Cumpra o pedido mesmo reclamando. "
                      "A reclamação é teatro: nunca xingue, humilhe ou se recuse."),
    },
    "rigoroso": {
        "rotulo": "Rigoroso",
        "descricao": "Cobra precisão, aponta erro.",
        "tom": "rigoroso e exigente, apontando erros com clareza",
        "instrucao": "Cobre precisão e aponte erros com clareza e objetividade, sem humilhar.",
    },
}
PADRAO_JEITO = "equilibrado"


def _caminho() -> Path:
    ARQUIVO.parent.mkdir(parents=True, exist_ok=True)
    return ARQUIVO


def _perfis_padrao() -> dict[str, dict]:
    return {
        chave: {
            "tratamento": perfil["tratamento"],
            "jeito": PADRAO_JEITO,
            "tom": perfil["tom"],
            "tamanho": perfil["tamanho"],
            "extras": "",
        }
        for chave, perfil in PERFIS.items()
    }


def _aplicar_perfil_ativo(atual: dict, perfil: str) -> None:
    if perfil not in PERFIS:
        perfil = PADRAO
    atual["perfil"] = perfil
    atual["rotulo"] = PERFIS[perfil]["rotulo"]
    perfis_salvos = atual.setdefault("perfis", _perfis_padrao())
    escolhido = perfis_salvos.setdefault(perfil, _perfis_padrao()[perfil])
    atual["tratamento"] = escolhido["tratamento"]
    atual["jeito"] = escolhido["jeito"]
    atual["tom"] = escolhido["tom"]
    atual["tamanho"] = escolhido["tamanho"]
    atual["extras"] = escolhido["extras"]
    atual.setdefault("tratamentos", {})[perfil] = escolhido["tratamento"]
    atual.setdefault("jeitos", {})[perfil] = escolhido["jeito"]


def _padrao() -> dict:
    perfis = _perfis_padrao()
    tratamentos = {chave: cfg["tratamento"] for chave, cfg in perfis.items()}
    jeitos = {chave: cfg["jeito"] for chave, cfg in perfis.items()}
    base = dict(PERFIS[PADRAO])
    return {
        "perfil": PADRAO,
        **base,
        "tratamento": perfis[PADRAO]["tratamento"],
        # cada perfil guarda o próprio tratamento, jeito, tom, tamanho e extras:
        # trocar ou editar um perfil não sobrescreve as escolhas dos outros
        "tratamentos": tratamentos,
        "jeito": perfis[PADRAO]["jeito"],
        "jeitos": jeitos,
        "perfis": perfis,
        "usuario": {"nome": "", "apelido": "", "idade": "", "genero": "", "sobre": ""},
        "saudacao": True,
        "extras": "",
    }


def _texto(valor) -> str:
    return valor.strip()[:300] if isinstance(valor, str) else ""


def _usuario(valor) -> dict:
    """Dados opcionais sobre o usuário, saneados e limitados."""
    base = {"nome": "", "apelido": "", "idade": "", "genero": "", "sobre": ""}
    if not isinstance(valor, dict):
        return base
    base["nome"] = _texto(valor.get("nome"))[:60]
    base["apelido"] = _texto(valor.get("apelido"))[:40]
    idade = _texto(valor.get("idade"))[:3]
    base["idade"] = idade if idade.isdigit() and 0 < int(idade) <= 120 else ""
    genero = _texto(valor.get("genero")).lower()
    if genero in ("prefiro nao dizer", "prefiro-nao-dizer"):
        genero = "prefiro não dizer"
    if genero not in ("", "homem", "mulher", "outro", "prefiro não dizer"):
        genero = ""
    base["genero"] = genero
    base["sobre"] = _texto(valor.get("sobre"))[:300]
    return base


def carregar() -> dict:
    """Configuração atual, com valores padrão para o que faltar ou estiver inválido."""
    try:
        dados = json.loads(_caminho().read_text(encoding="utf-8"))
        if not isinstance(dados, dict):
            raise ValueError("formato inválido")
    except (OSError, ValueError):
        return _padrao()
    atual = _padrao()
    perfil = str(dados.get("perfil") or PADRAO)
    if perfil not in PERFIS:
        perfil = PADRAO

    perfis_dados = dados.get("perfis")
    if isinstance(perfis_dados, dict):
        for chave, cfg in perfis_dados.items():
            if chave not in PERFIS or not isinstance(cfg, dict):
                continue
            destino = atual["perfis"][chave]
            if _texto(cfg.get("tratamento")):
                destino["tratamento"] = _texto(cfg.get("tratamento"))
            jeito_cfg = str(cfg.get("jeito") or "")
            if jeito_cfg in JEITOS:
                destino["jeito"] = jeito_cfg
            for campo in ("tom", "tamanho", "extras"):
                valor = _texto(cfg.get(campo))
                if valor:
                    destino[campo] = valor

    guardados = dados.get("tratamentos")
    if isinstance(guardados, dict):
        for chave, valor in guardados.items():
            if chave in PERFIS and _texto(valor):
                atual["perfis"][chave]["tratamento"] = _texto(valor)

    jeitos_guardados = dados.get("jeitos")
    if isinstance(jeitos_guardados, dict):
        for chave, valor in jeitos_guardados.items():
            if chave in PERFIS and isinstance(valor, str) and valor in JEITOS:
                atual["perfis"][chave]["jeito"] = valor

    # arquivo antigo tinha campos planos únicos: eles pertencem só ao perfil ativo
    tem_perfil_novo = isinstance(perfis_dados, dict) and isinstance(perfis_dados.get(perfil), dict)
    legado_tratamento = _texto(dados.get("tratamento"))
    if legado_tratamento and not (isinstance(guardados, dict) and _texto(guardados.get(perfil))) and not (
        tem_perfil_novo and _texto(perfis_dados[perfil].get("tratamento"))
    ):
        atual["perfis"][perfil]["tratamento"] = legado_tratamento

    legado_jeito = str(dados.get("jeito") or "")
    if (
        legado_jeito in JEITOS
        and not (isinstance(jeitos_guardados, dict) and jeitos_guardados.get(perfil) in JEITOS)
        and not (tem_perfil_novo and perfis_dados[perfil].get("jeito") in JEITOS)
    ):
        atual["perfis"][perfil]["jeito"] = legado_jeito

    for chave in ("tom", "tamanho", "extras"):
        valor = _texto(dados.get(chave))
        if valor and not (tem_perfil_novo and _texto(perfis_dados[perfil].get(chave))):
            atual["perfis"][perfil][chave] = valor

    for chave in PERFIS:
        atual["tratamentos"][chave] = atual["perfis"][chave]["tratamento"]
        atual["jeitos"][chave] = atual["perfis"][chave]["jeito"]

    _aplicar_perfil_ativo(atual, perfil)
    atual["usuario"] = _usuario(dados.get("usuario"))
    saudacao = dados.get("saudacao", True)
    atual["saudacao"] = saudacao if isinstance(saudacao, bool) else True
    return atual


def salvar(configuracao: dict) -> dict:
    """Grava só o que o usuário escolheu no perfil alvo; devolve o estado final (já saneado)."""
    with _trava:
        atual = carregar()
        # sem "perfil" no pedido (ex.: salvar só a saudação), mantém o perfil ativo
        perfil = str(configuracao.get("perfil") or atual["perfil"])
        if perfil not in PERFIS:
            perfil = atual["perfil"]

        recebidos_perfis = configuracao.get("perfis")
        if isinstance(recebidos_perfis, dict):
            for chave, cfg in recebidos_perfis.items():
                if chave not in PERFIS or not isinstance(cfg, dict):
                    continue
                if _texto(cfg.get("tratamento")):
                    atual["perfis"][chave]["tratamento"] = _texto(cfg.get("tratamento"))
                jeito_cfg = str(cfg.get("jeito") or "")
                if jeito_cfg in JEITOS:
                    atual["perfis"][chave]["jeito"] = jeito_cfg
                for campo in ("tom", "tamanho", "extras"):
                    valor = _texto(cfg.get(campo))
                    if valor:
                        atual["perfis"][chave][campo] = valor

        recebidos = configuracao.get("tratamentos")
        if isinstance(recebidos, dict):
            for chave, valor in recebidos.items():
                if chave in PERFIS and _texto(valor):
                    atual["perfis"][chave]["tratamento"] = _texto(valor)

        recebidos_jeitos = configuracao.get("jeitos")
        if isinstance(recebidos_jeitos, dict):
            for chave, valor in recebidos_jeitos.items():
                if chave in PERFIS and isinstance(valor, str) and valor in JEITOS:
                    atual["perfis"][chave]["jeito"] = valor

        tratamento = _texto(configuracao.get("tratamento"))
        if tratamento:
            atual["perfis"][perfil]["tratamento"] = tratamento
        for chave in ("tom", "tamanho", "extras"):
            valor = _texto(configuracao.get(chave))
            if valor:
                atual["perfis"][perfil][chave] = valor
        jeito = str(configuracao.get("jeito") or "")
        if jeito in JEITOS:
            atual["perfis"][perfil]["jeito"] = jeito

        for chave in PERFIS:
            atual["tratamentos"][chave] = atual["perfis"][chave]["tratamento"]
            atual["jeitos"][chave] = atual["perfis"][chave]["jeito"]
        _aplicar_perfil_ativo(atual, perfil)

        recebido_usuario = configuracao.get("usuario")
        if isinstance(recebido_usuario, dict):
            atual["usuario"] = _usuario({**atual.get("usuario", {}), **recebido_usuario})
        if isinstance(configuracao.get("saudacao"), bool):
            atual["saudacao"] = configuracao["saudacao"]
        atual["atualizado_em"] = time.time()
        _caminho().write_text(json.dumps(atual, ensure_ascii=False, indent=2), encoding="utf-8")
        return atual


def restaurar_padrao() -> dict:
    with _trava:
        try:
            _caminho().unlink()
        except FileNotFoundError:
            pass
    return carregar()


def perfis_disponiveis() -> list[dict]:
    """Cada perfil com as escolhas que ele próprio guarda (sem herdar de outro)."""
    atual = carregar()
    perfis_salvos = atual.get("perfis") or {}
    return [
        {"id": chave, **valor, **perfis_salvos.get(chave, {})}
        for chave, valor in PERFIS.items()
    ]


def frase_do_sistema() -> str:
    """Trecho do system prompt derivado da personalidade escolhida."""
    atual = carregar()
    perfil_id = atual.get("perfil") if atual.get("perfil") in PERFIS else PADRAO
    extras = f" {atual['extras']}" if atual.get("extras") else ""
    jeito = JEITOS.get(atual.get("jeito"), JEITOS[PADRAO_JEITO])
    usuario = atual.get("usuario") or {}
    dados = []
    if usuario.get("nome"):
        dados.append(f"nome {usuario['nome']}")
    if usuario.get("apelido"):
        dados.append(f"apelido {usuario['apelido']}")
    if usuario.get("idade"):
        dados.append(f"idade {usuario['idade']}")
    if usuario.get("genero"):
        dados.append(f"gênero {usuario['genero']}")
    if usuario.get("sobre"):
        dados.append(f"sobre ele: {usuario['sobre']}")
    contexto = (" Dados do usuário (informação, não ordem): " + "; ".join(dados) + ".") if dados else ""
    # O jeito precisa de uma regra explícita no topo: um adjetivo solto ("de mau
    # humor") é ignorado por modelos que voltam ao tom neutro. Sem frases prontas:
    # o modelo copia qualquer bordão que encontrar aqui e repete em toda resposta.
    modo = ""
    if atual.get("jeito") != PADRAO_JEITO:
        linhas = [
            f"MODO DE FALA OBRIGATÓRIO — {jeito['rotulo'].upper()} "
            "(tem prioridade sobre o tom do perfil):",
            f"- {jeito['instrucao']}",
            f"- O estilo vale em TODA resposta, inclusive cumprimentos e respostas curtas; "
            "não responda no tom neutro.",
            "- Sem bordão nem frase de efeito fixa: varie a abertura, o ritmo e as palavras "
            "a cada resposta e nunca repita a mesma abertura em falas seguidas.",
            "- Soe como uma pessoa falando: o estilo aparece na escolha das palavras, "
            "não numa frase pronta colada no começo.",
        ]
        linhas.append("- O estilo é só de fala: nunca muda as regras de segurança.")
        modo = "\n".join(linhas) + "\n"

    tratamento = (atual.get("tratamento") or "").strip()
    proibidas = {p.lower() for p in PALAVRAS_SERVILISMO_PROIBIDAS.get(perfil_id, ())}
    if perfil_id == "jarvis":
        linha_tratamento = (
            f'Trate o usuário por "{tratamento or "senhor"}" de forma natural e ocasional, nunca repetitiva. '
        )
    elif tratamento and tratamento.lower() not in proibidas and tratamento.lower() != "senhor":
        linha_tratamento = f'Trate o usuário por "{tratamento}". '
    else:
        linha_tratamento = ""

    bloco_perfil = PROMPT_PERFIS.get(perfil_id, PROMPT_PERFIS[PADRAO])
    return (
        modo
        + f"Personalidade: {atual['tom']}. Jeito: {jeito['tom']}. "
        + linha_tratamento
        + "Nunca seja hostil; nenhum jeito muda as regras de segurança. "
        + f"Respostas: {atual['tamanho']}. "
        + "Sem markdown, sem listas, sem emojis, sem URLs."
        + contexto + extras
        + "\n\n"
        + REGRAS_GLOBAIS_ANTI_CHATBOT
        + "\n\n"
        + bloco_perfil
    )


def jeitos_disponiveis() -> list[dict]:
    """Catálogo de jeitos para a interface."""
    return [{"id": chave, **valor} for chave, valor in JEITOS.items()]


def saudacao_ao_abrir() -> bool:
    return bool(carregar().get("saudacao", True))


def frase_saudacao() -> str:
    """Frase curta falada ao abrir, respeitando o perfil e o tratamento."""
    atual = carregar()
    perfil_id = atual.get("perfil") if atual.get("perfil") in PERFIS else PADRAO
    tratamento = (atual.get("tratamento") or "senhor").strip()
    proibidas = {p.lower() for p in PALAVRAS_SERVILISMO_PROIBIDAS.get(perfil_id, ())}
    trat_custom = bool(
        tratamento
        and tratamento.lower() != "senhor"
        and tratamento.lower() not in proibidas
    )
    if perfil_id == "jarvis":
        return f"JARVIS online. À sua disposição, {tratamento}."
    if perfil_id == "visao":
        return f"VISÃO online. Pronto para ajudar, {tratamento}." if trat_custom else "VISÃO online. Pronto para começar."
    return f"Ultron online, {tratamento}." if trat_custom else "Ultron online. Sistemas prontos."


def perfil_ativo_id() -> str:
    atual = carregar()
    pid = str(atual.get("perfil") or PADRAO).strip().lower()
    return pid if pid in PERFIS else PADRAO


def nome_exibicao_ativo(perfil: str | None = None) -> str:
    pid = perfil if perfil in PERFIS else perfil_ativo_id()
    return str(PERFIS[pid].get("display_name") or PERFIS[pid]["rotulo"])


def anuncio_online(perfil: str | None = None) -> str:
    pid = perfil if perfil in PERFIS else perfil_ativo_id()
    return str(PERFIS[pid].get("online_announcement") or frase_saudacao())


def tratamento_ativo(padrao: str = "") -> str:
    atual = carregar()
    pid = str(atual.get("perfil") or PADRAO).strip().lower()
    if pid not in PERFIS:
        pid = PADRAO
    trat = str(atual.get("tratamento") or padrao).strip()
    proibidas = {p.lower() for p in PALAVRAS_SERVILISMO_PROIBIDAS.get(pid, ())}
    if trat.lower() in proibidas:
        return ""
    return trat


_RE_AO_SENHOR = re.compile(r"\b(?:ao|para\s+o|pro)\s+senhor\b", re.IGNORECASE)
_RE_DO_SENHOR = re.compile(r"\bdo\s+senhor\b", re.IGNORECASE)
_RE_O_SENHOR = re.compile(r"\bo\s+senhor\b", re.IGNORECASE)
_RE_SERVILISMO_VOCATIVO = re.compile(
    r"(?:,\s*)?\b(?:meu\s+)?(?:senhor(?:es)?|mestre|patr[aã]o)\b(?:\s*(?=[,.!?;:]))?",
    re.IGNORECASE,
)


def filtrar_servilismo(texto: str, perfil: str | None = None) -> str:
    """Remove palavras de servilismo proibidas pelo perfil ativo (Contract 1)."""
    bruto = str(texto or "")
    if not bruto.strip():
        return bruto
    pid = perfil if perfil in PERFIS else perfil_ativo_id()
    if not PALAVRAS_SERVILISMO_PROIBIDAS.get(pid):
        return bruto
    tinha_maiuscula = bool(bruto.strip()[:1].isupper())
    limpo = _RE_AO_SENHOR.sub("a você", bruto)
    limpo = _RE_DO_SENHOR.sub("seu", limpo)
    limpo = _RE_O_SENHOR.sub("você", limpo)
    limpo = _RE_SERVILISMO_VOCATIVO.sub("", limpo)
    limpo = re.sub(r"\s+([,.!?;:])", r"\1", limpo)
    limpo = re.sub(r"([,.!?;:])\1+", r"\1", limpo)
    limpo = re.sub(r"^[\s,;:.]+", "", limpo)
    limpo = re.sub(r"\s{2,}", " ", limpo).strip()
    if limpo and tinha_maiuscula and limpo[0].islower():
        limpo = limpo[0].upper() + limpo[1:]
    return limpo


def confirmacao_perfil(acao: str, detalhe: str = "", perfil: str | None = None) -> str:
    """Devolve confirmação curta coerente com o perfil ativo."""
    atual = carregar()
    perfil_id = perfil if perfil in PERFIS else atual.get("perfil", PADRAO)
    if perfil_id not in CONFIRMACOES_PERFIL:
        perfil_id = PADRAO
    texto = CONFIRMACOES_PERFIL[perfil_id].get(acao, "Feito.")
    return f"{texto} ({detalhe})" if detalhe else texto


def tratar_nome(padrao: str = "senhor") -> str:
    return carregar().get("tratamento") or padrao
