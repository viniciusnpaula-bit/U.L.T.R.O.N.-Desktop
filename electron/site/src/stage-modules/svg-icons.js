// Fábrica de ícones SVG inline monocromáticos (100% DOM API segura, sem innerHTML / CSP-safe).
const SVG_NS = 'http://www.w3.org/2000/svg';

const ICON_SPECS = Object.freeze({
  prev: {
    paths: ['M19 20 9 12l10-8v16Z', 'M5 19V5'],
  },
  play: {
    paths: ['m6 4 14 8-14 8V4Z'],
  },
  pause: {
    paths: ['M7 5h3.5v14H7Z', 'M13.5 5H17v14h-3.5Z'],
  },
  next: {
    paths: ['m5 4 10 8-10 8V4Z', 'M19 5v14'],
  },
  volDown: {
    paths: ['M11 5 6 9H2v6h4l5 4V5Z', 'M15.5 8.5a5 5 0 0 1 0 7'],
  },
  volUp: {
    paths: ['M11 5 6 9H2v6h4l5 4V5Z', 'M15.5 8.5a5 5 0 0 1 0 7', 'M19 5a9 9 0 0 1 0 14'],
  },
  mute: {
    paths: ['M11 5 6 9H2v6h4l5 4V5Z', 'm22 9-6 6', 'm16 9 6 6'],
  },
  music: {
    paths: ['M9 18V5l12-2v13'],
    circles: [
      { cx: '6', cy: '18', r: '3' },
      { cx: '18', cy: '16', r: '3' },
    ],
  },
  plus: {
    paths: ['M12 5v14', 'M5 12h14'],
  },
  eye: {
    paths: ['M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6-10-6-10-6Z'],
    circles: [{ cx: '12', cy: '12', r: '2.5' }],
  },
  edit: {
    paths: ['M12 20h9', 'M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z'],
  },
  send: {
    paths: ['m22 2-7 20-4-9-9-4Z', 'M22 2 11 13'],
  },
  refresh: {
    paths: ['M21 12a9 9 0 1 1-2.64-6.36', 'M21 3v6h-6'],
  },
  zoomIn: {
    circles: [{ cx: '11', cy: '11', r: '7' }],
    paths: ['m21 21-4.35-4.35', 'M11 8v6', 'M8 11h6'],
  },
  zoomOut: {
    circles: [{ cx: '11', cy: '11', r: '7' }],
    paths: ['m21 21-4.35-4.35', 'M8 11h6'],
  },
  route: {
    circles: [
      { cx: '6', cy: '19', r: '2.5' },
      { cx: '18', cy: '5', r: '2.5' },
    ],
    paths: ['M8.5 19H15a3 3 0 0 0 0-6H9a3 3 0 0 1 0-6h6.5'],
  },
  external: {
    paths: ['M15 3h6v6', 'M10 14 21 3', 'M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6'],
  },
  reset: {
    circles: [{ cx: '12', cy: '12', r: '3' }],
    paths: ['M12 2v4', 'M12 18v4', 'M2 12h4', 'M18 12h4'],
  },
  calendar: {
    paths: ['M3 6h18v15H3Z', 'M16 2v4', 'M8 2v4', 'M3 10h18'],
  },
  clock: {
    circles: [{ cx: '12', cy: '12', r: '9' }],
    paths: ['M12 7v5l3 2'],
  },
  mic: {
    paths: ['M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z', 'M19 10v2a7 7 0 0 1-14 0v-2', 'M12 19v3'],
  },
  keyboard: {
    paths: ['M3 6h18v12H3Z', 'M7 10h.01', 'M11 10h.01', 'M15 10h.01', 'M7 14h10'],
  },
  close: {
    paths: ['M18 6 6 18', 'M6 6l12 12'],
  },
  sliders: {
    paths: ['M4 21v-7', 'M4 10V3', 'M12 21v-9', 'M12 8V3', 'M20 21v-5', 'M20 12V3', 'M1 14h6', 'M9 8h6', 'M17 16h6'],
  },
  lyrics: {
    paths: ['M4 6h16', 'M4 12h12', 'M4 18h9', 'M19 13v6', 'M19 13l3-1'],
    circles: [{ cx: '17', cy: '19', r: '2' }],
  },
  chat: {
    paths: ['M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2Z'],
  },
  micOff: {
    paths: ['M2 2l20 20', 'M18.89 13.23A7.12 7.12 0 0 0 19 12v-2', 'M5 10v2a7 7 0 0 0 12 5', 'M15 9.34V5a3 3 0 0 0-5.68-1.33', 'M9 9v3a3 3 0 0 0 5.12 2.12', 'M12 19v3'],
  },
  volume: {
    paths: ['M11 5 6 9H2v6h4l5 4V5Z', 'M15.5 8.5a5 5 0 0 1 0 7'],
  },
  power: {
    paths: ['M12 2v10', 'M18.4 6.6a9 9 0 1 1-12.77.04'],
  },
  sun: {
    circles: [{ cx: '12', cy: '12', r: '4' }],
    paths: ['M12 2v2', 'M12 20v2', 'm4.93 4.93 1.41 1.41', 'm17.66 17.66 1.41 1.41', 'M2 12h2', 'M20 12h2', 'm6.34 17.66-1.41 1.41', 'm19.07 4.93-1.41 1.41'],
  },
  folder: {
    paths: ['M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z'],
  },
  smartphone: {
    paths: ['M7 2h10v20H7Z', 'M11 18h2'],
  },
  sparkles: {
    paths: ['M12 3l1.8 4.2L18 9l-4.2 1.8L12 15l-1.8-4.2L6 9l4.2-1.8Z', 'M19 15l.9 2.1L22 18l-2.1.9L19 21l-.9-2.1L16 18l2.1-.9Z'],
  },
  bell: {
    paths: ['M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9', 'M13.73 21a2 2 0 0 1-3.46 0'],
  },
  wifiOff: {
    paths: ['M2 2l20 20', 'M8.5 16.5a5 5 0 0 1 7 0', 'M5 13a10 10 0 0 1 5.17-2.69', 'M19 13a10 10 0 0 0-2.09-1.64', 'M12 20h.01'],
  },
  download: {
    paths: ['M12 3v12', 'm7 10 5 5 5-5', 'M4 19h16'],
  },
});

function svgEl(tag) {
  return typeof document.createElementNS === 'function'
    ? document.createElementNS(SVG_NS, tag)
    : document.createElement(tag);
}

function appendSvgChild(parent, child) {
  if (typeof parent.appendChild === 'function') parent.appendChild(child);
  else parent.append?.(child);
}

export function createSvgIcon(name, { size = 16, className = 'ui-svg-icon' } = {}) {
  const spec = ICON_SPECS[name] || ICON_SPECS.music;
  const svg = svgEl('svg');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('width', String(size));
  svg.setAttribute('height', String(size));
  svg.setAttribute('fill', 'none');
  svg.setAttribute('stroke', 'currentColor');
  svg.setAttribute('stroke-width', '1.5');
  svg.setAttribute('stroke-linecap', 'round');
  svg.setAttribute('stroke-linejoin', 'round');
  svg.setAttribute('aria-hidden', 'true');
  if (className) svg.setAttribute('class', className);

  for (const d of spec.paths || []) {
    const path = svgEl('path');
    path.setAttribute('d', d);
    appendSvgChild(svg, path);
  }
  for (const c of spec.circles || []) {
    const circle = svgEl('circle');
    circle.setAttribute('cx', c.cx);
    circle.setAttribute('cy', c.cy);
    circle.setAttribute('r', c.r);
    appendSvgChild(svg, circle);
  }
  return svg;
}
