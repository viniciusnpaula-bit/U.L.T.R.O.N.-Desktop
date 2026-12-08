// Módulo IStageModule: Mapa Vetorial Geodésico Polar (Arcos Bézier + Canvas HiDPI + HUD nos Cantos).
import { createSvgIcon } from './svg-icons.js';

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = String(text);
  return node;
}

// Silhueta vetorial simplificada do território brasileiro (lat, lon)
const BRASIL_POLY = [
  [5.27, -60.21], [4.42, -51.55], [1.95, -50.10], [-0.45, -48.50], [-2.52, -44.30],
  [-3.73, -38.52], [-5.79, -35.20], [-8.05, -34.88], [-12.97, -38.50], [-18.20, -39.65],
  [-22.90, -42.02], [-23.55, -45.40], [-25.52, -48.52], [-28.60, -48.85], [-33.75, -53.37],
  [-30.90, -55.55], [-27.60, -54.80], [-25.51, -54.58], [-22.55, -55.70], [-19.00, -57.65],
  [-16.25, -59.95], [-12.00, -61.80], [-9.95, -65.35], [-7.55, -73.80], [-4.25, -69.95],
  [-1.10, -69.85], [1.25, -66.85], [2.25, -63.90], [4.10, -64.70], [5.27, -60.21],
];

const WAYPOINTS = [
  { id: 'sp', name: 'São Paulo', lat: -23.5505, lon: -46.6333, tag: 'Hub Principal' },
  { id: 'rj', name: 'Rio de Janeiro', lat: -22.9068, lon: -43.1729, tag: 'Costa Sudeste' },
  { id: 'bsb', name: 'Brasília', lat: -15.7975, lon: -47.8919, tag: 'Capital' },
  { id: 'bh', name: 'Belo Horizonte', lat: -19.9167, lon: -43.9345, tag: 'Minas Gerais' },
  { id: 'cwb', name: 'Curitiba', lat: -25.4284, lon: -49.2733, tag: 'Sul' },
  { id: 'poa', name: 'Porto Alegre', lat: -30.0346, lon: -51.2177, tag: 'Extremo Sul' },
  { id: 'nyc', name: 'Nova York', lat: 40.7128, lon: -74.006, tag: 'América do Norte' },
  { id: 'ldn', name: 'Londres', lat: 51.5072, lon: -0.1276, tag: 'Europa' },
  { id: 'tyo', name: 'Tóquio', lat: 35.6762, lon: 139.6503, tag: 'Ásia' },
];

function haversineKm(a, b) {
  const toRad = d => (d * Math.PI) / 180;
  const R = 6371;
  const dLat = toRad(b.lat - a.lat);
  const dLon = toRad(b.lon - a.lon);
  const s =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(toRad(a.lat)) * Math.cos(toRad(b.lat)) * Math.sin(dLon / 2) ** 2;
  return Math.round(2 * R * Math.atan2(Math.sqrt(s), Math.sqrt(1 - s)));
}

function quadBezierPt(a, ctrl, b, t) {
  const u = 1 - t;
  return {
    x: u * u * a.x + 2 * u * t * ctrl.x + t * t * b.x,
    y: u * u * a.y + 2 * u * t * ctrl.y + t * t * b.y,
  };
}

function arcControlPoint(a, b) {
  const mx = (a.x + b.x) / 2;
  const my = (a.y + b.y) / 2;
  const dx = b.x - a.x;
  const dy = b.y - a.y;
  const len = Math.hypot(dx, dy) || 1;
  const lift = Math.min(72, len * 0.24);
  return {
    x: mx - (dy / len) * lift * 0.35,
    y: my - Math.abs(dx / len) * lift - lift * 0.2,
  };
}

export const mapModule = {
  id: 'map',
  kind: 'map',
  title: 'Mapa Tático',
  icon: '⌖',

  mount(container, ctx) {
    const wrap = el('div', 'stage-mod stage-mod-map');
    const canvas = document.createElement('canvas');
    canvas.className = 'map-canvas-full';

    // HUD Superior Esquerdo: busca discreta + coordenadas + distância ativa
    const hudTL = el('div', 'map-hud-tl');
    const searchRow = el('div', 'map-search-row');
    const destInput = el('input', 'map-hud-input');
    destInput.type = 'text';
    destInput.placeholder = 'Destino… (Rio, Brasília, Tóquio)';
    destInput.setAttribute('aria-label', 'Destino no mapa');

    const routeBtn = el('button', 'ghost tiny btn-icon map-route-btn');
    routeBtn.type = 'button';
    routeBtn.title = 'Traçar rota';
    routeBtn.append(createSvgIcon('route', { size: 13 }), el('span', '', 'rota'));

    const extBtn = el('button', 'ghost tiny btn-icon map-ext-btn');
    extBtn.type = 'button';
    extBtn.hidden = true;
    extBtn.title = 'Abrir rota externa';
    extBtn.append(createSvgIcon('external', { size: 13 }));

    searchRow.append(destInput, routeBtn, extBtn);
    const telemetryLine = el('div', 'map-coords-readout', 'HUB SÃO PAULO · -23.55°, -46.63° · Z4.2');
    hudTL.append(searchRow, telemetryLine);

    // HUD Inferior Direito: controles circulares +, − e reset
    const hudBR = el('div', 'map-hud-br');
    const zoomInBtn = el('button', 'ghost tiny map-circle-btn');
    zoomInBtn.type = 'button';
    zoomInBtn.title = 'Aproximar';
    zoomInBtn.setAttribute('aria-label', 'Aproximar mapa');
    zoomInBtn.append(createSvgIcon('zoomIn', { size: 14 }));

    const zoomOutBtn = el('button', 'ghost tiny map-circle-btn');
    zoomOutBtn.type = 'button';
    zoomOutBtn.title = 'Afastar';
    zoomOutBtn.setAttribute('aria-label', 'Afastar mapa');
    zoomOutBtn.append(createSvgIcon('zoomOut', { size: 14 }));

    const resetBtn = el('button', 'ghost tiny map-circle-btn');
    resetBtn.type = 'button';
    resetBtn.title = 'Centralizar em São Paulo';
    resetBtn.setAttribute('aria-label', 'Centralizar mapa');
    resetBtn.append(createSvgIcon('reset', { size: 14 }));

    hudBR.append(zoomInBtn, zoomOutBtn, resetBtn);

    wrap.append(canvas, hudTL, hudBR);
    container.replaceChildren(wrap);

    const c = canvas.getContext('2d');
    let centerLat = -21.5;
    let centerLon = -47.0;
    let zoomLevel = 4.2;
    let origin = WAYPOINTS[0];
    let destination = null;
    let activeDistKm = 0;
    let dragging = false;
    let lastPtr = { x: 0, y: 0 };
    let raf = 0;
    let alive = true;

    function project(lat, lon, width, height) {
      const scale = Math.pow(1.45, zoomLevel) * 8;
      return {
        x: width / 2 + (lon - centerLon) * scale,
        y: height / 2 - (lat - centerLat) * scale,
      };
    }

    function updateTelemetryLine() {
      const distTxt = destination ? ` · ${origin.name} → ${destination.name} (${activeDistKm} km)` : '';
      telemetryLine.textContent = `LAT ${centerLat.toFixed(2)}° · LON ${centerLon.toFixed(2)}° · Z${zoomLevel.toFixed(1)}${distTxt}`;
    }

    function resetView() {
      centerLat = -21.5;
      centerLon = -47.0;
      zoomLevel = 4.2;
      destination = null;
      activeDistKm = 0;
      extBtn.hidden = true;
      updateTelemetryLine();
    }

    function setRoute(query) {
      const clean = String(query || '').trim().toLowerCase();
      if (!clean) return false;
      const found = WAYPOINTS.find(w => w.name.toLowerCase().includes(clean) || w.id === clean);
      destination = found || { id: 'custom', name: query.trim(), lat: -15.79, lon: -47.89, tag: 'Destino' };
      centerLat = (origin.lat + destination.lat) / 2;
      centerLon = (origin.lon + destination.lon) / 2;
      activeDistKm = haversineKm(origin, destination);
      zoomLevel = activeDistKm > 2500 ? 1.5 : activeDistKm > 900 ? 3.2 : 4.5;
      extBtn.hidden = false;
      extBtn.dataset.query = destination.name;
      updateTelemetryLine();
      return true;
    }

    function resizeCanvas() {
      const rect = canvas.getBoundingClientRect();
      const width = Math.max(320, Math.round(rect.width || 720));
      const height = Math.max(240, Math.round(rect.height || 420));
      const dpr = Math.min(typeof window !== 'undefined' ? (window.devicePixelRatio || 1) : 1, 2);
      const tw = Math.round(width * dpr);
      const th = Math.round(height * dpr);
      if (canvas.width !== tw || canvas.height !== th) {
        canvas.width = tw;
        canvas.height = th;
      }
      return { width, height, dpr };
    }

    let resizeObserver = null;
    if (typeof ResizeObserver === 'function') {
      resizeObserver = new ResizeObserver(() => { resizeCanvas(); });
      resizeObserver.observe(wrap);
    }

    function draw(now = 0) {
      if (!alive) return;
      const { width, height, dpr } = resizeCanvas();

      const coreColor = getComputedStyle(document.documentElement).getPropertyValue('--core').trim() || '#D92332';

      c.setTransform(1, 0, 0, 1, 0, 0);
      c.fillStyle = '#090C11';
      c.fillRect(0, 0, canvas.width, canvas.height);
      c.scale(dpr, dpr);

      // 1. Grade geodésica cartesiana + anéis polares centrados no hub ativo
      c.strokeStyle = 'rgba(191, 199, 206, 0.05)';
      c.lineWidth = 1;
      c.beginPath();
      for (let lon = -180; lon <= 180; lon += 10) {
        const p = project(0, lon, width, height);
        c.moveTo(p.x, 0);
        c.lineTo(p.x, height);
      }
      for (let lat = -80; lat <= 80; lat += 10) {
        const p = project(lat, 0, width, height);
        c.moveTo(0, p.y);
        c.lineTo(width, p.y);
      }
      c.stroke();

      const hubP = project(origin.lat, origin.lon, width, height);
      c.strokeStyle = 'rgba(191, 199, 206, 0.06)';
      for (const radius of [70, 140, 230, 340]) {
        c.beginPath();
        c.arc(hubP.x, hubP.y, radius, 0, Math.PI * 2);
        c.stroke();
      }

      // 2. Silhueta dupla do território brasileiro
      c.beginPath();
      for (let i = 0; i < BRASIL_POLY.length; i += 1) {
        const pt = project(BRASIL_POLY[i][0], BRASIL_POLY[i][1], width, height);
        if (i === 0) c.moveTo(pt.x, pt.y);
        else c.lineTo(pt.x, pt.y);
      }
      c.closePath?.();
      c.fillStyle = 'rgba(37, 42, 48, 0.36)';
      c.fill?.();
      c.strokeStyle = 'rgba(191, 199, 206, 0.14)';
      c.lineWidth = 4;
      c.stroke();
      c.strokeStyle = 'rgba(191, 199, 206, 0.34)';
      c.lineWidth = 1.1;
      c.stroke();

      // 3. Arcos Bézier sutis entre hubs
      c.strokeStyle = 'rgba(191, 199, 206, 0.12)';
      c.lineWidth = 1;
      for (let i = 1; i < WAYPOINTS.length; i += 1) {
        const a = hubP;
        const b = project(WAYPOINTS[i].lat, WAYPOINTS[i].lon, width, height);
        const ctrl = arcControlPoint(a, b);
        c.beginPath();
        c.moveTo(a.x, a.y);
        c.quadraticCurveTo(ctrl.x, ctrl.y, b.x, b.y);
        c.stroke();
      }

      // 4. Rota Bézier ativa + sinal viajando pelo arco
      if (destination) {
        const b = project(destination.lat, destination.lon, width, height);
        const ctrl = arcControlPoint(hubP, b);
        c.strokeStyle = coreColor;
        c.lineWidth = 2.2;
        c.setLineDash([7, 5]);
        c.lineDashOffset = -(now / 36);
        c.beginPath();
        c.moveTo(hubP.x, hubP.y);
        c.quadraticCurveTo(ctrl.x, ctrl.y, b.x, b.y);
        c.stroke();
        c.setLineDash([]);

        const flowT = (now % 2400) / 2400;
        const pkt = quadBezierPt(hubP, ctrl, b, flowT);
        c.fillStyle = '#ffffff';
        c.beginPath();
        c.arc(pkt.x, pkt.y, 3.2, 0, Math.PI * 2);
        c.fill();
      }

      // 5. Marcadores + pulso concêntrico na cidade ativa
      for (const wp of WAYPOINTS) {
        const p = project(wp.lat, wp.lon, width, height);
        if (p.x < -30 || p.x > width + 30 || p.y < -30 || p.y > height + 30) continue;
        const active = wp === origin || wp === destination;
        if (active) {
          const pulse = ((now || 0) % 2200) / 2200;
          c.strokeStyle = coreColor;
          c.globalAlpha = Math.max(0, (1 - pulse) * 0.55);
          c.lineWidth = 1.4;
          c.beginPath();
          c.arc(p.x, p.y, 6 + pulse * 16, 0, Math.PI * 2);
          c.stroke();
          c.globalAlpha = 1;
        }
        c.fillStyle = active ? coreColor : '#94a3b8';
        c.beginPath();
        c.arc(p.x, p.y, active ? 5.5 : 3.5, 0, Math.PI * 2);
        c.fill();
        if (active) {
          c.strokeStyle = '#ffffff';
          c.lineWidth = 1.4;
          c.stroke();
        }
        c.font = '11px "Segoe UI", sans-serif';
        c.fillStyle = active ? '#eef2f6' : 'rgba(191, 199, 206, 0.72)';
        c.textAlign = 'left';
        c.fillText(wp.name, p.x + 9, p.y + 4);
      }

      updateTelemetryLine();
      raf = requestAnimationFrame(draw);
    }

    const onDown = ev => {
      dragging = true;
      lastPtr = { x: ev.clientX, y: ev.clientY };
      canvas.setPointerCapture?.(ev.pointerId);
    };
    const onMove = ev => {
      if (!dragging) return;
      const scale = Math.pow(1.45, zoomLevel) * 8;
      centerLon -= (ev.clientX - lastPtr.x) / scale;
      centerLat += (ev.clientY - lastPtr.y) / scale;
      lastPtr = { x: ev.clientX, y: ev.clientY };
    };
    const onUp = () => { dragging = false; };
    const onWheel = ev => {
      ev.preventDefault();
      zoomLevel = Math.max(0.5, Math.min(8, zoomLevel + (ev.deltaY < 0 ? 0.35 : -0.35)));
    };

    canvas.addEventListener('pointerdown', onDown);
    canvas.addEventListener('pointermove', onMove);
    canvas.addEventListener('pointerup', onUp);
    canvas.addEventListener('pointercancel', onUp);
    canvas.addEventListener('wheel', onWheel, { passive: false });

    routeBtn.addEventListener('click', () => setRoute(destInput.value));
    destInput.addEventListener('keydown', ev => {
      if (ev.key === 'Enter') { ev.preventDefault(); setRoute(destInput.value); }
    });
    zoomInBtn.addEventListener('click', () => { zoomLevel = Math.min(8, zoomLevel + 0.6); });
    zoomOutBtn.addEventListener('click', () => { zoomLevel = Math.max(0.5, zoomLevel - 0.6); });
    resetBtn.addEventListener('click', resetView);
    extBtn.addEventListener('click', () => {
      const q = encodeURIComponent(extBtn.dataset.query || destInput.value || 'São Paulo');
      ctx?.openExternal?.(`https://www.openstreetmap.org/search?query=${q}`);
    });

    raf = requestAnimationFrame(draw);

    this._api = {
      zoomIn: () => { zoomLevel = Math.min(8, zoomLevel + 0.7); },
      zoomOut: () => { zoomLevel = Math.max(0.5, zoomLevel - 0.7); },
      resetView,
      setRoute,
      destroy() {
        alive = false;
        if (raf) cancelAnimationFrame(raf);
        raf = 0;
        resizeObserver?.disconnect?.();
        canvas.removeEventListener('pointerdown', onDown);
        canvas.removeEventListener('pointermove', onMove);
        canvas.removeEventListener('pointerup', onUp);
        canvas.removeEventListener('pointercancel', onUp);
        canvas.removeEventListener('wheel', onWheel);
      },
    };
  },

  update(data) {
    if (data?.destination && this._api) {
      this._api.setRoute(data.destination);
    }
  },

  handleVoiceCommand(intent) {
    if (!this._api || !intent) return false;
    if (intent.action === 'zoom_in') { this._api.zoomIn(); return true; }
    if (intent.action === 'zoom_out') { this._api.zoomOut(); return true; }
    if (intent.action === 'route') return this._api.setRoute(intent.destination);
    return false;
  },

  unmount() {
    this._api?.destroy();
    this._api = null;
  },
};
