// Gerenciador não-destrutivo de abas do Palco Central (@ultron/core-ui).

export function createStageTabManager({ maxTabs = 8, maxHistory = 30 } = {}) {
  const activeTabs = [];
  const closedHistory = [];
  let activeTabId = null;
  let tabSeq = 0;
  const listeners = new Set();

  function emit() {
    const snap = getSnapshot();
    for (const fn of listeners) {
      try {
        fn(snap);
      } catch {}
    }
  }

  function getActiveTab() {
    if (!activeTabId) return null;
    return activeTabs.find(t => t.id === activeTabId) || null;
  }

  function getSnapshot() {
    return {
      activeTabs: activeTabs.map(t => ({ ...t })),
      activeTabId,
      activeTab: getActiveTab(),
      closedHistory: closedHistory.map(t => ({ ...t })),
    };
  }

  function archiveClosed(tab) {
    if (!tab) return;
    const idx = closedHistory.findIndex(item => item.id === tab.id);
    if (idx >= 0) closedHistory.splice(idx, 1);
    closedHistory.unshift({ ...tab, closedAt: Date.now() });
    if (closedHistory.length > maxHistory) closedHistory.length = maxHistory;
  }

  function openTab(tab, { preserveExisting = false } = {}) {
    if (!tab || typeof tab !== 'object') return null;
    let id = String(tab.id || `${tab.kind || 'card'}-${Date.now()}-${++tabSeq}`).trim();
    if (preserveExisting && activeTabs.some(t => t.id === id)) {
      id = `${id}#${++tabSeq}`;
    }
    const normalized = {
      id,
      kind: String(tab.kind || 'texto'),
      title: String(tab.title || 'Módulo'),
      icon: String(tab.icon || '◈'),
      payload: tab.payload ?? null,
      quickAutoClose: tab.quickAutoClose === true,
      openedAt: tab.openedAt || Date.now(),
    };
    const existingIdx = activeTabs.findIndex(t => t.id === id);
    if (existingIdx >= 0) {
      activeTabs[existingIdx] = { ...activeTabs[existingIdx], ...normalized };
    } else {
      if (activeTabs.length >= maxTabs) {
        const evicted = activeTabs.shift();
        archiveClosed(evicted);
      }
      activeTabs.push(normalized);
    }
    activeTabId = id;
    emit();
    return normalized;
  }

  function activateTab(id) {
    const target = activeTabs.find(t => t.id === id);
    if (!target) return false;
    if (activeTabId !== target.id) {
      activeTabId = target.id;
      emit();
    }
    return true;
  }

  function nextTab() {
    if (activeTabs.length <= 1) return getActiveTab();
    const idx = activeTabs.findIndex(t => t.id === activeTabId);
    const nextIdx = (idx + 1) % activeTabs.length;
    activeTabId = activeTabs[nextIdx].id;
    emit();
    return activeTabs[nextIdx];
  }

  function prevTab() {
    if (activeTabs.length <= 1) return getActiveTab();
    const idx = activeTabs.findIndex(t => t.id === activeTabId);
    const prevIdx = (idx - 1 + activeTabs.length) % activeTabs.length;
    activeTabId = activeTabs[prevIdx].id;
    emit();
    return activeTabs[prevIdx];
  }

  function closeTab(id) {
    const idx = activeTabs.findIndex(t => t.id === id);
    if (idx < 0) return null;
    const [removed] = activeTabs.splice(idx, 1);
    archiveClosed(removed);
    if (activeTabId === removed.id) {
      if (activeTabs.length === 0) activeTabId = null;
      else activeTabId = activeTabs[Math.min(idx, activeTabs.length - 1)].id;
    }
    emit();
    return removed;
  }

  function closeActiveTab() {
    if (!activeTabId) return null;
    return closeTab(activeTabId);
  }

  function closeAll() {
    if (activeTabs.length === 0) return 0;
    const count = activeTabs.length;
    while (activeTabs.length > 0) {
      archiveClosed(activeTabs.pop());
    }
    activeTabId = null;
    emit();
    return count;
  }

  function focusTabByQuery(query) {
    const q = String(query || '')
      .trim()
      .toLowerCase()
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '');
    if (!q) return null;

    const kindMap = {
      grafo: 'graph',
      graph: 'graph',
      obsidian: 'graph',
      hardware: 'hardware',
      cpu: 'hardware',
      gpu: 'hardware',
      ram: 'hardware',
      mapa: 'map',
      map: 'map',
      rota: 'map',
      agenda: 'notes',
      nota: 'notes',
      notas: 'notes',
      notes: 'notes',
      midia: 'media',
      media: 'media',
      player: 'media',
      musica: 'media',
      spotify: 'media',
      noticias: 'noticias',
      video: 'video',
      imagem: 'imagem',
      pdf: 'pdf',
      site: 'site',
      texto: 'texto',
    };

    const mappedKind = kindMap[q];
    const match = activeTabs.find(t => {
      const titleNorm = t.title.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
      const kindNorm = t.kind.toLowerCase();
      return (mappedKind && kindNorm === mappedKind) || titleNorm.includes(q) || kindNorm.includes(q);
    });
    if (!match) return null;
    activeTabId = match.id;
    emit();
    return match;
  }

  function reopenFromHistory(id) {
    const idx = closedHistory.findIndex(item => item.id === id);
    if (idx < 0) return null;
    const [item] = closedHistory.splice(idx, 1);
    return openTab(item);
  }

  return {
    openTab,
    activateTab,
    nextTab,
    prevTab,
    closeTab,
    closeActiveTab,
    closeAll,
    focusTabByQuery,
    reopenFromHistory,
    getActiveTab,
    getSnapshot,
    subscribe(listener) {
      if (typeof listener !== 'function') return () => {};
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
  };
}
