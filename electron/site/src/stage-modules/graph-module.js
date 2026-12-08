// Módulo IStageModule: Grafo Neural Interativo de Habilidades (124+ tools) & Notas .md (1-2 Hops).
import { resolveActiveProfile } from './profile-adapter.js';
import { createSvgIcon } from './svg-icons.js';
import { applyObsidianPanelStyle } from './text-effects.js';

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

function extractWikiLinks(markdown) {
  const links = [];
  const text = String(markdown || '');
  for (const m of text.matchAll(/\[\[([^\]]+)\]\]/g)) {
    const target = m[1].split('|')[0].trim();
    if (target) links.push(target);
  }
  for (const m of text.matchAll(/(?:^|\s)#([a-zA-Z0-9_-]{2,28})/g)) {
    links.push(`#${m[1]}`);
  }
  return links;
}

function slugKey(raw) {
  return String(raw || '')
    .trim()
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[^a-z0-9_-]+/g, '-');
}

export function buildGraphFromData(raw, activeProfile = null) {
  const prof = resolveActiveProfile(activeProfile || 'ultron');
  const nodesMap = new Map();
  const edges = [];
  const edgeKeys = new Set();

  const addNode = (id, label, group, summary, extra = false) => {
    const cleanId = String(id || '').trim();
    if (!cleanId || nodesMap.has(cleanId)) return;
    nodesMap.set(cleanId, {
      id: cleanId,
      label: String(label || cleanId).slice(0, 34),
      group: group || 'nota.md',
      summary: String(summary || label || ''),
      extra,
      x: (Math.random() - 0.5) * 260,
      y: (Math.random() - 0.5) * 180,
      vx: 0,
      vy: 0,
    });
  };

  const addEdge = (a, b) => {
    if (!a || !b || a === b || !nodesMap.has(a) || !nodesMap.has(b)) return;
    const key = a < b ? `${a}::${b}` : `${b}::${a}`;
    if (edgeKeys.has(key)) return;
    edgeKeys.add(key);
    edges.push([a, b]);
  };

  const baseNodes = [
    { id: 'core', label: prof.displayName, group: 'nucleo', summary: `Núcleo local (${prof.displayName}) e orquestrador principal.` },
    { id: 'memoria', label: 'Memória Local', group: 'memoria', summary: 'Fatos, lembretes e contexto persistido.' },
    { id: 'skills', label: 'Skills & Fluxos', group: 'skills', summary: 'Automação modular aprovada pelo usuário.' },
    { id: 'mobile', label: 'Ponte Mobile', group: 'canal', summary: 'Sincronização HMAC LAN/Tailscale.' },
    { id: 'hardware', label: 'Telemetria PC', group: 'sistema', summary: 'CPU, RAM, disco e proteção térmica.' },
    { id: 'notas-md', label: 'Cofre .md', group: 'nota.md', summary: 'Notas Markdown locais com conexões 1-2 hops.' },
  ];
  for (const n of baseNodes) addNode(n.id, n.label, n.group, n.summary, false);
  for (const [a, b] of [
    ['core', 'memoria'],
    ['core', 'skills'],
    ['core', 'mobile'],
    ['core', 'hardware'],
    ['core', 'notas-md'],
    ['memoria', 'notas-md'],
    ['skills', 'mobile'],
  ]) {
    addEdge(a, b);
  }

  const notes = Array.isArray(raw?.notes) ? raw.notes.slice(0, 18) : [];
  const noteTitleMap = new Map();
  const noteEntries = notes.map((n, i) => {
    const title = String(n?.title || n?.relativePath || `Nota ${i + 1}`).trim();
    const id = `md-${slugKey(n?.id || title || i)}`;
    const cleanTitle = title.replace(/\.md$/i, '');
    noteTitleMap.set(slugKey(cleanTitle), id);
    if (n?.id) noteTitleMap.set(slugKey(n.id), id);
    return { n, i, title, cleanTitle, id, body: String(n?.body || n?.summary || '') };
  });
  for (const entry of noteEntries) {
    addNode(entry.id, `${entry.cleanTitle}.md`, 'nota.md', entry.body.slice(0, 140) || entry.title, false);
    addEdge('notas-md', entry.id);
  }
  for (const entry of noteEntries) {
    for (const ref of extractWikiLinks(entry.body)) {
      const refSlug = slugKey(ref.replace(/\.md$/i, ''));
      const refId = (!ref.startsWith('#') && noteTitleMap.get(refSlug)) || `md-${slugKey(ref)}`;
      addNode(refId, ref, ref.startsWith('#') ? 'tag' : 'nota.md', `Referência ${ref}`, entry.i >= 6);
      addEdge(entry.id, refId);
    }
  }

  const fatos = Array.isArray(raw?.fatos) ? raw.fatos.slice(0, 12) : [];
  for (let i = 0; i < fatos.length; i += 1) {
    const f = fatos[i];
    const texto = String(f?.texto || f?.fato || f || '').trim();
    if (!texto) continue;
    const id = `fato-${f?.id || i}`;
    addNode(id, texto.slice(0, 26), 'memoria', texto, i >= 5);
    addEdge('memoria', id);
  }

  const skills = Array.isArray(raw?.skills) ? raw.skills.slice(0, 10) : [];
  for (let i = 0; i < skills.length; i += 1) {
    const s = skills[i];
    const slug = String(s?.slug || s?.id || i);
    const id = `skill-${slug}`;
    addNode(id, s?.nome || s?.title || slug, 'skills', s?.descricao || s?.description || slug, i >= 4);
    addEdge('skills', id);
  }

  const tasks = Array.isArray(raw?.tasks) ? raw.tasks.slice(0, 6) : [];
  for (let i = 0; i < tasks.length; i += 1) {
    const t = tasks[i];
    const id = `task-${t?.id || i}`;
    addNode(id, t?.objetivo || t?.perfil_nome || `Tarefa ${i + 1}`, 'tarefa', `${t?.status || 'ativa'}: ${t?.objetivo || ''}`, i >= 3);
    addEdge('core', id);
  }

  return { nodes: [...nodesMap.values()], edges };
}

export function computeHopDistances(edges, rootId, maxHops = 2) {
  const adj = new Map();
  for (const [a, b] of edges) {
    if (!adj.has(a)) adj.set(a, []);
    if (!adj.has(b)) adj.set(b, []);
    adj.get(a).push(b);
    adj.get(b).push(a);
  }
  const dist = new Map([[rootId, 0]]);
  const queue = [rootId];
  while (queue.length > 0) {
    const cur = queue.shift();
    const d = dist.get(cur);
    if (d >= maxHops) continue;
    for (const nxt of adj.get(cur) || []) {
      if (!dist.has(nxt)) {
        dist.set(nxt, d + 1);
        queue.push(nxt);
      }
    }
  }
  return dist;
}

function hexToRgba(hex, alpha) {
  const clean = String(hex || '#D92332').replace('#', '');
  if (clean.length !== 6) return `rgba(217, 35, 50, ${alpha})`;
  const num = parseInt(clean, 16);
  return `rgba(${(num >> 16) & 255}, ${(num >> 8) & 255}, ${num & 255}, ${alpha})`;
}

export const graphModule = {
  id: 'graph',
  kind: 'graph',
  title: 'Grafo .md',
  icon: '◎',

  mount(container, ctx) {
    const wrap = el('div', 'stage-mod stage-mod-graph');

    // Barra superior de controle
    const toolbar = el('div', 'stage-mod-bar sg-toolbar');
    applyObsidianPanelStyle(toolbar, { radius: '12px' });

    const modeSeg = el('div', 'sg-seg');
    const skillsTabBtn = el('button', 'sg-seg-btn', 'Habilidades');
    const notesTabBtn = el('button', 'sg-seg-btn', 'Notas .md');
    for (const b of [skillsTabBtn, notesTabBtn]) b.type = 'button';
    modeSeg.append(skillsTabBtn, notesTabBtn);

    const searchInput = el('input', 'stage-mod-input sg-search');
    searchInput.type = 'search';
    searchInput.placeholder = 'Buscar habilidade, domínio ou gatilho...';
    searchInput.setAttribute('aria-label', 'Buscar nó no grafo');

    // Controles específicos do modo Habilidades
    const layoutSeg = el('div', 'sg-seg');
    const orbitalBtn = el('button', 'sg-seg-btn', 'Orbital');
    const forceBtn = el('button', 'sg-seg-btn', 'Física');
    for (const b of [orbitalBtn, forceBtn]) b.type = 'button';
    layoutSeg.append(orbitalBtn, forceBtn);

    const synergiesBtn = el('button', 'ghost tiny sg-btn', 'Sinergias');
    const exportBtn = el('button', 'ghost tiny sg-btn');
    exportBtn.append(createSvgIcon('download', { size: 12 }), el('span', '', 'JSON'));

    // Controles específicos do modo Notas .md
    const hop1Btn = el('button', 'ghost tiny', '1-hop');
    const hop2Btn = el('button', 'ghost tiny', '2-hop');
    const expandBtn = el('button', 'ghost tiny', 'todos');
    const refreshBtn = el('button', 'ghost tiny', 'atualizar');

    const resetBtn = el('button', 'ghost tiny sg-btn');
    resetBtn.append(createSvgIcon('reset', { size: 12 }), el('span', '', 'Centralizar'));

    for (const b of [synergiesBtn, exportBtn, hop1Btn, hop2Btn, expandBtn, refreshBtn, resetBtn]) {
      b.type = 'button';
    }

    const statsBadge = el('span', 'sg-stats tabular-nums', 'Carregando grafo...');

    toolbar.append(
      modeSeg,
      searchInput,
      layoutSeg,
      synergiesBtn,
      hop1Btn,
      hop2Btn,
      expandBtn,
      refreshBtn,
      resetBtn,
      exportBtn,
      statsBadge,
    );

    // Corpo central (Canvas HiDPI + Inspetor técnico retrátil)
    const stageBody = el('div', 'sg-stage-body');
    const canvasWrap = el('div', 'sg-canvas-wrap');
    const canvas = document.createElement('canvas');
    canvas.className = 'stage-mod-canvas sg-canvas';
    applyObsidianPanelStyle(canvas, { radius: '12px' });

    const hoverTip = el('div', 'sg-hover-tip');
    hoverTip.hidden = true;
    canvasWrap.append(canvas, hoverTip);

    const inspector = el('aside', 'sg-inspector');
    inspector.hidden = true;
    const inspHead = el('div', 'sg-insp-head');
    const inspTitles = el('div');
    const inspEyebrow = el('div', 'sg-insp-eyebrow', 'HABILIDADE');
    const inspTitle = el('h3', 'sg-insp-title', '--');
    inspTitles.append(inspEyebrow, inspTitle);
    const inspClose = el('button', 'sg-insp-close');
    inspClose.type = 'button';
    inspClose.setAttribute('aria-label', 'Fechar inspetor');
    inspClose.append(createSvgIcon('close', { size: 13 }));
    inspHead.append(inspTitles, inspClose);
    const inspBadges = el('div', 'sg-insp-badges');
    const inspScroll = el('div', 'sg-insp-scroll');
    inspector.append(inspHead, inspBadges, inspScroll);

    stageBody.append(canvasWrap, inspector);

    // Rodapé compacto (filtros de rota/domínio em Habilidades + detailBar em Notas .md)
    const bottomBar = el('div', 'stage-mod-bar sg-bottom-bar');
    applyObsidianPanelStyle(bottomBar, { radius: '10px' });

    const routeSeg = el('div', 'sg-seg');
    const routeBtns = [
      ['all', 'Todas'],
      ['fast_path', 'Fast-Path'],
      ['direct_turn', '1 Turno'],
      ['llm', 'LLM'],
    ].map(([val, label]) => {
      const b = el('button', 'sg-seg-btn', label);
      b.type = 'button';
      b.dataset.route = val;
      return b;
    });
    routeSeg.append(...routeBtns);

    const domainSelect = el('select', 'sg-select');
    domainSelect.setAttribute('aria-label', 'Filtrar por domínio');
    const allDomOpt = el('option', '', 'Todos os domínios');
    allDomOpt.value = 'all';
    domainSelect.append(allDomOpt);

    const legend = el('div', 'sg-legend');
    const lItems = [
      ['sg-glyph-diamond', 'Fast-Path'],
      ['sg-glyph-ring', '1 Turno'],
      ['sg-glyph-dot', 'LLM'],
      ['sg-glyph-arc', 'Sinergia'],
    ];
    for (const [cls, label] of lItems) {
      const item = el('span', 'sg-legend-item');
      item.append(el('i', cls), el('span', '', label));
      legend.append(item);
    }

    bottomBar.append(routeSeg, domainSelect, legend);

    const detailBar = el('div', 'stage-mod-detail', 'Clique em um nó .md para navegar na vizinhança de 1–2 hops.');
    applyObsidianPanelStyle(detailBar, { radius: '8px' });
    detailBar.style.padding = '8px 10px';

    wrap.append(toolbar, stageBody, bottomBar, detailBar);
    container.replaceChildren(wrap);

    const c = canvas.getContext?.('2d');

    let viewMode = 'skills'; // 'skills' | 'notes'
    let alive = true;
    let raf = 0;

    // ── Estado do Atlas de Habilidades ──────────────────────────────────────
    let rawSkillsPayload = null;
    let sNodes = [];
    let sNodeById = new Map();
    let sEdges = [];
    let sAdj = new Map();
    let sSynergies = new Map();
    let sLayoutMode = 'orbital'; // 'orbital' | 'force'
    let sLayoutBlend = 0;
    let sRouteFilter = 'all';
    let sDomainFilter = 'all';
    let sSearch = '';
    let sShowSynergies = true;
    let sSelectedId = null;
    let sHoveredId = null;
    let sDragNode = null;
    let sSimEnergy = 0;
    const sCam = { x: 0, y: 0, zoom: 0.62, tx: 0, ty: 0, tzoom: 0.62 };

    // ── Estado do Grafo .md (1-2 hops) ──────────────────────────────────────
    let notesGraph = buildGraphFromData(null, ctx?.getActiveProfile?.());
    let maxHopView = 2;
    let nZoom = 1;
    let nPanX = 0;
    let nPanY = 0;
    let nHoveredId = null;
    let nSelectedId = 'core';
    let nDragNode = null;

    let panState = null;
    let pointerMoved = false;
    let lastPtr = { x: 0, y: 0 };

    function activeCoreHex() {
      const prof = resolveActiveProfile(ctx?.getActiveProfile?.() || 'ultron');
      let hex = prof.primaryHex || '#D92332';
      try {
        const cssCore = getComputedStyle(document.documentElement).getPropertyValue('--core').trim();
        if (cssCore) hex = cssCore;
      } catch {}
      return { hex, name: prof.displayName };
    }

    function canvasMetrics() {
      const rect = canvas.getBoundingClientRect?.() || { left: 0, top: 0, width: 760, height: 440 };
      return {
        left: rect.left || 0,
        top: rect.top || 0,
        width: Math.max(240, rect.width || 760),
        height: Math.max(200, rect.height || 440),
      };
    }

    function stopRaf() {
      if (raf && typeof cancelAnimationFrame === 'function') {
        cancelAnimationFrame(raf);
      }
      raf = 0;
    }

    function scheduleDraw() {
      if (!alive || !c || typeof requestAnimationFrame !== 'function') return;
      if (!raf) raf = requestAnimationFrame(tick);
    }

    function buildSkillsIndex(payload) {
      rawSkillsPayload = payload;
      const nodesIn = Array.isArray(payload?.nodes) ? payload.nodes : [];
      const edgesIn = Array.isArray(payload?.edges) ? payload.edges : [];
      const prof = activeCoreHex();

      sNodes = nodesIn.map(n => ({
        ...n,
        label: n.kind === 'core' ? prof.name : String(n.label || n.id),
        x: 0,
        y: 0,
        ox: 0,
        oy: 0,
        fx: 0,
        fy: 0,
        vx: 0,
        vy: 0,
        angle: 0,
        radius: n.kind === 'core' ? 23 : (n.kind === 'domain' ? 14 : (n.fastPath ? 7.8 : 6.2)),
      }));
      sNodeById = new Map(sNodes.map(n => [n.id, n]));
      sEdges = edgesIn
        .map(e => ({ ...e, s: sNodeById.get(e.source), t: sNodeById.get(e.target) }))
        .filter(e => e.s && e.t);

      sAdj = new Map(sNodes.map(n => [n.id, new Set()]));
      sSynergies = new Map(sNodes.map(n => [n.id, []]));
      for (const e of sEdges) {
        sAdj.get(e.s.id).add(e.t.id);
        sAdj.get(e.t.id).add(e.s.id);
        if (e.kind === 'cross_domain' || e.kind === 'synergy') {
          sSynergies.get(e.s.id).push({ peer: e.t, kind: e.kind, reason: e.reason });
          sSynergies.get(e.t.id).push({ peer: e.s, kind: e.kind, reason: e.reason });
        }
      }

      // Distribuição Orbital Calibrada
      const domainNodes = sNodes.filter(n => n.kind === 'domain');
      const totalWeight = domainNodes.reduce((acc, d) => acc + Math.max(4, d.toolCount || 6), 0) || 1;
      let cursor = -Math.PI / 2;
      for (const d of domainNodes) {
        const span = (Math.max(4, d.toolCount || 6) / totalWeight) * Math.PI * 2;
        const mid = cursor + span / 2;
        d.angle = mid;
        d.ox = Math.cos(mid) * 180;
        d.oy = Math.sin(mid) * 180;
        const kids = sNodes.filter(n => n.kind === 'tool' && n.domain === d.domain);
        const pad = Math.min(0.06, span * 0.10);
        const usable = Math.max(0.08, span - pad * 2);
        kids.forEach((tool, idx) => {
          const ratio = kids.length <= 1 ? 0.5 : idx / (kids.length - 1);
          const a = cursor + pad + ratio * usable;
          const tier = idx % 2 === 0 ? 342 : 446;
          tool.angle = a;
          tool.ox = Math.cos(a) * tier;
          tool.oy = Math.sin(a) * tier;
        });
        cursor += span;
      }
      for (const n of sNodes) {
        n.x = n.ox;
        n.y = n.oy;
        n.fx = n.ox * 1.14;
        n.fy = n.oy * 1.14;
      }

      // Atualiza select de domínios
      domainSelect.replaceChildren(allDomOpt);
      for (const d of (payload?.meta?.domains || [])) {
        const opt = el('option', '', `${d.label} (${d.count})`);
        opt.value = d.id;
        domainSelect.append(opt);
      }

      const meta = payload?.meta || {};
      statsBadge.textContent = `${meta.totalTools || 0} tools · ${meta.totalDomains || 0} domínios · ${meta.fastPathCount || 0} fast-path`;
      fitSkillsCamera(false);
    }

    function fitSkillsCamera(animate = true) {
      const m = canvasMetrics();
      const fit = Math.min((m.width - 80) / 1180, (m.height - 60) / 1180);
      const z = Math.max(0.36, Math.min(1.05, fit));
      sCam.tx = 0;
      sCam.ty = 0;
      sCam.tzoom = z;
      if (!animate) {
        sCam.x = sCam.tx;
        sCam.y = sCam.ty;
        sCam.zoom = sCam.tzoom;
      }
      scheduleDraw();
    }

    function syncToolbarVisibility() {
      const isSkills = viewMode === 'skills';
      skillsTabBtn.setAttribute('aria-pressed', String(isSkills));
      notesTabBtn.setAttribute('aria-pressed', String(!isSkills));

      searchInput.placeholder = isSkills
        ? 'Buscar habilidade, domínio ou gatilho...'
        : 'Buscar nota .md ou nó (ex: memória, skills)…';

      layoutSeg.hidden = !isSkills;
      synergiesBtn.hidden = !isSkills;
      exportBtn.hidden = !isSkills;
      statsBadge.hidden = !isSkills;
      bottomBar.hidden = !isSkills;
      if (!isSkills) inspector.hidden = true;

      hop1Btn.hidden = isSkills;
      hop2Btn.hidden = isSkills;
      expandBtn.hidden = isSkills;
      refreshBtn.hidden = isSkills;
      detailBar.hidden = isSkills;

      orbitalBtn.setAttribute('aria-pressed', String(sLayoutMode === 'orbital'));
      forceBtn.setAttribute('aria-pressed', String(sLayoutMode === 'force'));
      synergiesBtn.setAttribute('aria-pressed', String(sShowSynergies));
      for (const rb of routeBtns) {
        rb.setAttribute('aria-pressed', String(rb.dataset.route === sRouteFilter));
      }
      hop1Btn.setAttribute('aria-pressed', String(maxHopView === 1));
      hop2Btn.setAttribute('aria-pressed', String(maxHopView === 2));
      expandBtn.setAttribute('aria-pressed', String(!Number.isFinite(maxHopView)));
    }

    function openSkillsInspector(node) {
      if (!node || viewMode !== 'skills') {
        inspector.hidden = true;
        return;
      }
      inspEyebrow.textContent = node.kind === 'core'
        ? 'NÚCLEO COGNITIVO'
        : (node.kind === 'domain' ? 'DOMÍNIO OFICIAL' : (node.domainLabel || 'HABILIDADE'));
      inspTitle.textContent = node.label;

      inspBadges.replaceChildren();
      if (node.fastPath) inspBadges.append(el('span', 'sg-badge core', 'FAST-PATH · ZERO-LLM'));
      if (node.directTurn) inspBadges.append(el('span', 'sg-badge core', '1 TURNO DIRETO'));
      if (node.kind === 'tool' && !node.fastPath && !node.directTurn) {
        inspBadges.append(el('span', 'sg-badge', 'LLM COMPLETO'));
      }
      if (node.kind === 'domain') inspBadges.append(el('span', 'sg-badge core', `${node.toolCount || 0} HABILIDADES`));
      inspBadges.append(el('span', 'sg-badge tabular-nums', `${node.degree || 0} CONEXÕES`));

      inspScroll.replaceChildren();
      const descSec = el('div');
      descSec.append(el('h4', 'sg-sec-title', 'Descrição real'), el('p', 'sg-desc', node.description || '--'));
      inspScroll.append(descSec);

      if (Array.isArray(node.fastPathExamples) && node.fastPathExamples.length) {
        const fpSec = el('div');
        fpSec.append(el('h4', 'sg-sec-title', 'Exemplos Fast-Path (< 150ms)'));
        const wrapChips = el('div', 'sg-chip-wrap');
        for (const ex of node.fastPathExamples) wrapChips.append(el('span', 'sg-chip', `"${ex}"`));
        fpSec.append(wrapChips);
        inspScroll.append(fpSec);
      }

      if (Array.isArray(node.params) && node.params.length) {
        const pSec = el('div');
        pSec.append(el('h4', 'sg-sec-title', `Parâmetros (${node.params.length})`));
        const list = el('div', 'sg-param-list');
        for (const p of node.params) {
          const row = el('div', 'sg-param-row');
          const top = el('div', 'sg-param-top');
          top.append(el('span', 'sg-param-name', p.name), el('span', 'sg-param-type', p.type));
          if (p.required) top.append(el('span', 'sg-param-req', 'obrigatório'));
          row.append(top);
          if (p.description) row.append(el('div', 'sg-param-desc', p.description));
          list.append(row);
        }
        pSec.append(list);
        inspScroll.append(pSec);
      }

      if (Array.isArray(node.triggers) && node.triggers.length) {
        const tSec = el('div');
        tSec.append(el('h4', 'sg-sec-title', 'Gatilhos do roteador Zero-LLM'));
        const wrapChips = el('div', 'sg-chip-wrap');
        for (const tr of node.triggers) wrapChips.append(el('span', 'sg-chip', tr));
        tSec.append(wrapChips);
        inspScroll.append(tSec);
      }

      const related = node.kind === 'tool'
        ? (sSynergies.get(node.id) || [])
        : Array.from(sAdj.get(node.id) || []).map(id => ({ peer: sNodeById.get(id), reason: '' })).filter(x => x.peer);

      if (related.length) {
        const rSec = el('div');
        rSec.append(el('h4', 'sg-sec-title', `Habilidades relacionadas (${related.length})`));
        const rList = el('div', 'sg-rel-list');
        for (const item of related.slice(0, 16)) {
          const rb = el('button', 'sg-rel-btn');
          rb.type = 'button';
          const rh = el('div', 'sg-rel-head');
          rh.append(el('span', 'sg-rel-name', item.peer.label), el('span', 'sg-rel-dom', item.peer.domainLabel || ''));
          rb.append(rh);
          if (item.reason) rb.append(el('span', 'sg-rel-reason', item.reason));
          rb.addEventListener('click', () => selectSkillsNode(item.peer, true));
          rList.append(rb);
        }
        rSec.append(rList);
        inspScroll.append(rSec);
      }

      inspector.hidden = false;
    }

    function selectSkillsNode(node, focusCamera = true) {
      sSelectedId = node ? node.id : null;
      openSkillsInspector(node);
      if (node && focusCamera) {
        const z = Math.max(sCam.zoom, node.kind === 'tool' ? 0.95 : 0.78);
        sCam.tzoom = z;
        sCam.tx = -node.x * z;
        sCam.ty = -node.y * z;
      } else if (!node) {
        fitSkillsCamera(true);
      }
      scheduleDraw();
    }

    function skillMatches(n) {
      if (n.kind === 'core') return true;
      if (n.kind === 'domain') return sDomainFilter === 'all' || n.domain === sDomainFilter;
      if (sDomainFilter !== 'all' && n.domain !== sDomainFilter) return false;
      if (sRouteFilter === 'fast_path' && !n.fastPath) return false;
      if (sRouteFilter === 'direct_turn' && !n.directTurn) return false;
      if (sRouteFilter === 'llm' && (n.fastPath || n.directTurn)) return false;
      if (sSearch) {
        const hay = `${n.label} ${n.domainLabel} ${n.description} ${(n.triggers || []).join(' ')}`.toLowerCase();
        if (!hay.includes(sSearch)) return false;
      }
      return true;
    }

    function stepSkillsForce() {
      const repulsion = 7800;
      const damp = 0.82;
      let totalK = 0;

      for (let i = 0; i < sNodes.length; i += 1) {
        const a = sNodes[i];
        if (a.kind === 'core') {
          a.fx = 0; a.fy = 0; a.vx = 0; a.vy = 0;
          continue;
        }
        if (sDragNode !== a) {
          const sc = a.kind === 'domain' ? 1.06 : 1.16;
          a.vx += (a.ox * sc - a.fx) * 0.015;
          a.vy += (a.oy * sc - a.fy) * 0.015;
        }
        for (let j = i + 1; j < sNodes.length; j += 1) {
          const b = sNodes[j];
          const dx = a.fx - b.fx;
          const dy = a.fy - b.fy;
          const d2 = dx * dx + dy * dy + 64;
          if (d2 > 34000) continue;
          const f = repulsion / d2;
          const inv = 1 / Math.sqrt(d2);
          const fx = dx * inv * f;
          const fy = dy * inv * f;
          if (sDragNode !== a && a.kind !== 'core') { a.vx += fx * 0.14; a.vy += fy * 0.14; }
          if (sDragNode !== b && b.kind !== 'core') { b.vx -= fx * 0.14; b.vy -= fy * 0.14; }
        }
      }

      for (const e of sEdges) {
        const ideal = e.kind === 'core_domain' ? 185 : (e.kind === 'domain_tool' ? 175 : 210);
        const k = e.kind === 'cross_domain' || e.kind === 'synergy' ? 0.004 : 0.022;
        const dx = e.t.fx - e.s.fx;
        const dy = e.t.fy - e.s.fy;
        const dist = Math.hypot(dx, dy) || 1;
        const pull = (dist - ideal) * k;
        const px = (dx / dist) * pull;
        const py = (dy / dist) * pull;
        if (e.s.kind !== 'core' && sDragNode !== e.s) { e.s.vx += px; e.s.vy += py; }
        if (e.t.kind !== 'core' && sDragNode !== e.t) { e.t.vx -= px; e.t.vy -= py; }
      }

      for (const n of sNodes) {
        if (n.kind === 'core' || sDragNode === n) continue;
        n.vx *= damp;
        n.vy *= damp;
        n.fx += n.vx;
        n.fy += n.vy;
        totalK += Math.abs(n.vx) + Math.abs(n.vy);
      }
      sSimEnergy = totalK;
    }

    function drawOctagon(x, y, r) {
      c.beginPath();
      for (let i = 0; i < 8; i += 1) {
        const a = (i * Math.PI) / 4 + Math.PI / 8;
        const px = x + Math.cos(a) * r;
        const py = y + Math.sin(a) * r;
        if (i === 0) c.moveTo(px, py);
        else c.lineTo(px, py);
      }
      c.closePath();
    }

    function drawDiamond(x, y, r) {
      c.beginPath();
      c.moveTo(x, y - r);
      c.lineTo(x + r, y);
      c.lineTo(x, y + r);
      c.lineTo(x - r, y);
      c.closePath();
    }

    function drawSkillsFrame() {
      const { width, height } = canvasMetrics();
      const dpr = Math.min(2, window.devicePixelRatio || 1);
      if (canvas.width !== Math.round(width * dpr) || canvas.height !== Math.round(height * dpr)) {
        canvas.width = Math.round(width * dpr);
        canvas.height = Math.round(height * dpr);
      }

      const { hex: accent, name: profName } = activeCoreHex();
      const focusId = sHoveredId || sSelectedId;
      const hasFilter = Boolean(sSearch || sRouteFilter !== 'all' || sDomainFilter !== 'all');

      c.setTransform(dpr, 0, 0, dpr, 0, 0);
      c.clearRect(0, 0, width, height);

      c.save();
      c.translate(width / 2 + sCam.x, height / 2 + sCam.y);
      c.scale(sCam.zoom, sCam.zoom);

      // Anéis polares do Astrolábio
      const rings = [180, 342, 446, 528];
      for (let i = 0; i < rings.length; i += 1) {
        c.beginPath();
        c.arc(0, 0, rings[i], 0, Math.PI * 2);
        c.strokeStyle = i === 3 ? 'rgba(191, 199, 206, 0.08)' : 'rgba(191, 199, 206, 0.045)';
        c.lineWidth = 1 / sCam.zoom;
        c.setLineDash(i === 1 || i === 2 ? [4 / sCam.zoom, 6 / sCam.zoom] : []);
        c.stroke();
      }
      c.setLineDash([]);

      for (const e of sEdges) {
        const isSyn = e.kind === 'cross_domain' || e.kind === 'synergy';
        if (isSyn && !sShowSynergies) continue;
        const sVis = skillMatches(e.s);
        const tVis = skillMatches(e.t);
        const connected = focusId && (e.s.id === focusId || e.t.id === focusId);

        let alpha;
        if (focusId) alpha = connected ? (isSyn ? 0.86 : 0.68) : 0.045;
        else if (hasFilter) alpha = sVis && tVis ? (isSyn ? 0.44 : 0.34) : 0.03;
        else alpha = isSyn ? 0.12 : (e.kind === 'core_domain' ? 0.22 : 0.14);

        c.beginPath();
        if (isSyn) {
          const mx = (e.s.x + e.t.x) * 0.36;
          const my = (e.s.y + e.t.y) * 0.36;
          c.moveTo(e.s.x, e.s.y);
          c.quadraticCurveTo(mx, my, e.t.x, e.t.y);
          c.setLineDash(connected ? [] : [4 / sCam.zoom, 5 / sCam.zoom]);
          c.strokeStyle = hexToRgba(accent, alpha);
          c.lineWidth = (connected ? 1.7 : 0.9) / sCam.zoom;
        } else {
          c.setLineDash([]);
          c.moveTo(e.s.x, e.s.y);
          c.lineTo(e.t.x, e.t.y);
          c.strokeStyle = connected ? hexToRgba(accent, alpha) : `rgba(191, 199, 206, ${alpha})`;
          c.lineWidth = (connected ? 1.5 : 0.85) / sCam.zoom;
        }
        c.stroke();
      }
      c.setLineDash([]);

      for (const n of sNodes) {
        const matched = skillMatches(n);
        const inFocus = !focusId || n.id === focusId || sAdj.get(focusId)?.has(n.id);
        const isSel = sSelectedId === n.id;
        const isHov = sHoveredId === n.id;
        let alpha = 1;
        if (focusId && !inFocus) alpha = 0.14;
        else if (hasFilter && !matched) alpha = 0.13;

        c.save();
        c.globalAlpha = alpha;
        if (n.kind === 'core') {
          c.beginPath();
          c.arc(n.x, n.y, n.radius + 8, 0, Math.PI * 2);
          c.strokeStyle = hexToRgba(accent, 0.38);
          c.lineWidth = 1.2 / sCam.zoom;
          c.stroke();

          c.beginPath();
          c.arc(n.x, n.y, n.radius, 0, Math.PI * 2);
          c.fillStyle = '#0B0F16';
          c.fill();
          c.strokeStyle = accent;
          c.lineWidth = 2.1 / sCam.zoom;
          c.stroke();

          c.beginPath();
          c.arc(n.x, n.y, 6.5, 0, Math.PI * 2);
          c.fillStyle = accent;
          c.fill();

          c.font = '600 10px "IBM Plex Mono", Consolas, monospace';
          c.textAlign = 'center';
          c.textBaseline = 'top';
          c.fillStyle = '#F1F5F9';
          c.fillText(profName, n.x, n.y + n.radius + 10);
        } else if (n.kind === 'domain') {
          drawOctagon(n.x, n.y, n.radius + (isSel || isHov ? 2 : 0));
          c.fillStyle = '#151A22';
          c.fill();
          c.strokeStyle = isSel || isHov ? accent : 'rgba(191, 199, 206, 0.42)';
          c.lineWidth = (isSel || isHov ? 1.8 : 1.1) / sCam.zoom;
          c.stroke();

          c.font = '600 9px "IBM Plex Mono", Consolas, monospace';
          c.textAlign = 'center';
          c.textBaseline = 'middle';
          c.fillStyle = '#F1F5F9';
          c.fillText(String(n.toolCount || ''), n.x, n.y + 0.5);

          c.font = '600 9.5px "Segoe UI", sans-serif';
          c.textBaseline = 'top';
          c.fillStyle = isSel || isHov ? '#F1F5F9' : '#BFC7CE';
          c.fillText(n.label, n.x, n.y + n.radius + 5);
        } else {
          const r = n.radius + (isSel || isHov ? 2 : 0);
          if (n.directTurn) {
            c.beginPath();
            c.arc(n.x, n.y, r + 3.8, 0, Math.PI * 2);
            c.strokeStyle = isSel || isHov ? accent : 'rgba(191, 199, 206, 0.55)';
            c.lineWidth = 1.1 / sCam.zoom;
            c.stroke();
          }
          if (n.fastPath) {
            drawDiamond(n.x, n.y, r * 1.12);
            c.fillStyle = accent;
            c.fill();
            c.strokeStyle = '#F1F5F9';
            c.lineWidth = 1.05 / sCam.zoom;
            c.stroke();
          } else {
            c.beginPath();
            c.arc(n.x, n.y, r, 0, Math.PI * 2);
            c.fillStyle = isSel || isHov ? accent : '#252A30';
            c.fill();
            c.strokeStyle = isSel || isHov ? '#F1F5F9' : 'rgba(191, 199, 206, 0.50)';
            c.lineWidth = 1.05 / sCam.zoom;
            c.stroke();
          }

          const inOrbital = sLayoutMode === 'orbital' && sLayoutBlend < 0.25;
          const showLabel = isSel || isHov || (focusId && inFocus) || (hasFilter && matched)
            || (inOrbital && sCam.zoom >= 0.44)
            || (!inOrbital && (n.fastPath || n.directTurn || sCam.zoom >= 0.86));
          if (showLabel) {
            c.font = `${isSel || isHov || n.fastPath ? '600' : '500'} 9.5px "IBM Plex Mono", Consolas, monospace`;
            c.fillStyle = isSel || isHov ? '#FFFFFF' : (n.fastPath ? '#F1F5F9' : '#BFC7CE');
            if (inOrbital) {
              const a = n.angle;
              const rightSide = Math.cos(a) >= -0.05;
              c.save();
              c.translate(n.x, n.y);
              c.rotate(rightSide ? a : a + Math.PI);
              c.textAlign = rightSide ? 'left' : 'right';
              c.textBaseline = 'middle';
              c.fillText(n.label, rightSide ? (r + 6) : -(r + 6), 0);
              c.restore();
            } else {
              c.textAlign = 'center';
              c.textBaseline = 'top';
              c.fillText(n.label, n.x, n.y + r + 5);
            }
          }
        }
        c.restore();
      }

      c.restore();
    }

    // ── Loop Notas .md (1-2 hops) ───────────────────────────────────────────
    function currentDistances() {
      const root = nHoveredId || nSelectedId || 'core';
      return computeHopDistances(notesGraph.edges, root, Number.isFinite(maxHopView) ? maxHopView : 8);
    }

    function visibleNotesNodes() {
      if (!Number.isFinite(maxHopView)) return notesGraph.nodes;
      const dist = computeHopDistances(notesGraph.edges, nSelectedId || 'core', maxHopView);
      const filtered = notesGraph.nodes.filter(n => dist.has(n.id));
      return filtered.length ? filtered : notesGraph.nodes;
    }

    function stepNotesPhysics(nodes, visibleSet) {
      const kRepulse = 2400;
      const kSpring = 0.018;
      const restLen = 96;
      const damping = 0.84;
      let kinetic = 0;

      for (let i = 0; i < nodes.length; i += 1) {
        const a = nodes[i];
        if (a === nDragNode) continue;
        a.vx += -a.x * 0.008;
        a.vy += -a.y * 0.008;
        for (let j = i + 1; j < nodes.length; j += 1) {
          const b = nodes[j];
          const dx = a.x - b.x;
          const dy = a.y - b.y;
          const dist2 = Math.max(120, dx * dx + dy * dy);
          const dist = Math.sqrt(dist2);
          const f = kRepulse / dist2;
          const fx = (dx / dist) * f;
          const fy = (dy / dist) * f;
          if (a !== nDragNode) { a.vx += fx; a.vy += fy; }
          if (b !== nDragNode) { b.vx -= fx; b.vy -= fy; }
        }
      }

      const byId = new Map(nodes.map(n => [n.id, n]));
      for (const [idA, idB] of notesGraph.edges) {
        if (!visibleSet.has(idA) || !visibleSet.has(idB)) continue;
        const a = byId.get(idA);
        const b = byId.get(idB);
        if (!a || !b) continue;
        const dx = b.x - a.x;
        const dy = b.y - a.y;
        const dist = Math.hypot(dx, dy) || 1;
        const f = (dist - restLen) * kSpring;
        const fx = (dx / dist) * f;
        const fy = (dy / dist) * f;
        if (a !== nDragNode) { a.vx += fx; a.vy += fy; }
        if (b !== nDragNode) { b.vx -= fx; b.vy -= fy; }
      }

      for (const n of nodes) {
        if (n === nDragNode) continue;
        n.vx *= damping;
        n.vy *= damping;
        n.x += Math.max(-8, Math.min(8, n.vx));
        n.y += Math.max(-8, Math.min(8, n.vy));
        kinetic += Math.abs(n.vx) + Math.abs(n.vy);
      }
      return kinetic;
    }

    function drawNotesFrame() {
      const { width, height } = canvasMetrics();
      const dpr = Math.min(2, window.devicePixelRatio || 1);
      if (canvas.width !== Math.round(width * dpr) || canvas.height !== Math.round(height * dpr)) {
        canvas.width = Math.round(width * dpr);
        canvas.height = Math.round(height * dpr);
      }

      const nodes = visibleNotesNodes();
      const visibleSet = new Set(nodes.map(n => n.id));
      const kinetic = stepNotesPhysics(nodes, visibleSet);
      const { hex: coreColor } = activeCoreHex();
      const activeFocusId = nHoveredId || nSelectedId;
      const hopMap = currentDistances();

      c.setTransform(1, 0, 0, 1, 0, 0);
      c.clearRect(0, 0, canvas.width, canvas.height);
      c.scale(dpr, dpr);
      c.save();
      c.translate(width / 2 + nPanX, height / 2 + nPanY);
      c.scale(nZoom, nZoom);

      const byId = new Map(nodes.map(n => [n.id, n]));
      for (const [idA, idB] of notesGraph.edges) {
        if (!visibleSet.has(idA) || !visibleSet.has(idB)) continue;
        const a = byId.get(idA);
        const b = byId.get(idB);
        if (!a || !b) continue;
        const isOneHop = idA === activeFocusId || idB === activeFocusId;
        const isTwoHop = hopMap.has(idA) && hopMap.has(idB);
        c.strokeStyle = isOneHop
          ? coreColor
          : (isTwoHop ? 'rgba(191, 199, 206, 0.34)' : 'rgba(191, 199, 206, 0.14)');
        c.lineWidth = isOneHop ? 1.8 / nZoom : 1 / nZoom;
        c.beginPath();
        c.moveTo(a.x, a.y);
        c.lineTo(b.x, b.y);
        c.stroke();
      }

      for (const n of nodes) {
        const isFocus = n.id === activeFocusId;
        const hop = hopMap.get(n.id);
        const radius = (n.id === 'core' ? 11 : (n.group === 'nota.md' ? 8 : 7)) / Math.sqrt(nZoom);
        c.globalAlpha = hop === 0 || hop === 1 ? 1 : (hop === 2 ? 0.72 : 0.25);
        c.fillStyle = isFocus || n.group === 'nucleo' ? coreColor : (n.group === 'nota.md' ? '#BFC7CE' : '#e2e8f0');
        c.beginPath();
        c.arc(n.x, n.y, radius, 0, Math.PI * 2);
        c.fill();
        if (isFocus) {
          c.strokeStyle = '#ffffff';
          c.lineWidth = 1.6 / nZoom;
          c.stroke();
        }
        c.font = `${Math.max(10, Math.round(11 / Math.sqrt(nZoom)))}px "Segoe UI", sans-serif`;
        c.fillStyle = '#f0f4fa';
        c.textAlign = 'center';
        c.fillText(n.label, n.x, n.y + radius + 13 / Math.sqrt(nZoom));
      }
      c.restore();
      c.globalAlpha = 1;
      return kinetic > 0.12 || Boolean(nDragNode);
    }

    function tick() {
      raf = 0;
      if (!alive || !c) return;
      let needsMore = false;

      if (viewMode === 'skills') {
        const dcx = sCam.tx - sCam.x;
        const dcy = sCam.ty - sCam.y;
        const dcz = sCam.tzoom - sCam.zoom;
        if (Math.abs(dcx) > 0.25 || Math.abs(dcy) > 0.25 || Math.abs(dcz) > 0.001) {
          sCam.x += dcx * 0.16;
          sCam.y += dcy * 0.16;
          sCam.zoom += dcz * 0.16;
          needsMore = true;
        } else {
          sCam.x = sCam.tx; sCam.y = sCam.ty; sCam.zoom = sCam.tzoom;
        }

        const targetBlend = sLayoutMode === 'force' ? 1 : 0;
        if (Math.abs(targetBlend - sLayoutBlend) > 0.005) {
          sLayoutBlend += (targetBlend - sLayoutBlend) * 0.14;
          needsMore = true;
        } else {
          sLayoutBlend = targetBlend;
        }

        if (sLayoutMode === 'force' && (sSimEnergy > 0.12 || sDragNode)) {
          stepSkillsForce();
          needsMore = true;
        }

        for (const n of sNodes) {
          const tx = n.ox + (n.fx - n.ox) * sLayoutBlend;
          const ty = n.oy + (n.fy - n.oy) * sLayoutBlend;
          if (Math.abs(tx - n.x) > 0.15 || Math.abs(ty - n.y) > 0.15) {
            n.x += (tx - n.x) * 0.28;
            n.y += (ty - n.y) * 0.28;
            needsMore = true;
          } else {
            n.x = tx;
            n.y = ty;
          }
        }
        drawSkillsFrame();
      } else {
        needsMore = drawNotesFrame();
      }

      if (needsMore && typeof requestAnimationFrame === 'function') {
        raf = requestAnimationFrame(tick);
      }
    }

    function pickSkillsNode(sx, sy) {
      const m = canvasMetrics();
      const wx = (sx - m.width / 2 - sCam.x) / sCam.zoom;
      const wy = (sy - m.height / 2 - sCam.y) / sCam.zoom;
      const pad = 8 / sCam.zoom;
      for (let i = sNodes.length - 1; i >= 0; i -= 1) {
        const n = sNodes[i];
        if (Math.hypot(wx - n.x, wy - n.y) <= n.radius + pad) return n;
      }
      return null;
    }

    function pickNotesNode(sx, sy) {
      const m = canvasMetrics();
      const wx = (sx - m.width / 2 - nPanX) / nZoom;
      const wy = (sy - m.height / 2 - nPanY) / nZoom;
      let best = null;
      let bestDist = 24 / nZoom;
      for (const n of visibleNotesNodes()) {
        const d = Math.hypot(n.x - wx, n.y - wy);
        if (d < bestDist) {
          bestDist = d;
          best = n;
        }
      }
      return best;
    }

    function focusNotesNode(query) {
      const q = String(query || '').trim().toLowerCase();
      if (!q) return false;
      const found = notesGraph.nodes.find(n =>
        n.label.toLowerCase().includes(q)
        || n.id.toLowerCase().includes(q)
        || n.group.toLowerCase().includes(q),
      );
      if (!found) {
        detailBar.textContent = `Nó "${query}" não encontrado no grafo.`;
        return false;
      }
      nSelectedId = found.id;
      nHoveredId = found.id;
      nPanX = -found.x * nZoom;
      nPanY = -found.y * nZoom;
      detailBar.textContent = `${found.label} [${found.group}] — ${found.summary}`;
      scheduleDraw();
      return true;
    }

    const onPointerDown = ev => {
      const m = canvasMetrics();
      const sx = ev.clientX - m.left;
      const sy = ev.clientY - m.top;
      pointerMoved = false;
      lastPtr = { x: ev.clientX, y: ev.clientY };

      if (viewMode === 'skills') {
        const hit = pickSkillsNode(sx, sy);
        if (hit && sLayoutMode === 'force' && hit.kind !== 'core') {
          sDragNode = hit;
          canvas.setPointerCapture?.(ev.pointerId);
          scheduleDraw();
          return;
        }
        panState = { sx: ev.clientX, sy: ev.clientY, cx: sCam.tx, cy: sCam.ty };
      } else {
        const hit = pickNotesNode(sx, sy);
        if (hit) {
          nDragNode = hit;
          nSelectedId = hit.id;
          const hopDist = computeHopDistances(notesGraph.edges, hit.id, 2);
          detailBar.textContent = `${hit.label} [${hit.group}] · ${hopDist.size - 1} conexões (1-2 hops) — ${hit.summary}`;
          scheduleDraw();
        } else {
          panState = { sx: ev.clientX, sy: ev.clientY, cx: nPanX, cy: nPanY };
        }
      }
      canvas.setPointerCapture?.(ev.pointerId);
    };

    const onPointerMove = ev => {
      const m = canvasMetrics();
      const sx = ev.clientX - m.left;
      const sy = ev.clientY - m.top;

      if (viewMode === 'skills') {
        if (sDragNode) {
          pointerMoved = true;
          const wx = (sx - m.width / 2 - sCam.x) / sCam.zoom;
          const wy = (sy - m.height / 2 - sCam.y) / sCam.zoom;
          sDragNode.fx = wx; sDragNode.fy = wy;
          sDragNode.x = wx; sDragNode.y = wy;
          sDragNode.vx = 0; sDragNode.vy = 0;
          sSimEnergy = 5;
          scheduleDraw();
          return;
        }
        if (panState) {
          const dx = ev.clientX - panState.sx;
          const dy = ev.clientY - panState.sy;
          if (Math.hypot(dx, dy) > 4) pointerMoved = true;
          sCam.x = panState.cx + dx; sCam.tx = sCam.x;
          sCam.y = panState.cy + dy; sCam.ty = sCam.y;
          scheduleDraw();
          return;
        }
        const hit = pickSkillsNode(sx, sy);
        const nextHov = hit ? hit.id : null;
        if (nextHov !== sHoveredId) {
          sHoveredId = nextHov;
          canvas.style.cursor = hit ? 'pointer' : 'grab';
          scheduleDraw();
        }
        if (hit) {
          hoverTip.replaceChildren(
            el('b', '', hit.label),
            el('span', '', `${hit.domainLabel || ''} · ${hit.fastPath ? 'Fast-Path' : hit.directTurn ? '1 Turno' : 'LLM'}`),
          );
          hoverTip.style.left = `${Math.min(m.width - 230, Math.max(8, sx + 12))}px`;
          hoverTip.style.top = `${Math.min(m.height - 64, Math.max(8, sy + 12))}px`;
          hoverTip.hidden = false;
        } else {
          hoverTip.hidden = true;
        }
      } else {
        if (nDragNode) {
          const wx = (sx - m.width / 2 - nPanX) / nZoom;
          const wy = (sy - m.height / 2 - nPanY) / nZoom;
          nDragNode.x = wx; nDragNode.y = wy;
          nDragNode.vx = 0; nDragNode.vy = 0;
          scheduleDraw();
          return;
        }
        if (panState) {
          nPanX += ev.clientX - lastPtr.x;
          nPanY += ev.clientY - lastPtr.y;
          lastPtr = { x: ev.clientX, y: ev.clientY };
          scheduleDraw();
          return;
        }
        const hit = pickNotesNode(sx, sy);
        if ((hit ? hit.id : null) !== nHoveredId) {
          nHoveredId = hit ? hit.id : null;
          canvas.style.cursor = hit ? 'grab' : 'default';
          scheduleDraw();
        }
      }
    };

    const onPointerUp = ev => {
      const wasMoved = pointerMoved;
      const hadSkillDrag = Boolean(sDragNode);
      sDragNode = null;
      nDragNode = null;
      panState = null;
      try { canvas.releasePointerCapture?.(ev.pointerId); } catch {}
      if (viewMode === 'skills' && !wasMoved && !hadSkillDrag) {
        const m = canvasMetrics();
        const hit = pickSkillsNode(ev.clientX - m.left, ev.clientY - m.top);
        selectSkillsNode(hit, Boolean(hit));
      }
    };

    const onWheel = ev => {
      ev.preventDefault?.();
      const factor = ev.deltaY < 0 ? 1.12 : 0.89;
      if (viewMode === 'skills') {
        const m = canvasMetrics();
        const sx = ev.clientX - m.left;
        const sy = ev.clientY - m.top;
        const nextZoom = Math.max(0.32, Math.min(2.6, sCam.tzoom * factor));
        const wx = (sx - m.width / 2 - sCam.x) / sCam.zoom;
        const wy = (sy - m.height / 2 - sCam.y) / sCam.zoom;
        sCam.tzoom = nextZoom;
        sCam.tx = sx - m.width / 2 - wx * nextZoom;
        sCam.ty = sy - m.height / 2 - wy * nextZoom;
        scheduleDraw();
      } else {
        nZoom = Math.max(0.45, Math.min(2.6, nZoom * factor));
        scheduleDraw();
      }
    };

    canvas.addEventListener?.('pointerdown', onPointerDown);
    canvas.addEventListener?.('pointermove', onPointerMove);
    canvas.addEventListener?.('pointerup', onPointerUp);
    canvas.addEventListener?.('pointercancel', onPointerUp);
    canvas.addEventListener?.('wheel', onWheel, { passive: false });

    const onResize = () => {
      if (viewMode === 'skills' && !sSelectedId) fitSkillsCamera(false);
      else scheduleDraw();
    };
    window?.addEventListener?.('resize', onResize);

    async function loadSkills() {
      if (typeof ctx?.loadSkillsGraph !== 'function') {
        statsBadge.textContent = 'Modo local';
        return;
      }
      try {
        const data = await ctx.loadSkillsGraph();
        if (data && Array.isArray(data.nodes) && data.nodes.length) {
          buildSkillsIndex(data);
        }
      } catch {
        statsBadge.textContent = 'Falha ao carregar grafo';
      }
    }

    async function loadNotes() {
      if (typeof ctx?.loadGraphData === 'function') {
        try {
          const data = await ctx.loadGraphData();
          notesGraph = buildGraphFromData(data, ctx?.getActiveProfile?.());
          scheduleDraw();
        } catch {}
      }
    }

    skillsTabBtn.addEventListener('click', () => {
      viewMode = 'skills';
      hoverTip.hidden = true;
      syncToolbarVisibility();
      if (!rawSkillsPayload) loadSkills();
      else scheduleDraw();
    });
    notesTabBtn.addEventListener('click', () => {
      viewMode = 'notes';
      hoverTip.hidden = true;
      syncToolbarVisibility();
      loadNotes();
      scheduleDraw();
    });

    orbitalBtn.addEventListener('click', () => {
      sLayoutMode = 'orbital';
      syncToolbarVisibility();
      scheduleDraw();
    });
    forceBtn.addEventListener('click', () => {
      sLayoutMode = 'force';
      sSimEnergy = 8;
      for (let i = 0; i < 40; i += 1) stepSkillsForce();
      syncToolbarVisibility();
      scheduleDraw();
    });
    synergiesBtn.addEventListener('click', () => {
      sShowSynergies = !sShowSynergies;
      syncToolbarVisibility();
      scheduleDraw();
    });

    routeSeg.addEventListener('click', ev => {
      const btn = ev.target?.closest?.('[data-route]');
      if (!btn) return;
      sRouteFilter = btn.dataset.route || 'all';
      syncToolbarVisibility();
      scheduleDraw();
    });
    domainSelect.addEventListener('change', () => {
      sDomainFilter = domainSelect.value || 'all';
      scheduleDraw();
    });
    searchInput.addEventListener('input', () => {
      const q = String(searchInput.value || '').trim();
      if (viewMode === 'skills') {
        sSearch = q.toLowerCase();
        scheduleDraw();
      } else if (q) {
        focusNotesNode(q);
      }
    });

    inspClose.addEventListener('click', () => selectSkillsNode(null, true));
    resetBtn.addEventListener('click', () => {
      if (viewMode === 'skills') {
        selectSkillsNode(null, true);
      } else {
        nZoom = 1; nPanX = 0; nPanY = 0;
        scheduleDraw();
      }
    });
    exportBtn.addEventListener('click', () => {
      if (!rawSkillsPayload || typeof Blob === 'undefined' || !URL?.createObjectURL) return;
      const blob = new Blob([JSON.stringify(rawSkillsPayload, null, 2)], { type: 'application/json;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'ultron-skills-graph.json';
      document.body?.append?.(a);
      a.click?.();
      a.remove?.();
      setTimeout(() => URL.revokeObjectURL?.(url), 1000);
    });

    hop1Btn.addEventListener('click', () => {
      maxHopView = 1;
      syncToolbarVisibility();
      detailBar.textContent = 'Filtro ativo: vizinhança direta de 1-hop.';
      scheduleDraw();
    });
    hop2Btn.addEventListener('click', () => {
      maxHopView = 2;
      syncToolbarVisibility();
      detailBar.textContent = 'Filtro ativo: vizinhança interativa de 1-2 hops.';
      scheduleDraw();
    });
    expandBtn.addEventListener('click', () => {
      maxHopView = Infinity;
      syncToolbarVisibility();
      detailBar.textContent = `Exibindo todos os ${notesGraph.nodes.length} nós conectados.`;
      scheduleDraw();
    });
    refreshBtn.addEventListener('click', loadNotes);

    syncToolbarVisibility();
    loadSkills();
    scheduleDraw();

    this._api = {
      focusNode: focusNotesNode,
      setHopDepth(depth) {
        maxHopView = depth === 1 ? 1 : (depth === 2 ? 2 : Infinity);
        syncToolbarVisibility();
      },
      expand() {
        maxHopView = Infinity;
        syncToolbarVisibility();
      },
      reloadData: loadNotes,
      destroy() {
        alive = false;
        stopRaf();
        canvas.removeEventListener?.('pointerdown', onPointerDown);
        canvas.removeEventListener?.('pointermove', onPointerMove);
        canvas.removeEventListener?.('pointerup', onPointerUp);
        canvas.removeEventListener?.('pointercancel', onPointerUp);
        canvas.removeEventListener?.('wheel', onWheel);
        window?.removeEventListener?.('resize', onResize);
      },
    };
  },

  update(data) {
    if (data && typeof data === 'object' && this._api) {
      if (data.query) this._api.focusNode(data.query);
    }
  },

  handleVoiceCommand(intent) {
    if (!this._api || !intent) return false;
    if (intent.action === 'focus_node') {
      return this._api.focusNode(intent.query);
    }
    if (intent.action === 'expand_connections') {
      this._api.expand();
      return true;
    }
    return false;
  },

  unmount() {
    this._api?.destroy();
    this._api = null;
  },
};
