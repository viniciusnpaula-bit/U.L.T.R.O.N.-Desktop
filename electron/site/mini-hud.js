import { criarOrbe } from './src/orb.js';
import { personaIdFromTheme } from './src/persona-cores.js';
import { resolveActiveProfile } from './src/stage-modules/profile-adapter.js';
import { createSvgIcon } from './src/stage-modules/svg-icons.js';

/* Segundo plano adaptativo:
   - Estilo "island": Dynamic Island (Notch configurável no topo ou laterais)
   - Estilo "orb": Núcleo Solto (Orbe 3D 96px arrastável + projeção holográfica + mini palco) */
const $ = id => document.getElementById(id);
let activeProfileCfg = resolveActiveProfile('ultron');

const island = $('island');
const freeCore = $('freeCore');
const coreAnchor = $('coreAnchor');
const coreOrbBtn = $('coreOrbBtn');
const waves = Array.from($('islandWaves').querySelectorAll('i'));

const islandOrb = criarOrbe($('hudOrb'), { modo: '3d' });
const freeOrb = criarOrbe($('freeOrbCanvas'), { modo: '3d' });

let activeStyle = 'island';
let activeTab = 'ask';
let expanded = false;
let pinned = false;
let islandMode = 'auto';
let islandPos = 'top-center';
let collapseTimer = null;
let shrinkWindowTimer = null;
let autoActivityTimer = null;
let quitArmTimer = null;
let animSeq = 0;
let lastResponseSeen = '';
let lastPalcoKey = '';
let lastTeleportSeq = 0;
let lastTeleportOutSeq = 0;
let teleportAnimTimer = null;
let fullscreenLocked = false;
let micPausedState = false;
let onlineState = true;
let mousePassthrough = true;
let cachedHitRects = [];
const HIT_RECT_MARGIN_PX = 6;

const mediaState = {
  active: false,
  playing: false,
  title: '',
  artist: '',
  audioLevel: 0,
};
let lastLyricsTrackKey = '';
let lyricsLoadedForKey = '';
let spectrumRaf = 0;
let spectrumPhase = 0;
let spectrumLastTs = 0;
const mixerDebounceTimers = new Map();
let mixerCurrentMaster = { volume: 50, muted: false };
let keepAwakeActive = false;
let activeTimers = [];
let countdownTimerId = null;
let shelfDragActive = false;
const activeNotices = new Map();

/* ── Inicialização de ícones SVG monocromáticos (100% createElementNS) ───── */
function montarIconesEstaticos() {
  const mapa = [
    ['islandTabIconAsk', 'chat', 12],
    ['islandTabIconMedia', 'music', 12],
    ['islandTabIconMixer', 'sliders', 12],
    ['islandSend', 'send', 13],
    ['coreSend', 'send', 13],
    ['islandMediaFallback', 'music', 18],
    ['islandPillCoverFallback', 'music', 11],
    ['islandMediaPrev', 'prev', 14],
    ['islandMediaPlay', 'play', 15],
    ['islandMediaNext', 'next', 14],
    ['islandLyricsIcon', 'lyrics', 13],
    ['mixerMasterMute', 'volume', 14],
    ['mixerMicIcon', 'mic', 13],
    ['islandTimerIcon', 'clock', 11],
    ['islandKeepAwakeBtn', 'sun', 13],
    ['islandShelfClose', 'close', 13],
    ['shelfIconAnalyze', 'sparkles', 16],
    ['shelfIconObsidian', 'folder', 16],
    ['shelfIconMobile', 'smartphone', 16],
  ];
  for (const [id, icon, size] of mapa) {
    const node = $(id);
    if (node) node.replaceChildren(createSvgIcon(icon, { size }));
  }
}
montarIconesEstaticos();

function sincronizarMotoresOrbe() {
  if (document.hidden || fullscreenLocked) {
    islandOrb.parar();
    freeOrb.parar();
    return;
  }
  if (activeStyle === 'orb') {
    islandOrb.parar();
    freeOrb.iniciar();
  } else {
    freeOrb.parar();
    islandOrb.iniciar();
  }
}

sincronizarMotoresOrbe();

function aplicarLayoutOrbe(info) {
  if (!info || typeof info !== 'object') return;
  if (info.side === 'left' || info.side === 'right') {
    freeCore.dataset.side = info.side;
  }
  if (Number.isFinite(info.orbOffsetY)) {
    coreAnchor.style.setProperty('--orb-y', `${Math.round(info.orbOffsetY)}px`);
  }
}

function inputFocado() {
  return document.activeElement === $('islandInput') || document.activeElement === $('coreInput');
}

function mouseSobreAtivo() {
  return activeStyle === 'orb' ? freeCore.matches(':hover') : island.matches(':hover');
}

function atualizarHitRects() {
  let alvos;
  if (activeStyle === 'orb') {
    alvos = expanded ? [coreAnchor, $('coreCard')] : [coreOrbBtn, $('coreMicFab')];
  } else {
    const notices = Array.from($('islandNotices')?.querySelectorAll('.island-notice') || []);
    alvos = [island, ...notices];
  }
  const rects = [];
  for (const el of alvos) {
    if (!el || typeof el.getBoundingClientRect !== 'function') continue;
    const r = el.getBoundingClientRect();
    if (r.width > 0 && r.height > 0) {
      rects.push({
        x: Math.round(r.left),
        y: Math.round(r.top),
        width: Math.round(r.width),
        height: Math.round(r.height),
      });
    }
  }
  cachedHitRects = rects;
  window.ultron?.setHitRects?.(rects);
}

function pontoEmHitRects(x, y) {
  for (const r of cachedHitRects) {
    if (
      x >= r.x - HIT_RECT_MARGIN_PX
      && x <= r.x + r.width + HIT_RECT_MARGIN_PX
      && y >= r.y - HIT_RECT_MARGIN_PX
      && y <= r.y + r.height + HIT_RECT_MARGIN_PX
    ) {
      return true;
    }
  }
  return false;
}

function definirPassthrough(ignorar) {
  const proximo = fullscreenLocked ? true : (shelfDragActive ? false : Boolean(ignorar));
  if (proximo === mousePassthrough) return;
  mousePassthrough = proximo;
  window.ultron?.setMousePassthrough?.(proximo);
}

/* ── Abas da Dynamic Island (Ask / Mídia / Mixer) ────────────────────────── */
function switchIslandTab(tab) {
  const next = ['ask', 'media', 'mixer'].includes(tab) ? tab : 'ask';
  activeTab = next;
  island.dataset.tab = next;
  const tabMap = {
    ask: [$('islandTabBtnAsk'), $('islandPanelAsk')],
    media: [$('islandTabBtnMedia'), $('islandPanelMedia')],
    mixer: [$('islandTabBtnMixer'), $('islandPanelMixer')],
  };
  for (const [k, [btn, panel]] of Object.entries(tabMap)) {
    const ativo = k === next;
    btn?.setAttribute('aria-selected', String(ativo));
    if (panel) panel.hidden = !ativo;
  }
  if (next === 'mixer') {
    carregarMixer();
  }
  if (next === 'media') {
    desenharEspectroQuadro(0, false);
    sincronizarEspectro();
  } else {
    pararEspectro();
  }
  requestAnimationFrame(atualizarHitRects);
}

for (const btn of [$('islandTabBtnAsk'), $('islandTabBtnMedia'), $('islandTabBtnMixer')]) {
  btn?.addEventListener('click', event => {
    event.stopPropagation();
    switchIslandTab(btn.dataset.islandTab);
  });
}

async function aplicarExpansao(abrir) {
  const proximo = fullscreenLocked ? false : Boolean(abrir);
  if (proximo === expanded) return;
  const seq = ++animSeq;
  clearTimeout(shrinkWindowTimer);
  shrinkWindowTimer = null;

  if (proximo) {
    expanded = true;
    const layout = await window.ultron?.setIslandExpanded?.(true).catch(() => null);
    if (seq !== animSeq) return;
    if (activeStyle === 'orb') aplicarLayoutOrbe(layout);
    requestAnimationFrame(() => {
      if (seq !== animSeq) return;
      island.dataset.expanded = 'true';
      freeCore.dataset.expanded = 'true';
      if (activeTab === 'mixer') carregarMixer();
      sincronizarEspectro();
      atualizarHitRects();
    });
  } else {
    expanded = false;
    pinned = false;
    desarmarQuit();
    island.dataset.expanded = 'false';
    freeCore.dataset.expanded = 'false';
    pararEspectro();
    atualizarHitRects();
    shrinkWindowTimer = setTimeout(async () => {
      if (seq !== animSeq || expanded) return;
      const layout = await window.ultron?.setIslandExpanded?.(false).catch(() => null);
      if (activeStyle === 'orb') aplicarLayoutOrbe(layout);
      atualizarHitRects();
    }, 310);
  }
}

function agendarRecolher(ms = 280) {
  clearTimeout(collapseTimer);
  collapseTimer = setTimeout(() => {
    if (pinned || inputFocado()) return;
    aplicarExpansao(false);
  }, ms);
}

function expandirPorAtividade(ms = 5200) {
  if (fullscreenLocked) return;
  if (islandMode !== 'auto' && islandMode !== 'activity') return;
  clearTimeout(autoActivityTimer);
  aplicarExpansao(true);
  autoActivityTimer = setTimeout(() => {
    if (!pinned && !inputFocado() && !mouseSobreAtivo()) {
      aplicarExpansao(false);
    }
  }, ms);
}

function desarmarQuit() {
  clearTimeout(quitArmTimer);
  quitArmTimer = null;
  for (const id of ['hudQuit', 'coreQuit']) {
    const btn = $(id);
    if (btn) {
      btn.dataset.armed = 'false';
      btn.title = `Encerrar ${activeProfileCfg.shortDockLabel}`;
    }
  }
}

function acionarQuit(btn) {
  if (btn.dataset.armed === 'true') {
    window.ultron?.quitApp?.();
    return;
  }
  btn.dataset.armed = 'true';
  btn.title = `Clique novamente para encerrar ${activeProfileCfg.displayName}`;
  $('ctxTag').textContent = 'SAIR';
  $('ctxText').textContent = 'Clique de novo no botão desligar para encerrar';
  $('coreResponse').textContent = `Clique novamente no botão desligar para encerrar ${activeProfileCfg.displayName}.`;
  clearTimeout(quitArmTimer);
  quitArmTimer = setTimeout(desarmarQuit, 3500);
}

/* ── Interações Dynamic Island ───────────────────────────────────────────── */
island.addEventListener('mouseenter', () => {
  if (fullscreenLocked) return;
  clearTimeout(collapseTimer);
  if (islandMode === 'auto' || islandMode === 'hover') aplicarExpansao(true);
});
island.addEventListener('mouseleave', () => {
  if (pinned) return;
  if (islandMode === 'auto' || islandMode === 'hover') agendarRecolher(280);
});
$('islandToggleArea').addEventListener('click', () => {
  if (fullscreenLocked) return;
  pinned = !expanded;
  aplicarExpansao(!expanded);
});
$('islandToggleArea').addEventListener('dblclick', () => window.ultron?.returnToMain?.());
$('islandToggleArea').addEventListener('keydown', event => {
  if (event.key === 'Enter' || event.key === ' ') {
    event.preventDefault();
    $('islandToggleArea').click();
  }
});

/* ── Interações Núcleo Solto (arrastar + clique + hover) ─────────────────── */
let dragState = null;

coreOrbBtn.addEventListener('pointerdown', event => {
  if (event.button !== 0) return;
  clearTimeout(collapseTimer);
  dragState = {
    pointerId: event.pointerId,
    startX: event.screenX,
    startY: event.screenY,
    lastX: event.screenX,
    lastY: event.screenY,
    moved: false,
  };
  coreOrbBtn.setPointerCapture(event.pointerId);
});

coreOrbBtn.addEventListener('pointermove', event => {
  if (!dragState || event.pointerId !== dragState.pointerId) return;
  const dx = event.screenX - dragState.lastX;
  const dy = event.screenY - dragState.lastY;
  const total = Math.hypot(event.screenX - dragState.startX, event.screenY - dragState.startY);
  if (!dragState.moved && total > 5) {
    dragState.moved = true;
    coreOrbBtn.classList.add('dragging');
  }
  if (dragState.moved && (dx !== 0 || dy !== 0)) {
    dragState.lastX = event.screenX;
    dragState.lastY = event.screenY;
    window.ultron?.moveOrb?.(dx, dy, false).then(aplicarLayoutOrbe).catch(() => {});
  }
});

function finalizarArraste(event) {
  if (!dragState || event.pointerId !== dragState.pointerId) return;
  const foiArraste = dragState.moved;
  dragState = null;
  coreOrbBtn.classList.remove('dragging');
  try { coreOrbBtn.releasePointerCapture(event.pointerId); } catch {}
  if (foiArraste) {
    window.ultron?.moveOrb?.(0, 0, true).then(aplicarLayoutOrbe).catch(() => {});
    return;
  }
  pinned = !expanded;
  aplicarExpansao(!expanded);
}

coreOrbBtn.addEventListener('pointerup', finalizarArraste);
coreOrbBtn.addEventListener('pointercancel', finalizarArraste);
coreOrbBtn.addEventListener('dblclick', () => window.ultron?.returnToMain?.());
coreOrbBtn.addEventListener('keydown', event => {
  if (event.key === 'Enter' || event.key === ' ') {
    event.preventDefault();
    pinned = !expanded;
    aplicarExpansao(!expanded);
  }
});

freeCore.addEventListener('mouseenter', () => {
  if (fullscreenLocked) return;
  clearTimeout(collapseTimer);
  if (!dragState && (islandMode === 'auto' || islandMode === 'hover')) aplicarExpansao(true);
});
freeCore.addEventListener('mouseleave', () => {
  if (pinned || dragState) return;
  if (islandMode === 'auto' || islandMode === 'hover') agendarRecolher(320);
});

/* Botões comuns */
$('hudReturn').onclick = () => window.ultron?.returnToMain?.();
$('coreReturn').onclick = () => window.ultron?.returnToMain?.();
$('corePalcoOpen').onclick = () => window.ultron?.returnToMain?.();
$('hudQuit').onclick = () => acionarQuit($('hudQuit'));
$('coreQuit').onclick = () => acionarQuit($('coreQuit'));

/* Envio rápido de comandos (ambos os estilos) */
function vincularForm(formId, inputId, btnId) {
  const form = $(formId);
  const input = $(inputId);
  const sendBtn = $(btnId);
  form.addEventListener('submit', async event => {
    event.preventDefault();
    const text = input.value.trim();
    if (!text) return;
    input.disabled = true;
    sendBtn.disabled = true;
    try {
      const ok = await window.ultron?.sendHudCommand?.(text);
      if (ok) input.value = '';
    } finally {
      input.disabled = false;
      sendBtn.disabled = false;
      input.focus();
    }
  });
  input.addEventListener('blur', () => {
    if (!pinned && (islandMode === 'auto' || islandMode === 'hover') && !mouseSobreAtivo()) {
      agendarRecolher(350);
    }
  });
}
vincularForm('islandForm', 'islandInput', 'islandSend');
vincularForm('coreForm', 'coreInput', 'coreSend');

/* Ações rápidas whitelisted */
document.querySelectorAll('[data-hud-action]').forEach(botao => {
  botao.onclick = async event => {
    event.stopPropagation();
    const alvo = botao.dataset.hudAction;
    botao.disabled = true;
    try { await window.ultron?.runHudAction?.(alvo); }
    finally { setTimeout(() => { botao.disabled = false; }, 500); }
  };
});

/* ── Micro-espectro HiDPI via requestAnimationFrame (pausa no idle/pause) ── */
function pararEspectro() {
  if (spectrumRaf) {
    cancelAnimationFrame(spectrumRaf);
    spectrumRaf = 0;
  }
  spectrumLastTs = 0;
  waves.forEach(bar => {
    bar.style.height = '3px';
  });
}

function desenharEspectroQuadro(phase, ativo) {
  const canvas = $('islandSpectrum');
  if (!canvas) return;
  const ctx = canvas.getContext?.('2d');
  if (!ctx) return;

  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const cssW = 88;
  const cssH = 30;
  const targetW = Math.round(cssW * dpr);
  const targetH = Math.round(cssH * dpr);
  if (canvas.width !== targetW || canvas.height !== targetH) {
    canvas.width = targetW;
    canvas.height = targetH;
  }
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, cssW, cssH);

  let accent = activeProfileCfg.primaryHex || '#D92332';
  try {
    const cssCore = getComputedStyle(document.documentElement).getPropertyValue('--core').trim();
    if (cssCore) accent = cssCore;
  } catch {}

  const bars = 16;
  const gap = 2.5;
  const bw = (cssW - (bars - 1) * gap) / bars;
  const amp = ativo ? Math.max(0.24, Math.min(1, mediaState.audioLevel || 0.48)) : 0.10;
  if (ativo && typeof ctx.createLinearGradient === 'function') {
    const grad = ctx.createLinearGradient(0, 0, 0, cssH);
    grad.addColorStop(0, accent);
    grad.addColorStop(0.5, accent);
    grad.addColorStop(1, 'rgba(191, 199, 206, 0.55)');
    ctx.fillStyle = grad;
  } else {
    ctx.fillStyle = ativo ? accent : 'rgba(191, 199, 206, 0.30)';
  }
  for (let i = 0; i < bars; i++) {
    const normCenter = 1 - Math.abs((i / (bars - 1)) * 2 - 1) * 0.38;
    const osc = ativo ? (0.30 + 0.70 * Math.abs(Math.sin(phase + i * 0.58))) * normCenter : 0.14 * normCenter;
    const h = Math.max(3, Math.round(3 + amp * (cssH - 6) * osc));
    const x = i * (bw + gap);
    const y = Math.round((cssH - h) / 2);
    const radius = Math.min(bw / 2, h / 2, 2);
    if (typeof ctx.roundRect === 'function') {
      ctx.beginPath();
      ctx.roundRect(x, y, bw, h, radius);
      ctx.fill();
    } else {
      ctx.fillRect(x, y, bw, h);
    }
  }

  if (ativo) {
    waves.forEach((bar, idx) => {
      const osc = 0.42 + 0.58 * Math.sin(phase * 1.35 + idx * 1.12);
      bar.style.height = `${Math.round(3 + amp * 12 * osc)}px`;
    });
  }
}

function tickEspectro(now) {
  if (!mediaState.playing || document.hidden || fullscreenLocked || micPausedState) {
    desenharEspectroQuadro(spectrumPhase, false);
    pararEspectro();
    return;
  }
  const dt = spectrumLastTs ? Math.min(0.05, (now - spectrumLastTs) / 1000) : 0.016;
  spectrumLastTs = now;
  spectrumPhase += dt * 4.2;
  desenharEspectroQuadro(spectrumPhase, true);
  spectrumRaf = requestAnimationFrame(tickEspectro);
}

function sincronizarEspectro() {
  const deveAnimar = Boolean(
    mediaState.playing
    && !document.hidden
    && !fullscreenLocked
    && !micPausedState
    && activeStyle === 'island',
  );
  if (!deveAnimar) {
    desenharEspectroQuadro(spectrumPhase, false);
    pararEspectro();
    return;
  }
  if (!spectrumRaf) {
    spectrumLastTs = 0;
    spectrumRaf = requestAnimationFrame(tickEspectro);
  }
}

/* ── Mídia Viva + Letras LRCLIB (exclusivo via backend Python) ──────────── */
function safeCoverDataUrl(url) {
  const raw = String(url || '').trim();
  if (/^data:image\/(?:png|jpeg|webp);base64,[A-Za-z0-9+/=]+$/i.test(raw)) {
    return raw;
  }
  return '';
}

function aplicarMediaLive(data) {
  if (!data || typeof data !== 'object') return;
  const title = String(data.title || '').trim();
  const artist = String(data.artist || '').trim();
  const playing = Boolean(data.playing);
  const level = Number.isFinite(Number(data.audio_level)) ? Number(data.audio_level) : mediaState.audioLevel;
  const trackKey = `${title}|${artist}`;

  mediaState.active = Boolean(title);
  mediaState.playing = playing;
  mediaState.title = title;
  mediaState.artist = artist;
  mediaState.audioLevel = Math.max(0, Math.min(1, level));

  island.dataset.media = playing ? 'playing' : (title ? 'paused' : 'none');

  $('islandMediaTitle').textContent = title || 'Nenhuma mídia ativa';
  $('islandMediaArtist').textContent = artist || (title ? 'Reprodução no Windows' : 'Reproduza algo no Spotify ou navegador');

  const pillMediaEl = $('islandPillMedia');
  const pillTrackEl = $('islandPillTrack');
  const pillCoverEl = $('islandPillCover');
  const pillFallbackEl = $('islandPillCoverFallback');
  if (pillMediaEl) pillMediaEl.hidden = !title;
  if (pillTrackEl) pillTrackEl.textContent = title;

  const cover = safeCoverDataUrl(data.cover_data_url);
  const coverEl = $('islandMediaCover');
  const fallbackEl = $('islandMediaFallback');
  if (cover) {
    if (coverEl.src !== cover) coverEl.src = cover;
    coverEl.hidden = false;
    fallbackEl.hidden = true;
    if (pillCoverEl && pillFallbackEl) {
      if (pillCoverEl.src !== cover) pillCoverEl.src = cover;
      pillCoverEl.hidden = false;
      pillFallbackEl.hidden = true;
    }
  } else {
    coverEl.hidden = true;
    coverEl.removeAttribute('src');
    fallbackEl.hidden = false;
    if (pillCoverEl && pillFallbackEl) {
      pillCoverEl.hidden = true;
      pillCoverEl.removeAttribute('src');
      pillFallbackEl.hidden = false;
    }
  }

  $('islandMediaPlay')?.replaceChildren(createSvgIcon(playing ? 'pause' : 'play', { size: 15 }));

  if (trackKey !== lastLyricsTrackKey) {
    lastLyricsTrackKey = trackKey;
    lyricsLoadedForKey = '';
    island.dataset.lyrics = 'closed';
    if (!$('islandLyricsPanel').hidden) {
      $('islandLyricsPanel').hidden = true;
      $('islandLyricsToggle').setAttribute('aria-expanded', 'false');
      $('islandLyricsContent').replaceChildren();
    }
  }
  sincronizarEspectro();
  requestAnimationFrame(atualizarHitRects);
}

$('islandMediaPrev').onclick = event => {
  event.stopPropagation();
  window.ultron?.mediaControl?.('previous').catch(() => {});
};
$('islandMediaPlay').onclick = event => {
  event.stopPropagation();
  window.ultron?.mediaControl?.('play_pause').catch(() => {});
};
$('islandMediaNext').onclick = event => {
  event.stopPropagation();
  window.ultron?.mediaControl?.('next').catch(() => {});
};

function renderizarLetras(res) {
  const container = $('islandLyricsContent');
  container.replaceChildren();
  if (!res || !res.found) {
    const p = document.createElement('p');
    p.className = 'island-lyrics-line muted';
    p.textContent = mediaState.title
      ? 'Letra indisponível para esta faixa.'
      : 'Nenhuma faixa em reprodução para buscar letra.';
    container.append(p);
    return;
  }
  const synced = Array.isArray(res.synced) ? res.synced : [];
  if (synced.length) {
    for (const item of synced) {
      const p = document.createElement('p');
      p.className = 'island-lyrics-line';
      p.textContent = String(item.text || '');
      if (p.textContent) container.append(p);
    }
    return;
  }
  for (const line of String(res.plain || '').split(/\r?\n/)) {
    const clean = line.trim();
    if (!clean) continue;
    const p = document.createElement('p');
    p.className = 'island-lyrics-line';
    p.textContent = clean;
    container.append(p);
  }
}

$('islandLyricsToggle').onclick = async event => {
  event.stopPropagation();
  const panel = $('islandLyricsPanel');
  const btn = $('islandLyricsToggle');
  const abrir = panel.hidden;
  panel.hidden = !abrir;
  island.dataset.lyrics = abrir ? 'open' : 'closed';
  btn.setAttribute('aria-expanded', String(abrir));
  if (abrir && lyricsLoadedForKey !== lastLyricsTrackKey) {
    const loading = document.createElement('p');
    loading.className = 'island-lyrics-line muted';
    loading.textContent = 'Buscando letra...';
    $('islandLyricsContent').replaceChildren(loading);
    requestAnimationFrame(atualizarHitRects);
    try {
      const res = await window.ultron?.mediaLyrics?.();
      lyricsLoadedForKey = lastLyricsTrackKey;
      renderizarLetras(res);
    } catch {
      renderizarLetras({ found: false });
    }
  }
  requestAnimationFrame(atualizarHitRects);
};

/* ── Mixer Rápido WASAPI (sob demanda, debounce 150ms) ───────────────────── */
function atualizarEstiloSlider(slider, pct) {
  const num = Math.max(0, Math.min(100, Math.round(Number(pct) || 0)));
  slider.value = String(num);
  slider.style.setProperty('--pct', `${num}%`);
}

function agendarMixerSync(target, payload) {
  clearTimeout(mixerDebounceTimers.get(target));
  mixerDebounceTimers.set(target, setTimeout(() => {
    mixerDebounceTimers.delete(target);
    window.ultron?.setAudioMixer?.({ target, ...payload })
      .then(res => { if (res) renderizarMixer(res); })
      .catch(() => {});
  }, 150));
}

function renderizarMixer(data) {
  if (!data || typeof data !== 'object') return;
  const masterVol = Math.max(0, Math.min(100, Math.round(Number(data.master_volume ?? 50))));
  const masterMuted = Boolean(data.master_muted);
  mixerCurrentMaster = { volume: masterVol, muted: masterMuted };

  const masterSlider = $('mixerMasterSlider');
  atualizarEstiloSlider(masterSlider, masterVol);
  $('mixerMasterPct').textContent = masterMuted ? 'MUDO' : `${masterVol}%`;
  $('mixerMasterMute').setAttribute('aria-pressed', String(masterMuted));
  $('mixerMasterMute').replaceChildren(createSvgIcon(masterMuted ? 'mute' : 'volume', { size: 14 }));

  const micMuted = Boolean(data.mic_muted);
  $('mixerMicToggle').setAttribute('aria-pressed', String(micMuted));
  $('mixerMicIcon').replaceChildren(createSvgIcon(micMuted ? 'micOff' : 'mic', { size: 13 }));
  $('mixerMicLabel').textContent = micMuted ? 'Microfone silenciado' : 'Microfone ativo';

  const appsWrap = $('islandMixerApps');
  appsWrap.replaceChildren();
  const apps = Array.isArray(data.apps) ? data.apps : [];
  if (!apps.length) {
    const empty = document.createElement('p');
    empty.className = 'island-mixer-empty';
    empty.textContent = 'Nenhum aplicativo com sessão de áudio ativa.';
    appsWrap.append(empty);
  } else {
    for (const app of apps) {
      const target = String(app.key || app.app || '').trim();
      if (!target) continue;
      const vol = Math.max(0, Math.min(100, Math.round(Number(app.volume ?? 50))));
      const muted = Boolean(app.muted);

      const row = document.createElement('div');
      row.className = 'island-mixer-row';

      const muteBtn = document.createElement('button');
      muteBtn.type = 'button';
      muteBtn.className = 'island-icon-btn';
      muteBtn.setAttribute('aria-pressed', String(muted));
      muteBtn.title = muted ? `Reativar ${app.app}` : `Mutar ${app.app}`;
      muteBtn.append(createSvgIcon(muted ? 'mute' : 'volume', { size: 13 }));

      const nameEl = document.createElement('span');
      nameEl.className = 'island-mixer-name';
      nameEl.textContent = String(app.app || target);

      const slider = document.createElement('input');
      slider.type = 'range';
      slider.className = 'island-slider';
      slider.min = '0';
      slider.max = '100';
      slider.setAttribute('aria-label', `Volume de ${app.app || target}`);
      atualizarEstiloSlider(slider, vol);

      const pctEl = document.createElement('span');
      pctEl.className = 'island-mixer-pct tabular-nums';
      pctEl.textContent = muted ? 'MUDO' : `${vol}%`;

      slider.addEventListener('input', () => {
        const nextVol = Math.max(0, Math.min(100, Math.round(Number(slider.value) || 0)));
        atualizarEstiloSlider(slider, nextVol);
        pctEl.textContent = `${nextVol}%`;
        agendarMixerSync(target, { volume: nextVol });
      });

      muteBtn.addEventListener('click', event => {
        event.stopPropagation();
        const nextMuted = muteBtn.getAttribute('aria-pressed') !== 'true';
        muteBtn.setAttribute('aria-pressed', String(nextMuted));
        muteBtn.replaceChildren(createSvgIcon(nextMuted ? 'mute' : 'volume', { size: 13 }));
        pctEl.textContent = nextMuted ? 'MUDO' : `${slider.value}%`;
        window.ultron?.setAudioMixer?.({ target, muted: nextMuted })
          .then(res => { if (res) renderizarMixer(res); })
          .catch(() => {});
      });

      row.append(muteBtn, nameEl, slider, pctEl);
      appsWrap.append(row);
    }
  }
  requestAnimationFrame(atualizarHitRects);
}

async function carregarMixer() {
  try {
    const res = await window.ultron?.audioMixer?.();
    if (res) renderizarMixer(res);
  } catch {}
}

$('mixerMasterSlider').addEventListener('input', () => {
  const val = Math.max(0, Math.min(100, Math.round(Number($('mixerMasterSlider').value) || 0)));
  atualizarEstiloSlider($('mixerMasterSlider'), val);
  $('mixerMasterPct').textContent = `${val}%`;
  mixerCurrentMaster.volume = val;
  agendarMixerSync('master', { volume: val });
});

$('mixerMasterMute').addEventListener('click', event => {
  event.stopPropagation();
  const nextMuted = !mixerCurrentMaster.muted;
  mixerCurrentMaster.muted = nextMuted;
  window.ultron?.setAudioMixer?.({ target: 'master', muted: nextMuted })
    .then(res => { if (res) renderizarMixer(res); })
    .catch(() => {});
});

$('mixerMicToggle').addEventListener('click', event => {
  event.stopPropagation();
  const nextMuted = $('mixerMicToggle').getAttribute('aria-pressed') !== 'true';
  window.ultron?.setAudioMixer?.({ target: 'mic', muted: nextMuted })
    .then(res => { if (res) renderizarMixer(res); })
    .catch(() => {});
});

/* ── Atualização visual a partir do snapshot real ────────────────────────── */
function pintar(snapshot) {
  if (!snapshot) return;
  const theme = snapshot.theme || 'ultron';
  const persona = snapshot.persona || personaIdFromTheme(theme);
  document.documentElement.dataset.theme = theme;
  islandOrb.definirPersona(persona);
  freeOrb.definirPersona(persona);

  const nextStyle = snapshot.islandStyle === 'orb' ? 'orb' : 'island';
  if (nextStyle !== activeStyle) {
    activeStyle = nextStyle;
    document.body.dataset.style = activeStyle;
    sincronizarMotoresOrbe();
  } else {
    document.body.dataset.style = activeStyle;
  }

  islandMode = snapshot.islandMode || 'auto';
  island.dataset.mode = islandMode;
  islandPos = snapshot.islandPos || 'top-center';
  document.body.dataset.pos = islandPos;

  if (activeStyle === 'orb') {
    aplicarLayoutOrbe({ side: snapshot.orbSide, orbOffsetY: snapshot.orbOffsetY });
    if (snapshot.orbTeleportPhase === 'idle') {
      coreOrbBtn.classList.remove('teleport-out');
    }
    if (Number.isFinite(snapshot.orbTeleportOutSeq) && snapshot.orbTeleportOutSeq !== lastTeleportOutSeq) {
      if (lastTeleportOutSeq !== 0 || snapshot.orbTeleportPhase === 'out') {
        clearTimeout(teleportAnimTimer);
        coreOrbBtn.classList.remove('teleport-in');
        coreOrbBtn.classList.add('teleport-out');
      }
      lastTeleportOutSeq = snapshot.orbTeleportOutSeq;
    }
    if (Number.isFinite(snapshot.orbTeleportSeq) && snapshot.orbTeleportSeq !== lastTeleportSeq) {
      if (lastTeleportSeq !== 0 || snapshot.orbTeleportPhase === 'in') {
        clearTimeout(teleportAnimTimer);
        coreOrbBtn.classList.remove('teleport-out', 'teleport-in');
        void coreOrbBtn.offsetWidth;
        coreOrbBtn.classList.add('teleport-in');
        teleportAnimTimer = setTimeout(() => coreOrbBtn.classList.remove('teleport-in'), 420);
      }
      lastTeleportSeq = snapshot.orbTeleportSeq;
    }
  }

  const cfg = resolveActiveProfile(snapshot.persona || theme);
  activeProfileCfg = cfg;
  const titulo = snapshot.displayName || cfg.displayName;
  const inputPh = snapshot.inputPlaceholder || cfg.inputPlaceholder;
  $('hudTitle').textContent = titulo;
  $('coreTitle').textContent = titulo;
  if ($('shelfAnalyzeLabel')) $('shelfAnalyzeLabel').textContent = `Analisar (${cfg.shortDockLabel})`;
  $('islandInput').placeholder = inputPh;
  $('coreInput').placeholder = inputPh;
  if (typeof snapshot.keep_awake === 'boolean') aplicarKeepAwakeEstado(snapshot.keep_awake);

  const online = snapshot.core === 'Online' && snapshot.api === 'Conectada';
  onlineState = online;
  const paused = snapshot.paused === true;
  micPausedState = paused;
  const speaking = snapshot.speaking === true;
  const capturing = snapshot.capturing === true;
  const processing = snapshot.processing === true;

  const estado = !online ? 'offline'
    : paused ? 'paused'
    : speaking ? 'speaking'
    : capturing ? 'capturing'
    : 'idle';
  island.dataset.state = estado;
  freeCore.dataset.state = estado;

  const rotuloEstado = {
    offline: 'offline',
    paused: 'pausado',
    speaking: 'falando',
    capturing: 'ouvindo',
    idle: 'pronto',
  }[estado];
  $('hudStateBadge').textContent = rotuloEstado;
  $('coreStateBadge').textContent = rotuloEstado;
  $('hudDot').className = `ctx-dot ${online ? 'online' : snapshot.core ? 'warn' : 'error'}`;

  const cpuTxt = snapshot.cpu !== null && snapshot.cpu !== undefined ? `CPU ${snapshot.cpu}%` : 'CPU --';
  const ramTxt = snapshot.ram !== null && snapshot.ram !== undefined ? `RAM ${snapshot.ram}%` : 'RAM --';
  $('hudCpu').textContent = cpuTxt;
  $('hudRam').textContent = ramTxt;
  $('coreCpu').textContent = cpuTxt;
  $('coreRam').textContent = ramTxt;

  $('islandMicQuick').setAttribute('aria-pressed', String(paused));
  $('islandMicQuick').title = paused ? 'Retomar microfone' : 'Mutar microfone';
  $('coreMicFab').setAttribute('aria-pressed', String(paused));
  $('coreMicFab').title = paused ? 'Retomar microfone' : 'Mutar microfone';
  for (const id of ['actMic', 'coreActMic']) {
    $(id).dataset.active = String(paused);
    $(id).textContent = paused ? 'Mudo' : 'Mic';
  }

  if ($('hudQuit').dataset.armed !== 'true') {
    if (speaking) {
      $('ctxTag').textContent = 'VOZ';
      $('ctxText').textContent = snapshot.speakingHudCaption || cfg.speakingHudCaption;
    } else if (processing) {
      $('ctxTag').textContent = 'ATIVO';
      $('ctxText').textContent = 'Processando comando...';
    } else if (snapshot.palcoTitulo) {
      $('ctxTag').textContent = (snapshot.palcoTipo || 'PALCO').toUpperCase().slice(0, 8);
      $('ctxText').textContent = snapshot.palcoTitulo;
    } else if (paused) {
      $('ctxTag').textContent = 'PAUSADO';
      $('ctxText').textContent = 'Microfone silenciado · clique em Mic para retomar';
    } else {
      $('ctxTag').textContent = 'PRONTO';
      $('ctxText').textContent = `${inputPh} · ouvindo em segundo plano`;
    }
  }

  const temPalco = Boolean(snapshot.palcoTitulo);
  $('corePalco').hidden = !temPalco;
  if (temPalco) {
    $('corePalcoTag').textContent = (snapshot.palcoTipo || 'PALCO').toUpperCase().slice(0, 9);
    $('corePalcoTitle').textContent = snapshot.palcoTitulo;
    $('corePalcoSummary').textContent = snapshot.palcoResumo || 'Conteúdo pronto no palco principal.';
  }

  const resp = snapshot.response && snapshot.response !== 'Indisponível'
    ? snapshot.response
    : cfg.onlineAnnouncement;
  if ($('islandResponseWrap').dataset.streaming !== 'true') {
    $('hudResponse').textContent = resp;
  }
  if ($('coreQuit').dataset.armed !== 'true') {
    $('coreResponse').textContent = resp;
  }

  const palcoKey = `${snapshot.palcoTipo || ''}|${snapshot.palcoTitulo || ''}`;
  if ((lastResponseSeen && resp !== lastResponseSeen) || (temPalco && palcoKey !== lastPalcoKey)) {
    expandirPorAtividade(5800);
  } else if (speaking || processing) {
    expandirPorAtividade(4500);
  }
  lastResponseSeen = resp;
  lastPalcoKey = palcoKey;

  const micNorm = Math.min(1, Math.max(0, (Number(snapshot.micLevel) || 0) / 100));
  const orbEstado = {
    energia: speaking ? 0.82 : capturing ? Math.max(0.35, micNorm) : 0.16,
    brilho: onlineState ? 0.94 : 0.35,
  };
  islandOrb.definir(orbEstado);
  freeOrb.definir(orbEstado);
  sincronizarEspectro();
}

function aplicarEventoPushIlha(frame) {
  if (!frame || typeof frame !== 'object') return;
  const ev = frame.event;
  const data = frame.data || {};
  if (ev === 'island:lifecycle') {
    const fs = data.fullscreen === true || data.state === 'hidden_fullscreen';
    fullscreenLocked = fs;
    sincronizarMotoresOrbe();
    sincronizarEspectro();
    if (fs) {
      pinned = false;
      clearTimeout(collapseTimer);
      clearTimeout(autoActivityTimer);
      desativarShelfDrag();
      aplicarExpansao(false);
      definirPassthrough(true);
    }
    sincronizarTimerInterval();
    return;
  }
  if (ev === 'island:ai_stream') {
    const phase = String(data.phase || 'delta');
    const route = String(data.route || 'cloud');
    const badge = String(data.badge || (route === 'fast_path' ? activeProfileCfg.fastPathLabel : '')).trim();
    const badgeEl = $('islandRouteBadge');
    const wrapEl = $('islandResponseWrap');
    if (data.profile) {
      activeProfileCfg = resolveActiveProfile(data.profile);
      $('hudTitle').textContent = activeProfileCfg.displayName;
      $('coreTitle').textContent = activeProfileCfg.displayName;
      if ($('shelfAnalyzeLabel')) $('shelfAnalyzeLabel').textContent = `Analisar (${activeProfileCfg.shortDockLabel})`;
    }
    if (badgeEl) {
      badgeEl.textContent = badge;
      badgeEl.hidden = !badge;
    }
    if (phase === 'start') {
      switchIslandTab('ask');
      wrapEl.dataset.streaming = 'true';
      $('ctxTag').textContent = 'ATIVO';
      $('ctxText').textContent = `${activeProfileCfg.displayName} processando...`;
      $('hudResponse').textContent = '';
      expandirPorAtividade(8000);
    } else if (phase === 'delta') {
      switchIslandTab('ask');
      wrapEl.dataset.streaming = 'true';
      const txt = String(data.text || data.delta || '');
      $('hudResponse').textContent = txt;
      $('coreResponse').textContent = txt;
      wrapEl.scrollTop = wrapEl.scrollHeight;
      expandirPorAtividade(8000);
    } else {
      wrapEl.dataset.streaming = 'false';
      const finalTxt = String(data.text || '').trim();
      if (finalTxt) {
        $('hudResponse').textContent = finalTxt;
        $('coreResponse').textContent = finalTxt;
        lastResponseSeen = finalTxt;
      }
      $('ctxTag').textContent = phase === 'error' ? 'ERRO' : 'PRONTO';
      $('ctxText').textContent = activeProfileCfg.inputPlaceholder;
      if (!pinned && !inputFocado() && !mouseSobreAtivo()) {
        clearTimeout(autoActivityTimer);
        autoActivityTimer = setTimeout(() => {
          if (!pinned && !inputFocado() && !mouseSobreAtivo()) aplicarExpansao(false);
        }, 4800);
      }
    }
    return;
  }
  if (ev === 'island:media_live') {
    aplicarMediaLive(data);
    return;
  }
  if (ev === 'island:live_activity') {
    aplicarLiveActivity(data);
    return;
  }
  if (ev === 'island:notices') {
    aplicarEventoNotice(data);
    return;
  }
  if (ev === 'island:shelf_drop') {
    aplicarResultadoShelf(data);
    return;
  }
  if (ev === 'island:system_badges') {
    if (typeof data.keep_awake === 'boolean') {
      aplicarKeepAwakeEstado(data.keep_awake);
    }
    if (Number.isFinite(data.cpu_percent)) {
      const cpuTxt = `CPU ${Math.round(data.cpu_percent)}%`;
      $('hudCpu').textContent = cpuTxt;
      $('coreCpu').textContent = cpuTxt;
    }
    if (Number.isFinite(data.ram_percent)) {
      const ramTxt = `RAM ${Math.round(data.ram_percent)}%`;
      $('hudRam').textContent = ramTxt;
      $('coreRam').textContent = ramTxt;
    }
    if (typeof data.mic_muted === 'boolean') {
      micPausedState = data.mic_muted;
      $('islandMicQuick').setAttribute('aria-pressed', String(micPausedState));
      $('coreMicFab').setAttribute('aria-pressed', String(micPausedState));
      for (const id of ['actMic', 'coreActMic']) {
        $(id).dataset.active = String(micPausedState);
        $(id).textContent = micPausedState ? 'Mudo' : 'Mic';
      }
      sincronizarEspectro();
    }
    if (Number.isFinite(data.mic_level) || typeof data.speaking === 'boolean' || typeof data.mic_capturing === 'boolean') {
      const thresh = Number(data.mic_threshold) || 0;
      const lvl = Number(data.mic_level) || 0;
      const micNorm = thresh > 0 ? Math.min(1, Math.max(0, lvl / thresh)) : 0;
      const speaking = data.speaking === true;
      const capturing = data.mic_capturing === true;
      const orbEstado = {
        energia: speaking ? 0.82 : capturing ? Math.max(0.35, micNorm) : 0.16,
        brilho: 0.94,
      };
      islandOrb.definir(orbEstado);
      freeOrb.definir(orbEstado);
    }
  }
}

document.addEventListener('pointermove', event => {
  if (fullscreenLocked) {
    definirPassthrough(true);
    return;
  }
  if (activeStyle === 'island' && island) {
    const rect = island.getBoundingClientRect();
    if (rect.width > 0 && rect.height > 0) {
      island.style.setProperty('--mx', `${Math.round(event.clientX - rect.left)}px`);
      island.style.setProperty('--my', `${Math.round(event.clientY - rect.top)}px`);
    }
  }
  if (dragState) {
    definirPassthrough(false);
    return;
  }
  if (!cachedHitRects.length) atualizarHitRects();
  definirPassthrough(!pontoEmHitRects(event.clientX, event.clientY));
});
document.documentElement.addEventListener('mouseleave', () => {
  if (!dragState) definirPassthrough(true);
});

const hitObserver = typeof ResizeObserver === 'function'
  ? new ResizeObserver(() => atualizarHitRects())
  : null;
hitObserver?.observe(island);
hitObserver?.observe(freeCore);
island.addEventListener('transitionend', atualizarHitRects);
$('coreCard').addEventListener('transitionend', atualizarHitRects);

const pararSnapshot = window.ultron?.onHudSnapshot?.(snap => {
  pintar(snap);
  atualizarHitRects();
});
const pararIslandEvent = window.ultron?.onIslandEvent?.(aplicarEventoPushIlha);
window.ultron?.getHudSnapshot?.().then(snapshot => {
  if (snapshot) pintar(snapshot);
  atualizarHitRects();
});
atualizarHitRects();
desenharEspectroQuadro(0, false);

document.addEventListener('visibilitychange', () => {
  sincronizarMotoresOrbe();
  sincronizarEspectro();
  sincronizarTimerInterval();
  if (document.hidden) {
    desativarShelfDrag();
    definirPassthrough(true);
  } else {
    atualizarHitRects();
  }
});

window.addEventListener('blur', () => {
  dragState = null;
  desativarShelfDrag();
  definirPassthrough(true);
});

window.addEventListener('beforeunload', () => {
  pararEspectro();
  pararTimerInterval();
  desativarShelfDrag();
  for (const entry of activeNotices.values()) clearTimeout(entry.timerId);
  activeNotices.clear();
  for (const timer of mixerDebounceTimers.values()) clearTimeout(timer);
  mixerDebounceTimers.clear();
  clearTimeout(collapseTimer);
  clearTimeout(shrinkWindowTimer);
  clearTimeout(autoActivityTimer);
  clearTimeout(quitArmTimer);
  clearTimeout(teleportAnimTimer);
  hitObserver?.disconnect();
  if (typeof pararSnapshot === 'function') pararSnapshot();
  if (typeof pararIslandEvent === 'function') pararIslandEvent();
  (islandOrb.destruir || islandOrb.parar).call(islandOrb);
  (freeOrb.destruir || freeOrb.parar).call(freeOrb);
});

/* ── Lote 3: Keep-Awake, Timers Live Activity, Shelf Drag-Drop & Notices ── */
function aplicarKeepAwakeEstado(ativo) {
  keepAwakeActive = Boolean(ativo);
  island.dataset.keepAwake = String(keepAwakeActive);
  const btn = $('islandKeepAwakeBtn');
  if (btn) {
    btn.setAttribute('aria-pressed', String(keepAwakeActive));
    btn.title = keepAwakeActive ? 'Keep-Awake ativo (clique para desativar)' : 'Manter tela acordada (Keep-Awake)';
  }
  requestAnimationFrame(atualizarHitRects);
}

$('islandKeepAwakeBtn')?.addEventListener('click', event => {
  event.stopPropagation();
  window.ultron?.setKeepAwake?.(!keepAwakeActive).then(res => {
    if (res && typeof res.keep_awake === 'boolean') aplicarKeepAwakeEstado(res.keep_awake);
  }).catch(() => {});
});

function formatarSegundosTimer(totalSegs) {
  const secs = Math.max(0, Math.floor(Number(totalSegs) || 0));
  const h = Math.floor(secs / 3600);
  const m = Math.floor((secs % 3600) / 60);
  const s = secs % 60;
  const pad = n => String(n).padStart(2, '0');
  return h > 0 ? `${h}:${pad(m)}:${pad(s)}` : `${pad(m)}:${pad(s)}`;
}

function pararTimerInterval() {
  if (countdownTimerId !== null) {
    clearInterval(countdownTimerId);
    countdownTimerId = null;
  }
}

function atualizarCountdownTimer() {
  const pill = $('islandTimerPill');
  const txt = $('islandTimerText');
  if (!pill || !txt) return;
  if (!activeTimers.length) {
    pill.hidden = true;
    island.dataset.hasTimer = 'false';
    pararTimerInterval();
    requestAnimationFrame(atualizarHitRects);
    return;
  }
  island.dataset.hasTimer = 'true';
  const agora = Date.now();
  const proximo = activeTimers[0];
  const rem = Math.max(0, Math.ceil((proximo.endMs - agora) / 1000));
  txt.textContent = formatarSegundosTimer(rem);
  pill.title = proximo.label || 'Lembrete ativo';
  pill.hidden = false;
  if (activeTimers.every(t => t.endMs <= agora)) {
    pararTimerInterval();
  }
}

function sincronizarTimerInterval() {
  const agora = Date.now();
  const precisaTick = activeTimers.length > 0 && !document.hidden && !fullscreenLocked && activeTimers.some(t => t.endMs > agora);
  if (precisaTick && countdownTimerId === null) {
    countdownTimerId = setInterval(atualizarCountdownTimer, 1000);
  } else if (!precisaTick) {
    pararTimerInterval();
  }
}

function aplicarLiveActivity(data) {
  if (!data || typeof data !== 'object') return;
  if (typeof data.keep_awake === 'boolean') aplicarKeepAwakeEstado(data.keep_awake);
  const agora = Date.now();
  const lista = Array.isArray(data.timers) ? data.timers : [];
  activeTimers = lista.slice(0, 5).map(t => ({
    id: String(t.id || ''),
    label: String(t.label || 'Lembrete'),
    endMs: agora + Math.max(0, Number(t.remaining_s || 0)) * 1000,
  }));
  atualizarCountdownTimer();
  sincronizarTimerInterval();
  requestAnimationFrame(atualizarHitRects);
}

function removerNoticePorChaveOuId(alvo) {
  if (!alvo) return;
  const entry = activeNotices.get(alvo);
  if (!entry) return;
  clearTimeout(entry.timerId);
  entry.el.remove();
  activeNotices.delete(alvo);
  const wrap = $('islandNotices');
  if (wrap && wrap.childElementCount === 0) wrap.hidden = true;
  requestAnimationFrame(atualizarHitRects);
}

function aplicarEventoNotice(data) {
  if (!data || typeof data !== 'object') return;
  const wrap = $('islandNotices');
  if (!wrap) return;
  const clearKey = String(data.clear_key || '').trim();
  if (data.clear === true) {
    if (clearKey) removerNoticePorChaveOuId(clearKey);
    return;
  }

  const key = clearKey || String(data.id || `notice_${Date.now()}`);
  if (activeNotices.has(key)) {
    removerNoticePorChaveOuId(key);
  }
  while (activeNotices.size >= 3) {
    const oldestKey = activeNotices.keys().next().value;
    removerNoticePorChaveOuId(oldestKey);
  }

  const card = document.createElement('div');
  card.className = 'island-notice';
  card.dataset.severity = ['info', 'warn', 'error', 'success'].includes(data.severity) ? data.severity : 'info';
  if (clearKey) card.dataset.clearKey = clearKey;

  const iconWrap = document.createElement('span');
  iconWrap.className = 'island-notice-icon';
  const iconName = data.source === 'mobile' ? 'smartphone' : (clearKey === 'mobile_bridge_disconnected' ? 'wifiOff' : 'bell');
  iconWrap.append(createSvgIcon(iconName, { size: 13 }));

  const body = document.createElement('div');
  body.className = 'island-notice-body';
  const titleEl = document.createElement('b');
  titleEl.className = 'island-notice-title';
  titleEl.textContent = String(data.title || 'Notificação');
  const msgEl = document.createElement('span');
  msgEl.className = 'island-notice-msg';
  msgEl.textContent = String(data.message || '');
  body.append(titleEl, msgEl);

  card.append(iconWrap, body);

  if (data.action && typeof data.action === 'object' && data.action.label) {
    const actionBtn = document.createElement('button');
    actionBtn.type = 'button';
    actionBtn.className = 'island-notice-action';
    actionBtn.textContent = String(data.action.label);
    actionBtn.addEventListener('click', ev => {
      ev.stopPropagation();
      if (data.action.kind === 'command' && data.action.command) {
        window.ultron?.sendHudCommand?.(String(data.action.command)).catch(() => {});
      }
      removerNoticePorChaveOuId(key);
    });
    card.append(actionBtn);
  }

  const closeBtn = document.createElement('button');
  closeBtn.type = 'button';
  closeBtn.className = 'island-notice-close';
  closeBtn.title = 'Dispensar aviso';
  closeBtn.setAttribute('aria-label', 'Dispensar aviso');
  closeBtn.append(createSvgIcon('close', { size: 11 }));
  closeBtn.addEventListener('click', ev => {
    ev.stopPropagation();
    removerNoticePorChaveOuId(key);
  });
  card.append(closeBtn);

  wrap.append(card);
  wrap.hidden = false;

  let timerId = null;
  const ttlMs = Number(data.ttl_ms);
  if (Number.isFinite(ttlMs) && ttlMs > 0) {
    timerId = setTimeout(() => removerNoticePorChaveOuId(key), Math.max(1500, Math.min(30000, ttlMs)));
  }
  activeNotices.set(key, { el: card, timerId });
  requestAnimationFrame(atualizarHitRects);
}

function aplicarResultadoShelf(res) {
  if (!res || typeof res !== 'object') return;
  const ok = res.ok !== false;
  const texto = ok ? String(res.message || 'Arquivo processado na Shelf.') : String(res.error || 'Falha ao processar arquivo na Shelf.');
  aplicarEventoNotice({
    id: `shelf_${res.action || 'drop'}`,
    clear_key: 'shelf_feedback',
    source: res.action === 'mobile' ? 'mobile' : 'pc',
    title: res.action === 'obsidian' ? 'Cofre Obsidian' : res.action === 'mobile' ? 'Galaxy A34' : activeProfileCfg.displayName,
    message: texto,
    severity: ok ? 'success' : 'error',
    ttl_ms: 5500,
  });
  if (ok && res.action === 'analyze') {
    switchIslandTab('ask');
    $('ctxTag').textContent = 'SHELF';
    $('ctxText').textContent = texto;
    expandirPorAtividade(6500);
  }
}

function eventoArrasteTemArquivos(event) {
  const tipos = event?.dataTransfer?.types;
  return Boolean(tipos && Array.from(tipos).includes('Files'));
}

function ativarShelfDrag() {
  if (fullscreenLocked || activeStyle === 'orb') return;
  if (shelfDragActive) return;
  shelfDragActive = true;
  island.dataset.shelf = 'true';
  const shelf = $('islandShelf');
  if (shelf) shelf.hidden = false;
  window.ultron?.setDragActive?.(true);
  definirPassthrough(false);
  requestAnimationFrame(atualizarHitRects);
}

function desativarShelfDrag() {
  if (!shelfDragActive && island.dataset.shelf !== 'true') return;
  shelfDragActive = false;
  island.dataset.shelf = 'false';
  const shelf = $('islandShelf');
  if (shelf) shelf.hidden = true;
  for (const z of document.querySelectorAll('.island-shelf-zone')) {
    delete z.dataset.dragOver;
  }
  window.ultron?.setDragActive?.(false);
  requestAnimationFrame(() => {
    atualizarHitRects();
    if (!mouseSobreAtivo()) definirPassthrough(true);
  });
}

$('islandShelfClose')?.addEventListener('click', event => {
  event.stopPropagation();
  desativarShelfDrag();
});

document.addEventListener('dragenter', event => {
  if (!eventoArrasteTemArquivos(event)) return;
  event.preventDefault();
  ativarShelfDrag();
});
document.addEventListener('dragover', event => {
  if (!shelfDragActive && !eventoArrasteTemArquivos(event)) return;
  event.preventDefault();
  if (event.dataTransfer) event.dataTransfer.dropEffect = 'copy';
  ativarShelfDrag();
});
document.documentElement.addEventListener('dragleave', event => {
  if (event.relatedTarget === null) {
    desativarShelfDrag();
  }
});
document.addEventListener('drop', event => {
  event.preventDefault();
  if (!event.target?.closest?.('.island-shelf-zone')) {
    desativarShelfDrag();
  }
});
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && shelfDragActive) {
    desativarShelfDrag();
  }
});

for (const zone of document.querySelectorAll('.island-shelf-zone')) {
  zone.addEventListener('dragenter', event => {
    if (!eventoArrasteTemArquivos(event)) return;
    event.preventDefault();
    zone.dataset.dragOver = 'true';
  });
  zone.addEventListener('dragover', event => {
    if (!eventoArrasteTemArquivos(event) && !shelfDragActive) return;
    event.preventDefault();
    if (event.dataTransfer) event.dataTransfer.dropEffect = 'copy';
    zone.dataset.dragOver = 'true';
  });
  zone.addEventListener('dragleave', event => {
    if (!zone.contains(event.relatedTarget)) {
      delete zone.dataset.dragOver;
    }
  });
  zone.addEventListener('drop', event => {
    event.preventDefault();
    event.stopPropagation();
    const files = event.dataTransfer?.files;
    const action = zone.dataset.shelfAction;
    desativarShelfDrag();
    if (!files || !files.length || !action) return;
    window.ultron?.submitShelfDrop?.(action, files)
      .then(res => {
        if (res && res.ok === false && res.error) {
          aplicarResultadoShelf(res);
        }
      })
      .catch(err => {
        aplicarResultadoShelf({ ok: false, action, error: err?.message || 'Erro ao processar arquivo na Shelf.' });
      });
  });
}
