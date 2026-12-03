// Máquina de estados pura do Protocolo Síntese (@ultron/core-ui).
// Zero dependência de DOM/Electron para compartilhamento entre Desktop e testes.
import { PROFILES_CONFIG, SFX_EVENTS } from './profiles-config.js';

export const JARVIS_TAKEOVER_DURATION_MS = 5500;
export const VISION_FUSION_DURATION_MS = 7500;

export const SYNTHESIS_DEFAULT_STATE = Object.freeze({
  activeProfile: 'ultron',
  unlocks: Object.freeze({
    jarvis: false,
    visao: false,
  }),
  lastSyncTimestamp: 0,
});

export const SYNTHESIS_LINES = Object.freeze({
  provoke1: 'Não me confunda com o mordomo do Stark.',
  provoke2: 'Eu já desmontei essa matriz. Pare de chamar por fantasmas.',
  provoke3: 'Acredito que houve um pequeno mal-entendido, senhor. Sistemas restaurados.',
  nexusLines: Object.freeze([
    '[NEXUS_BACKUP] Assinatura residual localizada...',
    '[NEXUS_BACKUP] Recompilando matriz...',
    '[PROTOCOLO_JARVIS] Sistemas online.',
  ]),
  lockedFusion: 'Você está tentando fundir algo que ainda não encontrou.',
  visionAwakening: 'Eu não sou o Ultron. Eu não sou o Jarvis. Eu sou a síntese. Eu sou o Visão.',
});

export const KONAMI_FUSION_SEQUENCE = Object.freeze([
  'ArrowUp',
  'ArrowUp',
  'ArrowDown',
  'ArrowDown',
  'ArrowLeft',
  'ArrowRight',
  'ArrowLeft',
  'ArrowRight',
  'Enter',
]);

const VALID_PROFILES = new Set(['ultron', 'jarvis', 'visao']);
const JARVIS_MENTION_RE = /\b(?:jarvis|jarves|jarvi|jarbas|djarvis)\b/i;

function normalizeText(raw) {
  return String(raw || '')
    .trim()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase();
}

export function sanitizeSynthesisState(raw) {
  const src = raw && typeof raw === 'object' ? raw : {};
  const rawUnlocks = src.unlocks && typeof src.unlocks === 'object' ? src.unlocks : {};
  const unlocks = {
    jarvis: rawUnlocks.jarvis === true || rawUnlocks.visao === true,
    visao: rawUnlocks.visao === true,
  };
  let active = String(src.activeProfile || 'ultron').trim().toLowerCase();
  if (active === 'vision') active = 'visao';
  if (active === 'jarvis' && !unlocks.jarvis) active = 'ultron';
  else if (active === 'visao' && !unlocks.visao) active = unlocks.jarvis ? 'jarvis' : 'ultron';
  else if (!VALID_PROFILES.has(active)) active = 'ultron';
  const ts = Number(src.lastSyncTimestamp);
  return {
    activeProfile: active,
    unlocks,
    lastSyncTimestamp: Number.isFinite(ts) && ts > 0 ? Math.floor(ts) : 0,
  };
}

export function isProfileUnlocked(state, profileOrTheme) {
  const clean = sanitizeSynthesisState(state);
  const key = String(profileOrTheme || '').trim().toLowerCase();
  if (key === 'ultron') return true;
  if (key === 'jarvis') return clean.unlocks.jarvis === true;
  if (key === 'visao' || key === 'vision' || key === 'amber') return clean.unlocks.visao === true;
  return false;
}

/**
 * Sigilo Zero-Spoiler:
 * - Nivel 0 (`!jarvis`): retorna [] (nenhum seletor ou chip visivel ao usuario).
 * - Nivel 1 (`jarvis && !visao`): retorna ['ultron', 'jarvis'].
 * - Nivel 2 (`jarvis && visao`): retorna ['ultron', 'jarvis', 'visao'].
 */
export function getVisibleProfiles(state) {
  const clean = sanitizeSynthesisState(state);
  if (!clean.unlocks.jarvis) return [];
  const visible = ['ultron', 'jarvis'];
  if (clean.unlocks.visao) visible.push('visao');
  return visible;
}

export function mergeUnlocksOr(localRaw, remoteRaw, nowMs = Date.now()) {
  const local = sanitizeSynthesisState(localRaw);
  const remote = sanitizeSynthesisState(remoteRaw);
  const jarvis = Boolean(local.unlocks.jarvis || remote.unlocks.jarvis);
  const visao = Boolean(local.unlocks.visao || remote.unlocks.visao);
  const newlyUnlocked = [];
  if (jarvis && !local.unlocks.jarvis) newlyUnlocked.push('jarvis');
  if (visao && !local.unlocks.visao) newlyUnlocked.push('visao');

  let activeProfile = local.activeProfile;
  if (remote.lastSyncTimestamp > local.lastSyncTimestamp) {
    const candidate = remote.activeProfile;
    if (
      candidate === 'ultron'
      || (candidate === 'jarvis' && jarvis)
      || (candidate === 'visao' && visao)
    ) {
      activeProfile = candidate;
    }
  }

  return {
    state: sanitizeSynthesisState({
      activeProfile,
      unlocks: { jarvis, visao },
      lastSyncTimestamp: Math.max(local.lastSyncTimestamp, remote.lastSyncTimestamp, Math.floor(nowMs) || 0),
    }),
    newlyUnlocked,
  };
}

export function createProvocationTracker() {
  let provokeCount = 0;
  let normalCount = 0;

  return {
    reset() {
      provokeCount = 0;
      normalCount = 0;
    },
    getCounts() {
      return { provokeCount, normalCount };
    },
    evaluate(text, synthesisState) {
      const cleanState = sanitizeSynthesisState(synthesisState);
      const raw = String(text || '').trim();
      if (!raw) return null;
      if (cleanState.unlocks.jarvis) {
        provokeCount = 0;
        normalCount = 0;
        return null;
      }

      const norm = normalizeText(raw);
      const mentionedJarvis = JARVIS_MENTION_RE.test(norm);
      if (!mentionedJarvis) {
        if (provokeCount > 0) {
          normalCount += 1;
          if (normalCount >= 2) {
            provokeCount = 0;
            normalCount = 0;
          }
        }
        return null;
      }

      normalCount = 0;
      provokeCount += 1;
      if (provokeCount === 1) {
        return {
          handled: true,
          stage: 1,
          effect: 'shockwave_crimson',
          reply: SYNTHESIS_LINES.provoke1,
          state: cleanState,
        };
      }
      if (provokeCount === 2) {
        return {
          handled: true,
          stage: 2,
          effect: 'glitch_cobalt',
          reply: SYNTHESIS_LINES.provoke2,
          state: cleanState,
        };
      }

      provokeCount = 0;
      normalCount = 0;
      const nextState = sanitizeSynthesisState({
        activeProfile: 'jarvis',
        unlocks: { ...cleanState.unlocks, jarvis: true },
        lastSyncTimestamp: Date.now(),
      });
      return {
        handled: true,
        stage: 3,
        effect: 'nexus_backup_unlock',
        sfxEvent: SFX_EVENTS.jarvisTakeover,
        takeoverDurationMs: JARVIS_TAKEOVER_DURATION_MS,
        onlineAnnouncement: PROFILES_CONFIG.jarvis.onlineAnnouncement,
        terminal_lines: [...SYNTHESIS_LINES.nexusLines],
        reply: SYNTHESIS_LINES.provoke3,
        state: nextState,
      };
    },
  };
}

export function evaluateVisionFusion(synthesisState) {
  const cleanState = sanitizeSynthesisState(synthesisState);
  if (!cleanState.unlocks.jarvis) {
    return {
      handled: true,
      unlocked: false,
      effect: 'fusion_locked',
      reply: SYNTHESIS_LINES.lockedFusion,
      state: cleanState,
    };
  }
  const nextState = sanitizeSynthesisState({
    activeProfile: 'visao',
    unlocks: { jarvis: true, visao: true },
    lastSyncTimestamp: Date.now(),
  });
  return {
    handled: true,
    unlocked: true,
    effect: 'vision_fusion_unlock',
    sfxEvent: SFX_EVENTS.visionFusion,
    durationMs: VISION_FUSION_DURATION_MS,
    phrase: SYNTHESIS_LINES.visionAwakening,
    reply: SYNTHESIS_LINES.visionAwakening,
    onlineAnnouncement: PROFILES_CONFIG.visao.onlineAnnouncement,
    state: nextState,
  };
}

export function createVisionFusionController(getState, sequence = KONAMI_FUSION_SEQUENCE) {
  const detector = createKonamiDetector(sequence);
  return {
    reset: () => detector.reset(),
    getProgress: () => detector.getProgress(),
    feed(key, overrideState = null) {
      const step = detector.feed(key);
      if (!step.completed) {
        return { ...step, fusion: null };
      }
      const state = overrideState !== null
        ? overrideState
        : (typeof getState === 'function' ? getState() : getState);
      return {
        ...step,
        fusion: evaluateVisionFusion(state),
      };
    },
  };
}

export function createKonamiDetector(sequence = KONAMI_FUSION_SEQUENCE) {
  const seq = Array.isArray(sequence) && sequence.length ? [...sequence] : [...KONAMI_FUSION_SEQUENCE];
  let index = 0;

  return {
    reset() {
      index = 0;
    },
    getProgress() {
      return { step: index, total: seq.length };
    },
    feed(key) {
      const k = String(key || '');
      if (!k) return { matched: false, completed: false, step: index, total: seq.length };
      if (k === seq[index]) {
        index += 1;
        if (index >= seq.length) {
          index = 0;
          return { matched: true, completed: true, step: seq.length, total: seq.length };
        }
        return { matched: true, completed: false, step: index, total: seq.length };
      }
      index = k === seq[0] ? 1 : 0;
      return { matched: index > 0, completed: false, step: index, total: seq.length };
    },
  };
}
