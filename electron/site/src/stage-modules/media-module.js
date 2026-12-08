// Módulo IStageModule: Deck Hi-Fi Espacial Horizontal (Orbital + Onda Sonora Fluida + Slider Custom).
import { applyObsidianPanelStyle } from './text-effects.js';
import { createSvgIcon } from './svg-icons.js';

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = String(text);
  return node;
}

function safeCoverUrl(url) {
  const raw = String(url || '').trim();
  if (!raw) return '';
  if (/^(?:data:image\/(?:png|jpeg|webp);base64,[A-Za-z0-9+/=]+|https:\/\/\S+|ultron-palco:\/\/\S+)$/i.test(raw)) {
    return raw;
  }
  return '';
}

function toAlpha(hexColor, alpha) {
  const clean = String(hexColor || '').trim().replace('#', '');
  if (/^[0-9a-fA-F]{6}$/.test(clean)) {
    const r = parseInt(clean.slice(0, 2), 16);
    const g = parseInt(clean.slice(2, 4), 16);
    const b = parseInt(clean.slice(4, 6), 16);
    return `rgba(${r}, ${g}, ${b}, ${alpha})`;
  }
  return `rgba(217, 35, 50, ${alpha})`;
}

function syncCanvasDpr(canvas, fallbackW, fallbackH) {
  const dpr = Math.min(typeof window !== 'undefined' ? (window.devicePixelRatio || 1) : 1, 2);
  const rect = typeof canvas.getBoundingClientRect === 'function' ? canvas.getBoundingClientRect() : null;
  const cssW = Math.max(80, Math.round(rect?.width || fallbackW));
  const cssH = Math.max(40, Math.round(rect?.height || fallbackH));
  const targetW = Math.round(cssW * dpr);
  const targetH = Math.round(cssH * dpr);
  if (canvas.width !== targetW || canvas.height !== targetH) {
    canvas.width = targetW;
    canvas.height = targetH;
  }
  return { w: cssW, h: cssH, dpr };
}

export const mediaModule = {
  id: 'media',
  kind: 'media',
  title: 'Player de Mídia',
  icon: '♪',

  mount(container, ctx) {
    const root = el('div', 'stage-mod stage-mod-media');
    const deck = el('div', 'media-deck');

    // Lado esquerdo: visualizador orbital/circular em Canvas HiDPI
    const orbitalWrap = el('div', 'media-orbital');
    applyObsidianPanelStyle(orbitalWrap, { radius: '14px', background: 'rgba(13, 17, 24, 0.52)' });
    const orbitalCanvas = document.createElement('canvas');
    orbitalCanvas.className = 'media-orbital-canvas';
    orbitalCanvas.width = 160;
    orbitalCanvas.height = 160;
    const orbitalIcon = el('div', 'media-orbital-core');
    orbitalIcon.append(createSvgIcon('music', { size: 20 }));
    const coverImg = document.createElement('img');
    coverImg.className = 'media-cover-img';
    coverImg.alt = 'Capa da mídia';
    coverImg.hidden = true;
    orbitalWrap.append(orbitalCanvas, orbitalIcon, coverImg);

    // Lado direito: metadados + onda sonora fluida + transporte + slider volume
    const main = el('div', 'media-main');

    const meta = el('div', 'media-meta');
    const titleEl = el('h3', 'media-title', 'Sessão de Mídia do Sistema');
    const subEl = el('p', 'media-artist', 'Integração Spotify / Windows Media Session');
    meta.append(titleEl, subEl);

    const waveCanvas = document.createElement('canvas');
    waveCanvas.className = 'media-wave';
    waveCanvas.width = 400;
    waveCanvas.height = 56;

    const progressWrap = el('div', 'media-progress');
    const progressFill = el('div', 'media-progress-fill');
    progressWrap.append(progressFill);

    const controlsBar = el('div', 'media-controls');
    const transport = el('div', 'media-transport');

    const prevBtn = el('button', 'ghost media-icon-btn');
    prevBtn.title = 'Faixa anterior';
    prevBtn.setAttribute('aria-label', 'Faixa anterior');
    prevBtn.append(createSvgIcon('prev', { size: 15 }));

    const playBtn = el('button', 'ghost media-play-btn');
    playBtn.title = 'Tocar ou pausar';
    playBtn.setAttribute('aria-label', 'Tocar ou pausar');
    playBtn.append(createSvgIcon('play', { size: 18 }));

    const nextBtn = el('button', 'ghost media-icon-btn');
    nextBtn.title = 'Próxima faixa';
    nextBtn.setAttribute('aria-label', 'Próxima faixa');
    nextBtn.append(createSvgIcon('next', { size: 15 }));
    transport.append(prevBtn, playBtn, nextBtn);

    const initialVol = ctx?.getVolume?.() || { level: 50, muted: false };
    let volLevel = Math.max(0, Math.min(100, Number(initialVol.level) || 50));
    let isMuted = Boolean(initialVol.muted);

    const volWrap = el('div', 'media-vol-wrap');
    const muteBtn = el('button', 'ghost tiny media-vol-btn');
    muteBtn.title = 'Silenciar';
    muteBtn.setAttribute('aria-label', 'Silenciar mídia');
    muteBtn.append(createSvgIcon('mute', { size: 14 }));

    const volSlider = document.createElement('input');
    volSlider.type = 'range';
    volSlider.className = 'vol-slider';
    volSlider.min = '0';
    volSlider.max = '100';
    volSlider.value = String(volLevel);
    volSlider.setAttribute('aria-label', 'Volume do sistema');
    volSlider.style?.setProperty?.('--vol-pct', `${volLevel}%`);

    const volPctEl = el('span', 'media-vol-pct', `${volLevel}%`);
    volWrap.append(muteBtn, volSlider, volPctEl);

    const spotifyBtn = el('button', 'ghost tiny btn-icon media-app-btn');
    spotifyBtn.append(createSvgIcon('external', { size: 13 }), el('span', '', 'Spotify'));

    for (const b of [prevBtn, playBtn, nextBtn, muteBtn, spotifyBtn]) {
      b.type = 'button';
    }
    controlsBar.append(transport, volWrap, spotifyBtn);
    main.append(meta, waveCanvas, progressWrap, controlsBar);

    deck.append(orbitalWrap, main);
    root.append(deck);
    container.replaceChildren(root);

    const oc = orbitalCanvas.getContext?.('2d');
    const wc = waveCanvas.getContext?.('2d');

    let playing = false;
    let audioLevel = 0;
    let progress = 0.28;
    let phase = 0;
    let lastTs = 0;
    let raf = 0;
    let alive = true;

    const syncVolumeUI = (val, mutedFlag = isMuted) => {
      volLevel = Math.max(0, Math.min(100, Math.round(Number(val) || 0)));
      isMuted = Boolean(mutedFlag);
      volSlider.value = String(volLevel);
      volSlider.style?.setProperty?.('--vol-pct', `${volLevel}%`);
      volPctEl.textContent = isMuted ? 'MUDO' : `${volLevel}%`;
      muteBtn.setAttribute('aria-pressed', String(isMuted));
    };

    const syncPlayIcon = () => {
      playBtn.replaceChildren(createSvgIcon(playing ? 'pause' : 'play', { size: 18 }));
      playBtn.classList.toggle('is-playing', playing);
      orbitalWrap.classList?.toggle?.('is-playing', playing);
    };

    const drawFrame = now => {
      if (!alive) return;
      const dt = lastTs ? Math.min(0.05, (now - lastTs) / 1000) : 0.016;
      lastTs = now;
      const activeMotion = playing || audioLevel > 0.06;
      if (activeMotion) {
        phase += dt * (playing ? 2.4 : 1.1);
        if (playing) {
          progress = (progress + 0.0005) % 1;
          progressFill.style.width = `${Math.round(progress * 100)}%`;
        }
      }

      let coreColor = '#D92332';
      try {
        const cssCore = getComputedStyle(document.documentElement).getPropertyValue('--core').trim();
        if (cssCore) coreColor = cssCore;
      } catch {}

      // 1. Orbital disc canvas (HiDPI)
      if (oc) {
        const { w, h, dpr } = syncCanvasDpr(orbitalCanvas, 152, 152);
        oc.setTransform?.(dpr, 0, 0, dpr, 0, 0);
        oc.clearRect(0, 0, w, h);
        const cx = w / 2;
        const cy = h / 2;
        const rBase = Math.min(w, h) * 0.42;

        // Anéis concêntricos finos
        for (const [mult, alpha] of [[1.0, 0.14], [0.76, 0.10], [0.50, 0.16]]) {
          oc.strokeStyle = `rgba(191, 199, 206, ${alpha})`;
          oc.lineWidth = 1;
          oc.beginPath();
          oc.arc(cx, cy, rBase * mult, 0, Math.PI * 2);
          oc.stroke();
        }

        // Arco orbital de energia
        const amp = activeMotion ? 0.65 + 0.35 * Math.sin(phase * 1.4) : 0.25;
        const arcSpan = activeMotion ? Math.PI * 0.95 : Math.PI * 0.4;
        const startAngle = phase * 0.9 - Math.PI / 2;
        oc.strokeStyle = toAlpha(coreColor, amp);
        oc.lineWidth = 2.4;
        oc.beginPath();
        oc.arc(cx, cy, rBase * 0.88, startAngle, startAngle + arcSpan);
        oc.stroke();

        // Anel externo reativo
        const pulseR = rBase * (activeMotion ? 1.0 + 0.045 * Math.sin(phase * 2.1) * Math.max(0.4, audioLevel) : 1.0);
        oc.strokeStyle = toAlpha(coreColor, activeMotion ? 0.32 : 0.12);
        oc.lineWidth = 1.25;
        oc.beginPath();
        oc.arc(cx, cy, pulseR, 0, Math.PI * 2);
        oc.stroke();
      }

      // 2. Onda sonora fluida contínua (HiDPI)
      if (wc) {
        const { w, h, dpr } = syncCanvasDpr(waveCanvas, 380, 56);
        wc.setTransform?.(dpr, 0, 0, dpr, 0, 0);
        wc.clearRect(0, 0, w, h);
        const midY = h / 2;
        const energy = activeMotion ? Math.max(0.28, audioLevel || 0.58) : 0.05;

        // Linha guia basal
        wc.strokeStyle = 'rgba(191, 199, 206, 0.10)';
        wc.lineWidth = 1;
        wc.beginPath();
        wc.moveTo(0, midY);
        wc.lineTo(w, midY);
        wc.stroke();

        // Onda principal (acento) + harmônica secundária (prata)
        for (const [freq, speed, ampScale, color, lw] of [
          [0.022, 1.0, 0.38, toAlpha(coreColor, activeMotion ? 0.88 : 0.32), 1.8],
          [0.036, -1.35, 0.22, 'rgba(191, 199, 206, 0.34)', 1.1],
        ]) {
          wc.strokeStyle = color;
          wc.lineWidth = lw;
          wc.beginPath();
          for (let x = 0; x <= w; x += 4) {
            const env = Math.sin((x / w) * Math.PI);
            const y = midY + Math.sin(x * freq + phase * speed) * (h * ampScale) * energy * env;
            if (x === 0) wc.moveTo(x, y);
            else wc.lineTo(x, y);
          }
          wc.stroke();
        }
      }

      if (activeMotion) {
        raf = requestAnimationFrame(drawFrame);
      } else {
        raf = 0;
        lastTs = 0;
      }
    };

    const ensureLoop = () => {
      if (!alive) return;
      if (raf) return;
      if (playing || audioLevel > 0.06) {
        raf = requestAnimationFrame(drawFrame);
      } else {
        drawFrame(0);
      }
    };

    let resizeObserver = null;
    if (typeof ResizeObserver === 'function') {
      resizeObserver = new ResizeObserver(() => {
        if (!raf) drawFrame(lastTs || 0);
      });
      resizeObserver.observe(deck);
    }

    const trigger = (cmd, label) => {
      if (label) subEl.textContent = label;
      ctx?.sendCommand?.(cmd);
    };

    prevBtn.addEventListener('click', () => trigger('Volte para a música anterior', 'Faixa anterior solicitada'));
    playBtn.addEventListener('click', () => {
      playing = !playing;
      syncPlayIcon();
      ensureLoop();
      trigger('Pause ou retome a música', playing ? 'Reproduzindo' : 'Pausado');
    });
    nextBtn.addEventListener('click', () => trigger('Passe para a próxima música', 'Próxima faixa solicitada'));
    muteBtn.addEventListener('click', () => {
      syncVolumeUI(volLevel, !isMuted);
      trigger('Mute o volume do PC');
    });
    volSlider.addEventListener('input', ev => {
      const nextVol = ev?.target?.value ?? 50;
      syncVolumeUI(nextVol, false);
      ctx?.setVolume?.(volLevel);
    });
    spotifyBtn.addEventListener('click', () => trigger('Abra o Spotify', 'Abrindo Spotify'));

    progressWrap.addEventListener('click', ev => {
      const rect = progressWrap.getBoundingClientRect();
      if (rect.width > 0) {
        progress = Math.max(0, Math.min(1, (ev.clientX - rect.left) / rect.width));
        progressFill.style.width = `${Math.round(progress * 100)}%`;
      }
    });

    ensureLoop();

    this._api = {
      updateStatus(st) {
        const activeMedia = ctx?.getActiveMedia?.();
        if (st && typeof st === 'object') {
          const thr = Number(st.microphone_threshold) || 0;
          const lvl = Number(st.microphone_level) || 0;
          audioLevel = st.speaking ? 0.85 : (thr > 0 ? Math.min(1, lvl / (thr * 1.6)) : 0);
          if (Number.isFinite(Number(st.system_volume)) && st.system_volume !== null) {
            syncVolumeUI(st.system_volume, st.system_muted);
          } else if (Number.isFinite(Number(st.volume_percent)) && st.volume_percent !== null) {
            syncVolumeUI(st.volume_percent, st.volume_muted);
          }
        }
        const trackTitle = st?.spotify_track
          || st?.media_title
          || ((st?.palco?.kind === 'video' || st?.palco?.kind === 'media') ? st.palco?.titulo : '')
          || activeMedia?.title;
        const rawArtist = st?.spotify_artist
          || st?.media_artist
          || ((st?.palco?.kind === 'video' || st?.palco?.kind === 'media') ? st.palco?.nota : '')
          || activeMedia?.subtitle;
        const album = String(st?.media_album || '').trim();
        const trackSub = album && rawArtist && album.toLowerCase() !== String(rawArtist).trim().toLowerCase()
          ? `${rawArtist} · ${album}`
          : (rawArtist || album);
        const coverUrl = safeCoverUrl(
          st?.media_cover
          || st?.media_session?.cover_data_url
          || activeMedia?.cover,
        );
        if (coverUrl) {
          if (coverImg.src !== coverUrl) coverImg.src = coverUrl;
          coverImg.hidden = false;
          orbitalIcon.hidden = true;
          orbitalWrap.classList?.add?.('has-cover');
        } else {
          coverImg.hidden = true;
          coverImg.removeAttribute?.('src');
          orbitalIcon.hidden = false;
          orbitalWrap.classList?.remove?.('has-cover');
        }
        if (trackTitle) {
          titleEl.textContent = String(trackTitle);
          if (trackSub) subEl.textContent = String(trackSub);
          playing = st?.spotify_playing !== undefined ? st.spotify_playing !== false : (activeMedia?.playing ?? true);
          syncPlayIcon();
        } else if (typeof st?.spotify_playing === 'boolean') {
          playing = st.spotify_playing;
          syncPlayIcon();
        }
        ensureLoop();
      },
      destroy() {
        alive = false;
        if (raf) cancelAnimationFrame(raf);
        raf = 0;
        resizeObserver?.disconnect?.();
      },
    };
    this._api.updateStatus(ctx?.getStatus?.());
  },

  update(status) {
    this._api?.updateStatus(status);
  },

  handleVoiceCommand() {
    return false;
  },

  unmount() {
    this._api?.destroy();
    this._api = null;
  },
};
