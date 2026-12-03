// Motor de SFX Web Audio API (<15ms de latência) — Contrato 2 (13 SfxEvents) + Modulação por activeProfile.sfxBank.
import { CANONICAL_CORE_PROFILES, resolveActiveProfile } from './stage-modules/profile-adapter.js';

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

export const SFX_EVENT_LIST = Object.freeze(Object.values(SFX_EVENTS));

export const SFX_RAW_FILENAMES = Object.freeze({
  wakeDetected: 'sfx_wake_detected.wav',
  speechEnd: 'sfx_speech_end.wav',
  ttsStart: 'sfx_tts_start.wav',
  ttsEnd: 'sfx_tts_end.wav',
  actionDone: 'sfx_action_done.wav',
  modeSwitch: 'sfx_mode_switch.wav',
  cardOpen: 'sfx_card_open.wav',
  cardDismiss: 'sfx_card_dismiss.wav',
  jarvisTakeover: 'sfx_jarvis_takeover.wav',
  visionFusion: 'sfx_vision_fusion.wav',
  vaultUnlock: 'sfx_vault_unlock.wav',
  vaultLock: 'sfx_vault_lock.wav',
  clipboardSecureCopy: 'sfx_clipboard_secure_copy.wav',
});

export const DEFAULT_SFX_BANKS = Object.freeze({
  ultron_crimson_pulse: CANONICAL_CORE_PROFILES.ultron.sfxBank,
  jarvis_cobalt_chime: CANONICAL_CORE_PROFILES.jarvis.sfxBank,
  visao_mind_harmonic: CANONICAL_CORE_PROFILES.visao.sfxBank,
});

function resolveBank(profileOrBank) {
  if (profileOrBank && typeof profileOrBank === 'object' && profileOrBank.bankId) {
    return profileOrBank;
  }
  const prof = resolveActiveProfile(profileOrBank || 'ultron');
  return prof.sfxBank;
}

function waveformConfig(bank) {
  switch (bank.bankId) {
    case 'jarvis_cobalt_chime':
      return { mainType: 'sine', harmonicType: 'triangle', harmonicRatio: 2.0, harmonicGain: 0.22 };
    case 'visao_mind_harmonic':
      return { mainType: 'sine', harmonicType: 'sine', harmonicRatio: 2.0, harmonicGain: 0.28, shimmerDetune: 7 };
    case 'ultron_crimson_pulse':
    default:
      return { mainType: 'sine', harmonicType: 'triangle', harmonicRatio: 0.5, harmonicGain: 0.24 };
  }
}

function buildCueSteps(eventName, bank) {
  const root = Number(bank.rootHz) || 659.25;
  const accent = Number(bank.accentHz) || 987.77;
  const fifth = root * 1.498;
  const third = root * 1.25;
  const fourth = root * 1.334;
  const octave = root * 2.0;
  const sub = root * 0.5;

  switch (eventName) {
    case SFX_EVENTS.wakeDetected:
      return [
        { freq: root, offset: 0, dur: 0.055, gain: 0.14 },
        { freq: accent, offset: 0.048, dur: 0.085, gain: 0.16 },
      ];
    case SFX_EVENTS.speechEnd:
      return [
        { freq: accent * 0.78, offset: 0, dur: 0.042, gain: 0.10 },
        { freq: root * 0.68, offset: 0.036, dur: 0.055, gain: 0.09 },
      ];
    case SFX_EVENTS.ttsStart:
      return [
        { freq: root * 0.85, offset: 0, dur: 0.065, gain: 0.08 },
      ];
    case SFX_EVENTS.ttsEnd:
      return [
        { freq: root * 0.72, offset: 0, dur: 0.070, gain: 0.08 },
      ];
    case SFX_EVENTS.actionDone:
      return [
        { freq: root, offset: 0, dur: 0.050, gain: 0.12 },
        { freq: fifth, offset: 0.045, dur: 0.075, gain: 0.14 },
      ];
    case SFX_EVENTS.modeSwitch:
      return [
        { freq: root * 0.75, offset: 0, dur: 0.055, gain: 0.11 },
        { freq: fourth, offset: 0.045, dur: 0.060, gain: 0.12 },
        { freq: accent, offset: 0.090, dur: 0.085, gain: 0.13 },
      ];
    case SFX_EVENTS.cardOpen:
      return [
        { freq: root, offset: 0, dur: 0.045, gain: 0.10 },
        { freq: third, offset: 0.038, dur: 0.055, gain: 0.11 },
        { freq: accent, offset: 0.076, dur: 0.075, gain: 0.12 },
      ];
    case SFX_EVENTS.cardDismiss:
      return [
        { freq: accent * 0.82, offset: 0, dur: 0.042, gain: 0.09 },
        { freq: root * 0.62, offset: 0.038, dur: 0.068, gain: 0.08 },
      ];
    case SFX_EVENTS.jarvisTakeover:
      return [
        { freq: 523.25, offset: 0, dur: 0.095, gain: 0.15 },
        { freq: 659.25, offset: 0.085, dur: 0.105, gain: 0.16 },
        { freq: 783.99, offset: 0.175, dur: 0.120, gain: 0.17 },
        { freq: 1046.5, offset: 0.275, dur: 0.180, gain: 0.18 },
      ];
    case SFX_EVENTS.visionFusion:
      return [
        { freq: 440.00, offset: 0, dur: 0.120, gain: 0.14 },
        { freq: 587.33, offset: 0.090, dur: 0.130, gain: 0.15 },
        { freq: 659.25, offset: 0.190, dur: 0.150, gain: 0.16 },
        { freq: 880.00, offset: 0.310, dur: 0.220, gain: 0.17 },
      ];
    case SFX_EVENTS.vaultUnlock:
      return [
        { freq: sub, offset: 0, dur: 0.050, gain: 0.13 },
        { freq: root, offset: 0.045, dur: 0.060, gain: 0.14 },
        { freq: octave, offset: 0.098, dur: 0.095, gain: 0.15 },
      ];
    case SFX_EVENTS.vaultLock:
      return [
        { freq: accent, offset: 0, dur: 0.055, gain: 0.13 },
        { freq: sub, offset: 0.050, dur: 0.105, gain: 0.14 },
      ];
    case SFX_EVENTS.clipboardSecureCopy:
      return [
        { freq: accent, offset: 0, dur: 0.036, gain: 0.12 },
        { freq: accent * 1.25, offset: 0.044, dur: 0.052, gain: 0.13 },
      ];
    default:
      return null;
  }
}

export function createSfxPlayer({
  audioContextFactory = null,
  initialProfile = 'ultron',
  discreetMode = false,
  nowMs = () => (typeof performance !== 'undefined' ? performance.now() : Date.now()),
} = {}) {
  let ctx = null;
  let activeProfile = resolveActiveProfile(initialProfile);
  let activeBank = resolveBank(activeProfile);
  let discreet = Boolean(discreetMode);
  let lastLatencyMs = 0;

  function defaultAudioContextFactory() {
    const Ctor = globalThis?.window?.AudioContext || globalThis?.window?.webkitAudioContext || globalThis?.AudioContext;
    if (typeof Ctor !== 'function') return null;
    try {
      return new Ctor({ latencyHint: 'interactive' });
    } catch {
      return new Ctor();
    }
  }

  function ensureContext() {
    if (ctx) {
      if (ctx.state === 'suspended' && typeof ctx.resume === 'function') {
        try { ctx.resume().catch?.(() => {}); } catch {}
      }
      return ctx;
    }
    const factory = typeof audioContextFactory === 'function' ? audioContextFactory : defaultAudioContextFactory;
    try {
      ctx = factory();
      if (ctx && ctx.state === 'suspended' && typeof ctx.resume === 'function') {
        try { ctx.resume().catch?.(() => {}); } catch {}
      }
    } catch {
      ctx = null;
    }
    return ctx;
  }

  function setProfile(profileOrBank) {
    if (profileOrBank && typeof profileOrBank === 'object' && profileOrBank.bankId) {
      activeBank = { ...activeBank, ...profileOrBank };
      return activeBank;
    }
    activeProfile = resolveActiveProfile(profileOrBank || 'ultron');
    activeBank = resolveBank(activeProfile);
    return activeBank;
  }

  function setDiscreetMode(enabled) {
    discreet = Boolean(enabled);
    return discreet;
  }

  function warmup() {
    return Boolean(ensureContext());
  }

  function play(eventName, opts = {}) {
    const startedAt = nowMs();
    if (!Object.hasOwn(SFX_EVENTS, eventName)) {
      return { played: false, muted: discreet, reason: 'unknown_event', event: eventName, latencyMs: 0 };
    }
    if (discreet) {
      lastLatencyMs = Math.max(0, nowMs() - startedAt);
      return {
        played: false,
        muted: true,
        reason: 'discreet_mode',
        event: eventName,
        rawFile: SFX_RAW_FILENAMES[eventName],
        bankId: activeBank.bankId,
        latencyMs: lastLatencyMs,
      };
    }

    const bank = opts.profile ? resolveBank(opts.profile) : activeBank;
    const steps = buildCueSteps(eventName, bank);
    const audioCtx = ensureContext();
    if (!audioCtx || !steps) {
      lastLatencyMs = Math.max(0, nowMs() - startedAt);
      return {
        played: false,
        muted: false,
        reason: 'no_audio_context',
        event: eventName,
        rawFile: SFX_RAW_FILENAMES[eventName],
        bankId: bank.bankId,
        latencyMs: lastLatencyMs,
      };
    }

    const baseTime = Number.isFinite(audioCtx.currentTime) ? audioCtx.currentTime : 0;
    const wf = waveformConfig(bank);
    const attackRatio = Math.max(0.04, Math.min(0.4, Number(bank.attackRatio) || 0.12));
    const releaseRatio = Math.max(0.15, Math.min(0.7, Number(bank.releaseRatio) || 0.35));
    const gainScale = Math.max(0.1, Math.min(1.5, Number(opts.volume) || 1));

    for (const step of steps) {
      const start = baseTime + step.offset;
      const dur = Math.max(0.025, step.dur);
      const peakAt = start + dur * attackRatio;
      const releaseStart = Math.max(peakAt + 0.004, start + dur * (1 - releaseRatio));
      const end = start + dur;
      const peakGain = Math.max(0.001, step.gain * gainScale);

      const osc = audioCtx.createOscillator();
      const gain = audioCtx.createGain();
      osc.type = wf.mainType;
      osc.frequency.setValueAtTime(step.freq, start);
      gain.gain.setValueAtTime(0.0001, start);
      gain.gain.linearRampToValueAtTime(peakGain, peakAt);
      gain.gain.setValueAtTime(peakGain, releaseStart);
      gain.gain.exponentialRampToValueAtTime(0.0001, end);
      osc.connect(gain);
      gain.connect(audioCtx.destination);
      osc.start(start);
      osc.stop(end + 0.005);

      if (wf.harmonicRatio && wf.harmonicGain > 0) {
        const subOsc = audioCtx.createOscillator();
        const subGain = audioCtx.createGain();
        subOsc.type = wf.harmonicType || 'sine';
        subOsc.frequency.setValueAtTime(step.freq * wf.harmonicRatio, start);
        if (wf.shimmerDetune && subOsc.detune?.setValueAtTime) {
          subOsc.detune.setValueAtTime(wf.shimmerDetune, start);
        }
        const hPeak = Math.max(0.0005, peakGain * wf.harmonicGain);
        subGain.gain.setValueAtTime(0.0001, start);
        subGain.gain.linearRampToValueAtTime(hPeak, peakAt);
        subGain.gain.exponentialRampToValueAtTime(0.0001, end);
        subOsc.connect(subGain);
        subGain.connect(audioCtx.destination);
        subOsc.start(start);
        subOsc.stop(end + 0.005);
      }
    }

    lastLatencyMs = Math.max(0, nowMs() - startedAt);
    return {
      played: true,
      muted: false,
      event: eventName,
      rawFile: SFX_RAW_FILENAMES[eventName],
      bankId: bank.bankId,
      stepsCount: steps.length,
      latencyMs: lastLatencyMs,
    };
  }

  function destroy() {
    if (ctx && typeof ctx.close === 'function') {
      try { ctx.close().catch?.(() => {}); } catch {}
    }
    ctx = null;
  }

  return Object.freeze({
    play,
    warmup,
    setProfile,
    setDiscreetMode,
    isDiscreetMode: () => discreet,
    getActiveBank: () => activeBank,
    getLastLatencyMs: () => lastLatencyMs,
    destroy,
  });
}
