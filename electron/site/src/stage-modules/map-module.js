// Módulo IStageModule: Mapa Vetorial Dark Matter Offline em Canvas2D + Rotas.
import { applyObsidianPanelStyle } from './text-effects.js';

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = String(text);
  return node;
}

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

export const mapModule = {
  id: 'map',
  kind: 'map',
  title: 'Mapa Tático',
  icon: '⌖',

  mount(container, ctx) {
    const wrap = el('div', 'stage-mod stage-mod-map');
    const bar = el('div', 'stage-mod-bar');
    applyObsidianPanelStyle(bar, { radius: '10px' });
    bar.style.padding = '8px 10px';
    const destInput = el('input', 'stage-mod-input');
    destInput.type = 'text';
    destInput.placeholder = 'Traçar rota para… (ex: Rio de Janeiro, Brasília, Tóquio)';
    destInput.setAttribute('aria-label', 'Destino no mapa');

    const routeBtn = el('button', 'ghost tiny', 'traçar rota');
    routeBtn.type = 'button';
    const zoomInBtn = el('button', 'ghost tiny', '+');
    zoomInBtn.type = 'button';
    zoomInBtn.title = 'Aproximar';
    const zoomOutBtn = el('button', 'ghost tiny', '−');
    zoomOutBtn.type = 'button';
    zoomOutBtn.title = 'Afastar';
    const extBtn = el('button', 'ghost tiny', 'abrir rota externa');
    extBtn.type = 'button';
    extBtn.hidden = true;

    bar.append(destInput, routeBtn, zoomInBtn, zoomOutBtn, extBtn);

    const canvas = document.createElement('canvas');
    canvas.className = 'stage-mod-canvas';
    const infoBar = el('div', 'stage-mod-detail', 'Origem: São Paulo · Use scroll para zoom ou digite um destino.');

    wrap.append(bar, canvas, infoBar);
    container.replaceChildren(wrap);

    const c = canvas.getContext('2d');
    let centerLat = -23.5505;
    let centerLon = -46.6333;
    let zoomLevel = 4.2;
    let origin = WAYPOINTS[0];
    let destination = null;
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

    function setRoute(query) {
      const q = String(query || '')
        .trim()
        .toLowerCase()
        .normalize('NFD')
        .replace(/[\u0300-\u036f]/g, '');
      if (!q) return false;
      const found = WAYPOINTS.find(wp =>
        wp.name.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').includes(q),
      );
      if (!found) {
        infoBar.textContent = `Destino "${query}" fora dos pontos locais. Use "abrir rota externa" se desejar.`;
        destination = null;
        extBtn.hidden = false;
        extBtn.dataset.query = query;
        return false;
      }
      destination = found;
      centerLat = (origin.lat + found.lat) / 2;
      centerLon = (origin.lon + found.lon) / 2;
      const distKm = haversineKm(origin, found);
      zoomLevel = distKm > 3000 ? 1.4 : distKm > 700 ? 3.2 : 4.6;
      infoBar.textContent = `Rota: ${origin.name} → ${found.name} (${distKm.toLocaleString('pt-BR')} km estimados em linha geodésica)`;
      extBtn.hidden = false;
      extBtn.dataset.query = found.name;
      return true;
    }

    function draw(now) {
      if (!alive) return;
      const rect = canvas.getBoundingClientRect();
      const width = Math.max(240, rect.width || 600);
      const height = Math.max(180, rect.height || 360);
      const dpr = Math.min(2, window.devicePixelRatio || 1);
      if (canvas.width !== Math.round(width * dpr) || canvas.height !== Math.round(height * dpr)) {
        canvas.width = Math.round(width * dpr);
        canvas.height = Math.round(height * dpr);
      }

      const coreColor = getComputedStyle(document.documentElement).getPropertyValue('--core').trim() || '#D92332';

      c.setTransform(1, 0, 0, 1, 0, 0);
      c.fillStyle = '#0c0f14';
      c.fillRect(0, 0, canvas.width, canvas.height);
      c.scale(dpr, dpr);

      // Grade lat/lon Dark Matter
      c.strokeStyle = 'rgba(191, 199, 206, 0.08)';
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

      // Eixo principal da rede vetorial entre hubs
      c.strokeStyle = 'rgba(255, 255, 255, 0.10)';
      c.lineWidth = 1;
      c.beginPath();
      for (let i = 1; i < WAYPOINTS.length; i += 1) {
        const a = project(origin.lat, origin.lon, width, height);
        const b = project(WAYPOINTS[i].lat, WAYPOINTS[i].lon, width, height);
        c.moveTo(a.x, a.y);
        c.lineTo(b.x, b.y);
      }
      c.stroke();

      // Rota ativa animada
      if (destination) {
        const a = project(origin.lat, origin.lon, width, height);
        const b = project(destination.lat, destination.lon, width, height);
        c.strokeStyle = coreColor;
        c.lineWidth = 2.4;
        c.setLineDash([8, 6]);
        c.lineDashOffset = -(now / 35);
        c.beginPath();
        c.moveTo(a.x, a.y);
        c.lineTo(b.x, b.y);
        c.stroke();
        c.setLineDash([]);
      }

      // Marcadores
      for (const wp of WAYPOINTS) {
        const p = project(wp.lat, wp.lon, width, height);
        if (p.x < -30 || p.x > width + 30 || p.y < -30 || p.y > height + 30) continue;
        const active = wp === origin || wp === destination;
        c.fillStyle = active ? coreColor : '#94a3b8';
        c.beginPath();
        c.arc(p.x, p.y, active ? 6 : 4, 0, Math.PI * 2);
        c.fill();
        if (active) {
          c.strokeStyle = '#ffffff';
          c.lineWidth = 1.5;
          c.stroke();
        }
        c.font = '11px "Segoe UI", sans-serif';
        c.fillStyle = active ? '#ffffff' : '#cbd5e1';
        c.textAlign = 'left';
        c.fillText(wp.name, p.x + 9, p.y + 4);
      }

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
    extBtn.addEventListener('click', () => {
      const q = encodeURIComponent(extBtn.dataset.query || destInput.value || 'São Paulo');
      ctx?.openExternal?.(`https://www.openstreetmap.org/search?query=${q}`);
    });

    raf = requestAnimationFrame(draw);

    this._api = {
      zoomIn: () => { zoomLevel = Math.min(8, zoomLevel + 0.7); },
      zoomOut: () => { zoomLevel = Math.max(0.5, zoomLevel - 0.7); },
      setRoute,
      destroy() {
        alive = false;
        cancelAnimationFrame(raf);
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
