// Módulo IStageModule: Grafo Interativo 1-2 Hops de Notas .md & Conhecimento Local (Canvas2D).
import { resolveActiveProfile } from './profile-adapter.js';
import { applyObsidianPanelStyle } from './text-effects.js';

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = String(text);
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

export const graphModule = {
  id: 'graph',
  kind: 'graph',
  title: 'Grafo .md (1-2 Hops)',
  icon: '◎',

  mount(container, ctx) {
    const wrap = el('div', 'stage-mod stage-mod-graph');
    const toolbar = el('div', 'stage-mod-bar');
    applyObsidianPanelStyle(toolbar, { radius: '10px' });
    toolbar.style.padding = '8px 10px';

    const searchInput = el('input', 'stage-mod-input');
    searchInput.type = 'search';
    searchInput.placeholder = 'Buscar nota .md ou nó (ex: memória, skills)…';
    searchInput.setAttribute('aria-label', 'Buscar nó no grafo');

    const hop1Btn = el('button', 'ghost tiny', '1-hop');
    const hop2Btn = el('button', 'ghost tiny', '2-hop');
    const expandBtn = el('button', 'ghost tiny', 'todos');
    const resetBtn = el('button', 'ghost tiny', 'centralizar');
    const refreshBtn = el('button', 'ghost tiny', 'atualizar');
    for (const b of [hop1Btn, hop2Btn, expandBtn, resetBtn, refreshBtn]) b.type = 'button';

    toolbar.append(searchInput, hop1Btn, hop2Btn, expandBtn, resetBtn, refreshBtn);

    const canvas = document.createElement('canvas');
    canvas.className = 'stage-mod-canvas';
    applyObsidianPanelStyle(canvas, { radius: '12px' });
    const detailBar = el('div', 'stage-mod-detail', 'Clique em um nó .md para navegar na vizinhança de 1–2 hops.');
    applyObsidianPanelStyle(detailBar, { radius: '8px' });
    detailBar.style.padding = '8px 10px';

    wrap.append(toolbar, canvas, detailBar);
    container.replaceChildren(wrap);

    const c = canvas.getContext?.('2d');
    let graph = buildGraphFromData(null, ctx?.getActiveProfile?.());
    let maxHopView = 2; // 1 | 2 | Infinity
    let zoom = 1;
    let panX = 0;
    let panY = 0;
    let hoveredId = null;
    let selectedId = 'core';
    let draggingNode = null;
    let panning = false;
    let lastPtr = { x: 0, y: 0 };
    let raf = 0;
    let alive = true;

    function paintHopButtons() {
      hop1Btn.setAttribute('aria-pressed', String(maxHopView === 1));
      hop2Btn.setAttribute('aria-pressed', String(maxHopView === 2));
      expandBtn.setAttribute('aria-pressed', String(!Number.isFinite(maxHopView)));
    }
    paintHopButtons();

    function currentDistances() {
      const root = hoveredId || selectedId || 'core';
      return computeHopDistances(graph.edges, root, Number.isFinite(maxHopView) ? maxHopView : 8);
    }

    function visibleNodes() {
      if (!Number.isFinite(maxHopView)) return graph.nodes;
      const dist = computeHopDistances(graph.edges, selectedId || 'core', maxHopView);
      const filtered = graph.nodes.filter(n => dist.has(n.id));
      return filtered.length ? filtered : graph.nodes;
    }

    function screenToWorld(sx, sy) {
      const rect = canvas.getBoundingClientRect();
      const cx = rect.width / 2;
      const cy = rect.height / 2;
      return {
        x: (sx - cx - panX) / zoom,
        y: (sy - cy - panY) / zoom,
      };
    }

    function pickNode(sx, sy) {
      const w = screenToWorld(sx, sy);
      let best = null;
      let bestDist = 24 / zoom;
      for (const n of visibleNodes()) {
        const d = Math.hypot(n.x - w.x, n.y - w.y);
        if (d < bestDist) {
          bestDist = d;
          best = n;
        }
      }
      return best;
    }

    function focusNode(query) {
      const q = String(query || '').trim().toLowerCase();
      if (!q) return false;
      const found = graph.nodes.find(n =>
        n.label.toLowerCase().includes(q) ||
        n.id.toLowerCase().includes(q) ||
        n.group.toLowerCase().includes(q),
      );
      if (!found) {
        detailBar.textContent = `Nó "${query}" não encontrado no grafo.`;
        return false;
      }
      selectedId = found.id;
      hoveredId = found.id;
      panX = -found.x * zoom;
      panY = -found.y * zoom;
      detailBar.textContent = `${found.label} [${found.group}] — ${found.summary}`;
      return true;
    }

    function stepPhysics(nodes, visibleSet) {
      const kRepulse = 2400;
      const kSpring = 0.018;
      const restLen = 96;
      const damping = 0.84;

      for (let i = 0; i < nodes.length; i += 1) {
        const a = nodes[i];
        if (a === draggingNode) continue;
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
          if (a !== draggingNode) { a.vx += fx; a.vy += fy; }
          if (b !== draggingNode) { b.vx -= fx; b.vy -= fy; }
        }
      }

      const byId = new Map(nodes.map(n => [n.id, n]));
      for (const [idA, idB] of graph.edges) {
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
        if (a !== draggingNode) { a.vx += fx; a.vy += fy; }
        if (b !== draggingNode) { b.vx -= fx; b.vy -= fy; }
      }

      for (const n of nodes) {
        if (n === draggingNode) continue;
        n.vx *= damping;
        n.vy *= damping;
        n.x += Math.max(-8, Math.min(8, n.vx));
        n.y += Math.max(-8, Math.min(8, n.vy));
      }
    }

    function draw() {
      if (!alive || !c) return;
      const rect = canvas.getBoundingClientRect();
      const width = Math.max(240, rect.width || 600);
      const height = Math.max(180, rect.height || 360);
      const dpr = Math.min(2, window.devicePixelRatio || 1);
      if (canvas.width !== Math.round(width * dpr) || canvas.height !== Math.round(height * dpr)) {
        canvas.width = Math.round(width * dpr);
        canvas.height = Math.round(height * dpr);
      }

      const nodes = visibleNodes();
      const visibleSet = new Set(nodes.map(n => n.id));
      stepPhysics(nodes, visibleSet);

      const prof = resolveActiveProfile(ctx?.getActiveProfile?.() || 'ultron');
      let coreColor = prof.primaryHex || '#D92332';
      try {
        const cssCore = getComputedStyle(document.documentElement).getPropertyValue('--core').trim();
        if (cssCore) coreColor = cssCore;
      } catch {}
      const activeFocusId = hoveredId || selectedId;
      const hopMap = currentDistances();

      c.setTransform(1, 0, 0, 1, 0, 0);
      c.clearRect(0, 0, canvas.width, canvas.height);
      c.scale(dpr, dpr);
      c.save();
      c.translate(width / 2 + panX, height / 2 + panY);
      c.scale(zoom, zoom);

      const byId = new Map(nodes.map(n => [n.id, n]));
      for (const [idA, idB] of graph.edges) {
        if (!visibleSet.has(idA) || !visibleSet.has(idB)) continue;
        const a = byId.get(idA);
        const b = byId.get(idB);
        if (!a || !b) continue;
        const isOneHop = idA === activeFocusId || idB === activeFocusId;
        const isTwoHop = hopMap.has(idA) && hopMap.has(idB);
        c.strokeStyle = isOneHop
          ? coreColor
          : (isTwoHop ? 'rgba(191, 199, 206, 0.34)' : 'rgba(191, 199, 206, 0.14)');
        c.lineWidth = isOneHop ? 1.8 / zoom : 1 / zoom;
        c.beginPath();
        c.moveTo(a.x, a.y);
        c.lineTo(b.x, b.y);
        c.stroke();
      }

      for (const n of nodes) {
        const isFocus = n.id === activeFocusId;
        const hop = hopMap.get(n.id);
        const radius = (n.id === 'core' ? 11 : (n.group === 'nota.md' ? 8 : 7)) / Math.sqrt(zoom);
        c.globalAlpha = hop === 0 || hop === 1 ? 1 : (hop === 2 ? 0.72 : 0.25);
        c.fillStyle = isFocus || n.group === 'nucleo' ? coreColor : (n.group === 'nota.md' ? '#BFC7CE' : '#e2e8f0');
        c.beginPath();
        c.arc(n.x, n.y, radius, 0, Math.PI * 2);
        c.fill();

        if (isFocus) {
          c.strokeStyle = '#ffffff';
          c.lineWidth = 1.6 / zoom;
          c.stroke();
        }

        c.font = `${Math.max(10, Math.round(11 / Math.sqrt(zoom)))}px "Segoe UI", sans-serif`;
        c.fillStyle = '#f0f4fa';
        c.textAlign = 'center';
        c.fillText(n.label, n.x, n.y + radius + 13 / Math.sqrt(zoom));
      }
      c.restore();
      c.globalAlpha = 1;
      raf = requestAnimationFrame(draw);
    }

    async function reloadData() {
      if (typeof ctx?.loadGraphData === 'function') {
        try {
          const data = await ctx.loadGraphData();
          graph = buildGraphFromData(data, ctx?.getActiveProfile?.());
        } catch {}
      }
    }

    const onPointerDown = ev => {
      const rect = canvas.getBoundingClientRect();
      const sx = ev.clientX - rect.left;
      const sy = ev.clientY - rect.top;
      lastPtr = { x: ev.clientX, y: ev.clientY };
      const hit = pickNode(sx, sy);
      if (hit) {
        draggingNode = hit;
        selectedId = hit.id;
        const hopDist = computeHopDistances(graph.edges, hit.id, 2);
        detailBar.textContent = `${hit.label} [${hit.group}] · ${hopDist.size - 1} conexões (1-2 hops) — ${hit.summary}`;
      } else {
        panning = true;
      }
      canvas.setPointerCapture?.(ev.pointerId);
    };

    const onPointerMove = ev => {
      const rect = canvas.getBoundingClientRect();
      const sx = ev.clientX - rect.left;
      const sy = ev.clientY - rect.top;
      if (draggingNode) {
        const w = screenToWorld(sx, sy);
        draggingNode.x = w.x;
        draggingNode.y = w.y;
        draggingNode.vx = 0;
        draggingNode.vy = 0;
        return;
      }
      if (panning) {
        panX += ev.clientX - lastPtr.x;
        panY += ev.clientY - lastPtr.y;
        lastPtr = { x: ev.clientX, y: ev.clientY };
        return;
      }
      const hit = pickNode(sx, sy);
      hoveredId = hit ? hit.id : null;
      canvas.style.cursor = hit ? 'grab' : 'default';
    };

    const onPointerUp = () => {
      draggingNode = null;
      panning = false;
    };

    const onWheel = ev => {
      ev.preventDefault();
      const factor = ev.deltaY < 0 ? 1.12 : 0.9;
      zoom = Math.max(0.45, Math.min(2.6, zoom * factor));
    };

    canvas.addEventListener('pointerdown', onPointerDown);
    canvas.addEventListener('pointermove', onPointerMove);
    canvas.addEventListener('pointerup', onPointerUp);
    canvas.addEventListener('pointercancel', onPointerUp);
    canvas.addEventListener('wheel', onWheel, { passive: false });

    searchInput.addEventListener('input', () => {
      const q = searchInput.value.trim();
      if (q) focusNode(q);
    });
    hop1Btn.addEventListener('click', () => {
      maxHopView = 1;
      paintHopButtons();
      detailBar.textContent = 'Filtro ativo: vizinhança direta de 1-hop.';
    });
    hop2Btn.addEventListener('click', () => {
      maxHopView = 2;
      paintHopButtons();
      detailBar.textContent = 'Filtro ativo: vizinhança interativa de 1-2 hops.';
    });
    expandBtn.addEventListener('click', () => {
      maxHopView = Infinity;
      paintHopButtons();
      detailBar.textContent = `Exibindo todos os ${graph.nodes.length} nós conectados.`;
    });
    resetBtn.addEventListener('click', () => {
      zoom = 1;
      panX = 0;
      panY = 0;
    });
    refreshBtn.addEventListener('click', reloadData);

    reloadData();
    if (typeof requestAnimationFrame === 'function') raf = requestAnimationFrame(draw);

    this._api = {
      focusNode,
      setHopDepth(depth) {
        maxHopView = depth === 1 ? 1 : (depth === 2 ? 2 : Infinity);
        paintHopButtons();
      },
      expand() {
        maxHopView = Infinity;
        paintHopButtons();
      },
      reloadData,
      destroy() {
        alive = false;
        if (typeof cancelAnimationFrame === 'function') cancelAnimationFrame(raf);
        canvas.removeEventListener('pointerdown', onPointerDown);
        canvas.removeEventListener('pointermove', onPointerMove);
        canvas.removeEventListener('pointerup', onPointerUp);
        canvas.removeEventListener('pointercancel', onPointerUp);
        canvas.removeEventListener('wheel', onWheel);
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
