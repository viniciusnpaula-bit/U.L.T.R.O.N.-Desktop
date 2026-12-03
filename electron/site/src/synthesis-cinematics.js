// Efeitos visuais, micro-glitch cromático, takeover [NEXUS_BACKUP], Web Audio tátil
// e orquestração da cinemática autônoma V.I.S.Ã.O. (100% livre de innerHTML / CSP safe).

const DEFAULT_NEXUS_LINES = [
  '[NEXUS_BACKUP] Assinatura residual localizada...',
  '[NEXUS_BACKUP] Recompilando matriz...',
  '[PROTOCOLO_JARVIS] Sistemas online.',
];

export function createSynthesisAudio() {
  let ctx = null;

  function ensureContext() {
    if (ctx) {
      if (ctx.state === 'suspended') {
        ctx.resume().catch(() => {});
      }
      return ctx;
    }
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return null;
    try {
      ctx = new AudioCtx();
      return ctx;
    } catch {
      return null;
    }
  }

  return {
    playTactileTick() {
      const audio = ensureContext();
      if (!audio) return;
      try {
        const now = audio.currentTime;
        const osc = audio.createOscillator();
        const gain = audio.createGain();
        osc.type = 'triangle';
        osc.frequency.setValueAtTime(880, now);
        osc.frequency.exponentialRampToValueAtTime(420, now + 0.022);
        gain.gain.setValueAtTime(0.045, now);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.026);
        osc.connect(gain);
        gain.connect(audio.destination);
        osc.start(now);
        osc.stop(now + 0.028);
      } catch {}
    },
    playCobaltStatic(durationMs = 160) {
      const audio = ensureContext();
      if (!audio) return;
      try {
        const now = audio.currentTime;
        const dur = Math.max(0.08, durationMs / 1000);
        const bufferSize = Math.max(256, Math.floor(audio.sampleRate * dur));
        const buffer = audio.createBuffer(1, bufferSize, audio.sampleRate);
        const data = buffer.getChannelData(0);
        for (let i = 0; i < bufferSize; i += 1) {
          data[i] = (Math.random() * 2 - 1) * (1 - i / bufferSize);
        }
        const noise = audio.createBufferSource();
        noise.buffer = buffer;
        const filter = audio.createBiquadFilter();
        filter.type = 'bandpass';
        filter.frequency.setValueAtTime(1650, now);
        filter.Q.setValueAtTime(2.4, now);
        const gain = audio.createGain();
        gain.gain.setValueAtTime(0.08, now);
        gain.gain.exponentialRampToValueAtTime(0.001, now + dur);
        noise.connect(filter);
        filter.connect(gain);
        gain.connect(audio.destination);
        noise.start(now);
        noise.stop(now + dur);
      } catch {}
    },
    playNexusTransition() {
      const audio = ensureContext();
      if (!audio) return;
      try {
        const now = audio.currentTime;
        const osc = audio.createOscillator();
        const chime = audio.createOscillator();
        const gain = audio.createGain();
        osc.type = 'sine';
        osc.frequency.setValueAtTime(110, now);
        osc.frequency.exponentialRampToValueAtTime(220, now + 0.6);
        chime.type = 'triangle';
        chime.frequency.setValueAtTime(523.25, now + 0.35);
        chime.frequency.exponentialRampToValueAtTime(659.25, now + 1.05);
        gain.gain.setValueAtTime(0.001, now);
        gain.gain.linearRampToValueAtTime(0.07, now + 0.12);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + 1.25);
        osc.connect(gain);
        chime.connect(gain);
        gain.connect(audio.destination);
        osc.start(now);
        chime.start(now + 0.35);
        osc.stop(now + 1.3);
        chime.stop(now + 1.3);
      } catch {}
    },
  };
}

export function runCobaltMicroGlitch({ chamberEl, coreEl, orb, audio, durationMs = 165 } = {}) {
  audio?.playCobaltStatic(durationMs);
  chamberEl?.classList?.add('synthesis-glitch-cobalt');
  coreEl?.classList?.add('synthesis-glitch-cobalt');
  orb?.setInvasionState?.({ active: true, stage: 2, intensity: 0.65, color: '#3E8FBF' });
  return new Promise(resolve => {
    setTimeout(() => {
      chamberEl?.classList?.remove('synthesis-glitch-cobalt');
      coreEl?.classList?.remove('synthesis-glitch-cobalt');
      orb?.setInvasionState?.(null);
      resolve();
    }, durationMs);
  });
}

function waitMs(ms) {
  return new Promise(resolve => setTimeout(resolve, ms));
}

export async function runNexusBackupSequence({
  doc = document,
  overlayEl,
  terminalEl,
  coreEl,
  orb,
  audio,
  lines = DEFAULT_NEXUS_LINES,
  durationMs = 5500,
  onSwitchToJarvis,
  onTriggerShockwave,
  onSpeakJarvis,
  onInvasionState,
  onComplete,
} = {}) {
  if (!doc) return;
  const totalMs = Math.max(300, Number(durationMs) || 5500);
  const phase1Ms = Math.round(totalMs * 0.32);
  const phase2Ms = Math.round(totalMs * 0.36);
  const phase3Ms = Math.max(100, totalMs - phase1Ms - phase2Ms);

  doc.documentElement.dataset.synthesisTakeover = 'nexus';
  coreEl?.classList?.add('nexus-overload');
  if (terminalEl) terminalEl.replaceChildren();
  if (overlayEl) overlayEl.hidden = false;
  audio?.playNexusTransition();

  const emitInvasion = state => {
    orb?.setInvasionState?.(state);
    onInvasionState?.(state);
  };

  const renderLines = Array.isArray(lines) && lines.length ? lines : DEFAULT_NEXUS_LINES;
  for (let i = 0; i < renderLines.length; i += 1) {
    if (terminalEl) {
      const row = doc.createElement('div');
      row.className = i === renderLines.length - 1 ? 'nexus-line nexus-line-ready' : 'nexus-line';
      row.textContent = String(renderLines[i]);
      terminalEl.append(row);
    }
    if (i === 0) {
      emitInvasion({ active: true, stage: 1, progress: 0.25, intensity: 0.55, color: '#3E8FBF' });
      await waitMs(phase1Ms);
    } else if (i === 1) {
      emitInvasion({ active: true, stage: 2, progress: 0.65, intensity: 0.90, color: '#3E8FBF' });
      await waitMs(phase2Ms);
    } else if (i === renderLines.length - 1) {
      emitInvasion({ active: true, stage: 3, progress: 1.0, intensity: 1.0, color: '#3E8FBF' });
      await onSwitchToJarvis?.();
      onTriggerShockwave?.('#3E8FBF');
      await waitMs(phase3Ms);
    } else {
      await waitMs(Math.round(totalMs / Math.max(1, renderLines.length)));
    }
  }

  emitInvasion(null);
  coreEl?.classList?.remove('nexus-overload');
  delete doc.documentElement.dataset.synthesisTakeover;
  if (overlayEl) overlayEl.hidden = true;
  if (terminalEl) terminalEl.replaceChildren();

  onSpeakJarvis?.('Acredito que houve um pequeno mal-entendido, senhor. Sistemas restaurados.');
  onComplete?.();
}

export function launchVisionFusionCinematic({
  doc = document,
  win = window,
  overlayEl,
  orb,
  onFusionState,
  onSpeakVision,
  onComplete,
} = {}) {
  if (!overlayEl || !doc || !win) {
    onComplete?.();
    return () => {};
  }

  let finished = false;
  let safetyTimer = 0;
  overlayEl.replaceChildren();

  const emitFusion = state => {
    orb?.setFusionState?.(state);
    onFusionState?.(state);
  };
  emitFusion({ active: true, act: 1, progress: 0, intensity: 0.85 });

  const iframe = doc.createElement('iframe');
  iframe.src = './cinematics/vision_fusion.html';
  iframe.title = 'Protocolo Síntese';
  iframe.setAttribute('allow', 'autoplay');

  function cleanup() {
    if (finished) return;
    finished = true;
    clearTimeout(safetyTimer);
    win.removeEventListener('message', onMessage);
    emitFusion(null);
    overlayEl.replaceChildren();
    overlayEl.hidden = true;
    onComplete?.();
  }

  function onMessage(event) {
    if (event.source !== iframe.contentWindow) return;
    const msg = event.data;
    if (!msg || typeof msg !== 'object') return;
    if (msg.type === 'fusionState') {
      emitFusion({
        active: true,
        act: Number(msg.act) || 1,
        progress: Number(msg.progress) || 0,
        intensity: Number(msg.intensity) || 0.85,
      });
    } else if (msg.type === 'fusionSpeak' && typeof msg.text === 'string' && msg.text.trim()) {
      onSpeakVision?.(msg.text.trim());
    } else if (msg.type === 'onFusionComplete') {
      cleanup();
    }
  }

  win.addEventListener('message', onMessage);
  overlayEl.append(iframe);
  overlayEl.hidden = false;

  // Fallback de segurança caso a aba perca foco ou algum timer atrase
  safetyTimer = setTimeout(cleanup, 10800);
  return cleanup;
}
