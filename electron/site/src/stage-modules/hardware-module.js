// Módulo IStageModule: Cockpit de Hardware Assimétrico (Mostrador Radial Duplo SVG + Faixas Segmentadas + Mobile Pill).
import { resolveActiveProfile } from './profile-adapter.js';
import {
  applyObsidianPanelStyle,
  createTelemetrySwapAnimator,
} from './text-effects.js';

const SVG_NS = 'http://www.w3.org/2000/svg';

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = String(text);
  return node;
}

function svgEl(tag, attrs = {}) {
  const node = typeof document.createElementNS === 'function'
    ? document.createElementNS(SVG_NS, tag)
    : document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    node.setAttribute(k, String(v));
  }
  return node;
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

function syncHiDpiCanvas(canvas, fallbackW, fallbackH) {
  const dpr = Math.min(typeof window !== 'undefined' ? (window.devicePixelRatio || 1) : 1, 2);
  const rect = typeof canvas.getBoundingClientRect === 'function' ? canvas.getBoundingClientRect() : null;
  const cssW = Math.max(120, Math.round(rect?.width || fallbackW));
  const cssH = Math.max(36, Math.round(rect?.height || fallbackH));
  const targetW = Math.round(cssW * dpr);
  const targetH = Math.round(cssH * dpr);
  if (canvas.width !== targetW || canvas.height !== targetH) {
    canvas.width = targetW;
    canvas.height = targetH;
  }
  return { cssW, cssH, dpr };
}

function drawStripSparkline(canvas, history, color) {
  const ctx = canvas.getContext?.('2d');
  if (!ctx) return;
  const { cssW: w, cssH: h, dpr } = syncHiDpiCanvas(canvas, 340, 44);
  ctx.setTransform?.(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);
  if (!history.length) return;

  const maxPts = Math.max(2, history.length);
  const pts = [];
  for (let i = 0; i < history.length; i += 1) {
    const x = (i / (maxPts - 1)) * w;
    const val = Math.max(0, Math.min(100, history[i]));
    const y = h - (val / 100) * (h - 8) - 4;
    pts.push([x, y]);
  }

  if (pts.length >= 2 && typeof ctx.createLinearGradient === 'function' && typeof ctx.fill === 'function') {
    const grad = ctx.createLinearGradient(0, 0, 0, h);
    grad.addColorStop(0, toAlpha(color, 0.22));
    grad.addColorStop(1, toAlpha(color, 0.0));
    ctx.beginPath();
    ctx.moveTo(pts[0][0], h);
    for (const [x, y] of pts) ctx.lineTo(x, y);
    ctx.lineTo(pts[pts.length - 1][0], h);
    ctx.closePath?.();
    ctx.fillStyle = grad;
    ctx.fill();
  }

  ctx.strokeStyle = toAlpha(color, 0.55);
  ctx.lineWidth = 1.4;
  ctx.beginPath();
  for (let i = 0; i < pts.length; i += 1) {
    if (i === 0) ctx.moveTo(pts[i][0], pts[i][1]);
    else ctx.lineTo(pts[i][0], pts[i][1]);
  }
  ctx.stroke();
}

export const hardwareModule = {
  id: 'hardware',
  kind: 'hardware',
  title: 'Monitoramento de Hardware',
  icon: '▤',

  mount(container, ctx) {
    const root = el('div', 'stage-mod stage-mod-hardware');

    // Topbar: root.children[0], mantendo children[1] === routeBadge (contrato hud-sfx.test.mjs)
    const header = el('div', 'hw-topbar');
    const alertBadge = el('span', 'hw-alert-badge', 'ESTÁVEL');
    const prof0 = resolveActiveProfile(ctx?.getActiveProfile?.() || 'ultron');
    const routeBadge = el('span', 'hw-alert-badge hw-route-badge', prof0.fastPathLabel);
    const tempChip = el('span', 'hw-temp-chip', 'Temp: sensor indisponível');
    const headerNote = el('span', 'hw-topbar-note', 'Telemetria contínua IPC');
    header.append(alertBadge, routeBadge, tempChip, headerNote);

    // Cockpit assimétrico: root.children[1], mantendo children[0] com applyObsidianPanelStyle
    const cockpit = el('div', 'hw-cockpit');

    // Bloco Hero à esquerda: mostrador radial duplo SVG
    const heroCard = el('section', 'hw-hero');
    applyObsidianPanelStyle(heroCard, { radius: '16px' });

    const rOuter = 70;
    const rInner = 52;
    const cOuter = 2 * Math.PI * rOuter;
    const cInner = 2 * Math.PI * rInner;

    const dialSvg = svgEl('svg', { viewBox: '0 0 180 180', class: 'hw-dial-svg', 'aria-hidden': 'true' });
    const ticksGroup = svgEl('g', { class: 'hw-dial-ticks' });
    for (let i = 0; i < 24; i += 1) {
      const ang = (i / 24) * Math.PI * 2 - Math.PI / 2;
      const innerR = i % 6 === 0 ? 79 : 81.5;
      const outerR = 85;
      const line = svgEl('line', {
        x1: (90 + Math.cos(ang) * innerR).toFixed(1),
        y1: (90 + Math.sin(ang) * innerR).toFixed(1),
        x2: (90 + Math.cos(ang) * outerR).toFixed(1),
        y2: (90 + Math.sin(ang) * outerR).toFixed(1),
        stroke: i % 6 === 0 ? 'rgba(191, 199, 206, 0.36)' : 'rgba(191, 199, 206, 0.14)',
        'stroke-width': i % 6 === 0 ? '1.4' : '1',
      });
      ticksGroup.append(line);
    }

    const cpuTrack = svgEl('circle', {
      cx: '90', cy: '90', r: String(rOuter),
      fill: 'none', stroke: 'rgba(191, 199, 206, 0.12)', 'stroke-width': '7',
    });
    const cpuArc = svgEl('circle', {
      cx: '90', cy: '90', r: String(rOuter),
      fill: 'none', stroke: prof0.primaryHex || '#D92332', 'stroke-width': '7',
      'stroke-linecap': 'round',
      'stroke-dasharray': cOuter.toFixed(2),
      'stroke-dashoffset': cOuter.toFixed(2),
      transform: 'rotate(-90 90 90)',
      class: 'hw-dial-arc-cpu',
    });

    const ramTrack = svgEl('circle', {
      cx: '90', cy: '90', r: String(rInner),
      fill: 'none', stroke: 'rgba(191, 199, 206, 0.08)', 'stroke-width': '5',
    });
    const ramArc = svgEl('circle', {
      cx: '90', cy: '90', r: String(rInner),
      fill: 'none', stroke: '#BFC7CE', 'stroke-width': '5',
      'stroke-linecap': 'round',
      'stroke-dasharray': cInner.toFixed(2),
      'stroke-dashoffset': cInner.toFixed(2),
      transform: 'rotate(-90 90 90)',
      class: 'hw-dial-arc-ram',
    });

    dialSvg.append(ticksGroup, cpuTrack, cpuArc, ramTrack, ramArc);

    const dialWrap = el('div', 'hw-dial-wrap');
    const dialCenter = el('div', 'hw-dial-center');
    const heroCpuVal = el('strong', 'hw-dial-val', '--');
    const heroCpuLbl = el('span', 'hw-dial-lbl', 'CPU');
    const heroRamVal = el('span', 'hw-dial-sub', 'RAM --');
    dialCenter.append(heroCpuLbl, heroCpuVal, heroRamVal);
    dialWrap.append(dialSvg, dialCenter);

    const heroMeta = el('div', 'hw-hero-foot');
    heroMeta.append(el('span', 'hw-hero-legend hw-legend-cpu', 'Anel externo · CPU'), el('span', 'hw-hero-legend hw-legend-ram', 'Anel interno · RAM'));
    heroCard.append(dialWrap, heroMeta);

    // Coluna à direita: 3 faixas limpas (CPU, RAM, Disco) com barras segmentadas + sparkline suave ao fundo
    const stripsCol = el('div', 'hw-strips');
    const specs = [
      { key: 'cpu', label: 'Processamento CPU', unit: '%', warn: 90 },
      { key: 'ram', label: 'Memória RAM', unit: '%', warn: 92 },
      { key: 'disk', label: 'Armazenamento Disco', unit: '%', warn: 95 },
    ];

    const history = { cpu: [], ram: [], disk: [] };
    const strips = {};
    const SEGMENTS = 16;

    for (const sp of specs) {
      const card = el('article', 'hw-strip');
      const canvas = document.createElement('canvas');
      canvas.className = 'hw-spark-bg';
      canvas.width = 340;
      canvas.height = 44;

      const top = el('div', 'hw-strip-top');
      const title = el('span', 'eyebrow', sp.label);
      const valEl = el('strong', 'hw-val', '--');
      top.append(title, valEl);

      const segBar = el('div', 'hw-seg-bar');
      const segs = [];
      for (let s = 0; s < SEGMENTS; s += 1) {
        const seg = el('span', 'hw-seg');
        segBar.append(seg);
        segs.push(seg);
      }

      const sub = el('div', 'hw-sub', `Limiar crítico: ${sp.warn}${sp.unit}`);
      card.append(canvas, top, segBar, sub);
      stripsCol.append(card);
      strips[sp.key] = { card, valEl, canvas, segs, spec: sp };
    }

    cockpit.append(heroCard, stripsCol);

    // Rodapé integrado: Pílula Mobile de 1 linha (expande mini-cartões somente em 1Hz ativo)
    const mobileCard = el('section', 'hw-mobile-pill is-idle');
    const mobileTop = el('div', 'hw-mobile-head');
    const mobileTitle = el('span', 'eyebrow', 'TELEMETRIA MOBILE · 1HZ ON-DEMAND');
    const mobileSubStatus = el('span', 'hw-mobile-status', 'aguardando stream 1Hz');
    mobileTop.append(mobileTitle, mobileSubStatus);

    const mobileMetrics = el('div', 'hw-mobile-metrics');
    mobileMetrics.hidden = true;
    const mobBattery = el('strong', 'hw-val', '--');
    const mobRam = el('strong', 'hw-val', '--');
    const mobNet = el('strong', 'hw-val', '--');
    for (const [lbl, valNode] of [
      ['Bateria', mobBattery],
      ['RAM Mobile', mobRam],
      ['Rede / Link', mobNet],
    ]) {
      const box = el('div', 'hw-mobile-chip');
      box.append(el('span', 'eyebrow', lbl), valNode);
      mobileMetrics.append(box);
    }
    mobileCard.append(mobileTop, mobileMetrics);

    root.append(header, cockpit, mobileCard);
    container.replaceChildren(root);

    const swapAnim = createTelemetrySwapAnimator();
    const subscriptionId = `desk-hw-${Date.now().toString(36)}`;
    let subscribed = true;
    let lastStatus = null;

    ctx?.subscribeTelemetry?.({
      action: 'subscribe',
      subscriptionId,
      intervalMs: 1000,
      reason: 'tab_open',
    });

    const onWindowUnsubscribe = () => {
      if (!subscribed) return;
      subscribed = false;
      ctx?.unsubscribeTelemetry?.({
        action: 'unsubscribe',
        subscriptionId,
        reason: 'tab_close',
      });
    };
    if (typeof window !== 'undefined' && window.addEventListener) {
      window.addEventListener('pagehide', onWindowUnsubscribe);
    }

    let resizeObserver = null;
    if (typeof ResizeObserver === 'function') {
      resizeObserver = new ResizeObserver(() => {
        if (lastStatus) pushSample(lastStatus, { skipHistory: true });
      });
      resizeObserver.observe(stripsCol);
    }

    const pushSample = (status, { skipHistory = false } = {}) => {
      if (!status || typeof status !== 'object') return;
      lastStatus = status;
      const prof = resolveActiveProfile(ctx?.getActiveProfile?.() || 'ultron');
      const rawRoute = String(status.execution_route || status.last_route || ctx?.getExecutionRoute?.() || 'fast_path').toLowerCase();
      const routeText = rawRoute.includes('cloud') ? prof.cloudFailoverLabel : prof.fastPathLabel;
      swapAnim.setValue('route', routeBadge, routeText, { mode: 'glitch', durationMs: 160 });

      const numOrNull = v => (v !== null && v !== undefined && v !== '' && Number.isFinite(Number(v)) ? Number(v) : null);
      const cpu = numOrNull(status.cpu_percent);
      const ram = numOrNull(status.ram_percent);
      const disk = numOrNull(status.disk_percent);
      const temp = numOrNull(status.cpu_temp_celsius) ?? numOrNull(status.gpu_temp_celsius);

      let coreColor = prof.primaryHex || '#D92332';
      try {
        const cssCore = getComputedStyle(document.documentElement).getPropertyValue('--core').trim();
        if (cssCore) coreColor = cssCore;
      } catch {}

      cpuArc.setAttribute('stroke', coreColor);

      const cpuRatio = cpu !== null ? Math.max(0, Math.min(1, cpu / 100)) : 0;
      const ramRatio = ram !== null ? Math.max(0, Math.min(1, ram / 100)) : 0;
      cpuArc.setAttribute('stroke-dashoffset', (cOuter * (1 - cpuRatio)).toFixed(2));
      ramArc.setAttribute('stroke-dashoffset', (cInner * (1 - ramRatio)).toFixed(2));
      heroCpuVal.textContent = cpu !== null ? `${Math.round(cpu)}%` : '--';
      heroRamVal.textContent = ram !== null ? `RAM ${Math.round(ram)}%` : 'RAM --';

      let critical = false;
      for (const [key, num] of [['cpu', cpu], ['ram', ram], ['disk', disk]]) {
        const entry = strips[key];
        if (num !== null) {
          if (!skipHistory) {
            history[key].push(num);
            if (history[key].length > 48) history[key].shift();
          }
          swapAnim.setValue(key, entry.valEl, `${Math.round(num)}${entry.spec.unit}`, { mode: 'decrypt', durationMs: 180 });
          const isAlert = num >= entry.spec.warn;
          if (isAlert) critical = true;
          entry.card.dataset.alert = isAlert ? 'on' : 'off';
          const litCount = Math.round((Math.max(0, Math.min(100, num)) / 100) * entry.segs.length);
          for (let s = 0; s < entry.segs.length; s += 1) {
            entry.segs[s].classList?.toggle?.('is-on', s < litCount);
          }
        } else {
          swapAnim.setValue(key, entry.valEl, '--', { mode: 'decrypt', durationMs: 120 });
          for (const seg of entry.segs) seg.classList?.remove?.('is-on');
        }
        drawStripSparkline(
          entry.canvas,
          history[key],
          entry.card.dataset.alert === 'on' ? '#D92332' : coreColor,
        );
      }

      if (temp !== null) {
        tempChip.textContent = `Temp: ${Math.round(temp)}°C`;
        tempChip.dataset.alert = temp >= 85 ? 'on' : 'off';
        if (temp >= 85) critical = true;
      } else {
        tempChip.textContent = 'Temp: sensor indisponível';
        tempChip.dataset.alert = 'off';
      }

      const mob = status.mobile_telemetry || ctx?.getMobileTelemetry?.() || null;
      if (mob && typeof mob === 'object') {
        mobileCard.classList.remove('is-idle');
        mobileMetrics.hidden = false;
        const batTxt = Number.isFinite(Number(mob.batteryLevel))
          ? `${Math.round(mob.batteryLevel)}%${mob.isCharging ? ' (AC)' : ''}`
          : '--';
        const ramTxt = Number.isFinite(Number(mob.ramUsedMb)) && Number.isFinite(Number(mob.ramTotalMb))
          ? `${Math.round(mob.ramUsedMb)}/${Math.round(mob.ramTotalMb)} MB`
          : '--';
        const netTxt = mob.networkType
          ? String(mob.networkType).toUpperCase()
          : (mob.wifiConnected ? 'WIFI' : (mob.cellularConnected ? 'CELLULAR' : 'OFFLINE'));
        swapAnim.setValue('mobBat', mobBattery, batTxt, { mode: 'decrypt', durationMs: 180 });
        swapAnim.setValue('mobRam', mobRam, ramTxt, { mode: 'decrypt', durationMs: 180 });
        swapAnim.setValue('mobNet', mobNet, netTxt, { mode: 'glitch', durationMs: 140 });
        mobileSubStatus.textContent = mob.discreetMode ? '1Hz ativo · modo discreto' : '1Hz stream ativo';
      } else {
        mobileCard.classList.add('is-idle');
        mobileMetrics.hidden = true;
        mobileSubStatus.textContent = 'aguardando stream 1Hz';
      }

      alertBadge.textContent = critical ? 'ALERTA CRÍTICO' : 'ESTÁVEL';
      alertBadge.dataset.alert = critical ? 'on' : 'off';
      ctx?.onHardwareAlert?.(critical);
    };

    this._api = {
      pushSample,
      destroy() {
        resizeObserver?.disconnect?.();
        swapAnim.cancelAll();
        onWindowUnsubscribe();
        if (typeof window !== 'undefined' && window.removeEventListener) {
          window.removeEventListener('pagehide', onWindowUnsubscribe);
        }
      },
    };
    if (ctx?.getStatus) {
      pushSample(ctx.getStatus());
    }
  },

  update(status) {
    this._api?.pushSample(status);
  },

  handleVoiceCommand() {
    return false;
  },

  unmount() {
    this._api?.destroy();
    this._api = null;
  },
};
