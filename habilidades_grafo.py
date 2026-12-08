"""Extrator real e gerador de grafo interativo de habilidades do U.L.T.R.O.N. Desktop."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import cerebro
import fast_path
import ferramentas

DOMINIO_ROTULOS: dict[str, str] = {
    "web_info": "Web & Informação",
    "sistema_apps": "Sistema & Apps",
    "midia_audio": "Mídia & Áudio",
    "janelas_ui_visao": "Janelas, UI & Visão",
    "arquivos": "Arquivos",
    "manutencao_disco": "Manutenção & Disco",
    "obsidian_memoria": "Obsidian & Memória",
    "agenda_lembretes": "Agenda & Lembretes",
    "otimizacao_pc": "Otimização de PC",
    "automacao_fluxos": "Automação & Fluxos",
    "dev_tarefas": "Dev & Tarefas",
    "mobile_bridge": "Ponte Mobile",
}

PERFIS_OFICIAIS: tuple[dict[str, str], ...] = (
    {"id": "ultron", "name": "U.L.T.R.O.N.", "hex": "#D92332"},
    {"id": "jarvis", "name": "J.A.R.V.I.S.", "hex": "#3E8FBF"},
    {"id": "visao", "name": "V.I.S.Ã.O.", "hex": "#F5A623"},
)

# Mapa explícito de ferramentas executadas diretamente pelo roteador Zero-LLM (fast_path.py + cerebro.py)
FAST_PATH_EXEMPLOS: dict[str, tuple[str, ...]] = {
    "abrir_programa": ("abra o spotify", "abrir vscode", "inicie o chrome"),
    "fechar_aplicativo": ("feche o discord", "fechar chrome"),
    "minimizar_janelas": ("minimize tudo", "recolha todas as janelas"),
    "bloquear_tela": ("bloqueie a tela", "travar o pc"),
    "alternar_modo_escuro": ("ative o modo escuro", "ative o modo claro"),
    "info_sistema": ("status do pc", "uso de cpu", "quanto de ram estou usando"),
    "controlar_midia": ("pausar", "proxima musica", "aumentar volume", "mutar"),
    "ajustar_volume": ("volume em 40", "deixe o volume do pc em 70"),
    "ajustar_volume_app": ("coloque o som do spotify em 50", "mute o discord"),
    "ajustar_brilho": ("brilho em 80", "aumentar brilho da tela"),
    "criar_lembrete": ("me lembre em 10 minutos de beber agua", "crie um timer de 15 minutos"),
}

# Conexões operacionais reais entre habilidades (cruzadas e sinergias diretas)
SINERGIAS_OPERACIONAIS: tuple[tuple[str, str, str], ...] = (
    ("abrir_programa", "ajustar_volume_app", "Abre o app e calibra seu canal WASAPI"),
    ("ver_tela", "clicar_em_texto", "Lê o texto visível na tela antes do clique"),
    ("obsidian_buscar", "lembrar_fato", "Cruza notas do cofre com fatos persistidos"),
    ("celular_controlar", "mostrar_na_interface", "Reflete comandos mobile no palco do PC"),
    ("pesquisar_web", "mostrar_na_interface", "Exibe resultados pesquisados direto no palco"),
    ("youtube", "controlar_midia", "Inicia reprodução e controla transporte de mídia"),
    ("spotify_tocar", "ajustar_volume_app", "Reproduz faixa e ajusta volume do Spotify"),
    ("info_hardware", "verificar_protecao_termica", "Monitora sensores e proteção térmica"),
    ("info_sistema", "purgar_memoria_ram", "Diagnostica memória e libera RAM ociosa"),
    ("criar_lembrete", "obsidian_diario", "Registra lembretes no log diário do cofre"),
    ("briefing_matinal", "noticias", "Compõe resumo matinal com manchetes"),
    ("briefing_matinal", "clima", "Integra previsão do tempo no briefing"),
    ("briefing_matinal", "listar_agenda", "Lê compromissos do dia para o briefing"),
    ("procurar_arquivo", "ler_arquivo", "Localiza caminho real antes de ler conteúdo"),
    ("procurar_arquivo", "registrar_programa", "Localiza a pasta do aplicativo e registra o executável no catálogo"),
    ("registrar_programa", "abrir_programa", "Atualiza o caminho personalizado para abrir e ativar Modo jogo"),
    ("ler_arquivo", "obsidian_criar", "Converte leitura de arquivo em nota permanente"),
    ("organizar_arquivos", "desfazer", "Permite reversão segura da última movimentação"),
    ("prever_organizacao", "organizar_arquivos", "Simula organização antes de mover arquivos"),
    ("limpar_disco", "info_sistema", "Confere ganho de espaço livre após limpeza"),
    ("arquivar_capturas_desktop", "ver_tela", "Captura e organiza screenshots do desktop"),
    ("delegar_tarefa", "criar_site", "Executa construção assíncrona em subagente"),
    ("rodar_codigo", "criar_arquivo", "Gera artefatos e valida scripts localmente"),
    ("create_mini_app", "mostrar_na_interface", "Projeta mini-app gerado no palco central"),
    ("executar_fluxo", "agendar_fluxo", "Orquestra rotina manual ou recorrente"),
    ("criar_skill", "usar_skill", "Registra nova skill e aciona no fluxo diário"),
    ("celular_consultar", "briefing_matinal", "Incorpora bateria e avisos do Galaxy A34"),
    ("celular_status", "info_sistema", "Consolida saúde local PC + ponte mobile"),
    ("navegar", "ler_pagina", "Abre URL controlada e extrai conteúdo limpo"),
    ("ler_pagina", "obsidian_anexar", "Salva trechos de artigos no cofre Obsidian"),
    ("fechar_aplicativo", "encerrar_apps_travados", "Encerramento normal ou forçado de processo"),
    ("ajustar_brilho", "ajustar_brilho_e_cor_tela", "Ajuste fino de luminância e temperatura"),
    ("minimizar_janelas", "otimizar_cpu_jogos_reunioes", "Prepara desktop limpo para foco ou jogo"),
    ("abrir_site", "suspender_abas_navegador", "Controla abertura e economia de abas"),
    ("listar_jogos", "otimizar_cpu_jogos_reunioes", "Identifica jogo e prioriza desempenho"),
    ("executar_backup_incremental", "compactar_arquivos", "Empacota e versiona cópias locais"),
    ("webcam_foto", "detectar_objetos", "Captura quadro da câmera para visão computacional"),
    ("detectar_gestos_mao", "controlar_mouse_com_gesto", "Mapeia gestos detectados no cursor"),
    ("controlar_mouse_com_gesto", "clicar", "Executa clique assistido por gesto"),
    ("listar_volumes_apps", "ajustar_volume_app", "Inspeciona sessões WASAPI antes de ajustar"),
)


def _extrair_gatilhos_regex(pattern_text: str) -> list[str]:
    """Converte regex de domínio em lista legível de palavras-chave do roteador."""
    limpo = pattern_text
    limpo = re.sub(r"\\b|\(\?:|\)", " ", limpo)
    limpo = re.sub(r"\[\\s-\]\?", " ", limpo)
    limpo = limpo.replace(r"\s+", " ").replace(r"\s*", " ")
    partes = re.split(r"[|]+", limpo)
    saida: list[str] = []
    vistos: set[str] = set()
    for p in partes:
        token = re.sub(r"[^a-zA-Z0-9À-ÿ\s_-]+", " ", p).strip()
        token = re.sub(r"\s+", " ", token)
        if len(token) < 2 or token in vistos:
            continue
        vistos.add(token)
        saida.append(token)
    return saida


def _extrair_parametros(schema_fn: dict[str, Any]) -> list[dict[str, Any]]:
    params_obj = schema_fn.get("parameters") or {}
    props = params_obj.get("properties") or {}
    obrigatorios = set(params_obj.get("required") or [])
    lista: list[dict[str, Any]] = []
    for pname, meta in props.items():
        if not isinstance(meta, dict):
            continue
        item: dict[str, Any] = {
            "name": str(pname),
            "type": str(meta.get("type") or "any"),
            "required": pname in obrigatorios,
            "description": str(meta.get("description") or "").strip(),
        }
        if isinstance(meta.get("enum"), list) and meta["enum"]:
            item["enum"] = [str(v) for v in meta["enum"]]
        lista.append(item)
    return lista


def build_skills_graph() -> dict[str, Any]:
    """Constrói o grafo completo e real a partir de ferramentas.py, fast_path.py e cerebro.py."""
    schemas = ferramentas.schemas()
    schemas_por_nome: dict[str, dict[str, Any]] = {
        str(item["function"]["name"]): item["function"]
        for item in schemas
        if isinstance(item, dict) and isinstance(item.get("function"), dict) and item["function"].get("name")
    }

    dominios_map: dict[str, tuple[str, ...]] = dict(getattr(ferramentas, "DOMINIOS_FERRAMENTAS", {}))
    tool_to_domain: dict[str, str] = {}
    for dom_id, nomes in dominios_map.items():
        for nome in nomes:
            tool_to_domain[str(nome)] = str(dom_id)

    gatilhos_por_dominio: dict[str, list[str]] = {}
    for dom_id, padrao in getattr(ferramentas, "_PADROES_DOMINIO", ()):
        gatilhos_por_dominio[str(dom_id)] = _extrair_gatilhos_regex(getattr(padrao, "pattern", ""))

    confirmacao_direta = set(getattr(cerebro, "_FERRAMENTAS_CONFIRMACAO_DIRETA", frozenset()))
    fast_path_tools = set(FAST_PATH_EXEMPLOS.keys())

    nodes: list[dict[str, Any]] = [
        {
            "id": "core",
            "kind": "core",
            "label": "Núcleo Central",
            "domain": "core",
            "domainLabel": "Orquestrador",
            "route": "core",
            "fastPath": False,
            "directTurn": False,
            "description": "Núcleo cognitivo local com Fast-Path (< 150ms), roteamento por domínio Zero-LLM e confirmação em 1 turno.",
            "params": [],
            "triggers": list(getattr(fast_path, "_ALIASES_APPS_FASTPATH", {}).keys())[:10],
            "fastPathExamples": [],
        }
    ]

    edges: list[dict[str, Any]] = []
    seen_edges: set[tuple[str, str, str]] = set()

    def _add_edge(src: str, dst: str, kind: str, reason: str = "") -> None:
        key = (src, dst, kind) if src < dst or kind == "domain_tool" or kind == "core_domain" else (dst, src, kind)
        if key in seen_edges:
            return
        seen_edges.add(key)
        edges.append({"source": src, "target": dst, "kind": kind, "reason": reason})

    domains_summary: list[dict[str, Any]] = []
    for dom_id, tool_names in dominios_map.items():
        dom_label = DOMINIO_ROTULOS.get(dom_id, dom_id)
        dom_triggers = gatilhos_por_dominio.get(dom_id, [])
        dom_node_id = f"dom:{dom_id}"
        valid_tools = [n for n in tool_names if n in schemas_por_nome]
        nodes.append(
            {
                "id": dom_node_id,
                "kind": "domain",
                "label": dom_label,
                "domain": dom_id,
                "domainLabel": dom_label,
                "route": "domain",
                "fastPath": any(n in fast_path_tools for n in valid_tools),
                "directTurn": any(n in confirmacao_direta for n in valid_tools),
                "toolCount": len(valid_tools),
                "description": f"Domínio {dom_label} ({len(valid_tools)} habilidades oficiais roteadas via _PADROES_DOMINIO).",
                "params": [],
                "triggers": dom_triggers[:18],
                "fastPathExamples": [],
            }
        )
        _add_edge("core", dom_node_id, "core_domain", f"Roteador de domínio -> {dom_label}")
        domains_summary.append({"id": dom_id, "label": dom_label, "count": len(valid_tools)})

    # Garante inclusão de 100% de ferramentas.schemas()
    tools_emitted: set[str] = set()
    ordered_tool_names = [n for nomes in dominios_map.values() for n in nomes if n in schemas_por_nome]
    for extra in sorted(set(schemas_por_nome.keys()) - set(ordered_tool_names)):
        ordered_tool_names.append(extra)

    for tool_name in ordered_tool_names:
        if tool_name in tools_emitted:
            continue
        tools_emitted.add(tool_name)
        fn = schemas_por_nome[tool_name]
        dom_id = tool_to_domain.get(tool_name, "outros")
        dom_label = DOMINIO_ROTULOS.get(dom_id, dom_id)
        is_fp = tool_name in fast_path_tools
        is_direct = tool_name in confirmacao_direta
        route = "fast_path" if is_fp else ("direct_turn" if is_direct else "llm")

        name_tokens = [tok for tok in tool_name.split("_") if len(tok) >= 3]
        dom_triggers = gatilhos_por_dominio.get(dom_id, [])
        matched_triggers = [
            t for t in dom_triggers
            if t in name_tokens or any(t.startswith(nt[:4]) or nt.startswith(t[:4]) for nt in name_tokens)
        ]
        for t in dom_triggers:
            if len(matched_triggers) >= 8:
                break
            if t not in matched_triggers:
                matched_triggers.append(t)

        nodes.append(
            {
                "id": tool_name,
                "kind": "tool",
                "label": tool_name,
                "domain": dom_id,
                "domainLabel": dom_label,
                "route": route,
                "fastPath": is_fp,
                "directTurn": is_direct,
                "description": str(fn.get("description") or "").strip(),
                "params": _extrair_parametros(fn),
                "triggers": matched_triggers[:10],
                "fastPathExamples": list(FAST_PATH_EXEMPLOS.get(tool_name, ())),
            }
        )
        if f"dom:{dom_id}" in {n["id"] for n in nodes}:
            _add_edge(f"dom:{dom_id}", tool_name, "domain_tool", f"Habilidade do domínio {dom_label}")
        else:
            _add_edge("core", tool_name, "domain_tool", "Habilidade registrada")

    for src, dst, reason in SINERGIAS_OPERACIONAIS:
        if src not in schemas_por_nome or dst not in schemas_por_nome:
            continue
        edge_kind = "cross_domain" if tool_to_domain.get(src) != tool_to_domain.get(dst) else "synergy"
        _add_edge(src, dst, edge_kind, reason)

    deg: dict[str, int] = {n["id"]: 0 for n in nodes}
    for e in edges:
        deg[e["source"]] = deg.get(e["source"], 0) + 1
        deg[e["target"]] = deg.get(e["target"], 0) + 1
    for n in nodes:
        n["degree"] = deg.get(n["id"], 0)

    cross_edges_count = sum(1 for e in edges if e["kind"] in {"cross_domain", "synergy"})
    return {
        "meta": {
            "title": "Atlas Neural de Habilidades · U.L.T.R.O.N. Desktop",
            "totalTools": len(tools_emitted),
            "totalDomains": len(domains_summary),
            "fastPathCount": sum(1 for n in nodes if n["kind"] == "tool" and n["fastPath"]),
            "directTurnCount": sum(1 for n in nodes if n["kind"] == "tool" and n["directTurn"]),
            "synergyEdgesCount": cross_edges_count,
            "domains": domains_summary,
            "profiles": list(PERFIS_OFICIAIS),
        },
        "nodes": nodes,
        "edges": edges,
    }


_HTML_TEMPLATE = """<!doctype html>
<html lang="pt-BR" data-profile="ultron">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="dark">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; connect-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'">
<title>Atlas Neural de Habilidades · U.L.T.R.O.N. Desktop</title>
<style>
:root {
  color-scheme: dark;
  --ink: #07090D;
  --obsidian: rgba(11, 14, 20, 0.84);
  --steel: #252A30;
  --silver: #BFC7CE;
  --text: #F1F5F9;
  --muted: #8C98AC;
  --dim: #5C677A;
  --line: rgba(191, 199, 206, 0.12);
  --line-strong: rgba(191, 199, 206, 0.22);
  --specular: rgba(255, 255, 255, 0.10);
  --core: #D92332;
  --core-wash: color-mix(in srgb, var(--core) 15%, transparent);
  --core-line: color-mix(in srgb, var(--core) 46%, transparent);
  --sans: "Segoe UI Variable Text", "Segoe UI", system-ui, sans-serif;
  --mono: "IBM Plex Mono", "Cascadia Mono", Consolas, ui-monospace, monospace;
  --spring: cubic-bezier(0.22, 1, 0.36, 1);
}
:root[data-profile="ultron"] { --core: #D92332; }
:root[data-profile="jarvis"] { --core: #3E8FBF; }
:root[data-profile="visao"]  { --core: #F5A623; }

* { box-sizing: border-box; }
[hidden] { display: none !important; }
html, body {
  width: 100%; height: 100%; margin: 0; padding: 0;
  background: var(--ink);
  color: var(--text);
  overflow: hidden;
  user-select: none;
  font: 12.5px/1.45 var(--sans);
  -webkit-font-smoothing: antialiased;
}
::-webkit-scrollbar { width: 4px; height: 4px; }
::-webkit-scrollbar-button { display: none; width: 0; height: 0; }
::-webkit-scrollbar-track { background: transparent; }
::-webkit-scrollbar-thumb { background: rgba(191, 199, 206, 0.22); border-radius: 999px; }
::-webkit-scrollbar-thumb:hover { background: var(--core-line); }

button, input, select { font: inherit; color: inherit; }
button { border: 0; background: none; padding: 0; cursor: pointer; }
.tabular-nums { font-variant-numeric: tabular-nums; }

#graphCanvas {
  position: fixed; inset: 0; width: 100vw; height: 100vh; display: block;
  cursor: grab;
}
#graphCanvas.grabbing { cursor: grabbing; }
#graphCanvas.hovering { cursor: pointer; }

.hud-bar {
  position: fixed; left: 16px; right: 16px; top: 14px;
  display: flex; align-items: flex-start; justify-content: space-between; gap: 12px;
  pointer-events: none; z-index: 20;
}
.hud-cluster {
  pointer-events: auto;
  display: flex; align-items: center; gap: 10px;
  padding: 8px 12px; border-radius: 16px;
  background: var(--obsidian);
  backdrop-filter: blur(22px);
  border: 1px solid var(--line);
  border-top-color: var(--specular);
  box-shadow: inset 0 1px 0 var(--specular), 0 16px 36px -14px rgba(0, 0, 0, 0.88);
}

.brand-meta { display: flex; flex-direction: column; gap: 2px; padding-right: 10px; border-right: 1px solid var(--line); }
.brand-title { font: 600 12px/1.1 var(--mono); letter-spacing: .12em; text-transform: uppercase; color: var(--text); }
.brand-stats { font: 500 10.5px/1.2 var(--mono); color: var(--muted); }

.segmented {
  display: inline-flex; align-items: center; gap: 2px;
  padding: 3px; border-radius: 10px;
  background: rgba(7, 9, 13, 0.65); border: 1px solid var(--line);
}
.seg-btn {
  height: 24px; padding: 0 9px; border-radius: 7px;
  font: 600 10px/1 var(--mono); letter-spacing: .06em; text-transform: uppercase;
  color: var(--muted); border: 1px solid transparent;
  transition: color 150ms, background 150ms, border-color 150ms;
}
.seg-btn:hover { color: var(--text); }
.seg-btn[aria-pressed="true"] {
  color: var(--text); background: var(--steel); border-color: var(--line-strong);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.08);
}
.profile-dot {
  display: inline-block; width: 6px; height: 6px; border-radius: 50%; margin-right: 5px;
  vertical-align: 1px;
}

.search-wrap {
  position: relative; display: flex; align-items: center;
  width: 228px; height: 30px; padding: 0 10px; border-radius: 10px;
  background: rgba(7, 9, 13, 0.65); border: 1px solid var(--line);
  gap: 7px; transition: border-color 160ms;
}
.search-wrap:focus-within { border-color: var(--core-line); }
.search-icon { display: grid; place-items: center; color: var(--muted); flex: 0 0 auto; }
.search-wrap input {
  flex: 1 1 0; min-width: 0; border: 0; outline: 0; background: transparent;
  font-size: 11.5px; color: var(--text);
}
.search-wrap input::placeholder { color: var(--dim); }

.hud-btn {
  display: inline-flex; align-items: center; gap: 6px;
  height: 30px; padding: 0 11px; border-radius: 10px;
  background: rgba(37, 42, 48, 0.55); border: 1px solid var(--line);
  color: var(--silver); font: 600 10px/1 var(--mono); letter-spacing: .06em; text-transform: uppercase;
  transition: color 150ms, background 150ms, border-color 150ms;
}
.hud-btn:hover { color: var(--text); background: var(--core-wash); border-color: var(--core-line); }
.hud-btn[aria-pressed="true"] { color: var(--text); background: var(--core-wash); border-color: var(--core-line); }

.hud-bottom {
  position: fixed; left: 16px; bottom: 14px;
  display: flex; align-items: center; gap: 10px; flex-wrap: wrap;
  max-width: calc(100vw - 404px);
  z-index: 20;
}
.domain-select {
  height: 28px; padding: 0 10px; border-radius: 9px;
  background: rgba(7, 9, 13, 0.72); border: 1px solid var(--line);
  color: var(--silver); font: 500 11px/1 var(--sans); outline: none; cursor: pointer;
}
.domain-select:focus { border-color: var(--core-line); }

.legend-row {
  display: inline-flex; align-items: center; gap: 12px;
  padding-left: 8px; border-left: 1px solid var(--line);
  font: 500 10.5px/1 var(--mono); color: var(--muted);
}
.legend-item { display: inline-flex; align-items: center; gap: 5px; }
.glyph-diamond {
  width: 8px; height: 8px; transform: rotate(45deg);
  background: var(--core); border: 1px solid rgba(255, 255, 255, 0.45);
}
.glyph-ring {
  width: 10px; height: 10px; border-radius: 50%;
  border: 1.5px solid var(--silver); box-shadow: 0 0 0 2px rgba(191, 199, 206, 0.25);
}
.glyph-dot { width: 7px; height: 7px; border-radius: 50%; background: var(--silver); }
.glyph-arc { width: 14px; height: 0; border-top: 1.5px dashed var(--core); }

/* Inspetor Técnico Lateral */
.inspector {
  position: fixed; top: 68px; right: 16px; bottom: 14px; width: 356px;
  display: flex; flex-direction: column; gap: 12px;
  padding: 15px 16px; border-radius: 20px;
  background: rgba(9, 12, 18, 0.90);
  backdrop-filter: blur(24px);
  border: 1px solid var(--line-strong);
  border-top-color: var(--specular);
  box-shadow: inset 0 1px 0 var(--specular), 0 24px 52px -14px rgba(0, 0, 0, 0.92);
  z-index: 25;
  transform: translateX(calc(100% + 28px));
  opacity: 0; pointer-events: none;
  transition: transform 320ms var(--spring), opacity 220ms var(--spring);
}
.inspector.open {
  transform: translateX(0); opacity: 1; pointer-events: auto;
}
.insp-head {
  display: flex; align-items: flex-start; justify-content: space-between; gap: 10px;
  padding-bottom: 10px; border-bottom: 1px solid var(--line);
}
.insp-eyebrow { font: 600 9.5px/1.2 var(--mono); letter-spacing: .12em; text-transform: uppercase; color: var(--core); }
.insp-title { margin: 4px 0 0; font: 600 15px/1.2 var(--mono); color: var(--text); word-break: break-word; }
.insp-close {
  width: 26px; height: 26px; border-radius: 999px; flex: 0 0 26px;
  display: grid; place-items: center; color: var(--muted);
  border: 1px solid transparent; transition: color 140ms, background 140ms, border-color 140ms;
}
.insp-close:hover { color: var(--text); background: rgba(255, 255, 255, 0.06); border-color: var(--line); }

.insp-badges { display: flex; flex-wrap: wrap; gap: 5px; }
.badge {
  padding: 3px 8px; border-radius: 999px;
  font: 600 9.5px/1.1 var(--mono); letter-spacing: .06em; text-transform: uppercase;
  background: rgba(37, 42, 48, 0.72); border: 1px solid var(--line); color: var(--silver);
}
.badge.core { background: var(--core-wash); border-color: var(--core-line); color: var(--text); }

.insp-scroll {
  flex: 1 1 0; min-height: 0; overflow-y: auto; padding-right: 4px;
  display: flex; flex-direction: column; gap: 14px;
}
.insp-sec-title {
  margin: 0 0 6px; font: 600 9.5px/1 var(--mono); letter-spacing: .12em;
  text-transform: uppercase; color: var(--muted);
}
.insp-desc { margin: 0; font-size: 12.5px; line-height: 1.5; color: var(--text); user-select: text; }

.param-list { display: flex; flex-direction: column; border-top: 1px solid var(--line); }
.param-row {
  padding: 7px 0; border-bottom: 1px solid var(--line);
  display: flex; flex-direction: column; gap: 3px;
}
.param-top { display: flex; align-items: center; gap: 6px; font: 600 11px/1.2 var(--mono); }
.param-name { color: var(--text); }
.param-type { color: var(--muted); font-weight: 500; }
.param-req { color: var(--core); font-size: 9px; letter-spacing: .08em; text-transform: uppercase; }
.param-desc { font-size: 11px; line-height: 1.4; color: var(--silver); }

.chip-wrap { display: flex; flex-wrap: wrap; gap: 5px; }
.chip {
  padding: 3px 7px; border-radius: 7px;
  background: rgba(37, 42, 48, 0.55); border: 1px solid var(--line);
  font: 500 10.5px/1.2 var(--mono); color: var(--silver);
}

.rel-list { display: flex; flex-direction: column; gap: 5px; }
.rel-btn {
  display: flex; flex-direction: column; align-items: flex-start; gap: 2px;
  width: 100%; padding: 7px 9px; border-radius: 10px; text-align: left;
  background: rgba(37, 42, 48, 0.36); border: 1px solid var(--line);
  transition: background 140ms, border-color 140ms, transform 120ms var(--spring);
}
.rel-btn:hover { background: var(--core-wash); border-color: var(--core-line); transform: translateX(2px); }
.rel-head { display: flex; align-items: center; justify-content: space-between; width: 100%; gap: 6px; }
.rel-name { font: 600 11px/1.2 var(--mono); color: var(--text); }
.rel-dom { font: 500 9.5px/1 var(--mono); color: var(--muted); }
.rel-reason { font-size: 10.5px; color: var(--silver); line-height: 1.3; }

.hover-tip {
  position: fixed; pointer-events: none; z-index: 30;
  padding: 6px 9px; border-radius: 10px;
  background: rgba(7, 9, 13, 0.92); border: 1px solid var(--line-strong);
  box-shadow: 0 10px 24px -8px rgba(0, 0, 0, 0.9);
  font: 500 11px/1.3 var(--sans); color: var(--text);
  max-width: 260px;
}
.hover-tip b { display: block; font: 600 11px/1.2 var(--mono); color: var(--core); margin-bottom: 2px; }
</style>
</head>
<body>
<canvas id="graphCanvas" aria-label="Grafo interativo de habilidades do U.L.T.R.O.N."></canvas>

<header class="hud-bar">
  <div class="hud-cluster">
    <div class="brand-meta">
      <span class="brand-title">Atlas Neural de Habilidades</span>
      <span class="brand-stats tabular-nums" id="statsLine"></span>
    </div>
    <div class="segmented" id="profileSwitch" role="group" aria-label="Perfil de acento visual"></div>
  </div>

  <div class="hud-cluster">
    <label class="search-wrap" aria-label="Buscar habilidade, domínio ou gatilho">
      <span class="search-icon" id="searchIconWrap" aria-hidden="true"></span>
      <input id="searchInput" type="search" spellcheck="false" autocomplete="off" placeholder="Buscar ferramenta, domínio, gatilho...">
    </label>
    <div class="segmented" id="layoutSwitch" role="group" aria-label="Modo de layout">
      <button type="button" class="seg-btn" id="btnOrbital" data-layout="orbital" aria-pressed="true">Orbital</button>
      <button type="button" class="seg-btn" id="btnForce" data-layout="force" aria-pressed="false">Física</button>
    </div>
    <button type="button" class="hud-btn" id="btnReset" title="Resetar câmera e seleção (R)"></button>
    <button type="button" class="hud-btn" id="btnExport" title="Baixar dataset completo em JSON"></button>
  </div>
</header>

<footer class="hud-cluster hud-bottom">
  <div class="segmented" id="routeFilterSwitch" role="group" aria-label="Filtro por rota de execução">
    <button type="button" class="seg-btn" data-route="all" aria-pressed="true">Todas</button>
    <button type="button" class="seg-btn" data-route="fast_path" aria-pressed="false">Fast-Path</button>
    <button type="button" class="seg-btn" data-route="direct_turn" aria-pressed="false">1 Turno Direto</button>
    <button type="button" class="seg-btn" data-route="llm" aria-pressed="false">LLM</button>
  </div>
  <select id="domainSelect" class="domain-select" aria-label="Filtrar por domínio">
    <option value="all">Todos os 12 domínios</option>
  </select>
  <button type="button" class="hud-btn" id="btnSynergies" aria-pressed="true" title="Exibir ou ocultar conexões cruzadas">Sinergias</button>
  <div class="legend-row" aria-label="Legenda visual">
    <span class="legend-item"><i class="glyph-diamond"></i>Fast-Path</span>
    <span class="legend-item"><i class="glyph-ring"></i>1 Turno</span>
    <span class="legend-item"><i class="glyph-dot"></i>LLM</span>
    <span class="legend-item"><i class="glyph-arc"></i>Sinergia</span>
  </div>
</footer>

<aside class="inspector" id="inspector" aria-label="Inspetor técnico de habilidade">
  <div class="insp-head">
    <div>
      <div class="insp-eyebrow" id="inspEyebrow">HABILIDADE</div>
      <h2 class="insp-title" id="inspTitle">--</h2>
    </div>
    <button type="button" class="insp-close" id="inspClose" title="Fechar inspetor (Esc)" aria-label="Fechar inspetor"></button>
  </div>
  <div class="insp-badges" id="inspBadges"></div>
  <div class="insp-scroll" id="inspBody"></div>
</aside>

<div class="hover-tip" id="hoverTip" hidden></div>

<script type="application/json" id="skillsGraphData">__GRAPH_JSON__</script>
<script>
(() => {
  'use strict';

  const DATA = JSON.parse(document.getElementById('skillsGraphData').textContent);
  const SVG_NS = 'http://www.w3.org/2000/svg';
  const ICON_SPECS = {
    search: ['M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14Z', 'm20 20-3.5-3.5'],
    reset: ['M3 12a9 9 0 1 0 3-6.7L3 8', 'M3 3v5h5'],
    download: ['M12 3v12', 'm7 10 5 5 5-5', 'M4 19h16'],
    close: ['M18 6 6 18', 'M6 6l12 12'],
    link: ['M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71', 'M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71'],
  };

  function svgIcon(name, size = 13) {
    const svg = document.createElementNS(SVG_NS, 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('width', String(size));
    svg.setAttribute('height', String(size));
    svg.setAttribute('fill', 'none');
    svg.setAttribute('stroke', 'currentColor');
    svg.setAttribute('stroke-width', '1.5');
    svg.setAttribute('stroke-linecap', 'round');
    svg.setAttribute('stroke-linejoin', 'round');
    for (const d of (ICON_SPECS[name] || [])) {
      const p = document.createElementNS(SVG_NS, 'path');
      p.setAttribute('d', d);
      svg.appendChild(p);
    }
    return svg;
  }

  function el(tag, className, text) {
    const n = document.createElement(tag);
    if (className) n.className = className;
    if (text !== undefined && text !== null) n.textContent = String(text);
    return n;
  }

  // Ícones estáticos
  document.getElementById('searchIconWrap').append(svgIcon('search', 13));
  const btnReset = document.getElementById('btnReset');
  btnReset.append(svgIcon('reset', 13), el('span', '', 'Resetar'));
  const btnExport = document.getElementById('btnExport');
  btnExport.append(svgIcon('download', 13), el('span', '', 'Exportar JSON'));
  document.getElementById('inspClose').append(svgIcon('close', 13));

  // Stats e seletor dos 3 perfis oficiais
  const meta = DATA.meta || {};
  document.getElementById('statsLine').textContent =
    `${meta.totalTools} habilidades · ${meta.totalDomains} domínios · ${meta.fastPathCount} fast-path · ${meta.directTurnCount} 1-turno`;

  let activeProfile = (meta.profiles && meta.profiles[0]) || { id: 'ultron', name: 'U.L.T.R.O.N.', hex: '#D92332' };
  const profileSwitch = document.getElementById('profileSwitch');
  for (const prof of (meta.profiles || [])) {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'seg-btn';
    b.dataset.profile = prof.id;
    b.setAttribute('aria-pressed', String(prof.id === activeProfile.id));
    const dot = el('i', 'profile-dot');
    dot.style.background = prof.hex;
    b.append(dot, document.createTextNode(prof.name));
    b.addEventListener('click', () => {
      activeProfile = prof;
      document.documentElement.dataset.profile = prof.id;
      for (const sibling of profileSwitch.querySelectorAll('.seg-btn')) {
        sibling.setAttribute('aria-pressed', String(sibling.dataset.profile === prof.id));
      }
      scheduleDraw();
    });
    profileSwitch.append(b);
  }

  const domainSelect = document.getElementById('domainSelect');
  for (const d of (meta.domains || [])) {
    const opt = document.createElement('option');
    opt.value = d.id;
    opt.textContent = `${d.label} (${d.count})`;
    domainSelect.append(opt);
  }

  // Estrutura em memória do grafo
  const nodes = DATA.nodes.map(n => ({ ...n, x: 0, y: 0, ox: 0, oy: 0, fx: 0, fy: 0, vx: 0, vy: 0, angle: 0, radius: 7 }));
  const nodeById = new Map(nodes.map(n => [n.id, n]));
  const edges = DATA.edges.map(e => ({ ...e, s: nodeById.get(e.source), t: nodeById.get(e.target) })).filter(e => e.s && e.t);

  const adjacency = new Map(nodes.map(n => [n.id, new Set()]));
  const toolSynergies = new Map(nodes.map(n => [n.id, []]));
  for (const e of edges) {
    adjacency.get(e.s.id).add(e.t.id);
    adjacency.get(e.t.id).add(e.s.id);
    if (e.kind === 'cross_domain' || e.kind === 'synergy') {
      toolSynergies.get(e.s.id).push({ peer: e.t, kind: e.kind, reason: e.reason });
      toolSynergies.get(e.t.id).push({ peer: e.s, kind: e.kind, reason: e.reason });
    }
  }

  // Cálculo Orbital Calibrado (setores angulares proporcionais ao volume do domínio)
  const domainNodes = nodes.filter(n => n.kind === 'domain');
  const totalToolsWeight = domainNodes.reduce((acc, d) => acc + Math.max(4, d.toolCount || 6), 0);
  let cursorAngle = -Math.PI / 2;
  for (const d of domainNodes) {
    const span = (Math.max(4, d.toolCount || 6) / totalToolsWeight) * Math.PI * 2;
    const mid = cursorAngle + span / 2;
    d.angle = mid;
    d.ox = Math.cos(mid) * 188;
    d.oy = Math.sin(mid) * 188;
    d.radius = 15;

    const kids = nodes.filter(n => n.kind === 'tool' && n.domain === d.domain);
    const pad = Math.min(0.06, span * 0.10);
    const usable = Math.max(0.08, span - pad * 2);
    const count = kids.length;
    kids.forEach((tool, idx) => {
      const ratio = count <= 1 ? 0.5 : idx / (count - 1);
      const a = cursorAngle + pad + ratio * usable;
      const tier = idx % 2 === 0 ? 355 : 462;
      tool.angle = a;
      tool.ox = Math.cos(a) * tier;
      tool.oy = Math.sin(a) * tier;
      tool.radius = tool.fastPath ? 8.2 : Math.min(7.8, 5.4 + (tool.degree || 1) * 0.45);
    });
    cursorAngle += span;
  }
  const coreNode = nodeById.get('core');
  if (coreNode) {
    coreNode.ox = 0; coreNode.oy = 0; coreNode.radius = 25;
  }

  for (const n of nodes) {
    n.x = n.ox; n.y = n.oy;
    n.fx = n.ox * 1.08; n.fy = n.oy * 1.08;
  }

  // Estado interativo
  const canvas = document.getElementById('graphCanvas');
  const ctx = canvas.getContext('2d');
  const inspector = document.getElementById('inspector');
  const hoverTip = document.getElementById('hoverTip');

  let viewW = window.innerWidth;
  let viewH = window.innerHeight;
  let dpr = Math.min(window.devicePixelRatio || 1, 2);

  let layoutMode = 'orbital';
  let layoutBlend = 0; // 0 = orbital, 1 = force
  let routeFilter = 'all';
  let domainFilter = 'all';
  let searchTerm = '';
  let showSynergies = true;

  let selectedId = null;
  let hoveredId = null;
  let dragNode = null;
  let panState = null;
  let pointerMoved = false;

  const cam = { x: 0, y: 0, zoom: 0.78, tx: 0, ty: 0, tzoom: 0.78 };

  function fitCamera(animate = true) {
    const inspOffset = selectedId ? -175 : 0;
    const fit = Math.min((viewW - (selectedId ? 430 : 120)) / 1240, (viewH - 140) / 1260);
    const z = Math.max(0.45, Math.min(1.08, fit));
    cam.tx = inspOffset;
    cam.ty = 4;
    cam.tzoom = z;
    if (!animate) {
      cam.x = cam.tx; cam.y = cam.ty; cam.zoom = cam.tzoom;
    }
    scheduleDraw();
  }

  function resizeCanvas() {
    viewW = window.innerWidth;
    viewH = window.innerHeight;
    dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.round(viewW * dpr);
    canvas.height = Math.round(viewH * dpr);
    canvas.style.width = `${viewW}px`;
    canvas.style.height = `${viewH}px`;
    if (!selectedId) fitCamera(false);
    scheduleDraw();
  }
  window.addEventListener('resize', resizeCanvas);

  function screenToWorld(sx, sy) {
    return {
      x: (sx - viewW / 2 - cam.x) / cam.zoom,
      y: (sy - viewH / 2 - cam.y) / cam.zoom,
    };
  }

  function nodeMatchesFilters(n) {
    if (n.kind === 'core') return true;
    if (n.kind === 'domain') {
      return domainFilter === 'all' || n.domain === domainFilter;
    }
    if (domainFilter !== 'all' && n.domain !== domainFilter) return false;
    if (routeFilter === 'fast_path' && !n.fastPath) return false;
    if (routeFilter === 'direct_turn' && !n.directTurn) return false;
    if (routeFilter === 'llm' && (n.fastPath || n.directTurn)) return false;
    if (searchTerm) {
      const hay = `${n.label} ${n.domainLabel} ${n.description} ${(n.triggers || []).join(' ')}`.toLowerCase();
      if (!hay.includes(searchTerm)) return false;
    }
    return true;
  }

  function isNeighbor(idA, idB) {
    if (!idA || !idB) return false;
    if (idA === idB) return true;
    return adjacency.get(idA)?.has(idB) || false;
  }

  // Simulação física estabilizada (damped forces + auto-stop rAF)
  let simEnergy = 0;
  function stepForcePhysics() {
    const repulsion = 7800;
    const damp = 0.82;
    let totalK = 0;

    for (let i = 0; i < nodes.length; i++) {
      const a = nodes[i];
      if (a.kind === 'core') {
        a.fx = 0; a.fy = 0; a.vx = 0; a.vy = 0;
        continue;
      }
      if (dragNode === a) continue;
      // Atração suave ao vetor orbital do próprio domínio para manter legibilidade orgânica
      const anchorScale = a.kind === 'domain' ? 1.06 : 1.16;
      a.vx += (a.ox * anchorScale - a.fx) * 0.015;
      a.vy += (a.oy * anchorScale - a.fy) * 0.015;

      for (let j = i + 1; j < nodes.length; j++) {
        const b = nodes[j];
        const dx = a.fx - b.fx;
        const dy = a.fy - b.fy;
        const d2 = dx * dx + dy * dy + 64;
        if (d2 > 34000) continue;
        const f = repulsion / d2;
        const inv = 1 / Math.sqrt(d2);
        const fx = dx * inv * f;
        const fy = dy * inv * f;
        if (dragNode !== a && a.kind !== 'core') { a.vx += fx * 0.14; a.vy += fy * 0.14; }
        if (dragNode !== b && b.kind !== 'core') { b.vx -= fx * 0.14; b.vy -= fy * 0.14; }
      }
    }

    for (const e of edges) {
      const ideal = e.kind === 'core_domain' ? 195 : (e.kind === 'domain_tool' ? 185 : 220);
      const k = e.kind === 'cross_domain' || e.kind === 'synergy' ? 0.004 : 0.022;
      const dx = e.t.fx - e.s.fx;
      const dy = e.t.fy - e.s.fy;
      const dist = Math.hypot(dx, dy) || 1;
      const pull = (dist - ideal) * k;
      const px = (dx / dist) * pull;
      const py = (dy / dist) * pull;
      if (e.s.kind !== 'core' && dragNode !== e.s) { e.s.vx += px; e.s.vy += py; }
      if (e.t.kind !== 'core' && dragNode !== e.t) { e.t.vx -= px; e.t.vy -= py; }
    }

    for (const n of nodes) {
      if (n.kind === 'core' || dragNode === n) continue;
      n.vx *= damp;
      n.vy *= damp;
      n.fx += n.vx;
      n.fy += n.vy;
      totalK += Math.abs(n.vx) + Math.abs(n.vy);
    }
    simEnergy = totalK;
  }

  let rafId = 0;
  function scheduleDraw() {
    if (!rafId) rafId = requestAnimationFrame(renderFrame);
  }

  function hexToRgba(hex, alpha) {
    const clean = hex.replace('#', '');
    const num = parseInt(clean, 16);
    const r = (num >> 16) & 255;
    const g = (num >> 8) & 255;
    const b = num & 255;
    return `rgba(${r}, ${g}, ${b}, ${alpha})`;
  }

  function renderFrame() {
    rafId = 0;
    let needsMore = false;

    // Interpolação câmera
    const dcx = cam.tx - cam.x;
    const dcy = cam.ty - cam.y;
    const dcz = cam.tzoom - cam.zoom;
    if (Math.abs(dcx) > 0.25 || Math.abs(dcy) > 0.25 || Math.abs(dcz) > 0.001) {
      cam.x += dcx * 0.16;
      cam.y += dcy * 0.16;
      cam.zoom += dcz * 0.16;
      needsMore = true;
    } else {
      cam.x = cam.tx; cam.y = cam.ty; cam.zoom = cam.tzoom;
    }

    // Interpolação Orbital <-> Física
    const targetBlend = layoutMode === 'force' ? 1 : 0;
    if (Math.abs(targetBlend - layoutBlend) > 0.005) {
      layoutBlend += (targetBlend - layoutBlend) * 0.14;
      needsMore = true;
    } else {
      layoutBlend = targetBlend;
    }

    if (layoutMode === 'force' && (simEnergy > 0.12 || dragNode)) {
      stepForcePhysics();
      needsMore = true;
    }

    for (const n of nodes) {
      const tx = n.ox + (n.fx - n.ox) * layoutBlend;
      const ty = n.oy + (n.fy - n.oy) * layoutBlend;
      if (Math.abs(tx - n.x) > 0.15 || Math.abs(ty - n.y) > 0.15) {
        n.x += (tx - n.x) * 0.28;
        n.y += (ty - n.y) * 0.28;
        needsMore = true;
      } else {
        n.x = tx; n.y = ty;
      }
    }

    drawScene();

    if (needsMore) {
      rafId = requestAnimationFrame(renderFrame);
    }
  }

  function drawOctagon(x, y, r) {
    ctx.beginPath();
    for (let i = 0; i < 8; i++) {
      const a = (i * Math.PI) / 4 + Math.PI / 8;
      const px = x + Math.cos(a) * r;
      const py = y + Math.sin(a) * r;
      if (i === 0) ctx.moveTo(px, py);
      else ctx.lineTo(px, py);
    }
    ctx.closePath();
  }

  function drawDiamond(x, y, r) {
    ctx.beginPath();
    ctx.moveTo(x, y - r);
    ctx.lineTo(x + r, y);
    ctx.lineTo(x, y + r);
    ctx.lineTo(x - r, y);
    ctx.closePath();
  }

  function drawScene() {
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, viewW, viewH);

    // Fundo Obsidian + vinheta radial discreta sem brilhos artificiais
    const bg = ctx.createRadialGradient(viewW * 0.5, viewH * 0.5, 40, viewW * 0.5, viewH * 0.5, Math.max(viewW, viewH) * 0.72);
    bg.addColorStop(0, '#0D1118');
    bg.addColorStop(1, '#07090D');
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, viewW, viewH);

    const accent = activeProfile.hex || '#D92332';
    const focusId = hoveredId || selectedId;
    const hasFilter = Boolean(searchTerm || routeFilter !== 'all' || domainFilter !== 'all');

    ctx.save();
    ctx.translate(viewW / 2 + cam.x, viewH / 2 + cam.y);
    ctx.scale(cam.zoom, cam.zoom);

    // Anéis polares de astrolábio (somente referência tática de fundo)
    const rings = [188, 355, 462, 545];
    for (let idx = 0; idx < rings.length; idx++) {
      ctx.beginPath();
      ctx.arc(0, 0, rings[idx], 0, Math.PI * 2);
      ctx.strokeStyle = idx === 3 ? 'rgba(191, 199, 206, 0.08)' : 'rgba(191, 199, 206, 0.05)';
      ctx.lineWidth = 1 / cam.zoom;
      if (idx === 1 || idx === 2) ctx.setLineDash([4 / cam.zoom, 6 / cam.zoom]);
      else ctx.setLineDash([]);
      ctx.stroke();
    }
    ctx.setLineDash([]);

    // Marcações de grau no anel externo
    ctx.strokeStyle = 'rgba(191, 199, 206, 0.08)';
    ctx.lineWidth = 1 / cam.zoom;
    for (let deg = 0; deg < 360; deg += 15) {
      const a = (deg * Math.PI) / 180;
      const r1 = 540;
      const r2 = deg % 45 === 0 ? 553 : 546;
      ctx.beginPath();
      ctx.moveTo(Math.cos(a) * r1, Math.sin(a) * r1);
      ctx.lineTo(Math.cos(a) * r2, Math.sin(a) * r2);
      ctx.stroke();
    }

    // Arestas estruturais + sinergias cruzadas
    for (const e of edges) {
      const isSyn = e.kind === 'cross_domain' || e.kind === 'synergy';
      if (isSyn && !showSynergies) continue;

      const sVis = nodeMatchesFilters(e.s);
      const tVis = nodeMatchesFilters(e.t);
      const connectedToFocus = focusId && (e.s.id === focusId || e.t.id === focusId);

      let alpha;
      if (focusId) {
        alpha = connectedToFocus ? (isSyn ? 0.85 : 0.65) : 0.045;
      } else if (hasFilter) {
        alpha = sVis && tVis ? (isSyn ? 0.42 : 0.34) : 0.03;
      } else {
        alpha = isSyn ? 0.11 : (e.kind === 'core_domain' ? 0.22 : 0.14);
      }

      ctx.beginPath();
      if (isSyn) {
        const mx = (e.s.x + e.t.x) * 0.36;
        const my = (e.s.y + e.t.y) * 0.36;
        ctx.moveTo(e.s.x, e.s.y);
        ctx.quadraticCurveTo(mx, my, e.t.x, e.t.y);
        ctx.setLineDash(connectedToFocus ? [] : [4 / cam.zoom, 5 / cam.zoom]);
        ctx.strokeStyle = hexToRgba(accent, alpha);
        ctx.lineWidth = (connectedToFocus ? 1.7 : 0.9) / cam.zoom;
      } else {
        ctx.setLineDash([]);
        ctx.moveTo(e.s.x, e.s.y);
        ctx.lineTo(e.t.x, e.t.y);
        ctx.strokeStyle = connectedToFocus ? hexToRgba(accent, alpha) : `rgba(191, 199, 206, ${alpha})`;
        ctx.lineWidth = (connectedToFocus ? 1.5 : 0.85) / cam.zoom;
      }
      ctx.stroke();
    }
    ctx.setLineDash([]);

    // Nós
    for (const n of nodes) {
      const matched = nodeMatchesFilters(n);
      const inFocus = !focusId || isNeighbor(focusId, n.id);
      const isSelected = selectedId === n.id;
      const isHovered = hoveredId === n.id;

      let alpha = 1;
      if (focusId && !inFocus) alpha = 0.14;
      else if (hasFilter && !matched) alpha = 0.13;

      ctx.save();
      ctx.globalAlpha = alpha;

      if (n.kind === 'core') {
        ctx.beginPath();
        ctx.arc(n.x, n.y, n.radius + 9, 0, Math.PI * 2);
        ctx.strokeStyle = hexToRgba(accent, 0.38);
        ctx.lineWidth = 1.2 / cam.zoom;
        ctx.stroke();

        ctx.beginPath();
        ctx.arc(n.x, n.y, n.radius, 0, Math.PI * 2);
        ctx.fillStyle = '#0B0F16';
        ctx.fill();
        ctx.strokeStyle = accent;
        ctx.lineWidth = 2.2 / cam.zoom;
        ctx.stroke();

        ctx.beginPath();
        ctx.arc(n.x, n.y, 7, 0, Math.PI * 2);
        ctx.fillStyle = accent;
        ctx.fill();

        ctx.font = '600 10.5px "IBM Plex Mono", Consolas, monospace';
        ctx.textAlign = 'center';
        ctx.textBaseline = 'top';
        ctx.fillStyle = '#F1F5F9';
        ctx.fillText(activeProfile.name, n.x, n.y + n.radius + 12);
      } else if (n.kind === 'domain') {
        drawOctagon(n.x, n.y, n.radius + (isSelected || isHovered ? 2.5 : 0));
        ctx.fillStyle = '#151A22';
        ctx.fill();
        ctx.strokeStyle = isSelected || isHovered ? accent : 'rgba(191, 199, 206, 0.42)';
        ctx.lineWidth = (isSelected || isHovered ? 2 : 1.2) / cam.zoom;
        ctx.stroke();

        // Contagem em tabular dentro do octógono
        ctx.font = '600 9.5px "IBM Plex Mono", Consolas, monospace';
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ctx.fillStyle = '#F1F5F9';
        ctx.fillText(String(n.toolCount || ''), n.x, n.y + 0.5);

        // Rótulo do domínio
        ctx.font = '600 10px "Segoe UI Variable Text", "Segoe UI", sans-serif';
        ctx.textBaseline = 'top';
        ctx.fillStyle = isSelected || isHovered ? '#F1F5F9' : '#BFC7CE';
        ctx.fillText(n.label, n.x, n.y + n.radius + 6);
      } else {
        const r = n.radius + (isSelected || isHovered ? 2.2 : 0);
        if (n.directTurn) {
          ctx.beginPath();
          ctx.arc(n.x, n.y, r + 4.2, 0, Math.PI * 2);
          ctx.strokeStyle = isSelected || isHovered ? accent : 'rgba(191, 199, 206, 0.55)';
          ctx.lineWidth = 1.2 / cam.zoom;
          ctx.stroke();
        }
        if (n.fastPath) {
          drawDiamond(n.x, n.y, r * 1.12);
          ctx.fillStyle = accent;
          ctx.fill();
          ctx.strokeStyle = '#F1F5F9';
          ctx.lineWidth = 1.1 / cam.zoom;
          ctx.stroke();
        } else {
          ctx.beginPath();
          ctx.arc(n.x, n.y, r, 0, Math.PI * 2);
          ctx.fillStyle = isSelected || isHovered ? accent : '#252A30';
          ctx.fill();
          ctx.strokeStyle = isSelected || isHovered ? '#F1F5F9' : 'rgba(191, 199, 206, 0.52)';
          ctx.lineWidth = 1.1 / cam.zoom;
          ctx.stroke();
        }

        // Rótulo calibrado: sempre em seleção/hover/busca/fast-path/direct-turn, todos no modo Orbital, e em zoom aproximado no modo Física
        const inOrbital = layoutMode === 'orbital' && layoutBlend < 0.25;
        const showLabel = isSelected || isHovered || (focusId && inFocus) || (hasFilter && matched)
          || (inOrbital && cam.zoom >= 0.52)
          || (!inOrbital && (n.fastPath || n.directTurn || cam.zoom >= 0.90));
        if (showLabel) {
          ctx.font = `${isSelected || isHovered || n.fastPath ? '600' : '500'} 9.5px "IBM Plex Mono", Consolas, monospace`;
          ctx.fillStyle = isSelected || isHovered ? '#FFFFFF' : (n.fastPath ? '#F1F5F9' : '#BFC7CE');
          if (layoutMode === 'orbital' && layoutBlend < 0.25) {
            const a = n.angle;
            const rightSide = Math.cos(a) >= -0.05;
            ctx.save();
            ctx.translate(n.x, n.y);
            ctx.rotate(rightSide ? a : a + Math.PI);
            ctx.textAlign = rightSide ? 'left' : 'right';
            ctx.textBaseline = 'middle';
            const padX = rightSide ? (r + 7) : -(r + 7);
            ctx.fillText(n.label, padX, 0);
            ctx.restore();
          } else {
            ctx.textAlign = 'center';
            ctx.textBaseline = 'top';
            ctx.fillText(n.label, n.x, n.y + r + 5);
          }
        }
      }
      ctx.restore();
    }

    ctx.restore();
  }

  function findNodeAt(sx, sy) {
    const w = screenToWorld(sx, sy);
    const hitPad = 8 / cam.zoom;
    for (let i = nodes.length - 1; i >= 0; i--) {
      const n = nodes[i];
      const d = Math.hypot(w.x - n.x, w.y - n.y);
      if (d <= n.radius + hitPad) return n;
    }
    return null;
  }

  function openInspector(node) {
    if (!node) {
      inspector.classList.remove('open');
      return;
    }
    document.getElementById('inspEyebrow').textContent =
      node.kind === 'core' ? 'NÚCLEO COGNITIVO' : (node.kind === 'domain' ? 'DOMÍNIO OFICIAL' : node.domainLabel);
    document.getElementById('inspTitle').textContent = node.label;

    const badges = document.getElementById('inspBadges');
    badges.replaceChildren();
    if (node.fastPath) badges.append(el('span', 'badge core', 'FAST-PATH · ZERO-LLM'));
    if (node.directTurn) badges.append(el('span', 'badge core', '1 TURNO DIRETO'));
    if (node.kind === 'tool' && !node.fastPath && !node.directTurn) {
      badges.append(el('span', 'badge', 'FLUXO LLM COMPLETO'));
    }
    if (node.kind === 'domain') badges.append(el('span', 'badge core', `${node.toolCount} HABILIDADES`));
    badges.append(el('span', 'badge tabular-nums', `${node.degree || 0} CONEXÕES`));

    const body = document.getElementById('inspBody');
    body.replaceChildren();

    const descSec = el('div');
    descSec.append(el('h3', 'insp-sec-title', 'Descrição real'), el('p', 'insp-desc', node.description || '--'));
    body.append(descSec);

    if (node.fastPathExamples && node.fastPathExamples.length) {
      const fpSec = el('div');
      fpSec.append(el('h3', 'insp-sec-title', 'Exemplos Fast-Path (< 150ms)'));
      const wrap = el('div', 'chip-wrap');
      for (const ex of node.fastPathExamples) wrap.append(el('span', 'chip', `"${ex}"`));
      fpSec.append(wrap);
      body.append(fpSec);
    }

    if (node.params && node.params.length) {
      const pSec = el('div');
      pSec.append(el('h3', 'insp-sec-title', `Parâmetros do schema (${node.params.length})`));
      const list = el('div', 'param-list');
      for (const p of node.params) {
        const row = el('div', 'param-row');
        const top = el('div', 'param-top');
        top.append(el('span', 'param-name', p.name), el('span', 'param-type', p.type));
        if (p.required) top.append(el('span', 'param-req', 'obrigatório'));
        row.append(top);
        if (p.description) row.append(el('div', 'param-desc', p.description));
        list.append(row);
      }
      pSec.append(list);
      body.append(pSec);
    } else if (node.kind === 'tool') {
      const pSec = el('div');
      pSec.append(el('h3', 'insp-sec-title', 'Parâmetros do schema'), el('p', 'insp-desc', 'Nenhum parâmetro obrigatório ou opcional.'));
      body.append(pSec);
    }

    if (node.triggers && node.triggers.length) {
      const tSec = el('div');
      tSec.append(el('h3', 'insp-sec-title', 'Gatilhos do roteador Zero-LLM'));
      const wrap = el('div', 'chip-wrap');
      for (const tr of node.triggers) wrap.append(el('span', 'chip', tr));
      tSec.append(wrap);
      body.append(tSec);
    }

    const related = node.kind === 'tool'
      ? toolSynergies.get(node.id) || []
      : Array.from(adjacency.get(node.id) || []).map(id => ({ peer: nodeById.get(id), kind: 'struct', reason: '' })).filter(x => x.peer);

    if (related.length) {
      const rSec = el('div');
      rSec.append(el('h3', 'insp-sec-title', `Habilidades relacionadas (${related.length})`));
      const rList = el('div', 'rel-list');
      for (const item of related.slice(0, 18)) {
        const rb = document.createElement('button');
        rb.type = 'button';
        rb.className = 'rel-btn';
        const head = el('div', 'rel-head');
        head.append(el('span', 'rel-name', item.peer.label), el('span', 'rel-dom', item.peer.domainLabel || ''));
        rb.append(head);
        if (item.reason) rb.append(el('span', 'rel-reason', item.reason));
        rb.addEventListener('click', () => selectNode(item.peer, true));
        rList.append(rb);
      }
      rSec.append(rList);
      body.append(rSec);
    }

    inspector.classList.add('open');
  }

  function selectNode(node, focusCamera = true) {
    selectedId = node ? node.id : null;
    openInspector(node);
    if (node && focusCamera) {
      const targetZoom = Math.max(cam.zoom, node.kind === 'tool' ? 1.15 : 0.92);
      cam.tzoom = targetZoom;
      cam.tx = -node.x * targetZoom - 175;
      cam.ty = -node.y * targetZoom;
    } else if (!node) {
      fitCamera(true);
    }
    scheduleDraw();
  }

  // Exposição controlada para captura/inspeção programática sem usar eval externo
  window.__skillsGraphApi = Object.freeze({
    selectById: id => selectNode(nodeById.get(id) || null, true),
    setLayout: mode => switchLayout(mode),
    setProfile: id => profileSwitch.querySelector(`[data-profile="${id}"]`)?.click(),
  });

  // Eventos de mouse/ponteiro
  canvas.addEventListener('pointerdown', e => {
    pointerMoved = false;
    const hit = findNodeAt(e.clientX, e.clientY);
    if (hit && layoutMode === 'force' && hit.kind !== 'core') {
      dragNode = hit;
      canvas.classList.add('grabbing');
      canvas.setPointerCapture(e.pointerId);
      scheduleDraw();
      return;
    }
    panState = { sx: e.clientX, sy: e.clientY, cx: cam.tx, cy: cam.ty };
    canvas.classList.add('grabbing');
    canvas.setPointerCapture(e.pointerId);
  });

  canvas.addEventListener('pointermove', e => {
    if (dragNode) {
      pointerMoved = true;
      const w = screenToWorld(e.clientX, e.clientY);
      dragNode.fx = w.x; dragNode.fy = w.y;
      dragNode.x = w.x; dragNode.y = w.y;
      dragNode.vx = 0; dragNode.vy = 0;
      simEnergy = 5;
      scheduleDraw();
      return;
    }
    if (panState) {
      const dx = e.clientX - panState.sx;
      const dy = e.clientY - panState.sy;
      if (Math.hypot(dx, dy) > 4) pointerMoved = true;
      cam.x = panState.cx + dx; cam.tx = cam.x;
      cam.y = panState.cy + dy; cam.ty = cam.y;
      scheduleDraw();
      return;
    }

    const hit = findNodeAt(e.clientX, e.clientY);
    const nextHover = hit ? hit.id : null;
    if (nextHover !== hoveredId) {
      hoveredId = nextHover;
      canvas.classList.toggle('hovering', Boolean(hit));
      scheduleDraw();
    }
    if (hit) {
      hoverTip.replaceChildren(
        el('b', '', hit.label),
        document.createTextNode(`${hit.domainLabel} · ${hit.fastPath ? 'Fast-Path' : hit.directTurn ? '1 Turno' : 'LLM'}`),
      );
      hoverTip.style.left = `${Math.min(viewW - 270, e.clientX + 14)}px`;
      hoverTip.style.top = `${Math.min(viewH - 70, e.clientY + 14)}px`;
      hoverTip.hidden = false;
    } else {
      hoverTip.hidden = true;
    }
  });

  canvas.addEventListener('pointerup', e => {
    const wasMoved = pointerMoved;
    dragNode = null;
    panState = null;
    canvas.classList.remove('grabbing');
    try { canvas.releasePointerCapture(e.pointerId); } catch {}
    if (!wasMoved) {
      const hit = findNodeAt(e.clientX, e.clientY);
      selectNode(hit, Boolean(hit));
    }
  });

  canvas.addEventListener('wheel', e => {
    e.preventDefault();
    const factor = e.deltaY < 0 ? 1.12 : 0.89;
    const nextZoom = Math.max(0.32, Math.min(2.6, cam.tzoom * factor));
    const wx = (e.clientX - viewW / 2 - cam.x) / cam.zoom;
    const wy = (e.clientY - viewH / 2 - cam.y) / cam.zoom;
    cam.tzoom = nextZoom;
    cam.tx = e.clientX - viewW / 2 - wx * nextZoom;
    cam.ty = e.clientY - viewH / 2 - wy * nextZoom;
    scheduleDraw();
  }, { passive: false });

  function switchLayout(mode) {
    layoutMode = mode === 'force' ? 'force' : 'orbital';
    document.getElementById('btnOrbital').setAttribute('aria-pressed', String(layoutMode === 'orbital'));
    document.getElementById('btnForce').setAttribute('aria-pressed', String(layoutMode === 'force'));
    if (layoutMode === 'force') {
      simEnergy = 8;
      for (let i = 0; i < 45; i++) stepForcePhysics();
    }
    scheduleDraw();
  }

  document.getElementById('btnOrbital').addEventListener('click', () => switchLayout('orbital'));
  document.getElementById('btnForce').addEventListener('click', () => switchLayout('force'));

  document.getElementById('searchInput').addEventListener('input', e => {
    searchTerm = String(e.target.value || '').trim().toLowerCase();
    scheduleDraw();
  });

  document.getElementById('routeFilterSwitch').addEventListener('click', e => {
    const btn = e.target.closest?.('[data-route]');
    if (!btn) return;
    routeFilter = btn.dataset.route;
    for (const s of document.querySelectorAll('#routeFilterSwitch .seg-btn')) {
      s.setAttribute('aria-pressed', String(s.dataset.route === routeFilter));
    }
    scheduleDraw();
  });

  domainSelect.addEventListener('change', e => {
    domainFilter = e.target.value || 'all';
    scheduleDraw();
  });

  const btnSynergies = document.getElementById('btnSynergies');
  btnSynergies.addEventListener('click', () => {
    showSynergies = !showSynergies;
    btnSynergies.setAttribute('aria-pressed', String(showSynergies));
    scheduleDraw();
  });

  btnReset.addEventListener('click', () => selectNode(null, true));
  document.getElementById('inspClose').addEventListener('click', () => selectNode(null, true));

  btnExport.addEventListener('click', () => {
    const blob = new Blob([JSON.stringify(DATA, null, 2)], { type: 'application/json;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'ultron-skills-graph.json';
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });

  window.addEventListener('keydown', e => {
    if (e.key === 'Escape' && selectedId) selectNode(null, true);
    else if ((e.key === 'r' || e.key === 'R') && document.activeElement?.tagName !== 'INPUT') selectNode(null, true);
  });

  window.addEventListener('beforeunload', () => {
    if (rafId) {
      cancelAnimationFrame(rafId);
      rafId = 0;
    }
  });

  resizeCanvas();
  fitCamera(false);
  scheduleDraw();
})();
</script>
</body>
</html>
"""


def render_standalone_html(graph: dict[str, Any] | None = None) -> str:
    """Renderiza o artefato HTML standalone completo sem inline eval ou innerHTML."""
    dados = graph if graph is not None else build_skills_graph()
    payload_json = json.dumps(dados, ensure_ascii=False).replace("</", "<\\/")
    return _HTML_TEMPLATE.replace("__GRAPH_JSON__", payload_json)


def write_standalone_html(output_path: Path | None = None) -> Path:
    """Gera e grava o artefato HTML standalone em disco."""
    target = Path(output_path) if output_path is not None else (Path(__file__).resolve().parent / "docs" / "grafo-habilidades.html")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(render_standalone_html(), encoding="utf-8")
    return target


def main() -> int:
    destino = write_standalone_html()
    grafo = build_skills_graph()
    meta = grafo["meta"]
    print(
        f"Grafo gerado em {destino} "
        f"({meta['totalTools']} habilidades, {meta['totalDomains']} domínios, "
        f"{meta['fastPathCount']} fast-path, {meta['directTurnCount']} 1-turno, "
        f"{meta['synergyEdgesCount']} conexões operacionais)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
