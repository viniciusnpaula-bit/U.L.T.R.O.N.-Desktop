// Orquestrador do Modo Foco, Pílula de Voz, Ancoragem Anti-Colisão e Módulos do Palco.
import {
  CORE_STATES,
  SYNTHESIS_DEFAULT_STATE,
  createCoreStateMachine,
  createStageTabManager,
  getProfileConfirmation,
  getThemeTokens,
  getVisibleProfiles,
  listThemeProfiles,
  matchLocalFastPath,
  sanitizeSynthesisState,
  selectAntiCollisionCorner,
} from './core-ui/index.js';
import {
  CORE_TRANSITION_DURATION_MS,
  CORE_TRANSITION_EASING,
  evaluateCubicBezier,
} from './core-ui/anti-collision-anchor.js';
import { criarGradeReativa } from './reactive-grid.js';
import { getStageModule, listStageModules } from './stage-modules/index.js';
import { createSvgIcon } from './stage-modules/svg-icons.js';
import { resolveActiveProfile } from './stage-modules/profile-adapter.js';
import { SFX_EVENTS } from './sfx-player.js';

const MODE_STORAGE_KEY = 'ultron-ui-mode';
const AUTOCLOSE_STORAGE_KEY = 'ultron-auto-close-quick';
const DISCREET_STORAGE_KEY = 'ultron-discreet-mode';

function readSavedMode() {
  try {
    const saved = localStorage.getItem(MODE_STORAGE_KEY);
    return saved === 'focus' ? 'focus' : 'tactical';
  } catch {
    return 'tactical';
  }
}

function readSavedAutoClose() {
  try {
    return localStorage.getItem(AUTOCLOSE_STORAGE_KEY) !== 'false';
  } catch {
    return true;
  }
}

function readSavedDiscreetMode() {
  try {
    return localStorage.getItem(DISCREET_STORAGE_KEY) === 'true';
  } catch {
    return false;
  }
}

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

export function criarPalcoAdaptativo(deps = {}) {
  const $ = deps.$ || (id => document.getElementById(id));
  const tabManager = createStageTabManager({ maxTabs: 8, maxHistory: 30 });
  const coreMachine = createCoreStateMachine(CORE_STATES.TACTICAL_FULL);
  const grid = criarGradeReativa($('gridCanvas'));

  let layoutMode = readSavedMode();
  let autoCloseQuick = readSavedAutoClose();
  let discreetMode = readSavedDiscreetMode();
  let currentTheme = 'ultron';
  let executionRoute = 'fast_path';
  let synthesisState = sanitizeSynthesisState(SYNTHESIS_DEFAULT_STATE);
  let lockedCorner = null;
  let lastCorner = null;
  let mountedModule = null;
  let mountedTabId = null;
  let lastStatus = {};
  let lastMobileTelemetry = null;
  let wasSpeaking = false;
  let autoCloseTimer = 0;
  let captureText = '';
  let captureUntil = 0;
  let streamActive = false;
  let streamText = '';
  let openPopover = null;
  let sharedVolume = 50;
  let sharedMuted = false;
  let volDebounceTimer = 0;
  const commandHistory = [];

  function stageSizeForKind(kind) {
    if (kind === 'media') return 'compact';
    if (kind === 'notes' || kind === 'map' || kind === 'graph' || kind === 'clima' || kind === 'painel' || kind === 'noticias') return 'wide';
    return 'balanced';
  }

  function getActiveMediaInfo() {
    const tabs = tabManager.getSnapshot().activeTabs;
    const mediaTab = tabs.find(t => t.kind === 'video' || t.kind === 'imagem');
    return mediaTab
      ? { title: mediaTab.title, subtitle: mediaTab.payload?.nota || '', playing: mediaTab.kind === 'video' }
      : null;
  }

  function syncDockMediaUI() {
    const activeMedia = getActiveMediaInfo();
    const trackEl = $('dockMediaTrack');
    const artistEl = $('dockMediaArtist');
    const coverEl = $('dockMediaCover');
    if (trackEl) {
      trackEl.textContent = String(
        lastStatus?.spotify_track
        || lastStatus?.media_title
        || ((lastStatus?.palco?.kind === 'video' || lastStatus?.palco?.kind === 'media') ? lastStatus.palco?.titulo : '')
        || activeMedia?.title
        || 'Sessão de Mídia do Sistema',
      );
    }
    const artistTxt = String(
      lastStatus?.spotify_artist
      || lastStatus?.media_artist
      || ((lastStatus?.palco?.kind === 'video' || lastStatus?.palco?.kind === 'media') ? lastStatus.palco?.nota : '')
      || activeMedia?.subtitle
      || '',
    ).trim();
    if (artistEl) {
      artistEl.textContent = artistTxt;
      artistEl.hidden = !artistTxt;
    }
    const coverUrl = safeCoverUrl(
      lastStatus?.media_cover
      || lastStatus?.media_session?.cover_data_url
      || activeMedia?.cover,
    );
    if (coverEl) {
      if (coverUrl) {
        if (coverEl.src !== coverUrl) coverEl.src = coverUrl;
        coverEl.hidden = false;
      } else {
        coverEl.hidden = true;
        coverEl.removeAttribute?.('src');
      }
    }
    const slider = $('dockMediaVolume');
    if (slider) {
      slider.value = String(sharedVolume);
      slider.style?.setProperty?.('--vol-pct', `${sharedVolume}%`);
    }
    const pctEl = $('dockMediaVolPct');
    if (pctEl) pctEl.textContent = `${sharedVolume}%`;
    const muteBtn = $('dockMediaMute');
    if (muteBtn) muteBtn.setAttribute('aria-pressed', String(sharedMuted));
    const playBtn = $('dockMediaPlay');
    if (playBtn && typeof playBtn.replaceChildren === 'function' && typeof document !== 'undefined') {
      const playing = lastStatus?.spotify_playing === true || activeMedia?.playing === true;
      playBtn.replaceChildren(createSvgIcon(playing ? 'pause' : 'play', { size: 17 }));
      playBtn.classList?.toggle?.('is-playing', playing);
    }
  }

  function setSharedVolume(val, { dispatch = true, fromModule = false } = {}) {
    const num = Math.max(0, Math.min(100, Math.round(Number(val) || 0)));
    sharedVolume = num;
    if (num > 0) sharedMuted = false;
    syncDockMediaUI();
    if (!fromModule && mountedModule?.id === 'media' && typeof mountedModule.update === 'function') {
      mountedModule.update({ system_volume: sharedVolume, system_muted: sharedMuted });
    }
    if (dispatch) {
      clearTimeout(volDebounceTimer);
      volDebounceTimer = setTimeout(() => {
        deps.sendCommand?.(`Coloque o volume em ${sharedVolume}%`);
      }, 200);
    }
  }

  // Transição suave do núcleo com curva cubic-bezier(0.22, 1, 0.36, 1)
  const coreAnim = {
    x: 0, startX: 0, targetX: 0,
    y: 0, startY: 0, targetY: 0,
    scale: 1, startScale: 1, targetScale: 1,
    raf: 0, startTs: 0, durationMs: CORE_TRANSITION_DURATION_MS,
  };

  function isReducedMotion() {
    try {
      return typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches === true;
    } catch {
      return false;
    }
  }

  function applyCoreTransform() {
    const coreEl = $('core');
    if (coreEl && coreEl.style) {
      coreEl.style.setProperty('--core-tx', `${coreAnim.x.toFixed(1)}px`);
      coreEl.style.setProperty('--core-ty', `${coreAnim.y.toFixed(1)}px`);
      coreEl.style.setProperty('--core-scale', coreAnim.scale.toFixed(4));
      coreEl.style.setProperty('--core-easing', CORE_TRANSITION_EASING);
    }
    const vw = Math.max(1, window.innerWidth || 1280);
    const vh = Math.max(1, window.innerHeight || 720);
    grid.setCorePosition?.((vw / 2 + coreAnim.x) / vw, 1 - (vh / 2 + coreAnim.y) / vh);
  }

  function tickCoreAnim(now) {
    const elapsed = Math.max(0, now - coreAnim.startTs);
    const t = coreAnim.durationMs > 0 ? Math.min(1, elapsed / coreAnim.durationMs) : 1;
    const eased = evaluateCubicBezier(t, 0.22, 1, 0.36, 1);

    coreAnim.x = coreAnim.startX + (coreAnim.targetX - coreAnim.startX) * eased;
    coreAnim.y = coreAnim.startY + (coreAnim.targetY - coreAnim.startY) * eased;
    coreAnim.scale = coreAnim.startScale + (coreAnim.targetScale - coreAnim.startScale) * eased;
    applyCoreTransform();

    if (t >= 1) {
      coreAnim.raf = 0;
      return;
    }
    coreAnim.raf = requestAnimationFrame(tickCoreAnim);
  }

  function animateCoreTo(tx, ty, ts, { shockwave = false } = {}) {
    const changed = Math.abs(coreAnim.targetX - tx) > 2 || Math.abs(coreAnim.targetY - ty) > 2 || Math.abs(coreAnim.targetScale - ts) > 0.02;
    if (!changed && !coreAnim.raf) return;
    if (changed && shockwave) {
      const vw = window.innerWidth || 1280;
      const vh = window.innerHeight || 720;
      grid.emitShockwave(vw / 2 + coreAnim.x, vh / 2 + coreAnim.y);
    }
    coreAnim.startX = coreAnim.x;
    coreAnim.startY = coreAnim.y;
    coreAnim.startScale = coreAnim.scale;
    coreAnim.targetX = tx;
    coreAnim.targetY = ty;
    coreAnim.targetScale = ts;
    if (isReducedMotion()) {
      cancelAnimationFrame(coreAnim.raf);
      coreAnim.raf = 0;
      coreAnim.x = tx;
      coreAnim.y = ty;
      coreAnim.scale = ts;
      applyCoreTransform();
      return;
    }
    coreAnim.startTs = performance.now();
    if (!coreAnim.raf) {
      coreAnim.raf = requestAnimationFrame(tickCoreAnim);
    }
  }

  function syncCorePosition({ shockwave = false } = {}) {
    const hasStage = tabManager.getSnapshot().activeTabs.length > 0;
    const isListening = Boolean(lastStatus.microphone_capturing && Number(lastStatus.microphone_level) > (Number(lastStatus.microphone_threshold) || 999999) * 0.8);
    const isSpeaking = lastStatus.speaking === true;
    const prevState = coreMachine.getState();
    const state = coreMachine.transition({
      layoutMode,
      hasActiveStage: hasStage,
      isListening,
      isSpeaking,
    });

    const chamber = $('chamber');
    const prevStageOpen = document.documentElement.dataset.stageOpen;
    document.documentElement.dataset.stageOpen = hasStage ? 'on' : 'off';
    if (chamber?.dataset) {
      chamber.dataset.coreState = state;
      chamber.dataset.palco = hasStage ? 'on' : 'off';
    }

    if (state === CORE_STATES.DOCKED_CORNER) {
      const rect = layoutMode === 'focus'
        ? { width: window.innerWidth || 1280, height: window.innerHeight || 720 }
        : (chamber?.getBoundingClientRect?.() || { width: window.innerWidth || 1280, height: window.innerHeight || 720 });
      const vw = Math.max(320, rect.width || window.innerWidth || 1280);
      const vh = Math.max(300, rect.height || window.innerHeight || 720);
      const isFocus = layoutMode === 'focus';
      const palcoW = isFocus ? Math.min(Math.round(vw * 0.76), 1140) : Math.max(220, vw - 160);
      const palcoH = isFocus ? Math.min(Math.round(vh * 0.68), vh - 236) : Math.max(180, vh - 136);
      const stageBounds = isFocus
        ? { x: Math.round((vw - palcoW) / 2), y: Math.max(48, Math.round((vh - palcoH) / 2 - 41)), width: palcoW, height: palcoH }
        : { x: 80, y: 68, width: palcoW, height: palcoH };
      const anchor = selectAntiCollisionCorner({
        viewportWidth: vw,
        viewportHeight: vh,
        coreSize: isFocus
          ? Math.min(440, Math.round(Math.min(vw, vh) * 0.50))
          : Math.min(340, Math.round(Math.min(vw, vh) * 0.45)),
        dockedScale: isFocus ? 0.25 : 0.18,
        margin: isFocus ? 20 : 8,
        topBarHeight: isFocus ? 40 : 4,
        dockHeight: isFocus ? 148 : 4,
        stageBounds,
        lastCorner,
        preferredCorner: lockedCorner,
      });
      const cornerChanged = lockedCorner !== anchor.corner;
      lockedCorner = anchor.corner;
      lastCorner = anchor.corner;
      if (chamber?.dataset) chamber.dataset.coreCorner = anchor.corner;
      const tx = anchor.absX - vw / 2;
      const ty = anchor.absY - vh / 2;
      animateCoreTo(tx, ty, anchor.scale, { shockwave: shockwave && (cornerChanged || prevState !== state) });
    } else {
      lockedCorner = null;
      if (chamber?.dataset) chamber.dataset.coreCorner = 'CENTER';
      animateCoreTo(0, 0, 1, { shockwave: shockwave && prevState !== state });
    }

    if (prevStageOpen !== document.documentElement.dataset.stageOpen) {
      requestAnimationFrame(() => window.dispatchEvent(new Event('resize')));
    }
  }

  function activeProfile() {
    return resolveActiveProfile(currentTheme);
  }

  function applyLayoutMode(mode, { persist = true, notify = false, sfx = false } = {}) {
    const prevMode = layoutMode;
    layoutMode = mode === 'focus' ? 'focus' : 'tactical';
    document.documentElement.dataset.uiMode = layoutMode;
    grid.setFocusMode(layoutMode === 'focus');
    const chamberEl = $('chamber');
    const arenaEl = document.querySelector?.('.arena');
    if (layoutMode === 'focus') {
      if (chamberEl?.style) {
        chamberEl.style.zIndex = '10';
        chamberEl.style.pointerEvents = 'none';
      }
      if (arenaEl?.style) {
        arenaEl.style.zIndex = '10';
        arenaEl.style.pointerEvents = 'none';
      }
    } else {
      if (chamberEl?.style) {
        chamberEl.style.zIndex = '';
        chamberEl.style.pointerEvents = '';
      }
      if (arenaEl?.style) {
        arenaEl.style.zIndex = '';
        arenaEl.style.pointerEvents = '';
      }
    }
    if (persist) {
      try { localStorage.setItem(MODE_STORAGE_KEY, layoutMode); } catch {}
    }
    const modeBtn = $('dockModeToggle');
    if (modeBtn) {
      modeBtn.setAttribute('aria-pressed', String(layoutMode === 'focus'));
      modeBtn.dataset.mode = layoutMode;
      const lbl = modeBtn.querySelector('.focus-dock-label');
      if (lbl) lbl.textContent = layoutMode === 'focus' ? 'Foco' : 'Tático';
      modeBtn.title = layoutMode === 'focus'
        ? 'Modo Foco ativo — alternar para Tático (Ctrl+M)'
        : 'Modo Tático ativo — alternar para Foco (Ctrl+M)';
    }
    if (sfx && prevMode !== layoutMode) {
      deps.playSfx?.(SFX_EVENTS.modeSwitch);
    }
    syncCorePosition({ shockwave: true });
    requestAnimationFrame(() => window.dispatchEvent(new Event('resize')));
    if (notify) deps.toast?.(layoutMode === 'focus' ? 'Modo Foco ativado.' : 'Modo Tático completo ativado.');
  }

  function unmountActiveModule() {
    if (mountedModule && typeof mountedModule.unmount === 'function') {
      try { mountedModule.unmount(); } catch {}
    }
    mountedModule = null;
    mountedTabId = null;
    const painel = $('palco');
    if (painel?.dataset) {
      delete painel.dataset.moduleActive;
      delete painel.dataset.stageSize;
    }
  }

  function renderVoicePill() {
    const pill = $('voicePill');
    if (!pill) return;
    const snap = tabManager.getSnapshot();
    const active = snap.activeTab;
    const now = Date.now();
    const prof = activeProfile();
    const capturing = Boolean(
      (lastStatus.microphone_capturing && Number(lastStatus.microphone_level) > (Number(lastStatus.microphone_threshold) || 999999) * 0.8) ||
      (captureText && now < captureUntil),
    );
    const speaking = lastStatus.speaking === true;
    const awaitingReply = lastStatus.awaiting_reply === true;
    const routeLabel = executionRoute === 'cloud' ? prof.cloudFailoverLabel : prof.fastPathLabel;

    if (!active && !capturing && !awaitingReply && !streamActive && !(layoutMode === 'focus' && speaking)) {
      pill.hidden = true;
      pill.dataset.substate = 'idle';
      return;
    }

    pill.hidden = false;
    const iconEl = $('voicePillIcon');
    const textEl = $('voicePillText');
    const badgeEl = $('voicePillBadge');
    const closeBtn = $('voicePillClose');

    if (streamActive && !active) {
      pill.dataset.substate = 'capture';
      if (iconEl) iconEl.textContent = '◈';
      if (textEl) textEl.textContent = streamText || `${prof.displayName} processando…`;
      if (badgeEl) badgeEl.textContent = routeLabel;
      if (closeBtn) closeBtn.hidden = true;
      return;
    }

    if (capturing && (!active || now < captureUntil)) {
      pill.dataset.substate = 'capture';
      if (iconEl) iconEl.textContent = '◉';
      if (textEl) textEl.textContent = captureText || 'Ouvindo comando de voz…';
      if (badgeEl) badgeEl.textContent = routeLabel;
      if (closeBtn) closeBtn.hidden = !active;
      return;
    }

    if (!active && speaking) {
      pill.dataset.substate = 'consolidated';
      if (iconEl) iconEl.textContent = '◈';
      if (textEl) textEl.textContent = prof.speakingHudCaption;
      if (badgeEl) badgeEl.textContent = routeLabel;
      if (closeBtn) closeBtn.hidden = true;
      return;
    }

    if (!active && awaitingReply) {
      pill.dataset.substate = 'capture';
      if (iconEl) iconEl.textContent = '◉';
      if (textEl) textEl.textContent = 'Pode responder diretamente (sem palavra de ativação)';
      if (badgeEl) badgeEl.textContent = 'ESCUTA ATIVA';
      if (closeBtn) closeBtn.hidden = true;
      return;
    }

    pill.dataset.substate = 'consolidated';
    const idx = snap.activeTabs.findIndex(t => t.id === active.id);
    if (iconEl) iconEl.textContent = active.icon || '◈';
    if (textEl) textEl.textContent = active.title || 'Palco';
    if (badgeEl) {
      badgeEl.textContent = snap.activeTabs.length > 1
        ? `${idx + 1}/${snap.activeTabs.length}`
        : active.kind.toUpperCase();
    }
    if (closeBtn) closeBtn.hidden = false;
  }

  function renderPagination() {
    const pag = $('dockPagination');
    if (!pag) return;
    const snap = tabManager.getSnapshot();
    pag.replaceChildren();
    pag.hidden = snap.activeTabs.length === 0;
    for (const tab of snap.activeTabs) {
      const dot = document.createElement('button');
      dot.type = 'button';
      dot.className = 'dock-page-dot';
      dot.setAttribute('aria-label', `Ir para ${tab.title}`);
      dot.title = tab.title;
      dot.setAttribute('aria-current', String(tab.id === snap.activeTabId));
      dot.addEventListener('click', () => tabManager.activateTab(tab.id));
      pag.append(dot);
    }
  }

  function renderStageTabs(snap) {
    const nav = $('palcoTabs');
    if (!nav || typeof nav.replaceChildren !== 'function') return;
    nav.replaceChildren();
    nav.hidden = snap.activeTabs.length === 0;
    for (const tab of snap.activeTabs) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'palco-tab';
      btn.setAttribute('aria-current', String(tab.id === snap.activeTabId));
      btn.append(el('span', 'palco-tab-label', tab.title));
      btn.addEventListener('click', () => tabManager.activateTab(tab.id));
      nav.append(btn);
    }
  }

  function renderHistoryPopover() {
    const histList = $('dockHistoryList');
    const closedList = $('dockHistoryClosed');
    if (!histList || !closedList) return;

    histList.replaceChildren();
    if (!commandHistory.length) {
      histList.append(el('p', 'micro nano', 'Nenhum comando recente nesta sessão.'));
    } else {
      for (const item of commandHistory.slice(0, 8)) {
        const row = el('div', 'popover-row');
        if (row.dataset) row.dataset.origin = item.fromVoice ? 'voice' : 'text';
        const bodyBtn = document.createElement('button');
        bodyBtn.type = 'button';
        bodyBtn.className = 'popover-row-body';
        bodyBtn.setAttribute('aria-expanded', 'false');
        const txtSpan = el('span', 'popover-row-text', item.text);
        let hhmm = '--:--';
        try {
          if (item.at) {
            hhmm = new Date(item.at).toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' });
          }
        } catch {}
        const metaSpan = el('span', 'popover-row-meta', `${item.fromVoice ? 'Voz' : 'Texto'} · ${hhmm}`);
        bodyBtn.append(txtSpan, metaSpan);
        bodyBtn.addEventListener('click', () => {
          const expanded = row.classList.toggle('is-expanded');
          bodyBtn.setAttribute('aria-expanded', String(expanded));
        });

        const btn = el('button', 'ghost tiny popover-row-action', 'repetir');
        btn.type = 'button';
        btn.addEventListener('click', () => {
          togglePopover(null);
          deps.sendCommand?.(item.text);
        });
        row.append(bodyBtn, btn);
        histList.append(row);
      }
    }

    const closed = tabManager.getSnapshot().closedHistory;
    closedList.replaceChildren();
    if (!closed.length) {
      closedList.append(el('p', 'micro nano', 'Nenhum card fechado ainda.'));
    } else {
      for (const tab of closed.slice(0, 6)) {
        const row = el('div', 'popover-row');
        row.append(el('span', 'popover-row-text', `${tab.icon} ${tab.title}`));
        const btn = el('button', 'ghost tiny', 'reabrir');
        btn.type = 'button';
        btn.addEventListener('click', () => {
          togglePopover(null);
          tabManager.reopenFromHistory(tab.id);
        });
        row.append(btn);
        closedList.append(row);
      }
    }
  }

  function renderConfigPopover() {
    const visibleIds = getVisibleProfiles(synthesisState);
    const showProfiles = visibleIds.length > 1;
    const profSection = $('dockProfileSection');
    if (profSection) profSection.hidden = !showProfiles;
    const profilesEl = $('dockProfilePills');
    if (profilesEl) {
      profilesEl.replaceChildren();
      if (showProfiles) {
        for (const prof of listThemeProfiles()) {
          if (!visibleIds.includes(prof.id)) continue;
          const resolved = resolveActiveProfile(prof);
          const btn = el('button', 'ghost tiny', resolved.displayName);
          btn.type = 'button';
          btn.setAttribute('aria-pressed', String(resolved.cssTheme === currentTheme));
          btn.addEventListener('click', () => deps.onSelectTheme?.(resolved.cssTheme));
          profilesEl.append(btn);
        }
        if (synthesisState.unlocks.visao && currentTheme === 'amber') {
          const replayBtn = el('button', 'ghost tiny synthesis-replay-btn', '✦ Rever Síntese');
          replayBtn.type = 'button';
          replayBtn.addEventListener('click', () => {
            togglePopover(null);
            deps.onReplaySynthesis?.();
          });
          profilesEl.append(replayBtn);
        }
      }
    }
    const modBtns = $('dockModuleButtons');
    if (modBtns) {
      modBtns.replaceChildren();
      for (const mod of listStageModules()) {
        const btn = el('button', 'ghost tiny', `${mod.icon} ${mod.title}`);
        btn.type = 'button';
        btn.addEventListener('click', () => {
          togglePopover(null);
          openModule(mod.id);
        });
        modBtns.append(btn);
      }
    }
    const acBtn = $('dockAutoCloseToggle');
    if (acBtn) {
      acBtn.setAttribute('aria-checked', String(autoCloseQuick));
      acBtn.textContent = autoCloseQuick ? 'auto-fechar cards rápidos (2,5s): ativo' : 'auto-fechar cards rápidos: desligado';
      const actionsRow = acBtn.parentElement;
      if (actionsRow) {
        let discreetBtn = $('dockDiscreetToggle');
        if (!discreetBtn && typeof document.createElement === 'function') {
          discreetBtn = el('button', 'ghost tiny', '');
          discreetBtn.id = 'dockDiscreetToggle';
          discreetBtn.type = 'button';
          discreetBtn.setAttribute('role', 'switch');
          discreetBtn.addEventListener('click', () => {
            setDiscreetMode(!discreetMode, { persist: true });
            renderConfigPopover();
          });
          actionsRow.insertBefore?.(discreetBtn, acBtn.nextSibling) || actionsRow.append(discreetBtn);
        }
        if (discreetBtn) {
          discreetBtn.setAttribute('aria-checked', String(discreetMode));
          discreetBtn.textContent = discreetMode ? 'modo discreto (SFX mudo): ativo' : 'modo discreto (SFX): desligado';
        }
      }
    }
  }

  function togglePopover(name) {
    const map = {
      history: $('dockHistoryPopover'),
      media: $('dockMediaPopover'),
      config: $('dockConfigPopover'),
    };
    const next = openPopover === name ? null : name;
    openPopover = next;
    for (const [k, node] of Object.entries(map)) {
      if (node) node.hidden = k !== next;
    }
    $('dockHistoryToggle')?.setAttribute('aria-expanded', String(next === 'history'));
    $('dockMediaToggle')?.setAttribute('aria-expanded', String(next === 'media'));
    $('dockConfigToggle')?.setAttribute('aria-expanded', String(next === 'config'));
    if (next === 'history') renderHistoryPopover();
    if (next === 'media') syncDockMediaUI();
    if (next === 'config') renderConfigPopover();
  }

  function renderActiveTab(snap) {
    clearTimeout(autoCloseTimer);
    autoCloseTimer = 0;

    const active = snap.activeTab;
    renderPagination();
    renderStageTabs(snap);
    renderVoicePill();

    if (!active) {
      unmountActiveModule();
      deps.onHideStage?.();
      syncCorePosition({ shockwave: true });
      return;
    }

    const painel = $('palco');
    if (painel?.dataset) painel.dataset.stageSize = stageSizeForKind(active.kind);

    const mod = getStageModule(active.kind);
    if (mod) {
      if (mountedTabId !== active.id || mountedModule !== mod) {
        unmountActiveModule();
        const corpo = $('palcoBody');
        if (painel && corpo) {
          painel.hidden = false;
          painel.classList.remove('saindo');
          if (painel.dataset) {
            painel.dataset.moduleActive = 'true';
            painel.dataset.stageSize = stageSizeForKind(active.kind);
          }
          $('palcoKind').textContent = active.kind;
          $('palcoTitle').textContent = active.title;
          $('palcoNote').textContent = '';
          $('palcoSource').textContent = '';
          $('palcoSound').hidden = true;
          $('palcoExternal').hidden = true;
          mountedModule = mod;
          mountedTabId = active.id;
          mod.mount(corpo, {
            getStatus: () => lastStatus,
            getMobileTelemetry: () => lastMobileTelemetry,
            getActiveProfile: activeProfile,
            getExecutionRoute: () => executionRoute,
            getActiveMedia: getActiveMediaInfo,
            getVolume: () => ({ level: sharedVolume, muted: sharedMuted }),
            setVolume: val => setSharedVolume(val, { dispatch: true, fromModule: true }),
            subscribeTelemetry: opts => deps.subscribeTelemetry?.(opts),
            unsubscribeTelemetry: opts => deps.unsubscribeTelemetry?.(opts),
            sendCommand: text => deps.sendCommand?.(text),
            openExternal: url => deps.openExternal?.(url),
            loadGraphData: () => deps.loadGraphData?.(),
            loadSkillsGraph: () => deps.loadSkillsGraph?.(),
            loadAgenda: () => deps.loadAgenda?.(),
            onHardwareAlert: activeAlert => grid.setAlert(activeAlert),
          });
          if (active.payload) mod.update(active.payload);
        }
      } else if (active.payload) {
        mod.update(active.payload);
      }
      syncCorePosition({ shockwave: true });
      return;
    }

    unmountActiveModule();
    if (painel?.dataset) painel.dataset.stageSize = stageSizeForKind(active.kind);
    deps.onShowBackendCard?.(active.payload);
    syncCorePosition({ shockwave: true });
  }

  tabManager.subscribe(renderActiveTab);

  function openModule(moduleId, payload = null, { quickAutoClose = false, bargeIn = false } = {}) {
    const mod = getStageModule(moduleId);
    if (!mod) return false;
    clearTimeout(autoCloseTimer);
    autoCloseTimer = 0;
    const hadTabs = tabManager.getSnapshot().activeTabs.length > 0;
    const opened = tabManager.openTab({
      id: `mod:${mod.id}`,
      kind: mod.kind,
      title: mod.title,
      icon: mod.icon,
      payload,
      quickAutoClose,
    }, { preserveExisting: bargeIn && hadTabs });
    if (opened) deps.playSfx?.(SFX_EVENTS.cardOpen);
    return true;
  }

  function openBackendCard(dados, { bargeIn = false } = {}) {
    if (!dados || typeof dados !== 'object') return;
    clearTimeout(autoCloseTimer);
    autoCloseTimer = 0;
    const icons = { video: '▶', imagem: '◫', pdf: '▤', site: '⌘', texto: '≡', noticias: '◈', clima: '◎', painel: '▤' };
    const tipo = String(dados.tipo || 'texto');
    const hasTabs = tabManager.getSnapshot().activeTabs.length > 0;
    const baseId = String(dados.id || `backend:${tipo}:${dados.titulo || 'card'}`);
    const quick = tipo === 'texto' && String(dados.conteudo || '').length < 280;
    const opened = tabManager.openTab({
      id: baseId,
      kind: tipo,
      title: String(dados.titulo || tipo),
      icon: icons[tipo] || '◈',
      payload: dados,
      quickAutoClose: (tipo === 'clima' || tipo === 'painel') ? false : (dados.quick === true || quick),
    }, { preserveExisting: Boolean(!dados.id || bargeIn || hasTabs) });
    if (opened) deps.playSfx?.(SFX_EVENTS.cardOpen);
  }

  function handleVoiceOrText(rawText, { fromVoice = false, bargeIn = false } = {}) {
    const text = String(rawText || '').trim();
    if (!text) return false;

    const isBargeIn = Boolean(bargeIn || lastStatus.speaking === true || tabManager.getSnapshot().activeTabs.length > 0);
    if (isBargeIn) {
      clearTimeout(autoCloseTimer);
      autoCloseTimer = 0;
    }

    commandHistory.unshift({ text, at: Date.now(), fromVoice });
    if (commandHistory.length > 30) commandHistory.length = 30;
    if (fromVoice) {
      captureText = text;
      captureUntil = Date.now() + 2200;
      renderVoicePill();
    }

    const fastMatch = matchLocalFastPath(text, currentTheme, synthesisState.unlocks);
    if (!fastMatch || fastMatch.layer !== 'ui') return false;
    const intent = fastMatch.intent;

    if (intent.type === 'SWITCH_PROFILE') {
      deps.onSelectTheme?.(intent.cssTheme);
      deps.playSfx?.(SFX_EVENTS.modeSwitch);
      if (fastMatch.confirmation) deps.toast?.(fastMatch.confirmation);
      return true;
    }
    if (intent.type === 'CLEAR_STAGE') {
      const closedCount = tabManager.closeAll();
      deps.onBackendClear?.();
      if (closedCount > 0) deps.playSfx?.(SFX_EVENTS.cardDismiss);
      deps.toast?.(fastMatch.confirmation || getProfileConfirmation(currentTheme, 'clear_stage'));
      return true;
    }
    if (intent.type === 'NEXT_TAB') {
      tabManager.nextTab();
      return true;
    }
    if (intent.type === 'PREV_TAB') {
      tabManager.prevTab();
      return true;
    }
    if (intent.type === 'CLOSE_TAB') {
      const closed = tabManager.closeActiveTab();
      if (closed) deps.playSfx?.(SFX_EVENTS.cardDismiss);
      if (closed && tabManager.getSnapshot().activeTabs.length === 0) {
        deps.onBackendClear?.();
      }
      return Boolean(closed);
    }
    if (intent.type === 'FOCUS_TAB') {
      const focused = tabManager.focusTabByQuery(intent.query);
      if (focused) return true;
      const fallbackMap = { grafo: 'graph', hardware: 'hardware', mapa: 'map', agenda: 'notes', notas: 'notes', midia: 'media', player: 'media' };
      const key = fallbackMap[intent.query.toLowerCase()];
      return key ? openModule(key, null, { bargeIn: isBargeIn }) : false;
    }
    if (intent.type === 'SET_MODE') {
      applyLayoutMode(intent.mode, { notify: false, sfx: true });
      if (fastMatch.confirmation) deps.toast?.(fastMatch.confirmation);
      return true;
    }
    if (intent.type === 'OPEN_MODULE') {
      return openModule(intent.moduleId, null, { bargeIn: isBargeIn });
    }
    if (intent.type === 'MODULE_COMMAND') {
      openModule(intent.moduleId, null, { bargeIn: isBargeIn });
      if (mountedModule && mountedModule.id === intent.moduleId) {
        return Boolean(mountedModule.handleVoiceCommand(intent));
      }
      return true;
    }
    return false;
  }

  function onStatus(st) {
    if (!st || typeof st !== 'object') return;
    lastStatus = st;

    const thr = Number(st.microphone_threshold) || 0;
    const lvl = Number(st.microphone_level) || 0;
    const normLevel = thr > 0 ? Math.min(1, Math.max(0, lvl / (thr * 1.6))) : 0;
    const working = st.microphone_state === 'processando' || st.microphone_state === 'calibrando' || st.working === true;
    const targetLevel = st.speaking === true
      ? Math.max(0.55, normLevel)
      : working
        ? Math.max(0.35, normLevel)
        : st.microphone_capturing === true
          ? Math.max(0.2, normLevel)
          : 0.0;
    grid.setAudioLevel(targetLevel, st.speaking === true);

    const cpuHigh = Number(st.cpu_percent) >= 90;
    const ramHigh = Number(st.ram_percent) >= 92;
    const tempHigh = Number(st.cpu_temp_celsius) >= 85 || Number(st.gpu_temp_celsius) >= 85;
    grid.setAlert(cpuHigh || ramHigh || tempHigh);

    if (typeof st.discreet_mode === 'boolean' || typeof st.discreetMode === 'boolean') {
      const nextDiscreet = st.discreet_mode === true || st.discreetMode === true;
      if (nextDiscreet !== discreetMode) setDiscreetMode(nextDiscreet, { persist: false });
    }
    if (typeof st.execution_route === 'string' || typeof st.last_route === 'string') {
      const rawRoute = String(st.execution_route || st.last_route).toLowerCase();
      executionRoute = rawRoute.includes('cloud') ? 'cloud' : 'fast_path';
    }
    if (st.mobile_telemetry && typeof st.mobile_telemetry === 'object') {
      lastMobileTelemetry = st.mobile_telemetry;
    }

    if (Number.isFinite(Number(st.volume_percent)) && st.volume_percent !== null) {
      sharedVolume = Math.max(0, Math.min(100, Math.round(Number(st.volume_percent))));
    }
    if (typeof st.volume_muted === 'boolean') {
      sharedMuted = st.volume_muted;
    }
    syncDockMediaUI();

    if (mountedModule && (mountedModule.id === 'hardware' || mountedModule.id === 'media')) {
      mountedModule.update({ ...st, mobile_telemetry: st.mobile_telemetry || lastMobileTelemetry, execution_route: executionRoute });
    }

    // Auto-fechamento 2.5s após término da fala em cards rápidos
    const speakingNow = st.speaking === true;
    if (wasSpeaking && !speakingNow) {
      const active = tabManager.getActiveTab();
      if (autoCloseQuick && active?.quickAutoClose) {
        clearTimeout(autoCloseTimer);
        autoCloseTimer = setTimeout(() => {
          tabManager.closeTab(active.id);
          if (tabManager.getSnapshot().activeTabs.length === 0) deps.onBackendClear?.();
        }, 2500);
      }
    }
    wasSpeaking = speakingNow;
    syncCorePosition({ shockwave: false });
    renderVoicePill();
  }

  // Swipe horizontal no palco
  let swipeStart = null;
  const palcoEl = $('palco');
  const onPalcoDown = ev => {
    if (ev.target?.closest?.('input, textarea, button, canvas')) return;
    swipeStart = { x: ev.clientX, y: ev.clientY, ts: Date.now() };
  };
  const onPalcoUp = ev => {
    if (!swipeStart) return;
    const dx = ev.clientX - swipeStart.x;
    const dy = ev.clientY - swipeStart.y;
    const dt = Date.now() - swipeStart.ts;
    swipeStart = null;
    if (dt < 500 && Math.abs(dx) > 64 && Math.abs(dx) > Math.abs(dy) * 1.6) {
      if (dx < 0) tabManager.nextTab();
      else tabManager.prevTab();
    }
  };
  if (palcoEl && typeof palcoEl.addEventListener === 'function') {
    palcoEl.addEventListener('pointerdown', onPalcoDown);
    palcoEl.addEventListener('pointerup', onPalcoUp);
  }

  // Ligações dos controles do Dock Inferior e Pílula de Voz
  const onModeClick = () => applyLayoutMode(layoutMode === 'focus' ? 'tactical' : 'focus', { notify: true, sfx: true });
  const onHistoryClick = () => togglePopover('history');
  const onMediaClick = () => togglePopover('media');
  const onConfigClick = () => togglePopover('config');
  const onPillClose = () => {
    const closed = tabManager.closeActiveTab();
    if (closed) deps.playSfx?.(SFX_EVENTS.cardDismiss);
    if (closed && tabManager.getSnapshot().activeTabs.length === 0) deps.onBackendClear?.();
  };
  const onAutoCloseClick = () => {
    autoCloseQuick = !autoCloseQuick;
    try { localStorage.setItem(AUTOCLOSE_STORAGE_KEY, String(autoCloseQuick)); } catch {}
    renderConfigPopover();
  };
  const onFullSettingsClick = () => {
    togglePopover(null);
    deps.onOpenFullSettings?.();
  };

  $('dockModeToggle')?.addEventListener?.('click', onModeClick);
  $('dockHistoryToggle')?.addEventListener?.('click', onHistoryClick);
  $('dockMediaToggle')?.addEventListener?.('click', onMediaClick);
  $('dockConfigToggle')?.addEventListener?.('click', onConfigClick);
  $('voicePillClose')?.addEventListener?.('click', onPillClose);
  $('dockAutoCloseToggle')?.addEventListener?.('click', onAutoCloseClick);
  $('dockOpenFullSettings')?.addEventListener?.('click', onFullSettingsClick);

  $('dockMediaPrev')?.addEventListener?.('click', () => deps.sendCommand?.('Volte para a música anterior'));
  $('dockMediaPlay')?.addEventListener?.('click', () => deps.sendCommand?.('Pause ou retome a música'));
  $('dockMediaNext')?.addEventListener?.('click', () => deps.sendCommand?.('Passe para a próxima música'));
  $('dockMediaMute')?.addEventListener?.('click', () => {
    sharedMuted = !sharedMuted;
    syncDockMediaUI();
    deps.sendCommand?.('Mute o volume do PC');
  });
  $('dockMediaVolume')?.addEventListener?.('input', ev => {
    setSharedVolume(ev?.target?.value ?? 50, { dispatch: true });
  });

  const onResize = () => syncCorePosition({ shockwave: false });
  window.addEventListener('resize', onResize);

  // Inicialização visual imediata
  grid.iniciar();
  applyLayoutMode(layoutMode, { persist: false, notify: false });
  renderPagination();
  renderVoicePill();

  function setDiscreetMode(enabled, { persist = true } = {}) {
    discreetMode = Boolean(enabled);
    if (persist) {
      try { localStorage.setItem(DISCREET_STORAGE_KEY, String(discreetMode)); } catch {}
    }
    document.documentElement.dataset.discreetMode = discreetMode ? 'on' : 'off';
    deps.onDiscreetModeChange?.(discreetMode);
    return discreetMode;
  }

  return {
    setSynthesisState(next) {
      synthesisState = sanitizeSynthesisState(next);
      if (openPopover === 'config') renderConfigPopover();
    },
    pulseGridAudio(boost = 0.25, durationMs = 120) {
      grid.pulseAudio?.(boost, durationMs);
    },
    triggerColoredShockwave(hexColor) {
      const vw = window.innerWidth || 1280;
      const vh = window.innerHeight || 720;
      grid.triggerColoredShockwave?.(hexColor, vw / 2 + coreAnim.x, vh / 2 + coreAnim.y);
    },
    setTheme(theme) {
      currentTheme = theme || 'ultron';
      const tok = getThemeTokens(currentTheme);
      const prof = resolveActiveProfile(currentTheme);
      document.documentElement.dataset.borderStyle = tok.borderStyle;
      document.documentElement.style.setProperty('--core-accent', prof.glowHex || tok.accent);
      document.documentElement.style.setProperty('--ink-focus', tok.bgBase);
      grid.setTheme(currentTheme);
      renderVoicePill();
      if (openPopover === 'config') renderConfigPopover();
    },
    setExecutionRoute(route) {
      executionRoute = String(route || '').toLowerCase().includes('cloud') ? 'cloud' : 'fast_path';
      renderVoicePill();
      if (mountedModule && mountedModule.id === 'hardware') {
        mountedModule.update({ ...lastStatus, mobile_telemetry: lastMobileTelemetry, execution_route: executionRoute });
      }
    },
    getExecutionRoute: () => executionRoute,
    onAiStream(data) {
      if (!data || typeof data !== 'object') return;
      const phase = String(data.phase || 'delta');
      if (typeof data.route === 'string') {
        executionRoute = data.route.toLowerCase().includes('cloud') ? 'cloud' : 'fast_path';
      }
      if (phase === 'start') {
        streamActive = true;
        streamText = `${activeProfile().displayName} processando…`;
      } else if (phase === 'delta') {
        streamActive = true;
        const txt = String(data.text || data.delta || '').replace(/\s+/g, ' ').trim();
        if (txt) streamText = txt.slice(0, 140);
      } else {
        streamActive = false;
        streamText = '';
      }
      renderVoicePill();
    },
    setDiscreetMode,
    isDiscreetMode: () => discreetMode,
    onMobileTelemetrySample(sample) {
      if (!sample || typeof sample !== 'object') return;
      lastMobileTelemetry = sample;
      if (mountedModule && mountedModule.id === 'hardware') {
        mountedModule.update({ ...lastStatus, mobile_telemetry: sample, execution_route: executionRoute });
      }
    },
    setLayoutMode(mode) {
      applyLayoutMode(mode, { notify: true, sfx: true });
    },
    getLayoutMode: () => layoutMode,
    toggleLayoutMode: () => applyLayoutMode(layoutMode === 'focus' ? 'tactical' : 'focus', { notify: true, sfx: true }),
    openModule,
    openBackendCard,
    closeTab(id) {
      const closed = tabManager.closeTab(id);
      if (closed) deps.playSfx?.(SFX_EVENTS.cardDismiss);
      if (closed && tabManager.getSnapshot().activeTabs.length === 0) {
        deps.onBackendClear?.();
      }
      return closed;
    },
    closeActiveOrAll() {
      if (tabManager.getSnapshot().activeTabs.length > 0) {
        const closed = tabManager.closeActiveTab();
        if (closed) deps.playSfx?.(SFX_EVENTS.cardDismiss);
      }
      if (tabManager.getSnapshot().activeTabs.length === 0) {
        deps.onBackendClear?.();
      }
    },
    closeAll() {
      const count = tabManager.closeAll();
      if (count > 0) deps.playSfx?.(SFX_EVENTS.cardDismiss);
      deps.onBackendClear?.();
    },
    nextTab: () => tabManager.nextTab(),
    prevTab: () => tabManager.prevTab(),
    hasTabs: () => tabManager.getSnapshot().activeTabs.length > 0,
    hasNonBackendTab: () => {
      const active = tabManager.getActiveTab();
      return Boolean(active && getStageModule(active.kind));
    },
    getTabSnapshot: () => tabManager.getSnapshot(),
    handleVoiceOrText,
    onStatus,
    setGamePaused(paused) {
      const on = Boolean(paused);
      grid.setGamePaused?.(on);
      if (on && coreAnim.raf) {
        cancelAnimationFrame(coreAnim.raf);
        coreAnim.raf = 0;
      }
    },
    destruir() {
      clearTimeout(autoCloseTimer);
      clearTimeout(volDebounceTimer);
      cancelAnimationFrame(coreAnim.raf);
      unmountActiveModule();
      grid.destruir();
      window.removeEventListener('resize', onResize);
      if (palcoEl && typeof palcoEl.removeEventListener === 'function') {
        palcoEl.removeEventListener('pointerdown', onPalcoDown);
        palcoEl.removeEventListener('pointerup', onPalcoUp);
      }
    },
  };
}
