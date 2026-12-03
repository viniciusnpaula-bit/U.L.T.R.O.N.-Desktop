// Módulo IStageModule: Player de Mídia Integrado + Visualizador de Espectro.
import { applyObsidianPanelStyle } from './text-effects.js';

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = String(text);
  return node;
}

export const mediaModule = {
  id: 'media',
  kind: 'media',
  title: 'Player de Mídia',
  icon: '♪',

  mount(container, ctx) {
    const root = el('div', 'stage-mod stage-mod-media');
    const hero = el('div', 'media-hero');
    applyObsidianPanelStyle(hero, { radius: '12px' });
    const cover = el('div', 'media-cover', '♪');
    const meta = el('div', 'media-meta');
    const titleEl = el('h3', '', 'Sessão de Mídia do Sistema');
    const subEl = el('p', 'micro nano', 'Integração Spotify / Windows Media Session');
    meta.append(titleEl, subEl);
    hero.append(cover, meta);

    const spectrum = document.createElement('canvas');
    spectrum.className = 'media-spectrum';
    applyObsidianPanelStyle(spectrum, { radius: '10px', background: '#07090D' });
    spectrum.width = 520;
    spectrum.height = 96;

    const progressWrap = el('div', 'media-progress');
    const progressFill = el('div', 'media-progress-fill');
    progressWrap.append(progressFill);

    const controls = el('div', 'media-controls');
    const prevBtn = el('button', 'ghost', '⏮ Anterior');
    const playBtn = el('button', 'ghost media-play-btn', '⏯ Play / Pause');
    const nextBtn = el('button', 'ghost', '⏭ Próxima');
    const volDownBtn = el('button', 'ghost tiny', 'Vol −');
    const volUpBtn = el('button', 'ghost tiny', 'Vol +');
    const muteBtn = el('button', 'ghost tiny', 'Mudo');
    const spotifyBtn = el('button', 'ghost tiny', 'Abrir Spotify');

    for (const b of [prevBtn, playBtn, nextBtn, volDownBtn, volUpBtn, muteBtn, spotifyBtn]) {
      b.type = 'button';
    }
    controls.append(prevBtn, playBtn, nextBtn, volDownBtn, volUpBtn, muteBtn, spotifyBtn);

    root.append(hero, spectrum, progressWrap, controls);
    container.replaceChildren(root);

    const c = spectrum.getContext('2d');
    const bars = Array.from({ length: 24 }, () => 0.14);
    let playing = false;
    let audioLevel = 0;
    let progress = 0.25;
    let raf = 0;
    let alive = true;

    const trigger = (cmd, label) => {
      if (label) subEl.textContent = label;
      ctx?.sendCommand?.(cmd);
    };

    prevBtn.addEventListener('click', () => trigger('Volte para a música anterior', 'Faixa anterior solicitada'));
    playBtn.addEventListener('click', () => {
      playing = !playing;
      trigger('Pause ou retome a música', playing ? 'Reproduzindo / alternado' : 'Pausado / alternado');
    });
    nextBtn.addEventListener('click', () => trigger('Passe para a próxima música', 'Próxima faixa solicitada'));
    volDownBtn.addEventListener('click', () => trigger('Diminua o volume do PC', 'Reduzindo volume'));
    volUpBtn.addEventListener('click', () => trigger('Aumente o volume do PC', 'Aumentando volume'));
    muteBtn.addEventListener('click', () => trigger('Mute o volume do PC', 'Alternando mudo'));
    spotifyBtn.addEventListener('click', () => trigger('Abra o Spotify', 'Abrindo Spotify'));

    progressWrap.addEventListener('click', ev => {
      const rect = progressWrap.getBoundingClientRect();
      if (rect.width > 0) {
        progress = Math.max(0, Math.min(1, (ev.clientX - rect.left) / rect.width));
        progressFill.style.width = `${Math.round(progress * 100)}%`;
      }
    });

    function draw(now) {
      if (!alive) return;
      const w = spectrum.width;
      const h = spectrum.height;
      c.clearRect(0, 0, w, h);
      const coreColor = getComputedStyle(document.documentElement).getPropertyValue('--core').trim() || '#D92332';
      const t = now / 1000;

      if (playing) {
        progress = (progress + 0.0006) % 1;
        progressFill.style.width = `${Math.round(progress * 100)}%`;
      }

      const barW = (w - (bars.length - 1) * 6) / bars.length;
      c.fillStyle = coreColor;
      for (let i = 0; i < bars.length; i += 1) {
        const energy = playing || audioLevel > 0.08
          ? 0.22 + 0.65 * Math.abs(Math.sin(t * (3.1 + i * 0.21) + i * 0.6)) * Math.max(0.45, audioLevel)
          : 0.10 + 0.06 * Math.sin(t * 1.6 + i * 0.5);
        bars[i] += (energy - bars[i]) * 0.22;
        const bh = Math.max(6, Math.round(bars[i] * (h - 10)));
        const x = i * (barW + 6);
        const y = h - bh;
        c.globalAlpha = 0.35 + bars[i] * 0.65;
        c.fillRect(x, y, barW, bh);
      }
      c.globalAlpha = 1;
      raf = requestAnimationFrame(draw);
    }

    raf = requestAnimationFrame(draw);

    this._api = {
      updateStatus(st) {
        if (!st || typeof st !== 'object') return;
        const thr = Number(st.microphone_threshold) || 0;
        const lvl = Number(st.microphone_level) || 0;
        audioLevel = st.speaking ? 0.85 : (thr > 0 ? Math.min(1, lvl / (thr * 1.6)) : 0);
        if (st.spotify_track) {
          titleEl.textContent = String(st.spotify_track);
          playing = st.spotify_playing !== false;
        }
      },
      destroy() {
        alive = false;
        cancelAnimationFrame(raf);
      },
    };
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
