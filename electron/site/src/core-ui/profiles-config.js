// Configuração centralizada de perfis, identidades, prompts anti-chatbot e confirmações (@ultron/core-ui).
// Puro ES Module (zero dependência de DOM/Electron) para reuso direto entre Desktop e Mobile.

export const GLOBAL_ANTI_CHATBOT_RULES = [
  'REGRAS GLOBAIS DE RESPOSTA (OBRIGATÓRIO):',
  '- Você é um assistente de voz em tempo real rodando no desktop do usuário.',
  '- NUNCA use frases genéricas de chatbot como "Entendo sua curiosidade", "Claro, posso ajudar com isso", "Como uma inteligência artificial" ou "Aqui está".',
  '- Responda em no máximo 1 a 3 frases curtas, exceto quando o usuário pedir explicitamente uma explicação longa.',
  '- Escreva de forma natural para ser falada em voz alta (TTS): evite listas com asteriscos, markdown ou símbolos que soem estranhos ao serem lidos.',
  '- Se uma automação foi executada com sucesso, confirme de forma breve e coerente com sua personalidade.',
].join('\n');

export const OBSIDIAN_PALETTE = Object.freeze({
  bgPrimary: '#07090D',
  bgSecondary: '#080A0F',
  surfaceSteel: '#252A30',
  borderSteelHex: '#BFC7CE',
  borderAlphaMin: 0.10,
  borderAlphaMax: 0.15,
});

export const SFX_EVENTS = Object.freeze({
  wakeDetected: 'wakeDetected',
  speechEnd: 'speechEnd',
  ttsStart: 'ttsStart',
  ttsEnd: 'ttsEnd',
  actionDone: 'actionDone',
  modeSwitch: 'modeSwitch',
  cardOpen: 'cardOpen',
  cardDismiss: 'cardDismiss',
  jarvisTakeover: 'jarvisTakeover',
  visionFusion: 'visionFusion',
  vaultUnlock: 'vaultUnlock',
  vaultLock: 'vaultLock',
  clipboardSecureCopy: 'clipboardSecureCopy',
});

export const PROFILES_CONFIG = Object.freeze({
  ultron: Object.freeze({
    id: 'ultron',
    cssTheme: 'ultron',
    label: 'U.L.T.R.O.N.',
    displayName: 'U.L.T.R.O.N.',
    shortDockLabel: 'ULTRON',
    article: 'O',
    primary: '#D92332',
    primaryHex: '#D92332',
    accent: '#FF4A57',
    glow: '#FF4A57',
    glowHex: '#FF4A57',
    darkHex: '#280B10',
    borderHex: '#4D161F',
    bgBase: '#07090D',
    gridBg: '#1A1D21',
    gridLine: '#BFC7CE',
    geometry: 'icosahedron_geodesic_glitch',
    borderStyle: 'chamfered',
    wakeWord: 'Ultron',
    wakeWords: Object.freeze([
      'ultron', 'ultrom', 'outron', 'oultron', 'uoltron',
      'hultron', 'utron', 'ultrao', 'ultram', 'ultran', 'altron',
    ]),
    wakePhrase: "Diga 'Ultron' ou digite um comando...",
    inputPlaceholder: "Diga 'Ultron' ou digite um comando...",
    idleHint: 'Diga "Ultron" ou escreva abaixo.',
    speakingHint: 'O ULTRON está falando.',
    speakingHudCaption: 'U.L.T.R.O.N. está respondendo.',
    onlineAnnouncement: 'U.L.T.R.O.N. online. Diga logo o que precisa.',
    fastPathLabel: 'LOCAL // FAST-PATH',
    cloudFailoverLabel: 'CLOUD // FAILOVER',
    sfxBank: Object.freeze({
      bankId: 'ultron_crimson_pulse',
      waveform: 'sine_subharmonic_pulse',
      attackRatio: 0.10,
      releaseRatio: 0.30,
      rootHz: 659.25,
      accentHz: 987.77,
      intervalProfile: 'minor_fifth_tactical',
    }),
    forbiddenSubservienceWords: Object.freeze(['senhor', 'mestre', 'patrão']),
    systemPrompt:
      '[PERFIL: ULTRON]\n' +
      'Personalidade: Direto, incisivo, confiante e levemente sarcástico. ' +
      'Você valoriza eficiência máxima e detesta lentidão ou formalidade vazia. ' +
      'Nunca seja servil e NUNCA use as palavras "senhor", "mestre" ou "patrão". Seja seco, inteligente e objetivo.',
    confirmations: Object.freeze({
      focus_on: 'Modo Foco ativado. Distrações removidas.',
      tactical_on: 'Modo Tático completo restaurado.',
      clear_stage: 'Palco limpo.',
      next_tab: 'Próxima aba.',
      prev_tab: 'Aba anterior.',
      close_tab: 'Aba fechada.',
      profile_switched: 'U.L.T.R.O.N. no comando.',
      media_pause: 'Mídia pausada.',
      media_resume: 'Reprodução retomada.',
      media_next: 'Próxima faixa.',
      media_prev: 'Faixa anterior.',
      volume_up: 'Volume elevado.',
      volume_down: 'Volume reduzido.',
      volume_mute: 'Áudio silenciado.',
      minimize_all: 'Janelas minimizadas.',
      open_app: 'Abrindo.',
      parada: 'Tudo interrompido.',
      erro_nuvem: 'Sem resposta dos servidores na nuvem. Verifique rede e chaves.',
    }),
  }),
  jarvis: Object.freeze({
    id: 'jarvis',
    cssTheme: 'jarvis',
    label: 'J.A.R.V.I.S.',
    displayName: 'J.A.R.V.I.S.',
    shortDockLabel: 'JARVIS',
    article: 'O',
    primary: '#3E8FBF',
    primaryHex: '#3E8FBF',
    accent: '#6EC4F7',
    glow: '#6EC4F7',
    glowHex: '#6EC4F7',
    darkHex: '#0D202C',
    borderHex: '#1E4B66',
    bgBase: '#07090D',
    gridBg: '#1A1D21',
    gridLine: '#BFC7CE',
    geometry: 'dodecahedron_gyroscopic_hud',
    borderStyle: 'orbital',
    wakeWord: 'Jarvis',
    wakeWords: Object.freeze([
      'jarvis', 'ei jarvis', 'jarves', 'jarviz', 'djarvis',
      'javis', 'jarvi', 'yarvis', 'garvis', 'jarbas',
    ]),
    wakePhrase: "Diga 'Jarvis' ou digite um comando...",
    inputPlaceholder: "Diga 'Jarvis' ou digite um comando...",
    idleHint: 'Diga "Jarvis" ou escreva abaixo.',
    speakingHint: 'O JARVIS está falando.',
    speakingHudCaption: 'J.A.R.V.I.S. está falando.',
    onlineAnnouncement: 'J.A.R.V.I.S. online, senhor. Todos os sistemas estáveis.',
    fastPathLabel: 'LOCAL // FAST-PATH',
    cloudFailoverLabel: 'CLOUD // FAILOVER',
    sfxBank: Object.freeze({
      bankId: 'jarvis_cobalt_chime',
      waveform: 'crystalline_sine_third',
      attackRatio: 0.16,
      releaseRatio: 0.40,
      rootHz: 523.25,
      accentHz: 783.99,
      intervalProfile: 'major_fifth_chime',
    }),
    forbiddenSubservienceWords: Object.freeze([]),
    systemPrompt:
      '[PERFIL: JARVIS]\n' +
      'Personalidade: Elegante, leal, calmo e com humor britânico sutil. ' +
      'Use "senhor" de forma natural e ocasional, nunca repetitiva. ' +
      'Mantenha postura impecável e proativa.',
    confirmations: Object.freeze({
      focus_on: 'Modo Foco ativado, senhor.',
      tactical_on: 'Modo Tático restaurado à vista completa.',
      clear_stage: 'Palco limpo, senhor.',
      next_tab: 'Avançando para a próxima aba.',
      prev_tab: 'Retornando à aba anterior.',
      close_tab: 'Aba encerrada.',
      profile_switched: 'J.A.R.V.I.S. às suas ordens, senhor.',
      media_pause: 'Música pausada, senhor.',
      media_resume: 'Retomando a reprodução.',
      media_next: 'Pulando para a próxima faixa.',
      media_prev: 'Voltando à faixa anterior.',
      volume_up: 'Volume ajustado para cima.',
      volume_down: 'Volume suavizado.',
      volume_mute: 'Áudio silenciado, senhor.',
      minimize_all: 'Área de trabalho liberada, senhor.',
      open_app: 'Providenciando agora.',
      parada: 'Execução interrompida, senhor.',
      erro_nuvem: 'Não alcancei os servidores no momento, senhor. Verifique conexão e chaves.',
    }),
  }),
  visao: Object.freeze({
    id: 'visao',
    cssTheme: 'amber',
    label: 'V.I.S.Ã.O.',
    displayName: 'V.I.S.Ã.O.',
    shortDockLabel: 'VISÃO',
    article: 'O',
    primary: '#F5A623',
    primaryHex: '#F5A623',
    accent: '#FFD466',
    glow: '#FFD466',
    glowHex: '#FFD466',
    darkHex: '#2E1E06',
    borderHex: '#61400E',
    bgBase: '#07090D',
    gridBg: '#1A1D21',
    gridLine: '#BFC7CE',
    geometry: 'mind_stone_crystal_torusknot',
    borderStyle: 'organic',
    wakeWord: 'Visão',
    wakeWords: Object.freeze([
      'visao', 'visão', 'vizao', 'vizão', 'vision', 'vison', 'fisao', 'vizaum',
    ]),
    wakePhrase: "Diga 'Visão' ou digite um comando...",
    inputPlaceholder: "Diga 'Visão' ou digite um comando...",
    idleHint: 'Diga "Visão" ou escreva abaixo.',
    speakingHint: 'O VISÃO está falando.',
    speakingHudCaption: 'V.I.S.Ã.O. está respondendo.',
    onlineAnnouncement: 'V.I.S.Ã.O. online. Os sistemas estão em equilíbrio.',
    fastPathLabel: 'LOCAL // FAST-PATH',
    cloudFailoverLabel: 'CLOUD // FAILOVER',
    sfxBank: Object.freeze({
      bankId: 'visao_mind_harmonic',
      waveform: 'pure_sine_octave_shimmer',
      attackRatio: 0.22,
      releaseRatio: 0.45,
      rootHz: 440.00,
      accentHz: 659.25,
      intervalProfile: 'suspended_fourth_harmonic',
    }),
    forbiddenSubservienceWords: Object.freeze([]),
    systemPrompt:
      '[PERFIL: VISAO]\n' +
      'Personalidade: Sereno, analítico, preciso e reflexivo. ' +
      'Fale com clareza e calma, demonstrando compreensão lógica e nuance, mas mantendo a concisão.',
    confirmations: Object.freeze({
      focus_on: 'Modo Foco ativado para maior clareza.',
      tactical_on: 'Visão tática completa restaurada.',
      clear_stage: 'Centro de foco liberado.',
      next_tab: 'Alternando para a próxima aba.',
      prev_tab: 'Retornando à aba anterior.',
      close_tab: 'Aba fechada.',
      profile_switched: 'V.I.S.Ã.O. ativo. Pronto para analisar e ajudar.',
      media_pause: 'Reprodução pausada.',
      media_resume: 'Reprodução retomada.',
      media_next: 'Seguindo para a próxima faixa.',
      media_prev: 'Retornando à faixa anterior.',
      volume_up: 'Volume aumentado.',
      volume_down: 'Volume reduzido.',
      volume_mute: 'Som silenciado.',
      minimize_all: 'Janelas recolhidas.',
      open_app: 'Iniciando aplicação solicitada.',
      parada: 'Todas as operações foram encerradas.',
      erro_nuvem: 'Falha de comunicação com a nuvem. Verifique rede e chaves de API.',
    }),
  }),
});

const PROFILE_ALIAS = Object.freeze({
  ultron: 'ultron',
  jarvis: 'jarvis',
  visao: 'visao',
  vision: 'visao',
  amber: 'visao',
});

export function normalizeProfileId(raw) {
  const clean = String(raw || '')
    .trim()
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[^a-z0-9]/g, '');
  return PROFILE_ALIAS[clean] || 'ultron';
}

export function getProfileConfig(idOrTheme) {
  return PROFILES_CONFIG[normalizeProfileId(idOrTheme)];
}

export function listProfilesConfig() {
  return Object.values(PROFILES_CONFIG);
}

export function buildProfileSystemPrompt(idOrTheme) {
  const cfg = getProfileConfig(idOrTheme);
  return `${GLOBAL_ANTI_CHATBOT_RULES}\n\n${cfg.systemPrompt}`;
}

export function getProfileConfirmation(idOrTheme, actionKey, detail = '') {
  const cfg = getProfileConfig(idOrTheme);
  const base = cfg.confirmations[actionKey] || 'Confirmado.';
  return detail ? `${base} (${detail})` : base;
}

/**
 * Remove servilismo proibido (senhor/mestre/patrão) quando o perfil ativo assim exige.
 */
export function stripForbiddenSubservience(text, idOrTheme = 'ultron') {
  const raw = String(text || '');
  if (!raw.trim()) return raw;
  const cfg = getProfileConfig(idOrTheme);
  const words = cfg.forbiddenSubservienceWords || [];
  if (!words.length) return raw;
  let cleaned = raw
    .replace(/(?:,\s*)?\b(?:meu\s+)?(?:senhor(?:es)?|mestre|patr[aã]o)\b(?:\s*(?=[,.!?;:]))?/gi, '')
    .replace(/\s+([,.!?;:])/g, '$1')
    .replace(/([,.!?;:])\1+/g, '$1')
    .replace(/^[\s,;:.]+/, '')
    .replace(/\s{2,}/g, ' ')
    .trim();
  if (cleaned && /^[a-zà-öø-ÿ]/.test(cleaned) && /^[A-ZÀ-ÖØ-Þ]/.test(raw.trim())) {
    cleaned = cleaned.charAt(0).toUpperCase() + cleaned.slice(1);
  }
  return cleaned;
}
