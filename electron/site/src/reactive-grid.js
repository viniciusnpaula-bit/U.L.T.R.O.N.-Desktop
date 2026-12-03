// Grade fluida reativa em 60 FPS usando Shader GLSL WebGL (+ fallback orgânico 2D).
import { getThemeTokens } from './core-ui/theme-tokens.js';
import { createFluidGridShader } from './fluid-grid-shader.js';

export function criarGradeReativa(canvas) {
  if (!canvas || typeof canvas.getContext !== 'function') {
    return {
      iniciar() {},
      parar() {},
      destruir() {},
      setTheme() {},
      setAudioLevel() {},
      setCorePosition() {},
      emitShockwave() {},
      setAlert() {},
      setFocusMode() {},
      setGamePaused() {},
      pulseAudio() {},
      triggerColoredShockwave() {},
      isWebGL: () => false,
    };
  }

  const reduzir = Boolean(window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches);
  let themeTokens = getThemeTokens('ultron');
  const shader = createFluidGridShader(canvas, themeTokens.primary);

  let w = 0;
  let h = 0;
  let dpr = 1;
  let raf = 0;
  let running = false;
  let lastTime = performance.now();

  let audioTarget = 0;
  let pulseBoost = 0;
  let pulseTimer = 0;
  let shockRestoreTimer = 0;
  let speaking = false;
  let gamePaused = false;

  function medir() {
    dpr = Math.min(2, window.devicePixelRatio || 1);
    w = Math.max(1, window.innerWidth || 1280);
    h = Math.max(1, window.innerHeight || 720);
    canvas.width = Math.max(1, Math.round(w * dpr));
    canvas.height = Math.max(1, Math.round(h * dpr));
    shader.resize(w, h, dpr);
  }

  function emitShockwave(originX = w / 2, originY = h / 2) {
    if (reduzir) return;
    if (Number.isFinite(originX) && Number.isFinite(originY) && w > 0 && h > 0) {
      shader.setCorePosition(originX / w, 1 - originY / h);
    }
    shader.triggerShockwave();
  }

  function renderFrame(now) {
    const rawDt = (now - lastTime) / 1000;
    const dt = Number.isFinite(rawDt) && rawDt > 0 ? Math.min(0.05, rawDt) : 0.016;
    lastTime = now;

    const timeStep = reduzir ? dt * 0.25 : dt;
    const baseLevel = speaking
      ? Math.max(audioTarget, 0.48 + 0.22 * Math.sin(now * 0.011))
      : audioTarget;
    const effectiveLevel = Math.min(1, baseLevel + pulseBoost);

    shader.update(timeStep, effectiveLevel);
    raf = requestAnimationFrame(renderFrame);
  }

  function onVisibility() {
    if (document.hidden || gamePaused) {
      cancelAnimationFrame(raf);
      raf = 0;
    } else if (running && !raf) {
      lastTime = performance.now();
      raf = requestAnimationFrame(renderFrame);
    }
  }

  window.addEventListener('resize', medir);
  document.addEventListener('visibilitychange', onVisibility);

  return {
    iniciar() {
      if (running) return;
      running = true;
      medir();
      if (!document.hidden && !gamePaused) {
        lastTime = performance.now();
        raf = requestAnimationFrame(renderFrame);
      }
    },
    parar() {
      running = false;
      cancelAnimationFrame(raf);
      raf = 0;
    },
    destruir() {
      this.parar();
      clearTimeout(pulseTimer);
      clearTimeout(shockRestoreTimer);
      window.removeEventListener('resize', medir);
      document.removeEventListener('visibilitychange', onVisibility);
      shader.dispose();
    },
    pulseAudio(boost = 0.25, durationMs = 120) {
      clearTimeout(pulseTimer);
      pulseBoost = Math.max(0, Math.min(0.85, Number(boost) || 0.25));
      pulseTimer = setTimeout(() => { pulseBoost = 0; }, Math.max(40, Number(durationMs) || 120));
    },
    triggerColoredShockwave(hexColor, originX = w / 2, originY = h / 2, restoreMs = 900) {
      clearTimeout(shockRestoreTimer);
      const canonical = String(hexColor || '').toUpperCase() === '#2B82FF' ? '#3E8FBF' : hexColor;
      if (canonical) shader.setProfileColor(canonical);
      emitShockwave(originX, originY);
      if (canonical) {
        shockRestoreTimer = setTimeout(() => shader.setProfileColor(themeTokens.primary), restoreMs);
      }
    },
    setTheme(theme) {
      themeTokens = getThemeTokens(theme);
      shader.setProfileColor(themeTokens.primary);
    },
    setAudioLevel(level01, isSpeaking = false) {
      const clamped = Math.max(0, Math.min(1, Number(level01) || 0));
      speaking = Boolean(isSpeaking);
      audioTarget = speaking ? Math.max(0.55, clamped) : clamped;
    },
    setCorePosition(normX, normY) {
      shader.setCorePosition(normX, normY);
    },
    emitShockwave,
    setAlert(active) {
      shader.setAlert(Boolean(active));
    },
    setFocusMode(enabled) {
      shader.setModeBoost(enabled ? 1.0 : 0.78);
    },
    setGamePaused(paused) {
      const next = Boolean(paused);
      if (next === gamePaused) return;
      gamePaused = next;
      onVisibility();
    },
    isWebGL: () => shader.isWebGL(),
  };
}
