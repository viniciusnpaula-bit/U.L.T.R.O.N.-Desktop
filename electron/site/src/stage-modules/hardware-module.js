// Módulo IStageModule: Monitoramento de Hardware + Telemetria Mobile 1Hz Sob Demanda + Rota Fast-Path/Cloud.
import { resolveActiveProfile } from './profile-adapter.js';
import {
  applyObsidianPanelStyle,
  createTelemetrySwapAnimator,
} from './text-effects.js';

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = String(text);
  return node;
}

function drawSparkline(canvas, history, color, warnLimit) {
  const ctx = canvas.getContext?.('2d');
  if (!ctx) return;
  const w = canvas.width;
  const h = canvas.height;
  ctx.clearRect(0, 0, w, h);

  // Linha de limiar crítico
  if (Number.isFinite(warnLimit)) {
    const wy = h - (warnLimit / 100) * (h - 8) - 4;
    ctx.strokeStyle = 'rgba(217, 35, 50, 0.35)';
    ctx.setLineDash([4, 4]);
    ctx.beginPath();
    ctx.moveTo(0, wy);
    ctx.lineTo(w, wy);
    ctx.stroke();
    ctx.setLineDash([]);
  }

  if (!history.length) return;
  ctx.strokeStyle = color;
  ctx.lineWidth = 2;
  ctx.beginPath();
  const maxPts = Math.max(2, history.length);
  for (let i = 0; i < history.length; i += 1) {
    const x = (i / (maxPts - 1)) * (w - 4) + 2;
    const val = Math.max(0, Math.min(100, history[i]));
    const y = h - (val / 100) * (h - 8) - 4;
    if (i === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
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
    const header = el('div', 'stage-mod-bar');
    const alertBadge = el('span', 'hw-alert-badge', 'ESTÁVEL');
    const prof0 = resolveActiveProfile(ctx?.getActiveProfile?.() || 'ultron');
    const routeBadge = el('span', 'hw-alert-badge', prof0.fastPathLabel);
    applyObsidianPanelStyle(routeBadge, { radius: '999px' });
    routeBadge.style.padding = '3px 9px';
    routeBadge.style.fontSize = '10px';
    routeBadge.style.letterSpacing = '0.08em';

    const note = el('span', 'micro nano', 'Telemetria contínua IPC + stream Mobile 1Hz sob demanda');
    header.append(alertBadge, routeBadge, note);

    const grid = el('div', 'hw-grid');
    const specs = [
      { key: 'cpu', label: 'CPU', unit: '%', warn: 90 },
      { key: 'ram', label: 'Memória RAM', unit: '%', warn: 92 },
      { key: 'disk', label: 'Disco', unit: '%', warn: 95 },
      { key: 'temp', label: 'Temperatura CPU/GPU', unit: '°C', warn: 85 },
    ];

    const history = { cpu: [], ram: [], disk: [], temp: [] };
    const cards = {};
    for (const sp of specs) {
      const card = el('article', 'hw-card');
      applyObsidianPanelStyle(card, { radius: '12px' });
      const top = el('div', 'hw-card-top');
      const title = el('span', 'eyebrow', sp.label);
      const valEl = el('strong', 'hw-val', '--');
      top.append(title, valEl);
      const canvas = document.createElement('canvas');
      canvas.className = 'hw-spark';
      canvas.width = 280;
      canvas.height = 72;
      const sub = el('div', 'hw-sub', `Limiar de alerta: ${sp.warn}${sp.unit}`);
      card.append(top, canvas, sub);
      grid.append(card);
      cards[sp.key] = { card, valEl, canvas, sub, spec: sp };
    }

    // Painel de Telemetria Mobile (telemetry_subscribe 1Hz on-demand)
    const mobileCard = el('section', 'hw-card hw-mobile-panel');
    applyObsidianPanelStyle(mobileCard, { radius: '12px' });
    mobileCard.style.padding = '12px';
    const mobileTop = el('div', 'hw-card-top');
    const mobileTitle = el('span', 'eyebrow', 'TELEMETRIA MOBILE · 1HZ ON-DEMAND');
    const mobileSubStatus = el('span', 'micro nano', 'telemetry_subscribe: ativo');
    mobileTop.append(mobileTitle, mobileSubStatus);
    const mobileMetrics = el('div', 'stage-mod-metrics');
    const mobBattery = el('strong', 'hw-val', '--');
    const mobRam = el('strong', 'hw-val', '--');
    const mobNet = el('strong', 'hw-val', '--');
    for (const [lbl, valNode] of [
      ['Bateria', mobBattery],
      ['RAM Mobile', mobRam],
      ['Rede / Link', mobNet],
    ]) {
      const box = el('div', 'stage-mod-card');
      applyObsidianPanelStyle(box, { radius: '8px', background: 'rgba(7, 9, 13, 0.55)' });
      box.append(el('span', 'eyebrow', lbl), valNode);
      mobileMetrics.append(box);
    }
    mobileCard.append(mobileTop, mobileMetrics);

    root.append(header, grid, mobileCard);
    container.replaceChildren(root);

    const swapAnim = createTelemetrySwapAnimator();
    const subscriptionId = `desk-hw-${Date.now().toString(36)}`;
    let subscribed = true;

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

    const pushSample = status => {
      if (!status || typeof status !== 'object') return;
      const prof = resolveActiveProfile(ctx?.getActiveProfile?.() || 'ultron');
      const rawRoute = String(status.execution_route || status.last_route || ctx?.getExecutionRoute?.() || 'fast_path').toLowerCase();
      const routeText = rawRoute.includes('cloud') ? prof.cloudFailoverLabel : prof.fastPathLabel;
      swapAnim.setValue('route', routeBadge, routeText, { mode: 'glitch', durationMs: 160 });

      const cpu = Number.isFinite(Number(status.cpu_percent)) ? Number(status.cpu_percent) : null;
      const ram = Number.isFinite(Number(status.ram_percent)) ? Number(status.ram_percent) : null;
      const disk = Number.isFinite(Number(status.disk_percent)) ? Number(status.disk_percent) : null;
      const temp = Number.isFinite(Number(status.cpu_temp_celsius))
        ? Number(status.cpu_temp_celsius)
        : (Number.isFinite(Number(status.gpu_temp_celsius)) ? Number(status.gpu_temp_celsius) : null);

      let coreColor = prof.primaryHex || '#D92332';
      try {
        const cssCore = getComputedStyle(document.documentElement).getPropertyValue('--core').trim();
        if (cssCore) coreColor = cssCore;
      } catch {}
      let critical = false;

      for (const [key, num] of [['cpu', cpu], ['ram', ram], ['disk', disk], ['temp', temp]]) {
        const entry = cards[key];
        if (num !== null) {
          history[key].push(num);
          if (history[key].length > 60) history[key].shift();
          swapAnim.setValue(key, entry.valEl, `${Math.round(num)}${entry.spec.unit}`, { mode: 'decrypt', durationMs: 200 });
          const isAlert = num >= entry.spec.warn;
          if (isAlert) critical = true;
          entry.card.dataset.alert = isAlert ? 'on' : 'off';
        } else {
          swapAnim.setValue(key, entry.valEl, '--', { mode: 'decrypt', durationMs: 120 });
        }
        drawSparkline(
          entry.canvas,
          history[key],
          entry.card.dataset.alert === 'on' ? '#D92332' : coreColor,
          entry.spec.warn,
        );
      }

      const mob = status.mobile_telemetry || ctx?.getMobileTelemetry?.() || null;
      if (mob && typeof mob === 'object') {
        const batTxt = Number.isFinite(Number(mob.batteryLevel))
          ? `${Math.round(mob.batteryLevel)}%${mob.isCharging ? ' ⚡' : ''}`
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
        mobileSubStatus.textContent = 'aguardando stream 1Hz';
      }

      alertBadge.textContent = critical ? 'ALERTA CRÍTICO' : 'ESTÁVEL';
      alertBadge.dataset.alert = critical ? 'on' : 'off';
      ctx?.onHardwareAlert?.(critical);
    };

    this._api = {
      pushSample,
      destroy() {
        swapAnim.cancelAll();
        onWindowUnsubscribe();
        if (typeof window !== 'undefined' && window.removeEventListener) {
          window.removeEventListener('pagehide', onWindowUnsubscribe);
        }
      },
    };
    if (ctx?.getStatus) pushSample(ctx.getStatus());
  },

  update(status) {
    this._api?.pushSample?.(status);
  },

  handleVoiceCommand() {
    return false;
  },

  unmount() {
    this._api?.destroy?.();
    this._api = null;
  },
};
