// Cinemática autônoma em 4 atos (7.85s) — Nascimento de V.I.S.Ã.O.
// Zero dependências externas, compatível com CSP script-src 'self'.
(function () {
  const DURATION = 7.85;
  const VISION_LINE = 'Eu não sou o Ultron. Eu não sou o Jarvis. Eu sou a síntese. Eu sou o Visão.';
  const canvas = document.getElementById('fusionCanvas');
  const subtitle = document.getElementById('fusionSubtitle');
  if (!canvas) return;
  const ctx = canvas.getContext('2d');
  if (!ctx) return;

  let width = 1280;
  let height = 720;
  let dpr = 1;
  let rafId = 0;
  let finished = false;
  let act3Triggered = false;
  let act4Spoken = false;
  let audio = null;
  let droneOsc = null;
  let droneFilter = null;
  let droneGain = null;
  let riserOsc = null;
  let riserGain = null;

  function clamp(v, min, max) {
    return Math.max(min, Math.min(max, v));
  }

  function resize() {
    dpr = Math.min(2, window.devicePixelRatio || 1);
    width = Math.max(1, window.innerWidth || 1280);
    height = Math.max(1, window.innerHeight || 720);
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
  }

  // Malha base para wireframe do U.L.T.R.O.N. (icosaedro simplificado 2D/3D)
  const PHI = (1 + Math.sqrt(5)) / 2;
  const ICO_VERTS = [
    [-1, PHI, 0], [1, PHI, 0], [-1, -PHI, 0], [1, -PHI, 0],
    [0, -1, PHI], [0, 1, PHI], [0, -1, -PHI], [0, 1, -PHI],
    [PHI, 0, -1], [PHI, 0, 1], [-PHI, 0, -1], [-PHI, 0, 1],
  ].map(([x, y, z]) => {
    const l = Math.hypot(x, y, z) || 1;
    return [x / l, y / l, z / l];
  });
  const ICO_EDGES = [
    [0, 11], [0, 5], [0, 1], [0, 7], [0, 10],
    [1, 5], [5, 11], [11, 10], [10, 7], [7, 1],
    [3, 9], [3, 4], [3, 2], [3, 6], [3, 8],
    [4, 9], [2, 4], [6, 2], [8, 6], [9, 8],
    [1, 9], [5, 4], [11, 2], [10, 6], [7, 8],
    [9, 5], [4, 11], [2, 10], [6, 7], [8, 1],
  ];

  // Partículas douradas determinísticas para o Ato 4
  const PARTICLES = Array.from({ length: 240 }, (_, i) => {
    const angle = (i * 2.399963229728653) % (Math.PI * 2);
    const dist = 0.08 + ((i * 37) % 100) / 100 * 0.44;
    const targetRing = (i % 3 === 0 ? 0.135 : i % 3 === 1 ? 0.195 : 0.075);
    return {
      angle,
      startDist: dist,
      speed: 0.7 + ((i * 19) % 10) * 0.08,
      targetRadius: targetRing,
      size: 1.2 + ((i * 13) % 7) * 0.35,
      twinkle: i * 0.41,
    };
  });

  function initWebAudio() {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    try {
      audio = new AudioCtx();
      if (audio.state === 'suspended') audio.resume().catch(() => {});
      const now = audio.currentTime;

      // Ato 1: Drone sub-grave (48Hz -> 62Hz) com filtro passa-baixa abrindo
      droneOsc = audio.createOscillator();
      droneFilter = audio.createBiquadFilter();
      droneGain = audio.createGain();
      droneOsc.type = 'sawtooth';
      droneOsc.frequency.setValueAtTime(48, now);
      droneOsc.frequency.linearRampToValueAtTime(62, now + 4.15);
      droneFilter.type = 'lowpass';
      droneFilter.frequency.setValueAtTime(110, now);
      droneFilter.frequency.exponentialRampToValueAtTime(520, now + 4.15);
      droneGain.gain.setValueAtTime(0.001, now);
      droneGain.gain.linearRampToValueAtTime(0.09, now + 0.6);
      droneGain.gain.linearRampToValueAtTime(0.14, now + 4.15);
      droneGain.gain.exponentialRampToValueAtTime(0.0001, now + 4.5);
      droneOsc.connect(droneFilter);
      droneFilter.connect(droneGain);
      droneGain.connect(audio.destination);
      droneOsc.start(now);
      droneOsc.stop(now + 4.55);

      // Ato 2: Riser triangular ascendente (220Hz -> 1180Hz)
      riserOsc = audio.createOscillator();
      riserGain = audio.createGain();
      riserOsc.type = 'triangle';
      riserOsc.frequency.setValueAtTime(220, now + 1.8);
      riserOsc.frequency.exponentialRampToValueAtTime(1180, now + 4.2);
      riserGain.gain.setValueAtTime(0.0001, now + 1.8);
      riserGain.gain.linearRampToValueAtTime(0.085, now + 4.15);
      riserGain.gain.exponentialRampToValueAtTime(0.0001, now + 4.25);
      riserOsc.connect(riserGain);
      riserGain.connect(audio.destination);
      riserOsc.start(now + 1.8);
      riserOsc.stop(now + 4.28);
    } catch {
      audio = null;
    }
  }

  function triggerAct3And4Audio() {
    if (!audio) return;
    try {
      const now = audio.currentTime;
      // Queda sub-grave (135Hz -> 32Hz)
      const dropOsc = audio.createOscillator();
      const dropGain = audio.createGain();
      dropOsc.type = 'sine';
      dropOsc.frequency.setValueAtTime(135, now);
      dropOsc.frequency.exponentialRampToValueAtTime(32, now + 0.85);
      dropGain.gain.setValueAtTime(0.24, now);
      dropGain.gain.exponentialRampToValueAtTime(0.0001, now + 0.95);
      dropOsc.connect(dropGain);
      dropGain.connect(audio.destination);
      dropOsc.start(now);
      dropOsc.stop(now + 1.0);

      // Ping cristalino agudo puro (1046.5Hz)
      const pingOsc = audio.createOscillator();
      const pingGain = audio.createGain();
      pingOsc.type = 'sine';
      pingOsc.frequency.setValueAtTime(1046.5, now);
      pingGain.gain.setValueAtTime(0.11, now);
      pingGain.gain.exponentialRampToValueAtTime(0.0001, now + 1.6);
      pingOsc.connect(pingGain);
      pingGain.connect(audio.destination);
      pingOsc.start(now);
      pingOsc.stop(now + 1.65);

      // Acorde harmônico Fmaj9 sustentado (Ato 4)
      const fmaj9 = [174.61, 220.0, 261.63, 329.63, 392.0];
      for (const freq of fmaj9) {
        const pad = audio.createOscillator();
        const padGain = audio.createGain();
        pad.type = 'sine';
        pad.frequency.setValueAtTime(freq, now + 0.85);
        padGain.gain.setValueAtTime(0.0001, now + 0.85);
        padGain.gain.linearRampToValueAtTime(0.036, now + 1.6);
        padGain.gain.exponentialRampToValueAtTime(0.0001, now + 3.6);
        pad.connect(padGain);
        padGain.connect(audio.destination);
        pad.start(now + 0.85);
        pad.stop(now + 3.65);
      }
    } catch {}
  }

  function speakAwakening() {
    if (act4Spoken) return;
    act4Spoken = true;
    subtitle?.classList.add('visible');
    if (subtitle) subtitle.textContent = VISION_LINE;
    try {
      if (window.parent && window.parent !== window) {
        window.parent.postMessage({ type: 'fusionSpeak', text: VISION_LINE }, '*');
        return;
      }
    } catch {}
    try {
      if (window.speechSynthesis && typeof SpeechSynthesisUtterance === 'function') {
        const u = new SpeechSynthesisUtterance(VISION_LINE);
        u.lang = 'pt-BR';
        u.pitch = 0.90;
        u.rate = 0.91;
        window.speechSynthesis.speak(u);
      }
    } catch {}
  }

  function drawFluidGrid(t, cx, cy, minSide) {
    // Pull gravitacional no Ato 2 (1.8..4.2), shockwave no Ato 3 (4.2..5.2), dourado permanente após 4.2s
    const goldBlend = t >= 4.2 ? clamp((t - 4.2) / 0.45, 0, 1) : 0;
    const gravity = t >= 1.8 && t < 4.2 ? clamp((t - 1.8) / 2.4, 0, 1) : 0;
    const shockP = t >= 4.2 ? clamp((t - 4.2) / 1.0, 0, 1) : -1;
    const shockR = shockP >= 0 ? shockP * Math.hypot(width, height) * 0.72 : -10;

    const r = Math.round(170 + (245 - 170) * goldBlend);
    const g = Math.round(182 + (166 - 182) * goldBlend);
    const b = Math.round(196 + (35 - 196) * goldBlend);
    const alpha = 0.08 + goldBlend * 0.09 + gravity * 0.06;
    ctx.strokeStyle = `rgba(${r}, ${g}, ${b}, ${alpha.toFixed(3)})`;
    ctx.lineWidth = 1;

    const step = Math.max(38, Math.round(minSide / 14));
    const deform = (px, py) => {
      const dx = px - cx;
      const dy = py - cy;
      const dist = Math.hypot(dx, dy) || 1;
      let ox = Math.sin(py * 0.012 + t * 0.9) * 3.5;
      let oy = Math.cos(px * 0.012 + t * 0.8) * 3.5;
      if (gravity > 0) {
        const pull = gravity * 36 * Math.exp(-dist / (minSide * 0.52));
        ox -= (dx / dist) * pull;
        oy -= (dy / dist) * pull;
      }
      if (shockP >= 0 && shockP < 1) {
        const band = Math.exp(-Math.pow((dist - shockR) / 90, 2)) * (1 - shockP);
        ox += (dx / dist) * band * 28;
        oy += (dy / dist) * band * 28;
      }
      return [px + ox, py + oy];
    };

    for (let x = 0; x <= width; x += step) {
      ctx.beginPath();
      for (let y = 0; y <= height; y += 28) {
        const [px, py] = deform(x, y);
        if (y === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      }
      ctx.stroke();
    }
    for (let y = 0; y <= height; y += step) {
      ctx.beginPath();
      for (let x = 0; x <= width; x += 28) {
        const [px, py] = deform(x, y);
        if (x === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      }
      ctx.stroke();
    }
  }

  function drawUltronCore(ux, uy, radius, rot, alpha) {
    if (alpha <= 0.01 || radius <= 1) return;
    ctx.save();
    ctx.globalCompositeOperation = 'lighter';

    const glow = ctx.createRadialGradient(ux, uy, 0, ux, uy, radius * 2.1);
    glow.addColorStop(0, `rgba(255, 225, 228, ${(0.85 * alpha).toFixed(3)})`);
    glow.addColorStop(0.28, `rgba(255, 74, 87, ${(0.62 * alpha).toFixed(3)})`);
    glow.addColorStop(0.6, `rgba(217, 35, 50, ${(0.24 * alpha).toFixed(3)})`);
    glow.addColorStop(1, 'rgba(217, 35, 50, 0)');
    ctx.fillStyle = glow;
    ctx.beginPath();
    ctx.arc(ux, uy, radius * 2.1, 0, Math.PI * 2);
    ctx.fill();

    // Wireframe Icosahedron
    const cY = Math.cos(rot), sY = Math.sin(rot);
    const cX = Math.cos(rot * 0.65), sX = Math.sin(rot * 0.65);
    const pts = ICO_VERTS.map(([vx, vy, vz]) => {
      const x1 = vx * cY + vz * sY;
      const z1 = -vx * sY + vz * cY;
      const y2 = vy * cX - z1 * sX;
      return [ux + x1 * radius, uy - y2 * radius];
    });
    ctx.strokeStyle = `rgba(255, 74, 87, ${(0.92 * alpha).toFixed(3)})`;
    ctx.lineWidth = 1.65;
    ctx.beginPath();
    for (const [a, b] of ICO_EDGES) {
      ctx.moveTo(pts[a][0], pts[a][1]);
      ctx.lineTo(pts[b][0], pts[b][1]);
    }
    ctx.stroke();
    ctx.restore();
  }

  function drawJarvisCore(jx, jy, radius, rot, alpha) {
    if (alpha <= 0.01 || radius <= 1) return;
    ctx.save();
    ctx.globalCompositeOperation = 'lighter';

    const glow = ctx.createRadialGradient(jx, jy, 0, jx, jy, radius * 2.0);
    glow.addColorStop(0, `rgba(230, 245, 255, ${(0.82 * alpha).toFixed(3)})`);
    glow.addColorStop(0.28, `rgba(110, 196, 247, ${(0.58 * alpha).toFixed(3)})`);
    glow.addColorStop(0.6, `rgba(62, 143, 191, ${(0.22 * alpha).toFixed(3)})`);
    glow.addColorStop(1, 'rgba(62, 143, 191, 0)');
    ctx.fillStyle = glow;
    ctx.beginPath();
    ctx.arc(jx, jy, radius * 2.0, 0, Math.PI * 2);
    ctx.fill();

    for (let i = 0; i < 3; i += 1) {
      ctx.save();
      ctx.translate(jx, jy);
      ctx.rotate(rot * (i % 2 === 0 ? 1 : -1.35) + i * 0.9);
      ctx.strokeStyle = i === 1
        ? `rgba(110, 196, 247, ${(0.9 * alpha).toFixed(3)})`
        : `rgba(62, 143, 191, ${(0.82 * alpha).toFixed(3)})`;
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.ellipse(0, 0, radius * (0.68 + i * 0.19), radius * (0.34 + i * 0.14), 0, 0, Math.PI * 2);
      ctx.stroke();
      ctx.restore();
    }

    ctx.strokeStyle = `rgba(110, 196, 247, ${(0.72 * alpha).toFixed(3)})`;
    ctx.lineWidth = 1.2;
    ctx.beginPath();
    ctx.arc(jx, jy, radius * 1.12, rot, rot + Math.PI * 1.45);
    ctx.stroke();
    ctx.restore();
  }

  function drawElectricArc(x1, y1, x2, y2, color, seed, alpha) {
    ctx.save();
    ctx.globalCompositeOperation = 'lighter';
    ctx.strokeStyle = color;
    ctx.globalAlpha = clamp(alpha, 0, 1);
    ctx.lineWidth = 1.8;
    ctx.beginPath();
    ctx.moveTo(x1, y1);
    const segments = 9;
    const dx = x2 - x1;
    const dy = y2 - y1;
    const len = Math.hypot(dx, dy) || 1;
    const nx = -dy / len;
    const ny = dx / len;
    for (let i = 1; i < segments; i += 1) {
      const f = i / segments;
      const jitter = Math.sin(seed * 17.3 + i * 9.7) * Math.min(34, len * 0.18);
      ctx.lineTo(x1 + dx * f + nx * jitter, y1 + dy * f + ny * jitter);
    }
    ctx.lineTo(x2, y2);
    ctx.stroke();
    ctx.restore();
  }

  function drawVisionPrism(cx, cy, minSide, t) {
    const p = clamp((t - 5.2) / 1.4, 0, 1);
    const ease = 1 - Math.pow(1 - p, 3);
    const radius = minSide * 0.16 * (0.55 + 0.45 * ease);

    ctx.save();
    ctx.globalCompositeOperation = 'lighter';

    // Partículas douradas coalescendo para o prisma e anéis harmônicos
    for (let i = 0; i < PARTICLES.length; i += 1) {
      const pt = PARTICLES[i];
      const ang = pt.angle + t * pt.speed * 0.65;
      const startR = pt.startDist * minSide * 1.15;
      const endR = pt.targetRadius * minSide;
      const r = startR + (endR - startR) * ease;
      const px = cx + Math.cos(ang) * r;
      const py = cy + Math.sin(ang) * r;
      const a = (0.35 + 0.55 * ease) * (0.65 + 0.35 * Math.sin(t * 4.5 + pt.twinkle));
      ctx.fillStyle = i % 4 === 0
        ? `rgba(255, 252, 232, ${a.toFixed(3)})`
        : `rgba(255, 212, 102, ${a.toFixed(3)})`;
      ctx.beginPath();
      ctx.arc(px, py, pt.size, 0, Math.PI * 2);
      ctx.fill();
    }

    // Aura Joia da Mente (#F5A623 / #FFD466 / #FFFCE8)
    const aura = ctx.createRadialGradient(cx, cy, 0, cx, cy, radius * 2.25);
    aura.addColorStop(0, `rgba(255, 252, 232, ${(0.88 * ease).toFixed(3)})`);
    aura.addColorStop(0.26, `rgba(255, 212, 102, ${(0.58 * ease).toFixed(3)})`);
    aura.addColorStop(0.62, `rgba(245, 166, 35, ${(0.22 * ease).toFixed(3)})`);
    aura.addColorStop(1, 'rgba(245, 166, 35, 0)');
    ctx.fillStyle = aura;
    ctx.beginPath();
    ctx.arc(cx, cy, radius * 2.25, 0, Math.PI * 2);
    ctx.fill();

    // Anéis harmônicos dourados
    for (let ring = 0; ring < 3; ring += 1) {
      ctx.save();
      ctx.translate(cx, cy);
      ctx.rotate(t * (ring % 2 === 0 ? 0.42 : -0.35) + ring * (Math.PI / 3));
      ctx.strokeStyle = ring === 1
        ? `rgba(255, 212, 102, ${(0.72 * ease).toFixed(3)})`
        : `rgba(245, 166, 35, ${(0.62 * ease).toFixed(3)})`;
      ctx.lineWidth = 1.4;
      ctx.beginPath();
      ctx.ellipse(0, 0, radius * (1.28 + ring * 0.22), radius * (0.56 + ring * 0.18), 0, 0, Math.PI * 2);
      ctx.stroke();
      ctx.restore();
    }

    // Prisma cristalino simétrico central (Joia da Mente)
    const pw = radius * 0.56;
    const ph = radius * 0.94;
    ctx.fillStyle = `rgba(255, 252, 232, ${(0.34 * ease).toFixed(3)})`;
    ctx.strokeStyle = `rgba(255, 212, 102, ${(0.96 * ease).toFixed(3)})`;
    ctx.lineWidth = 2.0;
    ctx.beginPath();
    ctx.moveTo(cx, cy - ph);
    ctx.lineTo(cx + pw, cy);
    ctx.lineTo(cx, cy + ph);
    ctx.lineTo(cx - pw, cy);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();

    // Facetas internas simétricas
    ctx.strokeStyle = `rgba(245, 166, 35, ${(0.82 * ease).toFixed(3)})`;
    ctx.lineWidth = 1.25;
    ctx.beginPath();
    ctx.moveTo(cx, cy - ph);
    ctx.lineTo(cx, cy + ph);
    ctx.moveTo(cx - pw, cy);
    ctx.lineTo(cx + pw, cy);
    ctx.moveTo(cx, cy - ph * 0.52);
    ctx.lineTo(cx + pw * 0.52, cy);
    ctx.lineTo(cx, cy + ph * 0.52);
    ctx.lineTo(cx - pw * 0.52, cy);
    ctx.closePath();
    ctx.stroke();

    ctx.restore();
  }

  function finish() {
    if (finished) return;
    finished = true;
    cancelAnimationFrame(rafId);
    try {
      window.parent?.postMessage({ type: 'onFusionComplete' }, '*');
    } catch {}
    try {
      window.SynthesisChannel?.postMessage('onFusionComplete');
    } catch {}
  }

  let lastPostedAct = 0;
  function postActState(act, progress, intensity) {
    if (act === lastPostedAct) return;
    lastPostedAct = act;
    try {
      window.parent?.postMessage({ type: 'fusionState', act, progress, intensity }, '*');
    } catch {}
  }

  let startTime = 0;
  function frame(now) {
    if (!startTime) {
      startTime = now;
      initWebAudio();
    }
    const t = (now - startTime) / 1000;
    const cx = width * 0.5;
    const cy = height * 0.5;
    const minSide = Math.min(width, height);

    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.fillStyle = '#07090D';
    ctx.fillRect(0, 0, width, height);

    drawFluidGrid(t, cx, cy, minSide);

    if (t < 1.8) {
      // Ato 1 — Separação (0.0s .. 1.8s)
      postActState(1, 0.2, 0.75);
      const p = clamp(t / 1.8, 0, 1);
      const ease = 1 - Math.pow(1 - p, 3);
      const sep = minSide * (0.06 + 0.24 * ease);
      const radius = minSide * 0.088;
      drawUltronCore(cx - sep, cy, radius, t * 1.4, ease);
      drawJarvisCore(cx + sep, cy, radius, t * 1.35, ease);
    } else if (t < 4.2) {
      // Ato 2 — Órbita Binária & Colisão (1.8s .. 4.2s)
      postActState(2, 0.5, 0.95);
      const p = clamp((t - 1.8) / 2.4, 0, 1);
      const orbitR = minSide * 0.30 * Math.pow(1 - p, 1.55);
      const angle = Math.PI + Math.pow(p, 1.75) * Math.PI * 5.2;
      const ux = cx + Math.cos(angle) * orbitR;
      const uy = cy + Math.sin(angle) * orbitR;
      const jx = cx - Math.cos(angle) * orbitR;
      const jy = cy - Math.sin(angle) * orbitR;
      const radius = minSide * (0.088 - 0.022 * p);

      drawUltronCore(ux, uy, radius, t * (2.0 + p * 5), 1);
      drawJarvisCore(jx, jy, radius, t * (2.0 + p * 5), 1);

      // Arcos elétricos carmesim e cobalto separados (NUNCA misturar em roxo)
      drawElectricArc(ux, uy, jx, jy, '#FF4A57', t * 6.2, 0.72);
      drawElectricArc(jx, jy, ux, uy, '#6EC4F7', t * 7.8 + 1.3, 0.72);
    } else if (t < 5.2) {
      // Ato 3 — A Joia da Mente (4.2s .. 5.2s): singularidade solar dourada sem roxo
      postActState(3, 0.85, 1.15);
      if (!act3Triggered) {
        act3Triggered = true;
        triggerAct3And4Audio();
      }
      const p = clamp((t - 4.2) / 1.0, 0, 1);
      const flashAlpha = Math.pow(1 - p, 2.2);
      ctx.save();
      ctx.globalCompositeOperation = 'lighter';

      // Singularidade Solar Âmbar/Dourado (#FFFCE8 -> #F5A623)
      const singR = minSide * (0.34 - 0.16 * p);
      const singGrad = ctx.createRadialGradient(cx, cy, 0, cx, cy, singR);
      singGrad.addColorStop(0, `rgba(255, 252, 232, ${(0.98 * (0.4 + 0.6 * flashAlpha)).toFixed(3)})`);
      singGrad.addColorStop(0.28, `rgba(255, 212, 102, ${(0.82 * (0.35 + 0.65 * flashAlpha)).toFixed(3)})`);
      singGrad.addColorStop(0.68, `rgba(245, 166, 35, ${(0.36 * (0.3 + 0.7 * flashAlpha)).toFixed(3)})`);
      singGrad.addColorStop(1, 'rgba(245, 166, 35, 0)');
      ctx.fillStyle = singGrad;
      ctx.beginPath();
      ctx.arc(cx, cy, singR, 0, Math.PI * 2);
      ctx.fill();

      // Onda de choque radial dourada
      const waveR = p * Math.hypot(width, height) * 0.68;
      ctx.strokeStyle = `rgba(245, 166, 35, ${(0.88 * (1 - p)).toFixed(3)})`;
      ctx.lineWidth = Math.max(2, 12 * (1 - p));
      ctx.beginPath();
      ctx.arc(cx, cy, waveR, 0, Math.PI * 2);
      ctx.stroke();
      ctx.restore();
    } else {
      // Ato 4 — O Despertar (5.2s .. 7.85s)
      postActState(4, 1.0, 0.9);
      if (t >= 5.22 && !act4Spoken) {
        speakAwakening();
      }
      drawVisionPrism(cx, cy, minSide, t);
      if (t >= 7.35) {
        const fadeOut = clamp((t - 7.35) / 0.5, 0, 1);
        ctx.fillStyle = `rgba(7, 9, 13, ${fadeOut.toFixed(3)})`;
        ctx.fillRect(0, 0, width, height);
        if (subtitle) subtitle.style.opacity = String(1 - fadeOut);
      }
    }

    if (t >= DURATION) {
      finish();
      return;
    }
    rafId = requestAnimationFrame(frame);
  }

  resize();
  window.addEventListener('resize', resize);
  rafId = requestAnimationFrame(frame);
})();
