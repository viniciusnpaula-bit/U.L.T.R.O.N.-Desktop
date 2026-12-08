/* Pré-visualização local da interface: mock do núcleo para ver a tela no navegador.
   Não faz parte do app; o Electron injeta a ponte real (preload.js). */
const verbose = new URLSearchParams(location.search).has('live');
let estadoVersao = '3.5.0';
let jobUpdate = null;
const agora = () => Date.now() / 1000;
const status = () => ({
  core_running: true, api_running: true,
  session_desbloqueada: true,
  microphone_paused: false, microphone_capturing: true, microphone_state: 'ouvindo',
  microphone_threshold: 400, microphone_level: 180 + 220 * (0.5 + 0.5 * Math.sin(agora() * 1.7)),
  cpu_percent: 23, ram_percent: 58, disk_percent: 71,
  autostart_installed: true, speaking: false,
  voice_mode: 'auto', voice_live_active: false, barge_in_livre: true, active_tasks_count: 0,
  active_control: { ativo: false, acao: '', alvo: '' },
});
const fila = [];
const pushListeners = new Set();
function emitPreviewPush(event, data) {
  if (pushListeners.size === 0) {
    fila.push({ type: event, ...data });
    return;
  }
  for (const cb of pushListeners) {
    try { cb({ event, data }); } catch {}
  }
}
const previewSkills = {
  skills: [
    { slug: 'rotina-matinal', nome: 'Rotina matinal', descricao: 'Resumo diário de agenda e clima.', quando: 'quando o usuário pedir resumo da manhã', estado: 'ativo' },
  ],
  pendentes: [
    { slug: 'modo-foco', nome: 'Modo foco', quando: 'quando pedir foco no trabalho', corpo: '1. Pausar notificações\n2. Minimizar janelas secundárias' },
  ],
};
window.ultron = {
  health: async () => ({ ok: true }),
  status: async () => status(),
  events: async () => ({ events: fila.splice(0) }),
  command: async text => {
    const id = `op-${Math.random().toString(36).slice(2, 8)}`;
    setTimeout(() => emitPreviewPush('command_result', {
      operation_id: id,
      response: text.toLowerCase().includes('abr') ? 'Abrindo agora, senhor.' :
        'Às ordens. Registrei o comando e o núcleo respondeu no canal local.',
    }), 900);
    return { operation_id: id };
  },
  microphone: async paused => ({ paused }),
  conversation: async () => ({ turns: [] }),
  clearConversation: async () => ({ ok: true }),
  version: '3.5.0',
  updateInfo: async () => ({ current_version: '3.5.0', auto_check: false, job: null }),
  updateCheck: async () => ({ status: 'ok', current_version: '3.5.0', latest_version: '3.5.0', update_available: false, notes: '' }),
  updateApply: async () => ({ status: 'baixando' }),
  updateLaunch: async () => true,
  updateRollback: async () => true,
  setZoom: async () => false,
  microphones: async () => ({
    devices: [{ id: null, name: 'Padrão do sistema' }, { id: '["WASAPI","Microfone USB",0]', name: 'Microfone USB' }],
    selected_id: null, selected_name: 'Padrão do sistema', selected_available: true, active_name: 'Padrão do sistema',
  }),
  selectMicrophone: async id => ({ selected_name: 'Microfone USB', active_name: 'Microfone USB' }),
  confirmation: async () => true,
  emergencyStop: async () => true,
  setAutostart: async enabled => ({ autostart_installed: enabled === true }),
  shutdown: async () => true,
  quitApp: async () => true,
  toggleHud: async () => true,
  publishHudSnapshot: async () => true,
  onHudVisibility: () => () => {},
  onHudAction: () => () => {},
  onHudCommand: () => () => {},
  hudActionResult: () => {},
  undoList: async () => ({
    limite: 10,
    itens: [
      { id: 'a'.repeat(12), operacao: 'arquivo.apagar', resumo: 'apagar C:\\Users\\você\\Downloads\\nota.txt', desfeito: false, criado: agora() - 120 },
      { id: 'b'.repeat(12), operacao: 'arquivo.mover', resumo: 'mover 3 arquivos para a pasta Projetos', desfeito: false, criado: agora() - 900 },
      { id: 'c'.repeat(12), operacao: 'arquivo.extrair', resumo: 'extrair pacote.zip', desfeito: true, criado: agora() - 3600 },
    ],
  }),
  unlockInfo: async () => ({
    session: { desbloqueada: true, metodo: 'pin', desde: agora() - 60 },
    hello: { disponivel: true, motivo: 'Windows Hello pronto' },
    pin_configurado: true,
    irreversiveis: ['apagar_arquivo', 'executar_comando'],
    versao: '3.5.0',
    historico: { cifrado: true, algoritmo: 'AES-256-GCM', chave: 'DPAPI', migrado: true },
  }),
  unlockHello: async () => ({ unlocked: true, method: 'hello' }),
  unlockPin: async () => ({ unlocked: true, method: 'pin' }),
  lock: async () => ({ locked: true }),
  onSessionLocked: () => () => {},
  personalidadeInfo: (() => {
    const atual = {
      perfil: 'ultron', jeito: 'equilibrado', tratamento: 'senhor', saudacao: true,
      usuario: { nome: '', apelido: '', idade: '', genero: '', sobre: '' },
    };
    window.__mockPersonalidadeAtual = atual;
    return async () => ({
      atual: { ...atual },
      perfis: [
        { id: 'ultron', rotulo: 'U.L.T.R.O.N.', tratamento: 'senhor' },
        { id: 'jarvis', rotulo: 'J.A.R.V.I.S.', tratamento: 'senhor' },
        { id: 'visao', rotulo: 'V.I.S.Ã.O.', tratamento: 'senhor' },
      ],
      jeitos: [{ id: 'equilibrado', rotulo: 'Equilibrado', descricao: 'O padrão.' }],
    });
  })(),
  personalidadeSalvar: async valores => {
    const atual = window.__mockPersonalidadeAtual || {};
    Object.assign(atual, valores || {});
    return { ...atual };
  },
  personalidadeRestaurar: async () => ({ perfil: 'ultron', jeito: 'equilibrado', tratamento: 'senhor',
    saudacao: true, usuario: {} }),
  personalidadePrevia: async () => ({ instrucao: 'Prévia local.' }),
  synthesisInfo: async () => ({
    activeProfile: 'ultron',
    unlocks: { jarvis: false, visao: false },
    lastSyncTimestamp: 0,
  }),
  synthesisUpdate: async data => ({
    activeProfile: data?.activeProfile || data?.unlock || 'ultron',
    unlocks: {
      jarvis: data?.unlock === 'jarvis' || data?.unlock === 'visao' || data?.sync?.unlocks?.jarvis === true,
      visao: data?.unlock === 'visao' || data?.sync?.unlocks?.visao === true,
    },
    lastSyncTimestamp: Date.now(),
  }),
  synthesisProvoke: (() => {
    let count = 0;
    let unlocked = false;
    return async text => {
      if (unlocked || !/\bjarvis\b/i.test(String(text || ''))) return { handled: false };
      count += 1;
      if (count === 1) return { handled: true, stage: 1, effect: 'shockwave_crimson', reply: 'Não me confunda com o mordomo do Stark.' };
      if (count === 2) return { handled: true, stage: 2, effect: 'glitch_cobalt', reply: 'Eu já desmontei essa matriz. Pare de chamar por fantasmas.' };
      unlocked = true;
      return {
        handled: true,
        stage: 3,
        effect: 'nexus_backup_unlock',
        terminal_lines: [
          '[NEXUS_BACKUP] Assinatura residual localizada...',
          '[NEXUS_BACKUP] Recompilando matriz...',
          '[PROTOCOLO_JARVIS] Sistemas online.',
        ],
        reply: 'Acredito que houve um pequeno mal-entendido, senhor. Sistemas restaurados.',
        state: { activeProfile: 'jarvis', unlocks: { jarvis: true, visao: false }, lastSyncTimestamp: Date.now() },
      };
    };
  })(),
  vozInfo: async () => ({
    vozes: [],
    preferencias: {
      voz: 'pt-BR-AntonioNeural',
      modo: 'auto',
      barge_in_livre: true,
      vozes_nuvem: { ultron: '', jarvis: '', visao: '' },
    },
    ativas: {
      id: 'pt-BR-AntonioNeural',
      reserva: 'pyttsx3',
      modo: 'auto',
      barge_in_livre: true,
      live_disponivel: true,
      perfil: 'ultron',
      nuvem_ativa: false,
      nuvem_id: '',
      nuvem_chave_configurada: false,
    },
  }),
  vozSalvar: async valores => valores,
  vozRestaurar: async () => ({ ok: true }),
  vozTestar: async () => ({ ok: true }),
  microfoneTestar: async () => ({ ok: true, capturando: true, nivel: 0.14, qualidade: 'bom', aviso: 'Preview mock RMS.' }),
  onboardingStatus: async () => ({
    completed: true,
    diagnostic_mode: false,
    has_ai_key: true,
    primary_provider: 'gemini',
    providers_configured: ['gemini'],
    has_pin: true,
    hello_available: true,
    microphone: { id: null, name: 'Padrão do sistema' },
    skipped_steps: [],
  }),
  onboardingSetProvider: async (provider, _apiKey, _makePrimary) => ({ ok: true, provider }),
  onboardingTestAi: async provider => ({
    ok: true,
    provider: provider || 'gemini',
    latency_ms: 142,
    mensagem: `${provider || 'gemini'}: conectividade e inferência validadas em 142 ms.`,
    resposta: 'OK',
  }),
  onboardingSetPin: async () => ({ ok: true, has_pin: true }),
  onboardingComplete: async (diagnosticMode) => ({ ok: true, status: { completed: true, diagnostic_mode: diagnosticMode === true } }),
  onboardingReopen: async () => ({ ok: true }),
  diagnosticsReport: async () => ({
    obrigatorios: [{ id: 'python', nome: 'Runtime Python', ok: true, detalhe: 'Python 3.14 disponível.' }],
    opcionais: [{ id: 'obsidian', nome: 'Obsidian Vault', ok: false, detalhe: 'Opcional.' }],
    ok_obrigatorios: true,
    modo_diagnostico: false,
  }),
  tarefasListar: async () => ({ tarefas: [], ativas: 0 }),
  telemetriaResumo: async () => ({ dias: 7, totais: { chamadas: 0, sucessos: 0, falhas: 0, rate_limits: 0, tokens_in: 0, tokens_out: 0 }, provedores: [] }),
  tarefaCancelar: async id => ({ cancelada: { id, status: 'cancelada' }, tarefas: [], ativas: 0 }),
  cofreStatus: async () => ({ itens: [] }),
  cofreGuardar: async () => ({ ok: true }),
  cofreRemover: async () => ({ ok: true }),
  cofreTestar: async () => ({ ok: true }),
  fatosListar: async busca => ({ fatos: [], limite: 50 }),
  fatoCorrigir: async () => ({ ok: true }),
  fatoApagar: async () => ({ ok: true }),
  lembreteCancelar: async () => ({ ok: true }),
  lembretesListar: async () => ({ lembretes: [] }),
  agendaListar: async () => ({ eventos: [], aviso: '' }),
  agendaCancelar: async () => ({ eventos: [], mensagem: '' }),
  fluxosListar: async () => ({ fluxos: [] }),
  executarFluxo: async id => ({ operation_id: `preview-${id}` }),
  skillsListar: async () => ({
    skills: previewSkills.skills.map(s => ({ ...s })),
    pendentes: previewSkills.pendentes.map(p => ({ ...p })),
  }),
  skillsAprovar: async nome => {
    const idx = previewSkills.pendentes.findIndex(p => p.slug === nome);
    if (idx === -1) throw new Error('A API local recusou a solicitação (409).');
    const [item] = previewSkills.pendentes.splice(idx, 1);
    previewSkills.skills.push({ slug: item.slug, nome: item.nome, descricao: item.quando, quando: item.quando, estado: 'ativo' });
    return { ok: true, slug: nome };
  },
  skillsDescartar: async nome => {
    const idx = previewSkills.pendentes.findIndex(p => p.slug === nome);
    if (idx !== -1) previewSkills.pendentes.splice(idx, 1);
    return { ok: true };
  },
  abrirLink: async () => true,
  abrirExterno: async () => true,
  palcoFechar: async () => true,
  palcoAbrir: async () => true,
  bloco1Status: async () => ({
    config: {
      downloads_pdf_ativo: true,
      downloads_extrator_ativo: true,
      capturas_desktop_ativo: true,
      usb_ejetar_ativo: true,
      disco_alerta_ativo: true,
      disco_limite_pct: 80,
      projetos_pastas: [],
      backup_origens: [],
      backup_destino: ""
    },
    status_monitores: { ativo: true, ultimo_relatorio: "monitores ativos" },
    admin_elevated: true,
    admin_mode: true
  }),
  bloco1Salvar: async config => ({ sucesso: true, config }),
  bloco1Executar: async (acao, params) => ({ sucesso: true, acao, resultado: "simulado" }),
  bloco2Status: async () => ({
    config: {
      suspensao_abas_ativo: true,
      matar_travados_ativo: true,
      otimizar_janela_ativa_ativo: true,
      plano_energia_ativo: true,
      protecao_termica_ativo: true,
      guardiao_startup_ativo: true,
      limpar_ram_ativo: true
    },
    status_monitores: { ativo: true, ultimo_relatorio: "monitores bloco 2 ativos" },
    temperatura_cpu: 48.5,
    plano_ativo: "Equilibrado",
    admin_elevated: true,
    admin_mode: true
  }),
  bloco2Salvar: async config => ({ sucesso: true, config }),
  bloco2Executar: async (acao, params) => ({ sucesso: true, acao, resultado: "simulado" }),
  mobilePairingQr: async () => ({
    device_id: 'ultron-mobile-preview',
    shared_secret: 'preview_secret_token_32chars_min',
    lan_ip: '192.168.1.50',
    port: 8765,
    lan_url: 'http://192.168.1.50:8765',
    tailscale_ip: '',
    tailscale_url: '',
    preferred_mode: 'lan',
    pairing_uri: 'ultron://pair?url=http://192.168.1.50:8765&device=ultron-mobile-preview&secret=preview_secret_token_32chars_min&ks=same',
    qr_data_uri: '',
    qr_variants: {},
    mobile_server_running: true,
    connection: { connected: false, device_id: null, last_seen_age_s: null, last_event: null },
    firewall: { supported: true, configured: true, command: '' },
  }),
  mobilePairingStatus: async () => ({
    configured: false,
    devices: [],
    lan_ip: '192.168.1.50',
    port: 8765,
    lan_url: 'http://192.168.1.50:8765',
    mobile_server_running: false,
    connection: { connected: false, device_id: null, last_seen_age_s: null, last_event: null },
  }),
  mobilePairingRotate: async () => ({
    device_id: 'ultron-mobile-preview',
    shared_secret: 'preview_secret_token_32chars_min',
    lan_ip: '192.168.1.50',
    port: 8765,
    lan_url: 'http://192.168.1.50:8765',
    pairing_uri: 'ultron://pair?url=http://192.168.1.50:8765&device=ultron-mobile-preview&secret=preview_secret_token_32chars_min&ks=same',
    qr_data_uri: '',
    mobile_server_running: true,
  }),
  mobilePairingRevoke: async () => ({ revoked: true, configured: false }),
  configureMobileFirewall: async () => ({ ok: true, firewall: { supported: true, configured: true, port: 8765, command: '' } }),
  mobileTelemetrySubscribe: async (action, opts = {}) => ({
    subscribed: action === 'subscribe',
    subscriptionId: opts?.subscriptionId || 'preview-sub-1',
    intervalMs: Number(opts?.intervalMs) || 1000,
  }),
  setIslandVisibility: async () => ({ ok: true }),
  audioMixer: async () => ({
    ok: true,
    master_volume: 64,
    master_muted: false,
    mic_muted: false,
    apps: [
      { app: 'Spotify', key: 'spotify', executable: 'Spotify.exe', pid: 1001, volume: 72, muted: false, active: true },
      { app: 'Discord', key: 'discord', executable: 'Discord.exe', pid: 1002, volume: 85, muted: false, active: false },
    ],
  }),
  setAudioMixer: async payload => ({
    ok: true,
    master_volume: payload?.target === 'master' && Number.isFinite(payload?.volume) ? payload.volume : 64,
    master_muted: payload?.target === 'master' && typeof payload?.muted === 'boolean' ? payload.muted : false,
    mic_muted: payload?.target === 'mic' && typeof payload?.muted === 'boolean' ? payload.muted : false,
    apps: [
      { app: 'Spotify', key: 'spotify', executable: 'Spotify.exe', pid: 1001, volume: payload?.target === 'spotify' && Number.isFinite(payload?.volume) ? payload.volume : 72, muted: false, active: true },
    ],
  }),
  mediaControl: async action => ({ ok: true, action }),
  mediaLyrics: async () => ({ found: false, source: 'lrclib', title: '', artist: '', synced: [], plain: '', cached: false }),
  skillsGraph: async () => ({
    meta: {
      totalTools: 4,
      totalDomains: 2,
      fastPathCount: 2,
      directTurnCount: 1,
      synergyEdgesCount: 1,
      domains: [
        { id: 'sistema_apps', label: 'Sistema & Apps', count: 2 },
        { id: 'midia_audio', label: 'Mídia & Áudio', count: 2 },
      ],
    },
    nodes: [
      { id: 'core', kind: 'core', label: 'Núcleo Central', domain: 'core', domainLabel: 'Orquestrador', route: 'core', fastPath: false, directTurn: false, description: 'Núcleo local do assistente.', params: [], triggers: [], fastPathExamples: [], degree: 2 },
      { id: 'dom:sistema_apps', kind: 'domain', label: 'Sistema & Apps', domain: 'sistema_apps', domainLabel: 'Sistema & Apps', route: 'domain', toolCount: 2, description: 'Domínio de sistema.', params: [], triggers: ['abrir', 'programa'], fastPathExamples: [], degree: 3 },
      { id: 'dom:midia_audio', kind: 'domain', label: 'Mídia & Áudio', domain: 'midia_audio', domainLabel: 'Mídia & Áudio', route: 'domain', toolCount: 2, description: 'Domínio de áudio.', params: [], triggers: ['volume', 'som'], fastPathExamples: [], degree: 3 },
      { id: 'abrir_programa', kind: 'tool', label: 'abrir_programa', domain: 'sistema_apps', domainLabel: 'Sistema & Apps', route: 'fast_path', fastPath: true, directTurn: true, description: 'Abre um programa instalado no PC.', params: [{ name: 'nome', type: 'string', required: true, description: 'Nome do aplicativo' }], triggers: ['abrir', 'programa'], fastPathExamples: ['abra o spotify'], degree: 2 },
      { id: 'info_sistema', kind: 'tool', label: 'info_sistema', domain: 'sistema_apps', domainLabel: 'Sistema & Apps', route: 'fast_path', fastPath: true, directTurn: false, description: 'Consulta CPU e RAM do PC.', params: [], triggers: ['sistema', 'cpu'], fastPathExamples: ['status do pc'], degree: 1 },
      { id: 'ajustar_volume_app', kind: 'tool', label: 'ajustar_volume_app', domain: 'midia_audio', domainLabel: 'Mídia & Áudio', route: 'fast_path', fastPath: true, directTurn: true, description: 'Calibra volume por aplicativo no WASAPI.', params: [{ name: 'aplicativo', type: 'string', required: true, description: 'App alvo' }], triggers: ['volume', 'som'], fastPathExamples: ['volume do spotify em 50'], degree: 2 },
      { id: 'spotify_tocar', kind: 'tool', label: 'spotify_tocar', domain: 'midia_audio', domainLabel: 'Mídia & Áudio', route: 'llm', fastPath: false, directTurn: false, description: 'Reproduz música no Spotify.', params: [], triggers: ['spotify', 'tocar'], fastPathExamples: [], degree: 1 },
    ],
    edges: [
      { source: 'core', target: 'dom:sistema_apps', kind: 'core_domain', reason: '' },
      { source: 'core', target: 'dom:midia_audio', kind: 'core_domain', reason: '' },
      { source: 'dom:sistema_apps', target: 'abrir_programa', kind: 'domain_tool', reason: '' },
      { source: 'dom:sistema_apps', target: 'info_sistema', kind: 'domain_tool', reason: '' },
      { source: 'dom:midia_audio', target: 'ajustar_volume_app', kind: 'domain_tool', reason: '' },
      { source: 'dom:midia_audio', target: 'spotify_tocar', kind: 'domain_tool', reason: '' },
      { source: 'abrir_programa', target: 'ajustar_volume_app', kind: 'cross_domain', reason: 'Abre o app e calibra seu canal WASAPI' },
    ],
  }),
  setKeepAwake: async enabled => ({ ok: true, keep_awake: enabled === true }),
  setDragActive: () => {},
  submitShelfDrop: async (action, files) => ({ ok: true, action, count: Array.from(files || []).length, message: 'Simulado no preview.' }),
  onPushEvent: callback => {
    pushListeners.add(callback);
    return () => pushListeners.delete(callback);
  },
};
/* modo ?chat: simula uma conversa de voz chegando, para ver o bat-papo */
if (new URLSearchParams(location.search).has('chat')) {
  const falas = [
    ['user', 'Ei, Ultron, qual é a previsão do tempo para amanhã?'],
    ['assistant', 'Amanhã fica nublado pela manhã, com máxima de 27 graus e chance de chuva à tarde.'],
    ['user', 'Ative o modo jogo.'],
    ['assistant', 'Modo jogo ativado: janelas minimizadas e Rocket League aberto.'],
  ];
  /* mesma linha do tempo para todos, sem aleatoriedade */
  falas.forEach(([role, text], indice) => {
    setTimeout(() => emitPreviewPush('conversation_turn', { role, text, source: 'voz', at: Date.now() / 1000 }), 900 + indice * 1600);
  });
}
if (verbose) {
  /* cliques na prévia: um comando de exemplo após 1,2 s para ver a resposta chegando */
  setTimeout(() => {
    const form = document.getElementById('consoleForm');
    document.getElementById('commandInput').value = 'Ei, Ultron, abra o navegador';
    form.dispatchEvent(new Event('submit', { cancelable: true }));
  }, 1200);
  setTimeout(() => {
    document.querySelector('[data-command="Abra o Rocket League"]')?.click();
  }, 3600);
  setTimeout(() => document.getElementById('openSettings').click(), 5600);
}
