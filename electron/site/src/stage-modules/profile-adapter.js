// Adaptador canônico de perfil (Contrato 1 — Strict 3-Core Canon).
// Garante compatibilidade contínua entre campos legados e o schema normativo de activeProfile.
import {
  getProfileConfig,
  listProfilesConfig,
  normalizeProfileId,
} from '../core-ui/profiles-config.js';

export const CANONICAL_CORE_PROFILES = Object.freeze({
  ultron: Object.freeze({
    id: 'ultron',
    cssTheme: 'ultron',
    displayName: 'U.L.T.R.O.N.',
    shortDockLabel: 'ULTRON',
    primaryHex: '#D92332',
    glowHex: '#FF4A57',
    darkHex: '#280B10',
    borderHex: '#4D161F',
    onlineAnnouncement: 'U.L.T.R.O.N. online. Diga logo o que precisa.',
    speakingHudCaption: 'U.L.T.R.O.N. está respondendo.',
    inputPlaceholder: "Diga 'Ultron' ou digite um comando...",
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
    wakeWords: Object.freeze([
      'ultron', 'ultrom', 'outron', 'oultron', 'uoltron',
      'hultron', 'utron', 'ultrao', 'ultram', 'ultran', 'altron',
    ]),
    forbiddenSubservienceWords: Object.freeze(['senhor', 'mestre', 'patrão']),
  }),
  jarvis: Object.freeze({
    id: 'jarvis',
    cssTheme: 'jarvis',
    displayName: 'J.A.R.V.I.S.',
    shortDockLabel: 'JARVIS',
    primaryHex: '#3E8FBF',
    glowHex: '#6EC4F7',
    darkHex: '#0D202C',
    borderHex: '#1E4B66',
    onlineAnnouncement: 'J.A.R.V.I.S. online, senhor. Todos os sistemas estáveis.',
    speakingHudCaption: 'J.A.R.V.I.S. está falando.',
    inputPlaceholder: "Diga 'Jarvis' ou digite um comando...",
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
    wakeWords: Object.freeze([
      'jarvis', 'ei jarvis', 'jarves', 'jarviz', 'djarvis',
      'javis', 'jarvi', 'yarvis', 'garvis', 'jarbas',
    ]),
    forbiddenSubservienceWords: Object.freeze([]),
  }),
  visao: Object.freeze({
    id: 'visao',
    cssTheme: 'amber',
    displayName: 'V.I.S.Ã.O.',
    shortDockLabel: 'VISÃO',
    primaryHex: '#F5A623',
    glowHex: '#FFD466',
    darkHex: '#2E1E06',
    borderHex: '#61400E',
    onlineAnnouncement: 'V.I.S.Ã.O. online. Os sistemas estão em equilíbrio.',
    speakingHudCaption: 'V.I.S.Ã.O. está respondendo.',
    inputPlaceholder: "Diga 'Visão' ou digite um comando...",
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
    wakeWords: Object.freeze([
      'visao', 'visão', 'vizao', 'vizão', 'vision', 'vison', 'fisao', 'vizaum',
    ]),
    forbiddenSubservienceWords: Object.freeze([]),
  }),
});

export function resolveActiveProfile(idOrTheme) {
  const raw = typeof idOrTheme === 'object' && idOrTheme !== null
    ? idOrTheme
    : getProfileConfig(idOrTheme);
  const id = normalizeProfileId(raw?.id || raw?.cssTheme || idOrTheme);
  const canon = CANONICAL_CORE_PROFILES[id] || CANONICAL_CORE_PROFILES.ultron;
  const hasContractDisplayName = typeof raw?.shortDockLabel === 'string' && raw.shortDockLabel.trim().length > 0;
  const displayName = (hasContractDisplayName ? raw.displayName : (raw?.label || canon.displayName)) || canon.displayName;
  const shortDockLabel = raw?.shortDockLabel || canon.shortDockLabel;
  const primaryHex = raw?.primaryHex || (raw?.id === 'jarvis' && raw?.primary === '#2B82FF' ? canon.primaryHex : (raw?.primary || canon.primaryHex));
  const glowHex = raw?.glowHex || raw?.glow || canon.glowHex;
  const darkHex = raw?.darkHex || canon.darkHex;
  const borderHex = raw?.borderHex || canon.borderHex;
  const onlineAnnouncement = raw?.onlineAnnouncement || canon.onlineAnnouncement;
  const speakingHudCaption = raw?.speakingHudCaption || raw?.speakingHint || canon.speakingHudCaption;
  const inputPlaceholder = raw?.inputPlaceholder || raw?.wakePhrase || canon.inputPlaceholder;
  const fastPathLabel = raw?.fastPathLabel || canon.fastPathLabel;
  const cloudFailoverLabel = raw?.cloudFailoverLabel || canon.cloudFailoverLabel;
  const sfxBank = raw?.sfxBank && typeof raw.sfxBank === 'object'
    ? { ...canon.sfxBank, ...raw.sfxBank }
    : canon.sfxBank;
  const wakeWords = Array.isArray(raw?.wakeWords) && raw.wakeWords.length
    ? raw.wakeWords
    : canon.wakeWords;
  const wakeWord = raw?.wakeWord || canon.wakeWords[0];

  return Object.freeze({
    ...canon,
    ...raw,
    id,
    cssTheme: raw?.cssTheme || canon.cssTheme,
    displayName,
    shortDockLabel,
    primaryHex,
    glowHex,
    darkHex,
    borderHex,
    onlineAnnouncement,
    speakingHudCaption,
    inputPlaceholder,
    fastPathLabel,
    cloudFailoverLabel,
    sfxBank,
    wakeWords,
    wakeWord,
  });
}

export function listResolvedProfiles() {
  return listProfilesConfig().map(p => resolveActiveProfile(p));
}
