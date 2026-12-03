import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { estadoDoOrbe, geometriaDoCristal, normalizarHumor, normalizarModo, projetar, criarOrbe } from '../src/orb.js';
import {
  PERSONA_CORES,
  normalizePersonaId,
  personaIdFromTheme,
  paintPersonaCore,
  paintStarfield,
} from '../src/persona-cores.js';
import { OBSIDIAN_PALETTE, THEME_TOKENS, cssVarsForTheme } from '../src/core-ui/theme-tokens.js';
import { FLUID_GRID_FRAGMENT_SHADER, createFluidGridShader } from '../src/fluid-grid-shader.js';
import { runNexusBackupSequence } from '../src/synthesis-cinematics.js';

test('modo do núcleo é 3d por padrão e só aceita 2d quando pedido', () => {
  assert.equal(normalizarModo('3d'), '3d');
  assert.equal(normalizarModo('2d'), '2d');
  assert.equal(normalizarModo('2D'), '3d');
  assert.equal(normalizarModo('webgl'), '3d');
  assert.equal(normalizarModo(''), '3d');
  assert.equal(normalizarModo(undefined), '3d');
});

test('projeção devolve números finitos e cresce com a profundidade', () => {
  const camera = { z: 7.4, foco: Math.PI / 4 };
  const longe = projetar({ x: 0, y: 0, z: 0 }, camera);
  const perto = projetar({ x: 0, y: 0, z: 2 }, camera);
  for (const valor of [longe.x, longe.y, longe.escala, perto.escala]) {
    assert.ok(Number.isFinite(valor), String(valor));
  }
  assert.ok(perto.escala > longe.escala);
  const invalido = projetar({}, { z: 0, foco: Number.NaN });
  assert.ok(Number.isFinite(invalido.escala) && invalido.escala > 0);
});

test('cristal: as arestas são medidas na malha regular, antes da escala', () => {
  const malha = geometriaDoCristal();
  assert.equal(malha.vertices.length, 12);
  assert.equal(malha.arestas.length, 30);
});

test('estadoDoOrbe continua traduzindo só o status real', () => {
  const agora = 1000;
  assert.equal(estadoDoOrbe(null, {}, agora).rotulo, 'SEM NÚCLEO');
  assert.equal(estadoDoOrbe({ core_running: true }, {}, agora).rotulo, 'À ESCUTA');
  assert.equal(estadoDoOrbe({ core_running: true, speaking: true }, {}, agora).rotulo, 'RESPONDENDO');
  assert.equal(estadoDoOrbe({ core_running: true, microphone_paused: true }, {}, agora).rotulo,
    'EM SILÊNCIO');
});

test('cada estado real escolhe um dos quatro humores de animação', () => {
  const agora = 1000;
  assert.equal(estadoDoOrbe(null, {}, agora).humor, 'ocioso');
  assert.equal(estadoDoOrbe({ core_running: true }, {}, agora).humor, 'ocioso');
  assert.equal(estadoDoOrbe({ core_running: true, microphone_paused: true }, {}, agora).humor, 'ocioso');
  assert.equal(estadoDoOrbe({ core_running: true, speaking: true }, {}, agora).humor, 'respondendo');
  assert.equal(estadoDoOrbe({ core_running: true, microphone_state: 'processando' }, {}, agora).humor,
    'trabalhando');
  assert.equal(estadoDoOrbe({ core_running: true, microphone_state: 'processando' }, {}, agora).rotulo,
    'TRABALHANDO');
  assert.equal(estadoDoOrbe({ core_running: true, microphone_state: 'calibrando' }, {}, agora).humor,
    'trabalhando');
  assert.equal(estadoDoOrbe({
    core_running: true, microphone_capturing: true, microphone_threshold: 100, microphone_level: 320,
  }, {}, agora).humor, 'escutando');
});

test('humor só aceita os quatro nomes; qualquer outra coisa volta ao ocioso', () => {
  for (const nome of ['ocioso', 'escutando', 'respondendo', 'trabalhando']) {
    assert.equal(normalizarHumor(nome), nome);
  }
  assert.equal(normalizarHumor('2d'), 'ocioso');
  assert.equal(normalizarHumor(''), 'ocioso');
  assert.equal(normalizarHumor(undefined), 'ocioso');
});

test('nível usa o volume real normalizado pelo limiar e nunca sai de 0..1', () => {
  const agora = 1000;
  const escutando = { core_running: true, microphone_capturing: true, microphone_threshold: 100 };
  assert.equal(estadoDoOrbe({ ...escutando, microphone_level: 80 }, {}, agora).nivel, 0.5);
  assert.equal(estadoDoOrbe({ ...escutando, microphone_level: 100000 }, {}, agora).nivel, 1);
  assert.equal(estadoDoOrbe({ ...escutando, microphone_level: -50 }, {}, agora).nivel, 0);
  assert.equal(estadoDoOrbe({ ...escutando, microphone_level: Number.NaN }, {}, agora).nivel, 0);
  assert.equal(estadoDoOrbe({ ...escutando, microphone_threshold: 0, microphone_level: 50 }, {}, agora).nivel, 0);
  const semCaptura = { core_running: true, microphone_capturing: false, microphone_threshold: 100, microphone_level: 90 };
  assert.equal(estadoDoOrbe(semCaptura, {}, agora).nivel, 0);
});

test('o fundo estelar nunca fica parado, nem com movimento reduzido', async () => {
  const css = await readFile(new URL('../style.css', import.meta.url), 'utf8');
  assert.match(css, /@keyframes star-drift/);
  assert.match(css, /\.vignette::before\s*\{[^}]*animation:\s*star-drift/);
  const reduzido = css.slice(css.indexOf('(prefers-reduced-motion: reduce)'));
  assert.match(reduzido, /\.vignette::before\s*\{[^}]*star-drift/);

  const fonte = await readFile(new URL('../src/orb.js', import.meta.url), 'utf8');
  const inicio = fonte.indexOf('function criarCampo');
  const campo = fonte.slice(inicio, fonte.indexOf('function aoVisibilidade', inicio));
  assert.match(campo, /reduzir \? 0\.5 : 1/);
  assert.match(campo, /p\.x \+= passo \* 0\.45 \* p\.dir/);
});

test('o holograma mede a câmara, ocupa o espaço e não vira elipse', async () => {
  const css = await readFile(new URL('../style.css', import.meta.url), 'utf8');
  const camara = css.slice(css.indexOf('.chamber {'), css.indexOf('.chamber::after'));
  assert.match(camara, /container-type:\s*size/);
  const frame = css.slice(css.indexOf('.core-frame {'), css.indexOf('.core-frame canvas'));
  assert.match(frame, /--core-size:\s*clamp\(180px, min\(calc\(100cqh - 124px\), 76cqw, 620px\), 620px\)/);
  assert.match(css, /\.core-frame canvas\s*\{[^}]*width:\s*calc\(100%/);
  assert.match(css, /\.reticle\s*\{[^}]*width:\s*var\(--core-size\)/);
  assert.match(css, /\.state-word\s*\{[^}]*top:\s*calc\(50% \+ var\(--core-size\) \/ 2 \+ 8px\)/);

  const fonte = await readFile(new URL('../src/orb.js', import.meta.url), 'utf8');
  // sem o zoom, o cristal desenhado ocupava só ~1/6 do canvas
  const zoom = fonte.match(/const R2 = R \* ([0-9.]+);/);
  assert.ok(zoom && Number(zoom[1]) >= 1.3, 'o desenho 3d precisa preencher o canvas');
});

test('persona-cores expõe os 3 núcleos por personalidade e renderiza sem erro', async () => {
  assert.deepEqual(Object.keys(PERSONA_CORES), ['ultron', 'jarvis', 'visao']);
  assert.equal(PERSONA_CORES.ultron.accentColor, '#D92332');
  assert.equal(PERSONA_CORES.jarvis.accentColor, '#3E8FBF');
  assert.equal(PERSONA_CORES.visao.accentColor, '#F5A623');
  assert.equal(new Set(Object.values(PERSONA_CORES).map(p => p.geometry)).size, 3);

  assert.equal(normalizePersonaId('vision'), 'visao');
  assert.equal(normalizePersonaId('desconhecido'), 'ultron');
  assert.equal(personaIdFromTheme('amber'), 'visao');
  assert.equal(personaIdFromTheme('jarvis'), 'jarvis');

  const assertFinite = (op, ...vals) => {
    for (const v of vals) {
      assert.ok(Number.isFinite(v), `${op}: valor não finito ${v}`);
    }
  };
  const noop = () => {};
  const makeGrad = () => ({
    addColorStop: (offset, color) => {
      assertFinite('addColorStop', offset);
      assert.ok(offset >= 0 && offset <= 1, `offset fora de 0..1: ${offset}`);
      assert.match(String(color), /^rgba\(\d+,\s*\d+,\s*\d+,\s*[0-9.]+\)$/, `cor inválida: ${color}`);
    },
  });
  const mockCtx = {
    save: noop,
    restore: noop,
    translate: (x, y) => assertFinite('translate', x, y),
    rotate: (a) => assertFinite('rotate', a),
    scale: (x, y) => assertFinite('scale', x, y),
    beginPath: noop,
    closePath: noop,
    moveTo: (x, y) => assertFinite('moveTo', x, y),
    lineTo: (x, y) => assertFinite('lineTo', x, y),
    arc: (x, y, r, s, e) => {
      assertFinite('arc', x, y, r, s, e);
      assert.ok(r >= 0, `arc raio negativo: ${r}`);
    },
    ellipse: (x, y, rx, ry, rot, s, e) => {
      assertFinite('ellipse', x, y, rx, ry, rot, s, e);
      assert.ok(rx >= 0 && ry >= 0, `ellipse raio negativo`);
    },
    stroke: noop,
    fill: noop,
    fillRect: (x, y, w, h) => assertFinite('fillRect', x, y, w, h),
    createLinearGradient: (x0, y0, x1, y1) => {
      assertFinite('createLinearGradient', x0, y0, x1, y1);
      return makeGrad();
    },
    createRadialGradient: (x0, y0, r0, x1, y1, r1) => {
      assertFinite('createRadialGradient', x0, y0, r0, x1, y1, r1);
      assert.ok(r0 >= 0 && r1 >= 0, `createRadialGradient raio negativo`);
      return makeGrad();
    },
    fillStyle: '', strokeStyle: '', lineWidth: 1, lineCap: 'round', lineJoin: 'round',
    globalCompositeOperation: 'source-over', globalAlpha: 1,
  };

  for (const persona of ['ultron', 'jarvis', 'visao']) {
    paintStarfield(mockCtx, 320, 320, 1.5, { persona, energy: 0.6 });
    paintPersonaCore(mockCtx, 32, 32, 0.9, {
      persona,
      energy: 0.5,
      pulse: 0.4,
    });
    paintPersonaCore(mockCtx, 320, 320, 1.5, {
      persona,
      energy: 1.0,
      camRotX: 0.25,
      camRotY: -0.4,
      pulse: 0.35,
    });
    paintPersonaCore(mockCtx, 900, 460, 2.2, {
      persona,
      energy: 1.0,
      spinPhase: 1.25,
      coreSize: 320,
      camRotX: 0.2,
      camRotY: 0.3,
      pulse: 0.7,
      invasionState: { active: true, intensity: 0.9, progress: 0.6, color: '#3E8FBF' },
      fusionState: { active: true, intensity: 0.95, progress: 0.8 },
    });
  }

  const pkg = JSON.parse(await readFile(new URL('../../package.json', import.meta.url), 'utf8'));
  assert.ok(pkg.build.files.includes('site/src/persona-cores.js'));
});

test('núcleos giram de forma monotônica com desaceleração lenta estilo volante de motor', async () => {
  const [orbSrc, coresSrc, bootSrc] = await Promise.all([
    readFile(new URL('../src/orb.js', import.meta.url), 'utf8'),
    readFile(new URL('../src/persona-cores.js', import.meta.url), 'utf8'),
    readFile(new URL('../src/boot-screen.js', import.meta.url), 'utf8'),
  ]);

  assert.match(orbSrc, /rotPhase\s*\+=\s*dt\s*\*\s*rotVel/);
  assert.match(orbSrc, /alvoRotVel\s*>\s*rotVel\s*\?\s*2\.2\s*:\s*0\.68/);
  assert.match(orbSrc, /spinPhase:\s*rotPhase/);
  assert.match(coresSrc, /options\.spinPhase/);
  assert.match(bootSrc, /bootSpin\s*\+=\s*dt\s*\*\s*bootVel/);
});

test('tela principal, tela de boot e HUD flutuante conectam os núcleos 3D por personalidade', async () => {
  const [appSrc, bootSrc, hudSrc, orbSrc] = await Promise.all([
    readFile(new URL('../app.js', import.meta.url), 'utf8'),
    readFile(new URL('../src/boot-screen.js', import.meta.url), 'utf8'),
    readFile(new URL('../mini-hud.js', import.meta.url), 'utf8'),
    readFile(new URL('../src/orb.js', import.meta.url), 'utf8'),
  ]);

  assert.match(orbSrc, /paintPersonaCore\(/);
  assert.match(appSrc, /criarOrbe\(\$\('orbCanvas'\),\s*\{[^}]*interativo:\s*true/);
  assert.match(appSrc, /orb\.definirPersona\(/);
  assert.match(bootSrc, /paintPersonaCore\(/);
  assert.match(bootSrc, /personaIdFromTheme\(/);
  assert.match(hudSrc, /islandOrb\.definirPersona\(/);
  assert.match(hudSrc, /freeOrb\.definirPersona\(/);
});

test('cânone 3 cores Obsidian, shader gravitacional/shockwave, hooks setInvasionState/setFusionState e takeover 5.5s', async () => {
  assert.equal(OBSIDIAN_PALETTE.bgPrimary, '#07090D');
  assert.equal(OBSIDIAN_PALETTE.bgSecondary, '#080A0F');
  assert.equal(OBSIDIAN_PALETTE.surfaceSteel, '#252A30');
  assert.equal(THEME_TOKENS.jarvis.primaryHex, '#3E8FBF');
  assert.equal(cssVarsForTheme('jarvis')['--core-primary'], '#3E8FBF');

  assert.match(FLUID_GRID_FRAGMENT_SHADER, /gravWell/);
  assert.match(FLUID_GRID_FRAGMENT_SHADER, /shockBandPrimary/);
  assert.match(FLUID_GRID_FRAGMENT_SHADER, /shockBandEcho/);

  const shader = createFluidGridShader(null, '#3E8FBF');
  shader.resize(1280, 720, 1);
  shader.setCorePosition(0.3, 0.7);
  shader.triggerShockwave();
  shader.update(0.016, 0.4);
  shader.dispose();

  const [styleCss, miniCss, indexHtml, miniHtml, cinSrc, fusionJs] = await Promise.all([
    readFile(new URL('../style.css', import.meta.url), 'utf8'),
    readFile(new URL('../mini-hud.css', import.meta.url), 'utf8'),
    readFile(new URL('../index.html', import.meta.url), 'utf8'),
    readFile(new URL('../mini-hud.html', import.meta.url), 'utf8'),
    readFile(new URL('../src/synthesis-cinematics.js', import.meta.url), 'utf8'),
    readFile(new URL('../cinematics/vision_fusion.js', import.meta.url), 'utf8'),
  ]);

  for (const text of [styleCss, miniCss, cinSrc, fusionJs]) {
    assert.doesNotMatch(text, /#2B82FF/i);
    assert.doesNotMatch(text, /\b(?:edith|emerald)\b/i);
  }
  assert.match(styleCss, /#gridCanvas\s*\{[^}]*position:\s*fixed;[^}]*inset:\s*0;[^}]*width:\s*100vw;[^}]*height:\s*100vh;[^}]*z-index:\s*0;/s);
  assert.doesNotMatch(indexHtml, /Diga "Ei, Ultron"/);
  assert.doesNotMatch(miniHtml, /Diga "Ei, Ultron"|Pergunte ao Ultron|Comando rápido para Ultron/);

  // Hooks setInvasionState / setFusionState em criarOrbe (usando mocks mínimos de DOM)
  const prevWin = globalThis.window;
  const prevDoc = globalThis.document;
  const prevRO = globalThis.ResizeObserver;
  const prevRAF = globalThis.requestAnimationFrame;
  const prevCAF = globalThis.cancelAnimationFrame;
  try {
    globalThis.requestAnimationFrame = () => 1;
    globalThis.cancelAnimationFrame = () => {};
    globalThis.window = {
      matchMedia: () => ({ matches: false }),
      addEventListener: () => {},
      removeEventListener: () => {},
      devicePixelRatio: 1,
    };
    globalThis.document = {
      documentElement: { dataset: { theme: 'ultron' } },
      hidden: false,
      addEventListener: () => {},
      removeEventListener: () => {},
    };
    globalThis.ResizeObserver = class {
      observe() {}
      disconnect() {}
    };
    const fakeCanvas = {
      clientWidth: 320,
      clientHeight: 320,
      width: 320,
      height: 320,
      getContext: () => ({}),
      addEventListener: () => {},
      removeEventListener: () => {},
    };
    const orbe = criarOrbe(fakeCanvas, { modo: '3d', persona: 'ultron' });
    assert.equal(typeof orbe.setInvasionState, 'function');
    assert.equal(typeof orbe.setFusionState, 'function');
    assert.equal(orbe.setInvasionState({ stage: 2, intensity: 0.9 }).active, true);
    assert.equal(orbe.setFusionState({ act: 3, progress: 0.85 }).active, true);
    assert.equal(orbe.getAnimationHooks().invasionState.stage, 2);
    assert.equal(orbe.getAnimationHooks().fusionState.act, 3);
    orbe.setInvasionState(null);
    orbe.setFusionState(false);
    assert.deepEqual(orbe.getAnimationHooks(), { invasionState: null, fusionState: null });
    orbe.destruir();
  } finally {
    globalThis.window = prevWin;
    globalThis.document = prevDoc;
    globalThis.ResizeObserver = prevRO;
    globalThis.requestAnimationFrame = prevRAF;
    globalThis.cancelAnimationFrame = prevCAF;
  }

  // Takeover NEXUS_BACKUP default 5500ms e shockwave #3E8FBF
  assert.match(cinSrc, /durationMs\s*=\s*5500/);
  const invasionEvents = [];
  let shockColor = null;
  const fakeDoc = {
    documentElement: { dataset: {} },
    createElement: () => ({ className: '', textContent: '' }),
  };
  const fakeTerm = { children: [], replaceChildren() { this.children = []; }, append(n) { this.children.push(n); } };
  await runNexusBackupSequence({
    doc: fakeDoc,
    overlayEl: { hidden: true },
    terminalEl: fakeTerm,
    coreEl: { classList: { add() {}, remove() {} } },
    durationMs: 300,
    onInvasionState: s => invasionEvents.push(s),
    onTriggerShockwave: c => { shockColor = c; },
  });
  assert.equal(shockColor, '#3E8FBF');
  assert.equal(fakeTerm.children.length, 0);
  assert.ok(invasionEvents.some(e => e?.stage === 1));
  assert.ok(invasionEvents.some(e => e?.stage === 3));
  assert.equal(invasionEvents[invasionEvents.length - 1], null);
});
