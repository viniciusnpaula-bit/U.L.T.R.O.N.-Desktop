// Utilitários leves em Vanilla ESM para superfícies Obsidian (#252A30 / #BFC7CE)
// e micro-efeitos DecryptedText / GlitchText em trocas de telemetria.

export const OBSIDIAN_SURFACE_BG = '#252A30';
export const OBSIDIAN_BORDER_CSS = '1px solid rgba(191, 199, 206, 0.14)';

export function applyObsidianPanelStyle(node, { radius = '12px', background = OBSIDIAN_SURFACE_BG } = {}) {
  if (!node || !node.style) return node;
  node.style.backgroundColor = background;
  node.style.border = OBSIDIAN_BORDER_CSS;
  if (radius) node.style.borderRadius = radius;
  return node;
}

function prefersReducedMotion() {
  try {
    return typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches === true;
  } catch {
    return false;
  }
}

export function animateDecryptedText(element, targetText, {
  durationMs = 240,
  charset = '0123456789ABCDEF%°C./_-',
  reducedMotion = prefersReducedMotion(),
} = {}) {
  const finalStr = String(targetText ?? '');
  if (!element) return () => {};
  if (reducedMotion || durationMs <= 0 || !finalStr) {
    element.textContent = finalStr;
    return () => {};
  }

  let rafId = 0;
  let cancelled = false;
  const start = typeof performance !== 'undefined' ? performance.now() : Date.now();

  const step = now => {
    if (cancelled) return;
    const ts = typeof now === 'number' ? now : (typeof performance !== 'undefined' ? performance.now() : Date.now());
    const progress = Math.min(1, Math.max(0, (ts - start) / durationMs));
    const revealCount = Math.floor(progress * finalStr.length);
    let out = '';
    for (let i = 0; i < finalStr.length; i += 1) {
      const ch = finalStr[i];
      if (i < revealCount || ch === ' ' || ch === '/' || ch === ':') {
        out += ch;
      } else {
        out += charset[(i + Math.floor(ts / 32)) % charset.length];
      }
    }
    element.textContent = out;
    if (progress < 1 && typeof requestAnimationFrame === 'function') {
      rafId = requestAnimationFrame(step);
    } else {
      element.textContent = finalStr;
    }
  };

  if (typeof requestAnimationFrame === 'function') {
    rafId = requestAnimationFrame(step);
  } else {
    element.textContent = finalStr;
  }

  return () => {
    cancelled = true;
    if (rafId && typeof cancelAnimationFrame === 'function') {
      cancelAnimationFrame(rafId);
    }
  };
}

export function triggerGlitchText(element, targetText, {
  durationMs = 160,
  charset = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789/#',
  reducedMotion = prefersReducedMotion(),
} = {}) {
  const finalStr = String(targetText ?? '');
  if (!element) return () => {};
  if (reducedMotion || durationMs <= 0 || !finalStr) {
    element.textContent = finalStr;
    return () => {};
  }

  if (element.dataset) element.dataset.glitch = 'on';
  let frame = 0;
  const scrambled = () => finalStr.split('').map((ch, idx) => (
    ch === ' ' || ch === '/' ? ch : charset[(idx * 7 + frame * 13) % charset.length]
  )).join('');

  element.textContent = scrambled();
  const t1 = setTimeout(() => {
    frame += 1;
    element.textContent = scrambled();
  }, Math.round(durationMs * 0.45));
  const t2 = setTimeout(() => {
    element.textContent = finalStr;
    if (element.dataset) element.dataset.glitch = 'off';
  }, durationMs);

  return () => {
    clearTimeout(t1);
    clearTimeout(t2);
    if (element.dataset) element.dataset.glitch = 'off';
    element.textContent = finalStr;
  };
}

export function createTelemetrySwapAnimator() {
  const lastValues = new Map();
  const activeCancels = new Map();

  function setValue(key, element, nextText, { mode = 'decrypt', durationMs = 220 } = {}) {
    if (!element) return;
    const str = String(nextText ?? '');
    if (lastValues.get(key) === str) {
      if (element.textContent !== str) element.textContent = str;
      return;
    }
    lastValues.set(key, str);
    activeCancels.get(key)?.();
    const cancel = mode === 'glitch'
      ? triggerGlitchText(element, str, { durationMs })
      : animateDecryptedText(element, str, { durationMs });
    activeCancels.set(key, cancel);
  }

  function cancelAll() {
    for (const cancel of activeCancels.values()) {
      try { cancel(); } catch {}
    }
    activeCancels.clear();
  }

  return Object.freeze({ setValue, cancelAll });
}
