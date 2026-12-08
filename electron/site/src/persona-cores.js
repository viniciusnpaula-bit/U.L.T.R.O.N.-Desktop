// Núcleos 3D de IA (Marvel) em Canvas2D com projeção perspectiva e blending aditivo.
// Fiel às geometrias e animações de n_cleos_de_ia_marvel_3d.tsx, sem dependência
// externa (100% compatível com CSP script-src 'self' e uso offline no Electron).

export const PERSONA_CORES = Object.freeze({
  ultron: Object.freeze({
    id: 'ultron',
    displayName: 'U.L.T.R.O.N.',
    tagline: 'Protocolo de Evolução Autônoma • Matriz Agressiva',
    badge: 'AMEAÇA ATIVA',
    themeName: 'Vermelho Carmesim',
    accentColor: '#D92332',
    secondaryColor: '#FF4A57',
    coreInner: '#ffe5ea',
    coreMid: '#D92332',
    coreOuter: '#4D161F',
    vertexColor: '#ffd6de',
    rings: Object.freeze(['#D92332', '#ff1e42', '#FF4A57', '#4D161F']),
    axisColor: '#ff9eb0',
    accentDark: '#280B10',
    accentBorder: '#4D161F',
    highlightColor: '#FF4A57',
    defaultStyle: 'direto',
    promptDirective:
      'Identidade ativa: U.L.T.R.O.N. Tom confiante, tático, conciso e altamente competente.',
    geometry: 'icosahedron_geodesic_glitch',
  }),
  jarvis: Object.freeze({
    id: 'jarvis',
    displayName: 'J.A.R.V.I.S.',
    tagline: 'Just A Rather Very Intelligent System • Matriz Astrolábio HUD',
    badge: 'OPERACIONAL',
    themeName: 'Azul Cobalto',
    accentColor: '#3E8FBF',
    secondaryColor: '#6EC4F7',
    coreInner: '#e6f5ff',
    coreMid: '#3E8FBF',
    coreOuter: '#1E4B66',
    vertexColor: '#bfe6ff',
    rings: Object.freeze(['#3E8FBF', '#6EC4F7', '#1E4B66']),
    accentDark: '#0D202C',
    accentBorder: '#1E4B66',
    highlightColor: '#6EC4F7',
    defaultStyle: 'executivo',
    promptDirective:
      'Identidade ativa: J.A.R.V.I.S. Tom cortês, analítico, organizado e sutilmente espirituoso.',
    geometry: 'dodecahedron_gyroscopic_hud',
  }),
  visao: Object.freeze({
    id: 'visao',
    displayName: 'V.I.S.Ã.O.',
    tagline: 'Matriz Sintética • Cristal da Joia da Mente',
    badge: 'SINTETIZADO',
    accentColor: '#F5A623',
    secondaryColor: '#FFD466',
    coreInner: '#fffce8',
    coreMid: '#F5A623',
    coreOuter: '#61400E',
    vertexColor: '#ffecb3',
    rings: Object.freeze(['#F5A623', '#FFD466', '#9E6308']),
    accentDark: '#2E1E06',
    accentBorder: '#61400E',
    highlightColor: '#FFD466',
    defaultStyle: 'calmo',
    promptDirective:
      'Identidade ativa: VISÃO. Tom calmo, empático, lógico e equilibrado.',
    geometry: 'mind_stone_crystal_torusknot',
  }),
});

export function normalizePersonaId(raw) {
  const clean = String(raw || '')
    .trim()
    .toLowerCase()
    .replace(/ã/g, 'a')
    .replace(/\./g, '');
  if (clean === 'vision' || clean === 'visao') return 'visao';
  if (clean === 'jarvis' || clean === 'ultron') return clean;
  return 'ultron';
}

const THEME_TO_PERSONA = Object.freeze({
  ultron: 'ultron',
  jarvis: 'jarvis',
  amber: 'visao',
  visao: 'visao',
  vision: 'visao',
});

export function personaIdFromTheme(theme) {
  const key = String(theme || '').trim().toLowerCase().replace(/ã/g, 'a').replace(/\./g, '');
  return THEME_TO_PERSONA[key] || normalizePersonaId(key);
}

function clamp(v, min, max) {
  return Math.max(min, Math.min(max, v));
}

function hexToRgb(hex) {
  const clean = String(hex || '#ff3b5c').replace('#', '');
  const full =
    clean.length === 3
      ? clean.split('').map((c) => c + c).join('')
      : clean.padEnd(6, '0').slice(0, 6);
  const num = parseInt(full, 16);
  return { r: (num >> 16) & 255, g: (num >> 8) & 255, b: num & 255 };
}

function lerpRgb(a, b, t) {
  const k = clamp(t, 0, 1);
  return {
    r: Math.round(a.r + (b.r - a.r) * k),
    g: Math.round(a.g + (b.g - a.g) * k),
    b: Math.round(a.b + (b.b - a.b) * k),
  };
}

function rgba(rgb, alpha = 1) {
  return `rgba(${rgb.r}, ${rgb.g}, ${rgb.b}, ${clamp(alpha, 0, 1).toFixed(4)})`;
}

const WHITE_RGB = { r: 255, g: 255, b: 255 };

// ── Matemática 3D (Euler XYZ do Three.js + Projeção Perspectiva fov=42, z=6.6) ──
function rotateXYZ(v, rx, ry, rz) {
  let x = v[0], y = v[1], z = v[2];
  if (rx) {
    const cx = Math.cos(rx), sx = Math.sin(rx);
    const ny = y * cx - z * sx;
    const nz = y * sx + z * cx;
    y = ny; z = nz;
  }
  if (ry) {
    const cy = Math.cos(ry), sy = Math.sin(ry);
    const nx = x * cy + z * sy;
    const nz = -x * sy + z * cy;
    x = nx; z = nz;
  }
  if (rz) {
    const cz = Math.cos(rz), sz = Math.sin(rz);
    const nx = x * cz - y * sz;
    const ny = x * sz + y * cz;
    x = nx; y = ny;
  }
  return [x, y, z];
}

function composeTransform(v, layers) {
  let cur = v;
  for (let i = 0; i < layers.length; i++) {
    const L = layers[i];
    if (L.scale) {
      cur = [cur[0] * L.scale[0], cur[1] * L.scale[1], cur[2] * L.scale[2]];
    } else if (L.scalar !== undefined) {
      cur = [cur[0] * L.scalar, cur[1] * L.scalar, cur[2] * L.scalar];
    }
    if (L.rx || L.ry || L.rz) cur = rotateXYZ(cur, L.rx || 0, L.ry || 0, L.rz || 0);
    if (L.tx || L.ty || L.tz) cur = [cur[0] + (L.tx || 0), cur[1] + (L.ty || 0), cur[2] + (L.tz || 0)];
  }
  return cur;
}

function project3D(v, cx, cy, focalPx, camZ = 6.6) {
  const denom = Math.max(0.45, camZ - v[2]);
  const factor = focalPx / denom;
  return { x: cx + v[0] * factor, y: cy - v[1] * factor, z: v[2], scale: factor };
}

function drawGlowSprite(ctx, x, y, radiusX, radiusY, innerRgb, midRgb, outerRgb, alpha) {
  if (
    !Number.isFinite(radiusX) ||
    !Number.isFinite(radiusY) ||
    !Number.isFinite(alpha) ||
    radiusX <= 0.5 ||
    radiusY <= 0.5 ||
    alpha <= 0.005
  ) {
    return;
  }
  ctx.save();
  ctx.translate(x, y);
  if (radiusY !== radiusX) ctx.scale(1, radiusY / radiusX);
  const grad = ctx.createRadialGradient(0, 0, 0, 0, 0, radiusX);
  const softCenter = lerpRgb(innerRgb, WHITE_RGB, 0.42);
  grad.addColorStop(0.0, rgba(softCenter, alpha * 0.66));
  grad.addColorStop(0.24, rgba(innerRgb, alpha * 0.48));
  grad.addColorStop(0.52, rgba(midRgb, alpha * 0.24));
  grad.addColorStop(0.80, rgba(outerRgb, alpha * 0.08));
  grad.addColorStop(1.0, rgba(outerRgb, 0));
  ctx.fillStyle = grad;
  ctx.beginPath();
  ctx.arc(0, 0, radiusX, 0, Math.PI * 2);
  ctx.fill();
  ctx.restore();
}

function drawVertexDot(ctx, x, y, radiusPx, rgb, alpha, depthFactor = 1) {
  const effAlpha = alpha * clamp(depthFactor, 0.22, 1.0);
  if (!Number.isFinite(radiusPx) || radiusPx <= 0.2 || effAlpha <= 0.01) return;
  const g = ctx.createRadialGradient(x, y, 0, x, y, radiusPx);
  g.addColorStop(0.0, rgba(lerpRgb(rgb, WHITE_RGB, 0.55), effAlpha * 0.72));
  g.addColorStop(0.42, rgba(rgb, effAlpha * 0.38));
  g.addColorStop(1.0, rgba(rgb, 0));
  ctx.fillStyle = g;
  ctx.beginPath();
  ctx.arc(x, y, radiusPx, 0, Math.PI * 2);
  ctx.fill();
}

function drawProjectedSegments(ctx, mesh, layers, cx, cy, focalPx, camZ, colorRgb, lineWidth, alpha) {
  if (alpha <= 0.005) return;
  const proj = new Array(mesh.vertices.length);
  for (let i = 0; i < mesh.vertices.length; i++) {
    proj[i] = project3D(composeTransform(mesh.vertices[i], layers), cx, cy, focalPx, camZ);
  }
  // Camada traseira (z < 0) atenuada + camada frontal nítida para leitura 3D confortável
  ctx.strokeStyle = rgba(colorRgb, alpha * 0.32);
  ctx.lineWidth = Math.max(0.45, lineWidth * 0.82);
  ctx.beginPath();
  for (let i = 0; i < mesh.edges.length; i++) {
    const [a, b] = mesh.edges[i];
    if ((proj[a].z + proj[b].z) * 0.5 < 0) {
      ctx.moveTo(proj[a].x, proj[a].y);
      ctx.lineTo(proj[b].x, proj[b].y);
    }
  }
  ctx.stroke();

  ctx.strokeStyle = rgba(colorRgb, alpha * 0.92);
  ctx.lineWidth = lineWidth;
  ctx.beginPath();
  for (let i = 0; i < mesh.edges.length; i++) {
    const [a, b] = mesh.edges[i];
    if ((proj[a].z + proj[b].z) * 0.5 >= 0) {
      ctx.moveTo(proj[a].x, proj[a].y);
      ctx.lineTo(proj[b].x, proj[b].y);
    }
  }
  ctx.stroke();
  return proj;
}

function drawEllipsePoints(radiusX, radiusY, start = 0, end = Math.PI * 2, segments = 64) {
  const pts = [];
  for (let i = 0; i <= segments; i++) {
    const a = start + ((end - start) * i) / segments;
    pts.push([Math.cos(a) * radiusX, Math.sin(a) * radiusY, 0]);
  }
  return pts;
}

function draw3DCurve(ctx, pts, layers, cx, cy, focalPx, camZ, colorRgb, lineWidth, alpha, closed = false) {
  if (alpha <= 0.005 || pts.length < 2) return;
  ctx.strokeStyle = rgba(colorRgb, alpha);
  ctx.lineWidth = lineWidth;
  ctx.beginPath();
  for (let i = 0; i < pts.length; i++) {
    const p = project3D(composeTransform(pts[i], layers), cx, cy, focalPx, camZ);
    if (i === 0) ctx.moveTo(p.x, p.y);
    else ctx.lineTo(p.x, p.y);
  }
  if (closed) ctx.closePath();
  ctx.stroke();
}

// ── Construtores de Malhas 3D ────────────────────────────────────────────────
function normV(x, y, z, radius = 1) {
  const d = Math.hypot(x, y, z) || 1;
  return [(x / d) * radius, (y / d) * radius, (z / d) * radius];
}

function buildIcosahedron(radius, subdivisions) {
  const t = (1 + Math.sqrt(5)) / 2;
  const verts = [
    [-1, t, 0], [1, t, 0], [-1, -t, 0], [1, -t, 0],
    [0, -1, t], [0, 1, t], [0, -1, -t], [0, 1, -t],
    [t, 0, -1], [t, 0, 1], [-t, 0, -1], [-t, 0, 1],
  ].map(([x, y, z]) => normV(x, y, z, radius));
  let faces = [
    [0, 11, 5], [0, 5, 1], [0, 1, 7], [0, 7, 10], [0, 10, 11],
    [1, 5, 9], [5, 11, 4], [11, 10, 2], [10, 7, 6], [7, 1, 8],
    [3, 9, 4], [3, 4, 2], [3, 2, 6], [3, 6, 8], [3, 8, 9],
    [4, 9, 5], [2, 4, 11], [6, 2, 10], [8, 6, 7], [9, 8, 1],
  ];
  for (let s = 0; s < subdivisions; s++) {
    const cache = new Map();
    const mid = (a, b) => {
      const k = a < b ? `${a}_${b}` : `${b}_${a}`;
      if (cache.has(k)) return cache.get(k);
      const va = verts[a], vb = verts[b];
      const idx = verts.length;
      verts.push(normV((va[0] + vb[0]) * 0.5, (va[1] + vb[1]) * 0.5, (va[2] + vb[2]) * 0.5, radius));
      cache.set(k, idx);
      return idx;
    };
    const next = [];
    for (const [f0, f1, f2] of faces) {
      const a = mid(f0, f1), b = mid(f1, f2), c = mid(f2, f0);
      next.push([f0, a, c], [f1, b, a], [f2, c, b], [a, b, c]);
    }
    faces = next;
  }
  const seen = new Set();
  const edges = [];
  for (const [f0, f1, f2] of faces) {
    for (const [a, b] of [[f0, f1], [f1, f2], [f2, f0]]) {
      const k = a < b ? `${a}_${b}` : `${b}_${a}`;
      if (!seen.has(k)) { seen.add(k); edges.push([a, b]); }
    }
  }
  return { vertices: verts, edges };
}

function buildDodecahedron(radius) {
  const phi = (1 + Math.sqrt(5)) / 2;
  const inv = 1 / phi;
  const verts = [];
  for (const x of [-1, 1])
    for (const y of [-1, 1])
      for (const z of [-1, 1]) verts.push(normV(x, y, z, radius));
  for (const y of [-inv, inv])
    for (const z of [-phi, phi]) verts.push(normV(0, y, z, radius));
  for (const x of [-inv, inv])
    for (const y of [-phi, phi]) verts.push(normV(x, y, 0, radius));
  for (const x of [-phi, phi])
    for (const z of [-inv, inv]) verts.push(normV(x, 0, z, radius));
  const edges = [];
  const thresh = (radius * 0.806) ** 2;
  for (let i = 0; i < verts.length; i++) {
    for (let j = i + 1; j < verts.length; j++) {
      const dx = verts[i][0] - verts[j][0];
      const dy = verts[i][1] - verts[j][1];
      const dz = verts[i][2] - verts[j][2];
      if (dx * dx + dy * dy + dz * dz < thresh) edges.push([i, j]);
    }
  }
  return { vertices: verts, edges };
}

function buildSphereWire(radius, rings = 8, segs = 14) {
  const vertices = [[0, radius, 0], [0, -radius, 0]];
  const edges = [];
  for (let r = 1; r < rings; r++) {
    const phi = (Math.PI * r) / rings;
    const sp = Math.sin(phi), cp = Math.cos(phi);
    const base = vertices.length;
    for (let s = 0; s < segs; s++) {
      const th = (s / segs) * Math.PI * 2;
      vertices.push([radius * sp * Math.cos(th), radius * cp, radius * sp * Math.sin(th)]);
      edges.push([base + s, base + ((s + 1) % segs)]);
      if (r === 1) edges.push([0, base + s]);
      else edges.push([base - segs + s, base + s]);
      if (r === rings - 1) edges.push([base + s, 1]);
    }
  }
  return { vertices, edges };
}

function buildOctahedronCrystal(radius, sx, sy, sz) {
  const raw = [[0, radius, 0], [0, -radius, 0], [radius, 0, 0], [-radius, 0, 0], [0, 0, radius], [0, 0, -radius]];
  const vertices = raw.map(([x, y, z]) => [x * sx, y * sy, z * sz]);
  const edges = [
    [0, 2], [0, 3], [0, 4], [0, 5],
    [1, 2], [1, 3], [1, 4], [1, 5],
    [2, 4], [4, 3], [3, 5], [5, 2],
  ];
  const faces = [
    [0, 2, 4], [0, 4, 3], [0, 3, 5], [0, 5, 2],
    [1, 4, 2], [1, 3, 4], [1, 5, 3], [1, 2, 5],
  ];
  return { vertices, edges, faces };
}

function buildTorusKnotWire(p = 2, q = 3, R = 1.48, tube = 0.22, tubularSegments = 72, radialSegments = 6) {
  const pos = (u) => {
    const cu = Math.cos(u), su = Math.sin(u);
    const quOverP = (q / p) * u;
    const cs = Math.cos(quOverP);
    return [R * (2 + cs) * 0.5 * cu, R * (2 + cs) * 0.5 * su, R * Math.sin(quOverP) * 0.5];
  };
  const vertices = [];
  const edges = [];
  for (let i = 0; i < tubularSegments; i++) {
    const u = (i / tubularSegments) * Math.PI * 2 * p;
    const p1 = pos(u);
    const p2 = pos(u + 0.01);
    const T = normV(p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2], 1);
    const N = normV(p1[0] + p2[0], p1[1] + p2[1], p1[2] + p2[2], 1);
    const B = normV(T[1] * N[2] - T[2] * N[1], T[2] * N[0] - T[0] * N[2], T[0] * N[1] - T[1] * N[0], 1);
    const N2 = [B[1] * T[2] - B[2] * T[1], B[2] * T[0] - B[0] * T[2], B[0] * T[1] - B[1] * T[0]];
    const base = i * radialSegments;
    for (let j = 0; j < radialSegments; j++) {
      const v = (j / radialSegments) * Math.PI * 2;
      const cv = -Math.cos(v), sv = Math.sin(v);
      vertices.push([
        p1[0] + tube * (cv * N2[0] + sv * B[0]),
        p1[1] + tube * (cv * N2[1] + sv * B[1]),
        p1[2] + tube * (cv * N2[2] + sv * B[2]),
      ]);
      const nextI = (i + 1) % tubularSegments;
      const nextJ = (j + 1) % radialSegments;
      edges.push([base + j, base + nextJ]);
      edges.push([base + j, nextI * radialSegments + j]);
    }
  }
  return { vertices, edges };
}

function buildHudGimbalGeometry(radius, segmentsCount, tickCount) {
  const arcGap = 0.22;
  const arcSpan = (Math.PI * 2) / segmentsCount - arcGap;
  const mainArcs = [];
  const outerArcs = [];
  for (let s = 0; s < segmentsCount; s++) {
    const start = s * ((Math.PI * 2) / segmentsCount);
    const end = start + arcSpan;
    mainArcs.push(drawEllipsePoints(radius, radius, start, end, 24));
    outerArcs.push(drawEllipsePoints(radius + 0.08, radius + 0.08, start + 0.06, end - 0.06, 18));
  }
  const ticksVerts = [];
  const ticksEdges = [];
  for (let i = 0; i < tickCount; i++) {
    const a = (i / tickCount) * Math.PI * 2;
    const major = i % 4 === 0;
    const rIn = radius - (major ? 0.13 : 0.06);
    const rOut = radius + (major ? 0.11 : 0.04);
    const idx = ticksVerts.length;
    ticksVerts.push([Math.cos(a) * rIn, Math.sin(a) * rIn, 0]);
    ticksVerts.push([Math.cos(a) * rOut, Math.sin(a) * rOut, 0]);
    ticksEdges.push([idx, idx + 1]);
  }
  return { mainArcs, outerArcs, ticks: { vertices: ticksVerts, edges: ticksEdges } };
}

// Malhas pré-computadas uma única vez
const ULTRON_CORE_PRISM = buildOctahedronCrystal(0.56, 0.86, 1.08, 0.86);
const ULTRON_INNER_CAGE = buildIcosahedron(0.94, 0);
const ULTRON_MAIN_MESH = buildIcosahedron(1.36, 1);
const ULTRON_APERTURE_ARCS = Array.from({ length: 6 }, (_, i) => {
  const step = (Math.PI * 2) / 6;
  const start = i * step + 0.11;
  const end = (i + 1) * step - 0.11;
  return drawEllipsePoints(0.74, 0.74, start, end, 14);
});
const ULTRON_COLLARS = [
  buildHudGimbalGeometry(1.60, 3, 36),
  buildHudGimbalGeometry(1.78, 4, 48),
];

const JARVIS_INNER_SPHERE = buildSphereWire(0.76, 8, 12);
const JARVIS_DODECA = buildDodecahedron(1.36);
const JARVIS_GIMBALS = [
  buildHudGimbalGeometry(1.92, 4, 48),
  buildHudGimbalGeometry(2.26, 3, 60),
  buildHudGimbalGeometry(2.58, 6, 72),
];
const JARVIS_POLAR_CIRCLES = [1.55, 2.05, 2.55, 3.05].map((r) => drawEllipsePoints(r, r, 0, Math.PI * 2, 64));
const JARVIS_POLAR_RADIALS = (() => {
  const vertices = [];
  const edges = [];
  for (let i = 0; i < 12; i++) {
    const a = (i / 12) * Math.PI * 2;
    vertices.push([Math.cos(a) * 1.45, Math.sin(a) * 1.45, 0], [Math.cos(a) * 3.05, Math.sin(a) * 3.05, 0]);
    edges.push([i * 2, i * 2 + 1]);
  }
  return { vertices, edges };
})();
const buildDataBandPoints = (count, radius, ySpread) =>
  Array.from({ length: count }, (_, i) => {
    const a = (i / count) * Math.PI * 2;
    return [Math.cos(a) * radius, ((i % 3) - 1) * ySpread, Math.sin(a) * radius];
  });
const JARVIS_BAND_1 = buildDataBandPoints(36, 1.72, 0.14);
const JARVIS_BAND_2 = buildDataBandPoints(48, 2.75, 0.22);

const VISAO_CRYSTAL = buildOctahedronCrystal(0.95, 0.68, 1.48, 0.68);
const VISAO_INNER_CRYSTAL = buildOctahedronCrystal(0.55, 0.66, 1.45, 0.66);
const VISAO_TORUS_KNOT = buildTorusKnotWire(2, 3, 1.48, 0.22, 68, 6);
const VISAO_HELICES = [0, 1].map((h) => {
  const pts = [];
  const offset = h * Math.PI;
  for (let i = 0; i <= 96; i++) {
    const t = i / 96;
    const phi = t * Math.PI;
    const theta = t * Math.PI * 6 + offset;
    const r = 1.88 * Math.sin(phi) + 0.25;
    pts.push([r * Math.cos(theta), (t - 0.5) * 3.6, r * Math.sin(theta)]);
  }
  return pts;
});
const VISAO_SHARD_MESH = buildOctahedronCrystal(0.11, 0.6, 1.5, 0.6);
const VISAO_SHARDS = Array.from({ length: 16 }, (_, i) => ({
  angle: (i / 16) * Math.PI * 2,
  radius: 2.05 + (i % 3) * 0.34,
  yBase: (i / 15 - 0.5) * 2.2,
  speed: 0.24 + (i % 4) * 0.06,
  phase: i * 0.9,
}));
const VISAO_WAVE_RING = drawEllipsePoints(1.55, 1.55, 0, Math.PI * 2, 64);

// ── Renderização dos 3 Núcleos 3D ────────────────────────────────────────────
function renderUltron3D(ctx, cx, cy, focalPx, camZ, time, spin, energy, pulseBoost, camLayer, spec, scalePx, compact = false) {
  const primaryRgb = hexToRgb(spec.accentColor);
  const secondaryRgb = hexToRgb(spec.secondaryColor);
  const innerRgb = hexToRgb(spec.coreInner);
  const midRgb = hexToRgb(spec.coreMid);
  const outerRgb = hexToRgb(spec.coreOuter);
  const vertexRgb = hexToRgb(spec.vertexColor);
  const steelRgb = [191, 199, 206];
  const obsidianRgb = [14, 10, 14];

  const pulseWave =
    Math.sin(time * 2.1) * 0.58 +
    Math.sin(time * 4.9) * 0.28 +
    Math.cos(time * 8.4) * 0.14;
  const coreScale = 1 + pulseWave * 0.08 + pulseBoost * 0.18;

  // Aura atmosférica controlada + brasa central contida (sem estouro branco)
  const unitPx = focalPx / camZ;
  const rAura = unitPx * 1.38 * coreScale;
  const rEmber = unitPx * 0.42 * coreScale;
  const rSpec = unitPx * 0.16 * coreScale;
  drawGlowSprite(ctx, cx, cy, rAura, rAura, primaryRgb, outerRgb, outerRgb, 0.22);
  drawGlowSprite(ctx, cx, cy, rEmber, rEmber, midRgb, primaryRgb, outerRgb, 0.54);
  drawGlowSprite(ctx, cx, cy, rSpec, rSpec, innerRgb, midRgb, outerRgb, 0.36);

  // Micro-glitch ultradiscreto apenas em picos extremos de energia
  const glitchSlot = Math.floor(time * 8.5);
  const glitchWindow = energy > 0.94 && Math.sin(time * 3.4 + glitchSlot * 0.17) > 0.88;
  const glitchActive = !compact && glitchWindow && (glitchSlot % 5 === 0);

  // 1. Prisma reator interno em obsidiana translúcida + arestas vivas
  const prismScale = 0.90 + clamp(energy, 0, 1.2) * 0.10 + pulseBoost * 0.12;
  const prismLayers = [
    { scalar: prismScale, rx: -spin * 0.40, ry: -spin * 0.66, rz: spin * 0.16 },
    camLayer,
  ];
  const projPrism = new Array(ULTRON_CORE_PRISM.vertices.length);
  for (let i = 0; i < ULTRON_CORE_PRISM.vertices.length; i++) {
    projPrism[i] = project3D(composeTransform(ULTRON_CORE_PRISM.vertices[i], prismLayers), cx, cy, focalPx, camZ);
  }
  ctx.save();
  ctx.globalCompositeOperation = 'source-over';
  for (let i = 0; i < ULTRON_CORE_PRISM.faces.length; i++) {
    const [a, b, c] = ULTRON_CORE_PRISM.faces[i];
    const pa = projPrism[a], pb = projPrism[b], pc = projPrism[c];
    if ((pa.z + pb.z + pc.z) / 3 >= 0) {
      ctx.beginPath();
      ctx.moveTo(pa.x, pa.y);
      ctx.lineTo(pb.x, pb.y);
      ctx.lineTo(pc.x, pc.y);
      ctx.closePath();
      ctx.fillStyle = rgba(obsidianRgb, 0.42);
      ctx.fill();
      ctx.fillStyle = rgba(primaryRgb, 0.18);
      ctx.fill();
    }
  }
  ctx.restore();
  drawProjectedSegments(
    ctx,
    ULTRON_CORE_PRISM,
    prismLayers,
    cx,
    cy,
    focalPx,
    camZ,
    midRgb,
    Math.max(0.7, 0.98 * scalePx),
    compact ? 0.50 : 0.58,
  );

  // 2. Jaula estrutural interna em contra-rotação
  const innerLayers = [
    { rx: -spin * 0.18, ry: -spin * 0.34, rz: 0.24 },
    camLayer,
  ];
  const projInner = new Array(ULTRON_INNER_CAGE.vertices.length);
  for (let i = 0; i < ULTRON_INNER_CAGE.vertices.length; i++) {
    projInner[i] = project3D(composeTransform(ULTRON_INNER_CAGE.vertices[i], innerLayers), cx, cy, focalPx, camZ);
  }
  const innerLw = Math.max(0.55, 0.78 * scalePx);
  ctx.strokeStyle = rgba(secondaryRgb, 0.14);
  ctx.lineWidth = Math.max(0.45, innerLw * 0.75);
  ctx.beginPath();
  for (let i = 0; i < ULTRON_INNER_CAGE.edges.length; i++) {
    const [a, b] = ULTRON_INNER_CAGE.edges[i];
    if ((projInner[a].z + projInner[b].z) * 0.5 < 0) {
      ctx.moveTo(projInner[a].x, projInner[a].y);
      ctx.lineTo(projInner[b].x, projInner[b].y);
    }
  }
  ctx.stroke();

  ctx.strokeStyle = rgba(midRgb, compact ? 0.32 : 0.38);
  ctx.lineWidth = innerLw;
  ctx.beginPath();
  for (let i = 0; i < ULTRON_INNER_CAGE.edges.length; i++) {
    const [a, b] = ULTRON_INNER_CAGE.edges[i];
    if ((projInner[a].z + projInner[b].z) * 0.5 >= 0) {
      ctx.moveTo(projInner[a].x, projInner[a].y);
      ctx.lineTo(projInner[b].x, projInner[b].y);
    }
  }
  ctx.stroke();

  if (!compact) {
    ctx.strokeStyle = rgba(steelRgb, 0.18);
    ctx.lineWidth = Math.max(0.4, innerLw * 0.55);
    ctx.stroke();
  }

  // 3. Anel obturador de 6 lâminas de precisão
  const aperture = 0.92 + clamp(energy, 0, 1.2) * 0.14 + pulseBoost * 0.12;
  const apertureLayers = [
    { scalar: aperture, rx: 0.18, ry: -0.10, rz: spin * 0.42 },
    camLayer,
  ];
  for (let i = 0; i < ULTRON_APERTURE_ARCS.length; i++) {
    draw3DCurve(
      ctx,
      ULTRON_APERTURE_ARCS[i],
      apertureLayers,
      cx,
      cy,
      focalPx,
      camZ,
      midRgb,
      Math.max(0.75, 1.02 * scalePx),
      compact ? 0.36 : 0.52,
      false,
    );
  }

  // 4. Exoesqueleto geodésico principal com 3 faixas de profundidade + brilho titânio frontal
  const mainLayers = [
    { rx: spin * 0.16, ry: spin * 0.34, rz: spin * 0.06 },
    camLayer,
  ];
  const projMain = new Array(ULTRON_MAIN_MESH.vertices.length);
  for (let i = 0; i < ULTRON_MAIN_MESH.vertices.length; i++) {
    let v = ULTRON_MAIN_MESH.vertices[i];
    if (glitchActive) {
      const hash = Math.sin((i + 1) * 12.9898 + glitchSlot * 78.233) * 43758.5453;
      const jitter = 1 + ((hash - Math.floor(hash)) - 0.5) * 0.024;
      v = [v[0] * jitter, v[1] * jitter, v[2] * jitter];
    }
    projMain[i] = project3D(composeTransform(v, mainLayers), cx, cy, focalPx, camZ);
  }
  const mainLw = Math.max(0.72, 1.02 * scalePx);

  ctx.strokeStyle = rgba(secondaryRgb, 0.15);
  ctx.lineWidth = Math.max(0.45, mainLw * 0.72);
  ctx.beginPath();
  for (let i = 0; i < ULTRON_MAIN_MESH.edges.length; i++) {
    const [a, b] = ULTRON_MAIN_MESH.edges[i];
    if ((projMain[a].z + projMain[b].z) * 0.5 < -0.15) {
      ctx.moveTo(projMain[a].x, projMain[a].y);
      ctx.lineTo(projMain[b].x, projMain[b].y);
    }
  }
  ctx.stroke();

  ctx.strokeStyle = rgba(primaryRgb, 0.48);
  ctx.lineWidth = Math.max(0.6, mainLw * 0.96);
  ctx.beginPath();
  for (let i = 0; i < ULTRON_MAIN_MESH.edges.length; i++) {
    const [a, b] = ULTRON_MAIN_MESH.edges[i];
    const zMid = (projMain[a].z + projMain[b].z) * 0.5;
    if (zMid >= -0.15 && zMid < 0.52) {
      ctx.moveTo(projMain[a].x, projMain[a].y);
      ctx.lineTo(projMain[b].x, projMain[b].y);
    }
  }
  ctx.stroke();

  ctx.strokeStyle = rgba(midRgb, 0.84);
  ctx.lineWidth = mainLw * 1.18;
  ctx.beginPath();
  for (let i = 0; i < ULTRON_MAIN_MESH.edges.length; i++) {
    const [a, b] = ULTRON_MAIN_MESH.edges[i];
    if ((projMain[a].z + projMain[b].z) * 0.5 >= 0.52) {
      ctx.moveTo(projMain[a].x, projMain[a].y);
      ctx.lineTo(projMain[b].x, projMain[b].y);
    }
  }
  ctx.stroke();

  if (!compact) {
    ctx.strokeStyle = rgba(steelRgb, 0.20);
    ctx.lineWidth = Math.max(0.45, mainLw * 0.62);
    ctx.stroke();

    const dotR = Math.max(1.9, 2.5 * scalePx);
    for (let i = 0; i < 12 && i < projMain.length; i++) {
      const depth = clamp((projMain[i].z + 1.36) / 2.72, 0.24, 1.0);
      drawVertexDot(ctx, projMain[i].x, projMain[i].y, dotR, vertexRgb, 0.88, depth);
    }
  }

  // 5. Dois colares de contenção segmentados e precisos (substituindo os anéis largos soltos)
  const collar0 = ULTRON_COLLARS[0];
  const collar0Layers = [{ rx: 0.44, ry: -0.22, rz: 0.18 + spin * 0.26 }, camLayer];
  for (let a = 0; a < collar0.mainArcs.length; a++) {
    draw3DCurve(
      ctx,
      collar0.mainArcs[a],
      collar0Layers,
      cx,
      cy,
      focalPx,
      camZ,
      primaryRgb,
      Math.max(0.8, 1.15 * scalePx),
      compact ? 0.34 : 0.44,
      false,
    );
  }
  if (!compact) {
    for (let a = 0; a < collar0.outerArcs.length; a++) {
      draw3DCurve(
        ctx,
        collar0.outerArcs[a],
        collar0Layers,
        cx,
        cy,
        focalPx,
        camZ,
        steelRgb,
        Math.max(0.55, 0.72 * scalePx),
        0.18,
        false,
      );
    }
    drawProjectedSegments(
      ctx,
      collar0.ticks,
      collar0Layers,
      cx,
      cy,
      focalPx,
      camZ,
      secondaryRgb,
      Math.max(0.55, 0.72 * scalePx),
      0.24,
    );

    const collar1 = ULTRON_COLLARS[1];
    const collar1Layers = [{ rx: -0.36, ry: 0.34, rz: -0.26 - spin * 0.19 }, camLayer];
    for (let a = 0; a < collar1.mainArcs.length; a++) {
      draw3DCurve(
        ctx,
        collar1.mainArcs[a],
        collar1Layers,
        cx,
        cy,
        focalPx,
        camZ,
        secondaryRgb,
        Math.max(0.7, 0.92 * scalePx),
        0.30,
        false,
      );
    }
    drawProjectedSegments(
      ctx,
      collar1.ticks,
      collar1Layers,
      cx,
      cy,
      focalPx,
      camZ,
      steelRgb,
      Math.max(0.5, 0.65 * scalePx),
      0.14,
    );
  }
}

function renderJarvis3D(ctx, cx, cy, focalPx, camZ, time, spin, energy, pulseBoost, camLayer, spec, scalePx, compact = false) {
  const primaryRgb = hexToRgb(spec.accentColor);
  const secondaryRgb = hexToRgb(spec.secondaryColor);
  const highlightRgb = hexToRgb(spec.highlightColor);
  const innerRgb = hexToRgb(spec.coreInner);
  const midRgb = hexToRgb(spec.coreMid);
  const outerRgb = hexToRgb(spec.coreOuter);
  const vertexRgb = hexToRgb(spec.vertexColor);
  const breath = Math.sin(time * 1.35);

  const unitPx = focalPx / camZ;
  const r1 = unitPx * 0.56 * (1 + breath * 0.07 + pulseBoost * 0.22);
  const r2 = unitPx * 1.9 * (1 + breath * 0.05 + pulseBoost * 0.18);
  drawGlowSprite(ctx, cx, cy, r1, r1, innerRgb, midRgb, outerRgb, 0.72);
  drawGlowSprite(ctx, cx, cy, r2, r2, primaryRgb, outerRgb, outerRgb, 0.24);

  // Esfera interna suave em rotação inversa
  const sphereScale = 1 + breath * 0.03 + pulseBoost * 0.08;
  drawProjectedSegments(
    ctx,
    JARVIS_INNER_SPHERE,
    [{ scalar: sphereScale, ry: -spin * 0.36 }, camLayer],
    cx,
    cy,
    focalPx,
    camZ,
    highlightRgb,
    Math.max(0.55, 0.75 * scalePx),
    0.24,
  );

  // Dodecaedro giroscópico com profundidade
  const dodecaLayers = [
    { rx: spin * 0.16, ry: spin * 0.32, rz: 0 },
    camLayer,
  ];
  const projDodeca = drawProjectedSegments(
    ctx,
    JARVIS_DODECA,
    dodecaLayers,
    cx,
    cy,
    focalPx,
    camZ,
    primaryRgb,
    Math.max(0.85, 1.2 * scalePx),
    0.76,
  );
  if (!compact) {
    const dotR = Math.max(1.8, 2.5 * scalePx);
    for (let i = 0; i < projDodeca.length; i++) {
      const depth = clamp((projDodeca[i].z + 1.4) / 2.8, 0.22, 1.0);
      drawVertexDot(ctx, projDodeca[i].x, projDodeca[i].y, dotR, vertexRgb, 0.85, depth);
    }
  }

  // Sistema giroscópico de anéis HUD ortogonais
  const gConfigs = [
    { gimbal: JARVIS_GIMBALS[0], color: highlightRgb, op: 0.54, rot: { rx: 0, ry: spin * 0.18, rz: spin * 0.40 } },
    { gimbal: JARVIS_GIMBALS[1], color: primaryRgb, op: 0.46, rot: { rx: Math.PI / 2, ry: -spin * 0.30, rz: spin * 0.20 } },
    { gimbal: JARVIS_GIMBALS[2], color: secondaryRgb, op: 0.38, rot: { rx: spin * 0.24, ry: Math.PI / 2, rz: -spin * 0.14 } },
  ];
  const gimbalLimit = compact ? 2 : gConfigs.length;
  for (let g = 0; g < gimbalLimit; g++) {
    const gc = gConfigs[g];
    const layers = [gc.rot, camLayer];
    for (let a = 0; a < gc.gimbal.mainArcs.length; a++) {
      draw3DCurve(ctx, gc.gimbal.mainArcs[a], layers, cx, cy, focalPx, camZ, gc.color, Math.max(0.85, 1.2 * scalePx), gc.op, false);
      if (!compact) {
        draw3DCurve(ctx, gc.gimbal.outerArcs[a], layers, cx, cy, focalPx, camZ, highlightRgb, Math.max(0.55, 0.75 * scalePx), gc.op * 0.48, false);
      }
    }
    if (!compact) {
      drawProjectedSegments(ctx, gc.gimbal.ticks, layers, cx, cy, focalPx, camZ, highlightRgb, Math.max(0.55, 0.75 * scalePx), gc.op * 0.56);
    }
  }

  if (!compact) {
    // Grade polar equatorial sutil
    const polarLayers = [{ rx: Math.PI / 2, rz: spin * 0.08 }, camLayer];
    for (const circlePts of JARVIS_POLAR_CIRCLES) {
      draw3DCurve(ctx, circlePts, polarLayers, cx, cy, focalPx, camZ, primaryRgb, Math.max(0.45, 0.65 * scalePx), 0.08, true);
    }
    drawProjectedSegments(ctx, JARVIS_POLAR_RADIALS, polarLayers, cx, cy, focalPx, camZ, highlightRgb, Math.max(0.45, 0.65 * scalePx), 0.08);

    // 2 faixas equatoriais de nós de dados
    const drawBand = (pts, ryRot, alpha, rDot) => {
      const layers = [{ ry: ryRot }, camLayer];
      for (let i = 0; i < pts.length; i++) {
        const p = project3D(composeTransform(pts[i], layers), cx, cy, focalPx, camZ);
        const depth = clamp((p.z + 2.8) / 5.6, 0.25, 1.0);
        drawVertexDot(ctx, p.x, p.y, rDot, highlightRgb, alpha, depth);
      }
    };
    drawBand(JARVIS_BAND_1, spin * 0.42, 0.72, Math.max(1.6, 2.2 * scalePx));
    drawBand(JARVIS_BAND_2, -spin * 0.26, 0.54, Math.max(1.4, 1.9 * scalePx));
  }
}

function renderVisao3D(ctx, cx, cy, focalPx, camZ, time, spin, energy, pulseBoost, camLayer, spec, scalePx, compact = false) {
  const primaryRgb = hexToRgb(spec.accentColor);
  const secondaryRgb = hexToRgb(spec.secondaryColor);
  const highlightRgb = hexToRgb(spec.highlightColor);
  const innerRgb = hexToRgb(spec.coreInner);
  const outerRgb = hexToRgb(spec.coreOuter);

  const levitateY = Math.sin(time * 1.35) * 0.14;
  const levLayer = { ty: levitateY };
  const worldLayers = [levLayer, camLayer];
  const centerProj = project3D(composeTransform([0, 0, 0], worldLayers), cx, cy, focalPx, camZ);

  const beatPhase = (time * 1.1) % (Math.PI * 2);
  const heartbeat =
    Math.pow(Math.max(0, Math.sin(beatPhase)), 6) * 0.55 +
    Math.pow(Math.max(0, Math.sin(beatPhase - 0.65)), 8) * 0.30;

  const unitPx = focalPx / camZ;
  drawGlowSprite(
    ctx,
    centerProj.x,
    centerProj.y,
    unitPx * 0.66 * (1 + heartbeat * 0.16 + pulseBoost * 0.24),
    unitPx * 0.92 * (1 + heartbeat * 0.18 + pulseBoost * 0.26),
    innerRgb,
    primaryRgb,
    outerRgb,
    0.76,
  );
  drawGlowSprite(
    ctx,
    centerProj.x,
    centerProj.y,
    unitPx * 2.15 * (1 + heartbeat * 0.10 + pulseBoost * 0.20),
    unitPx * 2.15 * (1 + heartbeat * 0.10 + pulseBoost * 0.20),
    primaryRgb,
    outerRgb,
    outerRgb,
    0.28,
  );

  // Cristal da Joia da Mente (faces translúcidas suaves + arestas profundas + núcleo)
  const crystalLayers = [{ ry: spin * 0.30 }, levLayer, camLayer];
  const projCry = VISAO_CRYSTAL.vertices.map((v) =>
    project3D(composeTransform(v, crystalLayers), cx, cy, focalPx, camZ),
  );
  const sortedFaces = [...VISAO_CRYSTAL.faces].sort((f1, f2) => {
    const z1 = (projCry[f1[0]].z + projCry[f1[1]].z + projCry[f1[2]].z) / 3;
    const z2 = (projCry[f2[0]].z + projCry[f2[1]].z + projCry[f2[2]].z) / 3;
    return z1 - z2;
  });
  for (const [f0, f1, f2] of sortedFaces) {
    ctx.fillStyle = rgba(primaryRgb, 0.15);
    ctx.beginPath();
    ctx.moveTo(projCry[f0].x, projCry[f0].y);
    ctx.lineTo(projCry[f1].x, projCry[f1].y);
    ctx.lineTo(projCry[f2].x, projCry[f2].y);
    ctx.closePath();
    ctx.fill();
  }
  drawProjectedSegments(ctx, VISAO_CRYSTAL, crystalLayers, cx, cy, focalPx, camZ, highlightRgb, Math.max(0.95, 1.35 * scalePx), 0.84);
  drawProjectedSegments(ctx, VISAO_INNER_CRYSTAL, crystalLayers, cx, cy, focalPx, camZ, innerRgb, Math.max(0.75, 1.0 * scalePx), 0.64);
  // Malha octaédrica simétrica da Joia da Mente (planos cruzados axiais)
  draw3DCurve(
    ctx,
    [
      [0, 1.41, 0], [0.65, 0, 0], [0, -1.41, 0], [-0.65, 0, 0], [0, 1.41, 0],
    ],
    crystalLayers,
    cx,
    cy,
    focalPx,
    camZ,
    innerRgb,
    Math.max(0.6, 0.85 * scalePx),
    0.58,
    false,
  );
  draw3DCurve(
    ctx,
    [
      [0, 1.41, 0], [0, 0, 0.65], [0, -1.41, 0], [0, 0, -0.65], [0, 1.41, 0],
    ],
    crystalLayers,
    cx,
    cy,
    focalPx,
    camZ,
    highlightRgb,
    Math.max(0.6, 0.85 * scalePx),
    0.54,
    false,
  );

  if (!compact) {
    // TorusKnot wireframe sutil
    drawProjectedSegments(
      ctx,
      VISAO_TORUS_KNOT,
      [{ rx: spin * 0.14, ry: -spin * 0.22 }, levLayer, camLayer],
      cx,
      cy,
      focalPx,
      camZ,
      secondaryRgb,
      Math.max(0.55, 0.75 * scalePx),
      0.16,
    );
  }

  // Dupla hélice esférica envolvendo o cristal
  for (let h = 0; h < VISAO_HELICES.length; h++) {
    draw3DCurve(
      ctx,
      VISAO_HELICES[h],
      [{ ry: spin * 0.24 }, levLayer, camLayer],
      cx,
      cy,
      focalPx,
      camZ,
      h === 0 ? highlightRgb : primaryRgb,
      Math.max(0.8, 1.1 * scalePx),
      0.42,
      false,
    );
  }

  if (!compact) {
    // Fragmentos cristalinos em espiral lenta
    for (const sh of VISAO_SHARDS) {
      const ang = sh.angle + spin * sh.speed * 0.85;
      const yOsc = Math.sin(time * 1.1 + sh.phase) * 0.24;
      const shardLayers = [
        { ry: spin * 0.70, rz: Math.sin(time + sh.phase) * 0.32, tx: Math.cos(ang) * sh.radius, ty: sh.yBase + yOsc, tz: Math.sin(ang) * sh.radius },
        levLayer,
        camLayer,
      ];
      drawProjectedSegments(ctx, VISAO_SHARD_MESH, shardLayers, cx, cy, focalPx, camZ, innerRgb, Math.max(0.65, 0.85 * scalePx), 0.68);
    }
  }

  // 2 ondas quentes suaves expandindo no plano equatorial
  for (let idx = 0; idx < 2; idx++) {
    const cycle = (time * 0.28 + idx * 0.5) % 1;
    const sc = 0.85 + cycle * 1.25;
    const alpha = Math.sin(cycle * Math.PI) * (0.22 + pulseBoost * 0.20);
    draw3DCurve(
      ctx,
      VISAO_WAVE_RING,
      [{ scalar: sc, rx: Math.PI / 2 }, levLayer, camLayer],
      cx,
      cy,
      focalPx,
      camZ,
      highlightRgb,
      Math.max(0.7, 0.95 * scalePx),
      alpha,
      true,
    );
  }
}

// ── Campo Estelar Determinístico ──────────────────────────────────────────────
function createStarfield(count = 96) {
  let state = 20260711;
  const rand = () => {
    state = (state + 0x6d2b79f5) | 0;
    let t = Math.imul(state ^ (state >>> 15), 1 | state);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  return Array.from({ length: count }, () => {
    const nx = rand(), ny = rand(), depth = rand();
    const angle = rand() * Math.PI * 2.0;
    const driftMag = 0.0012 + depth * 0.0024;
    const toneRoll = rand();
    return {
      nx, ny,
      radius: 0.55 + depth * 1.15,
      baseAlpha: 0.14 + depth * 0.46,
      twinkleSpeed: 0.55 + rand() * 1.35,
      phase: rand() * Math.PI * 2.0,
      driftX: Math.cos(angle) * driftMag,
      driftY: Math.sin(angle) * driftMag,
      tone: toneRoll < 0.54 ? 0 : toneRoll < 0.84 ? 1 : 2,
      hasHalo: depth > 0.78,
    };
  });
}

const PRECOMPUTED_STARS = createStarfield(96);

export function paintStarfield(ctx, width, height, time, options = {}) {
  if (width <= 0 || height <= 0) return;
  const spec = PERSONA_CORES[normalizePersonaId(options.persona)];
  const energy = clamp(options.energy ?? 0.2, 0.0, 1.2);
  const starCount = clamp(options.starCount ?? 78, 0, PRECOMPUTED_STARS.length);
  const nebulaIntensity = clamp(options.nebulaIntensity ?? 1.0, 0.0, 1.5);
  const accentRgb = hexToRgb(options.accentColor || spec.accentColor);
  const cx = width * (options.centerX ?? 0.5);
  const cy = height * (options.centerY ?? 0.5);

  if (nebulaIntensity > 0.01) {
    const glowRadius = Math.max(width, height) * 0.56;
    const nebulaAlpha = (0.075 + energy * 0.035) * nebulaIntensity;
    const deepNebula = lerpRgb(accentRgb, { r: 0x1a, g: 0x04, b: 0x08 }, 0.35);
    const grad = ctx.createRadialGradient(cx, cy, 0, cx, cy, glowRadius);
    grad.addColorStop(0.0, rgba(deepNebula, nebulaAlpha));
    grad.addColorStop(0.42, rgba(deepNebula, nebulaAlpha * 0.38));
    grad.addColorStop(1.0, 'rgba(8, 8, 8, 0)');
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, width, height);
  }

  const primaryTint = lerpRgb(accentRgb, { r: 0xff, g: 0x6b, b: 0x7d }, 0.24);
  const softTint = lerpRgb(accentRgb, WHITE_RGB, 0.66);
  const warmWhite = { r: 0xff, g: 0xf3, b: 0xf5 };
  const driftFactor = 1.0 + energy * 0.55;

  for (let i = 0; i < starCount; i++) {
    const s = PRECOMPUTED_STARS[i];
    let fx = (s.nx + s.driftX * time * driftFactor) % 1.0;
    let fy = (s.ny + s.driftY * time * driftFactor) % 1.0;
    if (fx < 0) fx += 1.0;
    if (fy < 0) fy += 1.0;
    const edgeFade = clamp(Math.min(1.0, Math.min(Math.min(fx, 1.0 - fx) * 6.0, Math.min(fy, 1.0 - fy) * 6.0)), 0.15, 1.0);
    const twinkle = 0.52 + 0.48 * Math.sin(time * s.twinkleSpeed + s.phase);
    const alpha = clamp(s.baseAlpha * twinkle * (0.85 + 0.28 * energy) * edgeFade * (0.45 + 0.55 * nebulaIntensity), 0.0, 0.85);
    if (alpha <= 0.01) continue;

    const rgb = s.tone === 0 ? primaryTint : s.tone === 1 ? softTint : warmWhite;
    if (s.hasHalo) {
      ctx.fillStyle = rgba(rgb, alpha * 0.24);
      ctx.beginPath();
      ctx.arc(fx * width, fy * height, s.radius * 2.7, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.fillStyle = rgba(rgb, alpha);
    ctx.beginPath();
    ctx.arc(fx * width, fy * height, s.radius, 0, Math.PI * 2);
    ctx.fill();
  }
}

function drawEnergyPulse(ctx, cx, cy, width, height, side, pulseP, spec, scalePx) {
  if (!Number.isFinite(pulseP) || pulseP <= 0 || pulseP >= 1) return;
  const easeOut = 1 - Math.pow(1 - pulseP, 3);
  const fade = Math.pow(1 - pulseP, 1.65);
  const startR = Math.max(2, side * 0.16);
  const maxR = Math.max(startR + 8, Math.hypot(width, height) * 0.56);
  const curR = startR + (maxR - startR) * easeOut;
  const bandW = Math.max(10, side * 0.14);
  const innerStopR = Math.max(0, curR - bandW);
  const outerStopR = Math.max(innerStopR + 1, curR + bandW * 0.6);

  const accentRgb = hexToRgb(spec.accentColor);
  const highlightRgb = hexToRgb(spec.highlightColor || spec.coreInner);
  const crispRgb = lerpRgb(highlightRgb, WHITE_RGB, 0.35);

  // 1) Faixa radial suave em torno da frente de onda
  const grad = ctx.createRadialGradient(cx, cy, innerStopR, cx, cy, outerStopR);
  grad.addColorStop(0.0, rgba(accentRgb, 0));
  grad.addColorStop(0.45, rgba(accentRgb, 0.13 * fade));
  grad.addColorStop(0.75, rgba(highlightRgb, 0.05 * fade));
  grad.addColorStop(1.0, rgba(accentRgb, 0));
  ctx.fillStyle = grad;
  ctx.beginPath();
  ctx.arc(cx, cy, outerStopR, 0, Math.PI * 2);
  ctx.fill();

  // 2) Anel principal de energia (halo difuso + linha nítida)
  ctx.strokeStyle = rgba(accentRgb, 0.16 * fade);
  ctx.lineWidth = Math.max(1.5, 4.2 * scalePx);
  ctx.beginPath();
  ctx.arc(cx, cy, curR, 0, Math.PI * 2);
  ctx.stroke();

  ctx.strokeStyle = rgba(crispRgb, 0.48 * fade);
  ctx.lineWidth = Math.max(0.75, 1.45 * scalePx);
  ctx.beginPath();
  ctx.arc(cx, cy, curR, 0, Math.PI * 2);
  ctx.stroke();

  // 3) Anel harmônico secundário acompanhando a onda
  const trailR = curR * 0.74;
  if (trailR > 2) {
    ctx.strokeStyle = rgba(accentRgb, 0.24 * fade);
    ctx.lineWidth = Math.max(0.6, 0.9 * scalePx);
    ctx.beginPath();
    ctx.arc(cx, cy, trailR, 0, Math.PI * 2);
    ctx.stroke();
  }
}

function drawInvasionOverlay(ctx, cx, cy, side, time, invasionState, camLayer, focalPx, camZ, scalePx) {
  if (!invasionState || !invasionState.active) return;
  const intensity = clamp(invasionState.intensity ?? 0.75, 0.05, 1.5);
  const progress = clamp(invasionState.progress ?? intensity, 0, 1);
  const cobaltRgb = hexToRgb(invasionState.color || PERSONA_CORES.jarvis.accentColor);
  const cyanRgb = hexToRgb(PERSONA_CORES.jarvis.highlightColor);

  const sweepR = Math.max(4, side * (0.24 + 0.22 * progress));
  drawGlowSprite(ctx, cx, cy, sweepR, sweepR, cyanRgb, cobaltRgb, cobaltRgb, 0.24 * intensity);

  const arcPts = drawEllipsePoints(1.78 + progress * 0.42, 1.78 + progress * 0.42, 0, Math.PI * 1.4, 48);
  draw3DCurve(
    ctx,
    arcPts,
    [{ rx: 0.65, ry: time * 2.4, rz: -time * 1.8 }, camLayer],
    cx,
    cy,
    focalPx,
    camZ,
    cyanRgb,
    Math.max(0.9, 1.35 * scalePx),
    clamp(0.45 + 0.4 * intensity, 0, 0.95),
    false,
  );
}

function drawFusionOverlay(ctx, cx, cy, side, time, fusionState, camLayer, focalPx, camZ, scalePx) {
  if (!fusionState || !fusionState.active) return;
  const intensity = clamp(fusionState.intensity ?? 0.85, 0.05, 1.5);
  const progress = clamp(fusionState.progress ?? 0.5, 0, 1);
  // Singularidade solar dourada pura (#F5A623 / #FFD466 / #FFFCE8), zero roxo
  const goldRgb = hexToRgb(PERSONA_CORES.visao.accentColor);
  const brightGoldRgb = hexToRgb(PERSONA_CORES.visao.highlightColor);
  const whiteGoldRgb = hexToRgb(PERSONA_CORES.visao.coreInner);

  const singR = Math.max(4, side * (0.28 + 0.20 * Math.sin(progress * Math.PI)));
  drawGlowSprite(ctx, cx, cy, singR, singR, whiteGoldRgb, brightGoldRgb, goldRgb, 0.36 * intensity);

  const latticePts = drawEllipsePoints(1.45 + progress * 0.35, 1.45 + progress * 0.35, 0, Math.PI * 2, 48);
  draw3DCurve(
    ctx,
    latticePts,
    [{ rx: Math.PI / 3, ry: time * 1.3, rz: time * 0.7 }, camLayer],
    cx,
    cy,
    focalPx,
    camZ,
    brightGoldRgb,
    Math.max(0.9, 1.3 * scalePx),
    clamp(0.42 + 0.42 * intensity, 0, 0.92),
    true,
  );
}

export function paintPersonaCore(ctx, width, height, time, options = {}) {
  const side =
    Number.isFinite(options.coreSize) && options.coreSize > 0
      ? options.coreSize
      : Math.min(width, height);
  if (width <= 0 || height <= 0 || side <= 0) return;

  const persona = normalizePersonaId(options.persona);
  const spec = PERSONA_CORES[persona];
  const energy = clamp(options.energy ?? 0.25, 0.0, 1.2);
  const pulseP = clamp(options.pulse ?? 0, 0, 1);
  const pulseBoost = pulseP > 0 && pulseP < 1 ? Math.sin(pulseP * Math.PI) : 0;
  const spin = Number.isFinite(options.spinPhase) ? options.spinPhase : time * 0.34;

  const camRotX = Number.isFinite(options.camRotX) ? options.camRotX : 0.14;
  const camRotY = Number.isFinite(options.camRotY) ? options.camRotY : 0;
  const camLayer = { rx: camRotX, ry: camRotY, rz: 0 };

  const cx = width * 0.5;
  const cy = height * 0.5;
  const camZ = 6.6;
  // Enquadramento confortável em qualquer área (câmara, boot, orbe ou Dynamic Island)
  const focalPx = side * 0.84;
  const scalePx = clamp(side / 260, 0.26, 2.2);
  const compact = side < 76;

  ctx.save();
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  ctx.globalCompositeOperation = 'lighter';

  if (persona === 'jarvis') {
    renderJarvis3D(ctx, cx, cy, focalPx, camZ, time, spin, energy, pulseBoost, camLayer, spec, scalePx, compact);
  } else if (persona === 'visao') {
    renderVisao3D(ctx, cx, cy, focalPx, camZ, time, spin, energy, pulseBoost, camLayer, spec, scalePx, compact);
  } else {
    renderUltron3D(ctx, cx, cy, focalPx, camZ, time, spin, energy, pulseBoost, camLayer, spec, scalePx, compact);
  }

  if (options.invasionState?.active) {
    drawInvasionOverlay(ctx, cx, cy, side, time, options.invasionState, camLayer, focalPx, camZ, scalePx);
  }
  if (options.fusionState?.active) {
    drawFusionOverlay(ctx, cx, cy, side, time, options.fusionState, camLayer, focalPx, camZ, scalePx);
  }

  if (pulseP > 0 && pulseP < 1) {
    drawEnergyPulse(ctx, cx, cy, width, height, side, pulseP, spec, scalePx);
  }

  ctx.restore();
}

export function mountPersonaCore(canvas, initialOptions = {}) {
  const ctx = canvas.getContext('2d');
  if (!ctx) throw new Error('Could not acquire 2D context for PersonaCore canvas.');

  let persona = normalizePersonaId(initialOptions.persona);
  let energy = initialOptions.energy ?? 0.2;
  let accentColor = initialOptions.accentColor ?? null;
  let active = initialOptions.active ?? true;
  let showStarfield = initialOptions.showStarfield ?? false;
  const starCount = initialOptions.starCount ?? 78;
  const nebulaIntensity = initialOptions.nebulaIntensity ?? 1.0;

  let rafId = null;
  let startMs = null;
  let lastFrameMs = null;
  let spinPhase = 0;
  let destroyed = false;

  const renderFrame = (nowMs) => {
    if (destroyed) return;
    if (startMs === null) startMs = nowMs;
    const dt = lastFrameMs === null ? 0.016 : clamp((nowMs - lastFrameMs) / 1000.0, 0.001, 0.05);
    lastFrameMs = nowMs;
    spinPhase += dt * (0.24 + energy * 0.44);
    const elapsedSec = (nowMs - startMs) / 1000.0;

    const dpr = window.devicePixelRatio || 1;
    const cssWidth = canvas.clientWidth || canvas.width || 240;
    const cssHeight = canvas.clientHeight || canvas.height || 240;
    const targetW = Math.max(1, Math.round(cssWidth * dpr));
    const targetH = Math.max(1, Math.round(cssHeight * dpr));

    if (canvas.width !== targetW || canvas.height !== targetH) {
      canvas.width = targetW;
      canvas.height = targetH;
    }

    ctx.save();
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, cssWidth, cssHeight);
    if (showStarfield) {
      paintStarfield(ctx, cssWidth, cssHeight, elapsedSec, { persona, energy, accentColor, starCount, nebulaIntensity });
    }
    paintPersonaCore(ctx, cssWidth, cssHeight, elapsedSec, { persona, energy, spinPhase, accentColor });
    ctx.restore();

    rafId = active && !document.hidden ? window.requestAnimationFrame(renderFrame) : null;
  };

  const syncLoop = () => {
    if (destroyed) return;
    const shouldRun = active && !document.hidden;
    if (shouldRun && rafId === null) rafId = window.requestAnimationFrame(renderFrame);
    else if (!shouldRun && rafId !== null) {
      window.cancelAnimationFrame(rafId);
      rafId = null;
    }
  };

  document.addEventListener('visibilitychange', syncLoop);
  syncLoop();

  return {
    setPersona: (next) => { persona = normalizePersonaId(next); },
    setEnergy: (next) => { energy = clamp(Number(next) || 0, 0.0, 1.2); },
    setAccentColor: (next) => { accentColor = next || null; },
    setActive: (next) => { active = Boolean(next); syncLoop(); },
    setShowStarfield: (next) => { showStarfield = Boolean(next); },
    destroy: () => {
      destroyed = true;
      if (rafId !== null) window.cancelAnimationFrame(rafId);
      document.removeEventListener('visibilitychange', syncLoop);
    },
  };
}
