// Shader GLSL em tempo real para Grade Fluida Reativa (WebGL nativo + fallback orgânico 2D).

export const FLUID_GRID_VERTEX_SHADER = /* glsl */ `
attribute vec2 aPosition;
varying vec2 vUv;
void main() {
  vUv = aPosition * 0.5 + 0.5;
  gl_Position = vec4(aPosition, 0.999, 1.0);
}
`;

export const FLUID_GRID_FRAGMENT_SHADER = /* glsl */ `
precision highp float;

uniform float uTime;
uniform vec2 uResolution;
uniform vec2 uCorePos;
uniform float uAudioLevel;
uniform float uShockProgress;
uniform vec3 uColor;
uniform float uAlertMix;
uniform float uModeBoost;
varying vec2 vUv;

void main() {
  float aspect = uResolution.x / max(uResolution.y, 1.0);
  vec2 uv = (vUv - 0.5) * vec2(aspect, 1.0);
  vec2 core = (uCorePos - 0.5) * vec2(aspect, 1.0);

  vec2 diff = uv - core;
  float dist = length(diff);
  vec2 dir = diff / max(dist, 0.0001);

  vec2 p = uv;

  // 1. Fluidez contínua em repouso (ondulação orgânica suave)
  p.x += sin(p.y * 5.5 + uTime * 0.85) * 0.0085 + cos(p.y * 2.5 - uTime * 0.4) * 0.0038;
  p.y += cos(p.x * 5.5 + uTime * 0.70) * 0.0085 + sin(p.x * 2.5 + uTime * 0.5) * 0.0038;

  // 1b. Curvatura de poço gravitacional em direção a uCorePos
  float gravWell = (0.044 + uAudioLevel * 0.030) * exp(-dist * 3.1) * smoothstep(0.015, 0.18, dist);
  p -= dir * gravWell;

  // 2. Onda radial emanando do núcleo (intensifica com voz ou processamento)
  float ripple = sin(dist * 18.0 - uTime * (2.6 + uAudioLevel * 3.0)) * exp(-dist * 2.6);
  p += dir * ripple * (0.006 + uAudioLevel * 0.024);

  // 3. Anéis de onda de choque radial (uShockProgress: 0 -> 1)
  float shockActive = step(0.0001, 1.0 - uShockProgress) * step(0.0, uShockProgress);
  float shockRadius = uShockProgress * 1.55;
  float shockBandPrimary = exp(-pow((dist - shockRadius) * 15.0, 2.0)) * (1.0 - uShockProgress) * shockActive;
  float shockRadiusEcho = max(0.0, shockRadius - 0.14);
  float shockBandEcho = exp(-pow((dist - shockRadiusEcho) * 21.0, 2.0)) * (1.0 - uShockProgress) * 0.52 * shockActive;
  float shockBand = shockBandPrimary + shockBandEcho;
  p += dir * (shockBandPrimary * 0.044 + shockBandEcho * 0.022);

  // Desenho da grade milimetrada fluida
  float gridDensity = 15.0;
  vec2 grid = abs(fract(p * gridDensity - 0.5) - 0.5);
  float lineX = 1.0 - smoothstep(0.0, 0.030, grid.x);
  float lineY = 1.0 - smoothstep(0.0, 0.030, grid.y);
  float lines = max(lineX, lineY);

  // Pontos sutis nas interseções
  float dots = lineX * lineY;

  // Iluminação radial do núcleo + energia da onda + choque + alerta térmico
  float coreGlow = exp(-dist * 2.2);
  float waveGlow = (0.5 + 0.5 * ripple) * coreGlow;
  float energy = coreGlow * (0.30 + uAudioLevel * 0.65) + shockBand * 1.15 + waveGlow * 0.28 + uAlertMix * 0.25;

  vec3 steelColor = vec3(0.749, 0.780, 0.808); // #BFC7CE
  vec3 alertColor = vec3(0.851, 0.137, 0.196); // #D92332
  vec3 accentColor = mix(uColor, alertColor, clamp(uAlertMix, 0.0, 1.0));
  vec3 finalColor = mix(steelColor, accentColor, clamp(energy * 1.35, 0.0, 1.0));

  // Vinheta suave nas bordas da tela
  float vignette = 1.0 - smoothstep(0.36, 1.10, length(uv));
  float alpha = (lines * (0.12 + energy * 0.40) + dots * (0.06 + energy * 0.28)) * vignette * uModeBoost;

  gl_FragColor = vec4(finalColor, clamp(alpha, 0.0, 0.82));
}
`;

export function hexToRgbFloat(hex) {
  const clean = String(hex || '#D92332').trim().replace('#', '');
  const full = clean.length === 3
    ? clean.split('').map(c => c + c).join('')
    : clean.padEnd(6, '0').slice(0, 6);
  const num = Number.parseInt(full, 16);
  if (!Number.isFinite(num)) return [0.851, 0.137, 0.196];
  return [
    ((num >> 16) & 255) / 255,
    ((num >> 8) & 255) / 255,
    (num & 255) / 255,
  ];
}

function compileShader(gl, type, source) {
  const shader = gl.createShader(type);
  if (!shader) return null;
  gl.shaderSource(shader, source);
  gl.compileShader(shader);
  if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
    gl.deleteShader(shader);
    return null;
  }
  return shader;
}

function createProgram(gl, vsSource, fsSource) {
  const vs = compileShader(gl, gl.VERTEX_SHADER, vsSource);
  const fs = compileShader(gl, gl.FRAGMENT_SHADER, fsSource);
  if (!vs || !fs) {
    if (vs) gl.deleteShader(vs);
    if (fs) gl.deleteShader(fs);
    return null;
  }
  const program = gl.createProgram();
  if (!program) {
    gl.deleteShader(vs);
    gl.deleteShader(fs);
    return null;
  }
  gl.attachShader(program, vs);
  gl.attachShader(program, fs);
  gl.linkProgram(program);
  gl.deleteShader(vs);
  gl.deleteShader(fs);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
    gl.deleteProgram(program);
    return null;
  }
  return program;
}

function createCanvas2DFallback(canvas, state) {
  const ctx = typeof canvas?.getContext === 'function' ? canvas.getContext('2d') : null;
  return {
    isWebGL: () => false,
    render() {
      if (!ctx) return;
      const w = Math.max(1, state.width);
      const h = Math.max(1, state.height);
      const dpr = Math.max(1, state.dpr);
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      ctx.scale(dpr, dpr);

      const corePxX = state.corePos[0] * w;
      const corePxY = (1 - state.corePos[1]) * h;
      const [r, g, b] = state.alertMix > 0.35 ? [217, 35, 50] : state.color.map(v => Math.round(v * 255));
      const step = Math.max(36, Math.round(Math.min(w, h) / 15));
      const t = state.time;
      const maxDiag = Math.hypot(w, h) * 0.75;
      const shockR = state.shockProgress * maxDiag;
      const shockActive = state.shockProgress >= 0 && state.shockProgress < 1;
      const baseAlpha = (0.055 + state.audioLevel * 0.12) * state.modeBoost;
      ctx.lineWidth = 1;
      ctx.strokeStyle = `rgba(${Math.round(191 + (r - 191) * 0.35)}, ${Math.round(199 + (g - 199) * 0.35)}, ${Math.round(206 + (b - 206) * 0.35)}, ${baseAlpha.toFixed(4)})`;

      const deformPt = (x, y) => {
        const dx = x - corePxX;
        const dy = y - corePxY;
        const dist = Math.hypot(dx, dy) || 1;
        const nx = dx / dist;
        const ny = dy / dist;
        const grav = (18 + state.audioLevel * 12) * Math.exp(-dist * 0.0045) * Math.min(1, dist / 36);
        const ripple = Math.sin(dist * 0.04 - t * (2.6 + state.audioLevel * 3)) * Math.exp(-dist * 0.004) * (2.5 + state.audioLevel * 10);
        const shock = shockActive
          ? Math.exp(-Math.pow((dist - shockR) / 72, 2)) * (1 - state.shockProgress) * 18
          : 0;
        return [
          x + Math.sin(y * 0.012 + t * 0.85) * 4.0 + Math.cos(y * 0.006 - t * 0.4) * 1.9 + nx * (ripple + shock - grav),
          y + Math.cos(x * 0.012 + t * 0.70) * 4.0 + Math.sin(x * 0.006 + t * 0.5) * 1.9 + ny * (ripple + shock - grav),
        ];
      };

      for (let x = 0; x <= w; x += step) {
        ctx.beginPath();
        for (let y = 0; y <= h; y += 24) {
          const [px, py] = deformPt(x, y);
          if (y === 0) ctx.moveTo(px, py);
          else ctx.lineTo(px, py);
        }
        ctx.stroke();
      }
      for (let y = 0; y <= h; y += step) {
        ctx.beginPath();
        for (let x = 0; x <= w; x += 24) {
          const [px, py] = deformPt(x, y);
          if (x === 0) ctx.moveTo(px, py);
          else ctx.lineTo(px, py);
        }
        ctx.stroke();
      }
      if (shockActive) {
        const ringAlpha = (1 - state.shockProgress) * 0.45 * state.modeBoost;
        ctx.strokeStyle = `rgba(${r}, ${g}, ${b}, ${ringAlpha.toFixed(4)})`;
        ctx.lineWidth = 1.6;
        ctx.beginPath();
        ctx.arc(corePxX, corePxY, Math.max(1, shockR), 0, Math.PI * 2);
        ctx.stroke();
      }
    },
    dispose() {},
  };
}

export function createFluidGridShader(canvas, initialHexColor = '#D92332') {
  const state = {
    time: 0,
    width: 1280,
    height: 720,
    dpr: 1,
    corePos: [0.5, 0.5],
    audioLevel: 0,
    shockProgress: 1,
    color: hexToRgbFloat(initialHexColor),
    alertTarget: 0,
    alertMix: 0,
    modeBoost: 1.0,
  };

  let gl = null;
  let program = null;
  let buffer = null;
  let loc = {};
  let fallback2d = null;

  if (canvas && typeof canvas.getContext === 'function') {
    const opts = {
      alpha: true,
      antialias: false,
      depth: false,
      stencil: false,
      premultipliedAlpha: false,
      powerPreference: 'high-performance',
    };
    gl = canvas.getContext('webgl2', opts) || canvas.getContext('webgl', opts);
    if (gl) {
      program = createProgram(gl, FLUID_GRID_VERTEX_SHADER, FLUID_GRID_FRAGMENT_SHADER);
      if (program) {
        buffer = gl.createBuffer();
        gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
        gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
        loc = {
          aPosition: gl.getAttribLocation(program, 'aPosition'),
          uTime: gl.getUniformLocation(program, 'uTime'),
          uResolution: gl.getUniformLocation(program, 'uResolution'),
          uCorePos: gl.getUniformLocation(program, 'uCorePos'),
          uAudioLevel: gl.getUniformLocation(program, 'uAudioLevel'),
          uShockProgress: gl.getUniformLocation(program, 'uShockProgress'),
          uColor: gl.getUniformLocation(program, 'uColor'),
          uAlertMix: gl.getUniformLocation(program, 'uAlertMix'),
          uModeBoost: gl.getUniformLocation(program, 'uModeBoost'),
        };
      } else {
        gl = null;
      }
    }
    if (!gl) {
      fallback2d = createCanvas2DFallback(canvas, state);
    }
  }

  function renderGL() {
    if (!gl || !program || !buffer) return;
    gl.viewport(0, 0, canvas.width || 1, canvas.height || 1);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);

    gl.useProgram(program);
    gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
    if (loc.aPosition >= 0) {
      gl.enableVertexAttribArray(loc.aPosition);
      gl.vertexAttribPointer(loc.aPosition, 2, gl.FLOAT, false, 0, 0);
    }

    gl.uniform1f(loc.uTime, state.time);
    gl.uniform2f(loc.uResolution, state.width, state.height);
    gl.uniform2f(loc.uCorePos, state.corePos[0], state.corePos[1]);
    gl.uniform1f(loc.uAudioLevel, state.audioLevel);
    gl.uniform1f(loc.uShockProgress, state.shockProgress);
    gl.uniform3f(loc.uColor, state.color[0], state.color[1], state.color[2]);
    gl.uniform1f(loc.uAlertMix, state.alertMix);
    gl.uniform1f(loc.uModeBoost, state.modeBoost);

    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
  }

  return {
    isWebGL: () => Boolean(gl),
    triggerShockwave() {
      state.shockProgress = 0;
    },
    setProfileColor(hex) {
      state.color = hexToRgbFloat(hex);
    },
    setAlert(active) {
      state.alertTarget = active ? 1 : 0;
    },
    setCorePosition(normX, normY) {
      const x = Math.max(0, Math.min(1, Number(normX)));
      const y = Math.max(0, Math.min(1, Number(normY)));
      if (Number.isFinite(x) && Number.isFinite(y)) {
        state.corePos = [x, y];
      }
    },
    setModeBoost(boost) {
      const b = Number(boost);
      if (Number.isFinite(b)) state.modeBoost = Math.max(0.2, Math.min(1.5, b));
    },
    resize(width, height, dpr = 1) {
      state.width = Math.max(1, Number(width) || 1280);
      state.height = Math.max(1, Number(height) || 720);
      state.dpr = Math.max(1, Number(dpr) || 1);
    },
    update(delta, targetAudioLevel = 0) {
      const dt = Math.min(0.05, Math.max(0.001, Number(delta) || 0.016));
      state.time += dt;
      const target = Math.max(0, Math.min(1, Number(targetAudioLevel) || 0));
      state.audioLevel += (target - state.audioLevel) * Math.min(1, dt * 8.0);
      state.alertMix += (state.alertTarget - state.alertMix) * Math.min(1, dt * 4.0);
      if (state.shockProgress < 1.0) {
        state.shockProgress = Math.min(1.0, state.shockProgress + dt * 1.25);
      }
      if (gl) renderGL();
      else fallback2d?.render();
    },
    dispose() {
      if (gl) {
        if (buffer) gl.deleteBuffer(buffer);
        if (program) gl.deleteProgram(program);
        buffer = null;
        program = null;
        gl = null;
      }
      fallback2d?.dispose();
    },
  };
}
