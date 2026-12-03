// Parser local de intenções de voz/texto para UI Adaptativa (@ultron/core-ui).

export function normalizeIntentText(raw) {
  return String(raw || '')
    .trim()
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[^a-z0-9\s]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

export function parseVoiceIntent(rawText) {
  const rawClean = String(rawText || '').trim();
  const norm = normalizeIntentText(rawText)
    .replace(/^(?:ei|ok|ola|hey)\s+(?:ultron|jarvis|visao|vision)\s+/, '')
    .replace(/^(?:ultron|jarvis|visao|vision)\s+/, '')
    .trim();
  if (!norm) return null;

  // 1. Retorno ao centro / limpeza do palco
  if (
    /^(?:limpar tela|limpa a tela|limpar a tela|dispensar|voltar ao centro|volta ao centro|fechar tudo|fecha tudo|fechar palco|esconder palco)$/.test(norm)
  ) {
    return { type: 'CLEAR_STAGE' };
  }

  // 2. Navegação de abas
  if (/^(?:proxima aba|aba seguinte|avancar aba)$/.test(norm)) {
    return { type: 'NEXT_TAB' };
  }
  if (/^(?:aba anterior|voltar aba)$/.test(norm)) {
    return { type: 'PREV_TAB' };
  }
  if (/^(?:fechar aba|fechar aba atual|fecha essa aba|fechar esta aba)$/.test(norm)) {
    return { type: 'CLOSE_TAB' };
  }
  const mGoTab = norm.match(/^(?:ir para|mostrar aba|focar aba|mudar para)\s+(?:o |a )?(.+)$/);
  if (mGoTab && mGoTab[1]) {
    return { type: 'FOCUS_TAB', query: mGoTab[1].trim() };
  }

  // 3. Alternância de Modo Foco <-> Tático
  if (
    /^(?:entrar em modo foco|ativar modo foco|modo foco|ativar modo minimalista|modo minimalista)$/.test(norm)
  ) {
    return { type: 'SET_MODE', mode: 'focus' };
  }
  if (
    /^(?:ativar modo completo|modo completo|ativar modo tatico|modo tatico|sair do modo foco|modo padrao)$/.test(norm)
  ) {
    return { type: 'SET_MODE', mode: 'tactical' };
  }

  // 4. Comandos contextuais dos módulos
  const mFocusNode = rawClean.match(/(?:focar|destacar|mostrar)\s+(?:no\s+)?n[oó]\s+(.+)$/i);
  if (mFocusNode && mFocusNode[1]) {
    return { type: 'MODULE_COMMAND', moduleId: 'graph', action: 'focus_node', query: mFocusNode[1].trim() };
  }
  if (/\bexpandir conexoes\b/.test(norm)) {
    return { type: 'MODULE_COMMAND', moduleId: 'graph', action: 'expand_connections' };
  }
  if (/^(?:aproximar|zoom in|aproximar mapa)$/.test(norm)) {
    return { type: 'MODULE_COMMAND', moduleId: 'map', action: 'zoom_in' };
  }
  if (/^(?:afastar|zoom out|afastar mapa)$/.test(norm)) {
    return { type: 'MODULE_COMMAND', moduleId: 'map', action: 'zoom_out' };
  }
  const mRoute = rawClean.match(/(?:mostrar|tra[cç]ar|calcular)\s+rota\s+para\s+(.+)$/i);
  if (mRoute && mRoute[1]) {
    return { type: 'MODULE_COMMAND', moduleId: 'map', action: 'route', destination: mRoute[1].trim() };
  }
  const mAddNote = rawClean.match(/^(?:(?:ei|ok|ol[aá]|hey)\s+(?:ultron|jarvis|vis[aã]o|vision)\s+)?(?:adicionar|criar|anotar)\s+nota[:\s]+(.+)$/i);
  if (mAddNote && mAddNote[1]) {
    return { type: 'MODULE_COMMAND', moduleId: 'notes', action: 'add_note', text: mAddNote[1].trim() };
  }

  // 5. Abertura direta dos 5 módulos visuais no palco
  if (/^(?:abrir|mostrar|ver|exibir)\s+(?:o\s+)?(?:grafo|grafo de informacoes|mapa mental)$/.test(norm)) {
    return { type: 'OPEN_MODULE', moduleId: 'graph' };
  }
  if (/^(?:abrir|mostrar|ver|exibir)\s+(?:o\s+)?(?:monitoramento de\s+)?(?:hardware|telemetria|sensores)(?:\s+do\s+pc)?$/.test(norm)) {
    return { type: 'OPEN_MODULE', moduleId: 'hardware' };
  }
  if (/^(?:abrir|mostrar|ver|exibir)\s+(?:o\s+)?mapa$/.test(norm)) {
    return { type: 'OPEN_MODULE', moduleId: 'map' };
  }
  if (/^(?:abrir|mostrar|ver|exibir)\s+(?:a\s+)?(?:agenda e notas|notas rapidas|agenda|notas)$/.test(norm)) {
    return { type: 'OPEN_MODULE', moduleId: 'notes' };
  }
  if (/^(?:abrir|mostrar|ver|exibir)\s+(?:o\s+)?(?:player|player de midia|midia)$/.test(norm)) {
    return { type: 'OPEN_MODULE', moduleId: 'media' };
  }

  return null;
}
