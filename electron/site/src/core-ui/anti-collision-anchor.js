// Algoritmo de ancoragem aleatória anti-colisão + física de mola amortecida (@ultron/core-ui).

export const CORNERS = Object.freeze([
  'TOP_LEFT',
  'TOP_RIGHT',
  'BOTTOM_LEFT',
  'BOTTOM_RIGHT',
]);

export const CORE_TRANSITION_EASING = 'cubic-bezier(0.22, 1, 0.36, 1)';
export const CORE_TRANSITION_DURATION_MS = 460;

export const DEFAULT_SPRING = Object.freeze({
  stiffness: 180,
  damping: 24,
  mass: 0.9,
});

function sampleBezier(u, p1, p2) {
  const inv = 1 - u;
  return 3 * inv * inv * u * p1 + 3 * inv * u * u * p2 + u * u * u;
}

function sampleBezierSlope(u, p1, p2) {
  const inv = 1 - u;
  return 3 * inv * inv * p1 + 6 * inv * u * (p2 - p1) + 3 * u * u * (1 - p2);
}

export function evaluateCubicBezier(t, x1 = 0.22, y1 = 1, x2 = 0.36, y2 = 1) {
  const clamped = Math.max(0, Math.min(1, Number(t) || 0));
  if (clamped === 0 || clamped === 1) return clamped;
  let u = clamped;
  for (let i = 0; i < 6; i += 1) {
    const err = sampleBezier(u, x1, x2) - clamped;
    if (Math.abs(err) < 1e-5) break;
    const slope = sampleBezierSlope(u, x1, x2);
    if (Math.abs(slope) < 1e-5) break;
    u = Math.max(0, Math.min(1, u - err / slope));
  }
  return sampleBezier(u, y1, y2);
}

export function computeStageBounds({
  viewportWidth,
  viewportHeight,
  topBarHeight = 56,
  dockHeight = 104,
}) {
  const vw = Math.max(320, Number(viewportWidth) || 1280);
  const vh = Math.max(320, Number(viewportHeight) || 720);
  const safeTop = Math.max(0, Number(topBarHeight) || 0);
  const safeBottom = Math.max(0, Number(dockHeight) || 0);
  const availH = Math.max(180, vh - safeTop - safeBottom);

  if (vw < 768) {
    const width = Math.round(vw * 0.92);
    const height = Math.min(availH - 16, Math.round(vh * 0.65));
    const x = Math.round((vw - width) / 2);
    const y = Math.round(vh - safeBottom - height - 8);
    return { x, y, width, height, breakpoint: 'mobile' };
  }

  if (vw < 1024) {
    const width = Math.round(vw * 0.78);
    const height = Math.min(availH - 24, Math.round(vh * 0.62));
    const x = Math.round((vw - width) / 2);
    const y = Math.round(safeTop + (availH - height) / 2);
    return { x, y, width, height, breakpoint: 'tablet' };
  }

  const width = Math.round(vw * 0.64);
  const height = Math.min(availH - 24, Math.round(vh * 0.62));
  const x = Math.round((vw - width) / 2);
  const y = Math.round(safeTop + (availH - height) / 2);
  return { x, y, width, height, breakpoint: 'desktop' };
}

export function overlapArea(a, b) {
  const x1 = Math.max(a.x, b.x);
  const y1 = Math.max(a.y, b.y);
  const x2 = Math.min(a.x + a.width, b.x + b.width);
  const y2 = Math.min(a.y + a.height, b.y + b.height);
  if (x2 <= x1 || y2 <= y1) return 0;
  return (x2 - x1) * (y2 - y1);
}

export function selectAntiCollisionCorner({
  viewportWidth,
  viewportHeight,
  viewport = null,
  coreSize = 260,
  dockedScale = 0.32,
  margin = 32,
  topBarHeight = 56,
  dockHeight = 104,
  stageBounds = null,
  lastCorner = null,
  previousCorner = null,
  preferredCorner = null,
  randomFn = Math.random,
} = {}) {
  const vw = Math.max(320, Number(viewportWidth ?? viewport?.width) || 1280);
  const vh = Math.max(320, Number(viewportHeight ?? viewport?.height) || 720);
  const prevCorner = lastCorner ?? previousCorner ?? null;
  const safeTop = Math.max(0, Number(topBarHeight) || 0);
  const safeBottom = Math.max(0, Number(dockHeight) || 0);
  const pad = 16;
  const effMargin = Math.max(0, Number(margin) || 0);
  const scale = Number(dockedScale) > 0 ? Number(dockedScale) : 0.32;
  const d = Math.max(48, Math.round((Number(coreSize) || 260) * scale));

  const stage = stageBounds
    ? {
        x: Number(stageBounds.x ?? stageBounds.left) || 0,
        y: Number(stageBounds.y ?? stageBounds.top) || 0,
        width: Number(stageBounds.width) || 0,
        height: Number(stageBounds.height) || 0,
      }
    : computeStageBounds({
        viewportWidth: vw,
        viewportHeight: vh,
        topBarHeight: safeTop,
        dockHeight: safeBottom,
      });

  const guardedStage = {
    x: stage.x - effMargin,
    y: stage.y - effMargin,
    width: stage.width + effMargin * 2,
    height: stage.height + effMargin * 2,
  };

  const zones = {
    TOP_LEFT: { x: pad, y: safeTop + pad, width: d, height: d },
    TOP_RIGHT: { x: vw - pad - d, y: safeTop + pad, width: d, height: d },
    BOTTOM_LEFT: { x: pad, y: vh - safeBottom - pad - d, width: d, height: d },
    BOTTOM_RIGHT: { x: vw - pad - d, y: vh - safeBottom - pad - d, width: d, height: d },
  };

  const allowedCorners = vw < 768 ? ['TOP_LEFT', 'TOP_RIGHT'] : CORNERS;
  const scored = allowedCorners.map(corner => {
    const rect = zones[corner];
    return { corner, rect, overlap: overlapArea(rect, guardedStage) };
  });

  const zeroList = scored.filter(entry => entry.overlap === 0);
  const zeroCollision = zeroList.length > 0;
  let picked = null;
  if (preferredCorner && allowedCorners.includes(preferredCorner)) {
    picked = scored.find(entry => entry.corner === preferredCorner) || null;
  }
  if (!picked) {
    let pool = zeroCollision
      ? zeroList
      : [...scored].sort((a, b) => a.overlap - b.overlap).slice(0, 1);

    if (pool.length >= 2 && prevCorner) {
      const filtered = pool.filter(entry => entry.corner !== prevCorner);
      if (filtered.length > 0) pool = filtered;
    }

    const r = Math.min(0.999999, Math.max(0, Number(randomFn?.()) || 0));
    picked = pool[Math.floor(r * pool.length)] || scored[0];
  }
  const centerViewportX = vw / 2;
  const centerViewportY = safeTop + Math.max(120, vh - safeTop - safeBottom) / 2;
  const pickedCenterX = picked.rect.x + picked.rect.width / 2;
  const pickedCenterY = picked.rect.y + picked.rect.height / 2;

  return {
    corner: picked.corner,
    rect: picked.rect,
    x: Math.round(pickedCenterX - centerViewportX),
    y: Math.round(pickedCenterY - centerViewportY),
    absX: Math.round(pickedCenterX),
    absY: Math.round(pickedCenterY),
    scale,
    easing: CORE_TRANSITION_EASING,
    zeroCollision,
    validCorners: zeroList.map(z => z.corner),
    stageBounds: stage,
  };
}

export function stepSpring(value, target, velocity, dt, config = DEFAULT_SPRING) {
  const k = Number(config?.stiffness) || DEFAULT_SPRING.stiffness;
  const c = Number(config?.damping) || DEFAULT_SPRING.damping;
  const m = Number(config?.mass) || DEFAULT_SPRING.mass;
  const stepDt = Math.min(0.05, Math.max(0.001, Number(dt) || 0.016));

  const displacement = value - target;
  const force = -k * displacement - c * velocity;
  const accel = force / m;
  const nextVelocity = velocity + accel * stepDt;
  const nextValue = value + nextVelocity * stepDt;
  const settled = Math.abs(target - nextValue) < 0.25 && Math.abs(nextVelocity) < 0.5;

  return {
    value: settled ? target : nextValue,
    velocity: settled ? 0 : nextVelocity,
    settled,
  };
}
