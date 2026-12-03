import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile, readdir } from 'node:fs/promises';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

import {
  CORE_STATES,
  CORNERS,
  DEFAULT_SPRING,
  GLOBAL_ANTI_CHATBOT_RULES,
  PROFILES_CONFIG,
  THEME_TOKENS,
  buildProfileSystemPrompt,
  computeCoreState,
  createCoreStateMachine,
  createStageTabManager,
  cssVarsForTheme,
  getThemeTokens,
  listThemeProfiles,
  matchLocalFastPath,
  parseVoiceIntent,
  selectAntiCollisionCorner,
  stepSpring,
} from '../src/core-ui/index.js';
import { estadoDoOrbe } from '../src/orb.js';
import {
  FLUID_GRID_VERTEX_SHADER,
  FLUID_GRID_FRAGMENT_SHADER,
  hexToRgbFloat,
  createFluidGridShader,
} from '../src/fluid-grid-shader.js';
import { STAGE_MODULES, getStageModule, listStageModules } from '../src/stage-modules/index.js';

const ROOT = fileURLToPath(new URL('../..', import.meta.url));

test('theme tokens: 3 perfis HUD com grid e alertas definidos', () => {
  const profiles = listThemeProfiles();
  assert.equal(profiles.length, 3);
  const keys = profiles.map(p => p.id);
  assert.deepEqual(keys.sort(), ['jarvis', 'ultron', 'visao'].sort());

  const ultron = getThemeTokens('ULTRON');
  assert.equal(ultron.cssTheme, 'ultron');
  assert.equal(ultron.gridLine, '#BFC7CE');
  assert.equal(ultron.primary, '#D92332');
  assert.equal(ultron.gridBg, '#1A1D21');

  const visao = getThemeTokens('visão');
  assert.equal(visao.id, 'visao');
  assert.equal(visao.cssTheme, 'amber');

  const vars = cssVarsForTheme('JARVIS');
  assert.equal(vars['--core-primary'], THEME_TOKENS.jarvis.primary);
  assert.equal(vars['--core-accent'], THEME_TOKENS.jarvis.accent);
  assert.equal(THEME_TOKENS.jarvis.borderStyle, 'orbital');
});

test('core state machine: transições IDLE_CENTER, LISTENING, DOCKED_CORNER e TACTICAL_FULL', () => {
  assert.equal(computeCoreState({ layoutMode: 'tactical', hasActiveStage: false, isListening: false }), CORE_STATES.TACTICAL_FULL);
  assert.equal(computeCoreState({ layoutMode: 'focus', hasActiveStage: false, isListening: false }), CORE_STATES.IDLE_CENTER);
  assert.equal(computeCoreState({ layoutMode: 'focus', hasActiveStage: false, isListening: true }), CORE_STATES.LISTENING);
  assert.equal(computeCoreState({ layoutMode: 'focus', hasActiveStage: true, isListening: false }), CORE_STATES.DOCKED_CORNER);
  assert.equal(computeCoreState({ layoutMode: 'tactical', hasActiveStage: true, isListening: false }), CORE_STATES.DOCKED_CORNER);

  const sm = createCoreStateMachine();
  assert.equal(sm.getState(), CORE_STATES.TACTICAL_FULL);
  sm.transition({ layoutMode: 'focus', hasActiveStage: false, isListening: false });
  assert.equal(sm.getState(), CORE_STATES.IDLE_CENTER);
  sm.transition({ layoutMode: 'focus', hasActiveStage: true });
  assert.equal(sm.getState(), CORE_STATES.DOCKED_CORNER);
  sm.transition({ layoutMode: 'tactical', hasActiveStage: false });
  assert.equal(sm.getState(), CORE_STATES.TACTICAL_FULL);
});

test('anti-collision anchor & spring: evita sobreposição e restringe mobile ao topo', () => {
  const viewport = { width: 1280, height: 800 };
  const stageBounds = { left: 260, top: 90, right: 1020, bottom: 700, width: 760, height: 610 };
  const corner = selectAntiCollisionCorner({ viewport, stageBounds, previousCorner: CORNERS.TOP_RIGHT });
  assert.ok([CORNERS.TOP_LEFT, CORNERS.TOP_RIGHT, CORNERS.BOTTOM_LEFT, CORNERS.BOTTOM_RIGHT].includes(corner.id));
  assert.equal(corner.scale, 0.32);

  // Quando preferredCorner está travado, mantém o mesmo canto sem re-sortear
  const locked = selectAntiCollisionCorner({
    viewportWidth: 1280,
    viewportHeight: 800,
    lastCorner: 'BOTTOM_LEFT',
    preferredCorner: 'BOTTOM_LEFT',
  });
  assert.equal(locked.corner, 'BOTTOM_LEFT');

  // Mobile (< 768px): apenas cantos superiores são permitidos
  for (let i = 0; i < 4; i++) {
    const mobileCorner = selectAntiCollisionCorner({
      viewport: { width: 390, height: 844 },
      stageBounds: { left: 16, top: 140, right: 374, bottom: 720, width: 358, height: 580 },
      previousCorner: CORNERS.BOTTOM_RIGHT,
    });
    assert.ok(mobileCorner.id === CORNERS.TOP_LEFT || mobileCorner.id === CORNERS.TOP_RIGHT);
  }

  // Spring physics converge até repouso
  assert.equal(DEFAULT_SPRING.stiffness, 180);
  let val = 0;
  let vel = 0;
  let settled = false;
  for (let step = 0; step < 300; step++) {
    const res = stepSpring(val, 240, vel, 0.016);
    val = res.value;
    vel = res.velocity;
    settled = res.settled;
    if (settled) break;
  }
  assert.equal(settled, true);
  assert.ok(Math.abs(val - 240) < 0.6);
});

test('stage tab manager: múltiplos módulos e histórico não-destrutivo', () => {
  const mgr = createStageTabManager();
  mgr.openTab({ id: 'mod:graph', kind: 'graph', title: 'Grafo', icon: '◈' });
  mgr.openTab({ id: 'mod:hardware', kind: 'hardware', title: 'Hardware', icon: '▣' });
  mgr.openTab({ id: 'mod:notes', kind: 'notes', title: 'Notas', icon: '≡' });

  let snap = mgr.getSnapshot();
  assert.equal(snap.activeTabs.length, 3);
  assert.equal(snap.activeTabId, 'mod:notes');

  mgr.prevTab();
  assert.equal(mgr.getSnapshot().activeTabId, 'mod:hardware');
  mgr.nextTab();
  assert.equal(mgr.getSnapshot().activeTabId, 'mod:notes');
  mgr.nextTab();
  assert.equal(mgr.getSnapshot().activeTabId, 'mod:graph');

  mgr.closeTab('mod:hardware');
  snap = mgr.getSnapshot();
  assert.equal(snap.activeTabs.length, 2);
  assert.equal(snap.closedHistory[0].id, 'mod:hardware');

  mgr.reopenFromHistory('mod:hardware');
  snap = mgr.getSnapshot();
  assert.equal(snap.activeTabs.length, 3);
  assert.equal(snap.activeTabId, 'mod:hardware');

  mgr.closeAll();
  snap = mgr.getSnapshot();
  assert.equal(snap.activeTabs.length, 0);
  assert.ok(snap.closedHistory.length >= 3);
});

test('voice intent parser: reconhece módulos, abas, modo foco e limpeza', () => {
  assert.deepEqual(parseVoiceIntent('abrir o grafo de informações'), { type: 'OPEN_MODULE', moduleId: 'graph' });
  assert.deepEqual(parseVoiceIntent('mostrar monitoramento de hardware do PC'), { type: 'OPEN_MODULE', moduleId: 'hardware' });
  assert.deepEqual(parseVoiceIntent('abrir mapa'), { type: 'OPEN_MODULE', moduleId: 'map' });
  assert.deepEqual(parseVoiceIntent('abrir agenda e notas'), { type: 'OPEN_MODULE', moduleId: 'notes' });
  assert.deepEqual(parseVoiceIntent('abrir player de mídia'), { type: 'OPEN_MODULE', moduleId: 'media' });
  assert.equal(parseVoiceIntent('próxima aba').type, 'NEXT_TAB');
  assert.equal(parseVoiceIntent('aba anterior').type, 'PREV_TAB');
  assert.equal(parseVoiceIntent('fechar tudo').type, 'CLEAR_STAGE');
  assert.deepEqual(parseVoiceIntent('ativar modo foco'), { type: 'SET_MODE', mode: 'focus' });
  assert.deepEqual(parseVoiceIntent('ativar modo tático'), { type: 'SET_MODE', mode: 'tactical' });
  assert.deepEqual(parseVoiceIntent('traçar rota para Brasília'), {
    type: 'MODULE_COMMAND',
    moduleId: 'map',
    action: 'route',
    destination: 'Brasília',
  });
});

test('stage modules: todos implementam IStageModule sem innerHTML', () => {
  const mods = listStageModules();
  assert.equal(mods.length, 5);
  for (const kind of ['graph', 'hardware', 'map', 'notes', 'media']) {
    const mod = getStageModule(kind);
    assert.ok(mod, `módulo ${kind} ausente`);
    assert.equal(typeof mod.mount, 'function');
    assert.equal(typeof mod.update, 'function');
    assert.equal(typeof mod.unmount, 'function');
    assert.equal(typeof mod.handleVoiceCommand, 'function');
    assert.ok(STAGE_MODULES[kind]);
  }
});

test('CSP e paridade de DOM/build entre index.html, preview.html e package.json', async () => {
  const indexHtml = await readFile(join(ROOT, 'site/index.html'), 'utf8');
  const previewHtml = await readFile(join(ROOT, 'site/preview.html'), 'utf8');
  const pkg = JSON.parse(await readFile(join(ROOT, 'package.json'), 'utf8'));

  for (const id of [
    'windowDragBar',
    'focusTopAccent',
    'gridCanvas',
    'voicePill',
    'voicePillWave',
    'voicePillIcon',
    'voicePillText',
    'voicePillBadge',
    'voicePillClose',
    'focusDock',
    'dockPagination',
    'dockModeToggle',
    'dockHistoryToggle',
    'dockMediaToggle',
    'dockConfigToggle',
    'dockHistoryPopover',
    'dockMediaPopover',
    'dockConfigPopover',
  ]) {
    assert.ok(indexHtml.includes(`id="${id}"`), `index.html sem #${id}`);
    assert.ok(previewHtml.includes(`id="${id}"`), `preview.html sem #${id}`);
  }

  for (const rel of [
    'site/src/core-ui/index.js',
    'site/src/core-ui/profiles-config.js',
    'site/src/core-ui/local-fast-path.js',
    'site/src/fluid-grid-shader.js',
    'site/src/reactive-grid.js',
    'site/src/adaptive-stage.js',
    'site/src/stage-modules/index.js',
  ]) {
    assert.ok(pkg.build.files.includes(rel), `package.json build.files sem ${rel}`);
  }

  // Nenhum arquivo novo pode usar innerHTML / outerHTML / eval
  const dirs = [
    join(ROOT, 'site/src/core-ui'),
    join(ROOT, 'site/src/stage-modules'),
  ];
  const files = [
    join(ROOT, 'site/src/fluid-grid-shader.js'),
    join(ROOT, 'site/src/reactive-grid.js'),
    join(ROOT, 'site/src/adaptive-stage.js'),
  ];
  for (const d of dirs) {
    for (const name of await readdir(d)) {
      if (name.endsWith('.js')) files.push(join(d, name));
    }
  }
  for (const f of files) {
    const src = await readFile(f, 'utf8');
    assert.equal(/\.innerHTML\s*=|\.outerHTML\s*=|\beval\s*\(/.test(src), false, `CSP violation em ${f}`);
  }
});

test('perfis: estadoDoOrbe sincroniza texto dinâmico entre ULTRON, JARVIS e VISÃO', () => {
  const agora = 1000;
  assert.equal(estadoDoOrbe({ core_running: true, speaking: true }, {}, agora, 'ultron').dica, 'O ULTRON está falando.');
  assert.equal(estadoDoOrbe({ core_running: true, speaking: true }, {}, agora, 'jarvis').dica, 'O JARVIS está falando.');
  assert.equal(estadoDoOrbe({ core_running: true, speaking: true }, {}, agora, 'visao').dica, 'O VISÃO está falando.');

  assert.match(estadoDoOrbe({ core_running: true }, {}, agora, 'jarvis').dica, /Jarvis/i);
  assert.match(estadoDoOrbe({ core_running: true }, {}, agora, 'visao').dica, /Visão/i);
});

test('layout inquebrável: main.js oculta menu nativo e style.css aplica camadas fixas no Modo Foco', async () => {
  const mainJs = await readFile(join(ROOT, 'main.js'), 'utf8');
  assert.match(mainJs, /titleBarStyle:\s*'hidden'/);
  assert.match(mainJs, /titleBarOverlay:/);
  assert.match(mainJs, /setMenuBarVisibility\(false\)/);
  assert.match(mainJs, /Menu\.setApplicationMenu\(null\)/);

  const css = await readFile(join(ROOT, 'site/style.css'), 'utf8');
  assert.match(css, /:root\[data-ui-mode="focus"\]\s+\.bridge\s*\{[^}]*visibility:\s*hidden/s);
  assert.match(css, /:root\[data-ui-mode="focus"\]\s+\.chamber\s*\{[^}]*width:\s*100vw;[^}]*height:\s*100vh;/s);
  assert.match(css, /:root\[data-ui-mode="focus"\]\s+\.palco\s*\{[^}]*\bheight:\s*min\(/s);
  assert.match(css, /:root\[data-ui-mode="focus"\]\s+\.console-hull\s+\.verbs/);
  assert.match(css, /:root\[data-ui-mode="focus"\]\s+\.console-hull\s+\.reply/);
});

test('profiles-config e local-fast-path: prompts anti-chatbot, perfis e roteamento rápido', () => {
  assert.match(GLOBAL_ANTI_CHATBOT_RULES, /REGRAS GLOBAIS DE RESPOSTA/);
  assert.equal(Object.keys(PROFILES_CONFIG).length, 3);
  const ultronPrompt = buildProfileSystemPrompt('ultron');
  const jarvisPrompt = buildProfileSystemPrompt('jarvis');
  assert.match(ultronPrompt, /\[PERFIL: ULTRON\]/);
  assert.match(jarvisPrompt, /\[PERFIL: JARVIS\]/);

  const uiFocus = matchLocalFastPath('modo foco', 'ultron');
  assert.equal(uiFocus.layer, 'ui');
  assert.equal(uiFocus.intent.type, 'SET_MODE');
  assert.equal(uiFocus.intent.mode, 'focus');

  const sw = matchLocalFastPath('trocar para Jarvis', 'ultron');
  assert.equal(sw.layer, 'ui');
  assert.equal(sw.intent.type, 'SWITCH_PROFILE');
  assert.equal(sw.intent.profileId, 'jarvis');

  const sysMedia = matchLocalFastPath('pausar música', 'jarvis');
  assert.equal(sysMedia.layer, 'system');
  assert.equal(sysMedia.action, 'media_pause');
  assert.match(sysMedia.confirmation, /senhor/i);

  assert.equal(matchLocalFastPath('abrir navegador e explicar por que existe latência?', 'ultron'), null);
});

test('game-aware: orb, reactive-grid, adaptive-stage e app.js pausam render em tela cheia', async () => {
  const orbSrc = await readFile(join(ROOT, 'site/src/orb.js'), 'utf8');
  const gridSrc = await readFile(join(ROOT, 'site/src/reactive-grid.js'), 'utf8');
  const stageSrc = await readFile(join(ROOT, 'site/src/adaptive-stage.js'), 'utf8');
  const appSrc = await readFile(join(ROOT, 'site/app.js'), 'utf8');

  assert.match(orbSrc, /definirPausaJogo/);
  assert.match(gridSrc, /setGamePaused/);
  assert.match(stageSrc, /setGamePaused/);
  assert.match(appSrc, /data\.fullscreen_active === true/);
});

test('fluid-grid-shader: shaders GLSL possuem fluidez orgânica, ripple, shockwave e vinheta', async () => {
  assert.match(FLUID_GRID_VERTEX_SHADER, /gl_Position\s*=\s*vec4\(aPosition,\s*0\.999,\s*1\.0\)/);
  for (const token of ['uTime', 'uResolution', 'uCorePos', 'uAudioLevel', 'uShockProgress', 'uColor', 'gridDensity', 'vignette']) {
    assert.ok(FLUID_GRID_FRAGMENT_SHADER.includes(token), `Fragment shader sem ${token}`);
  }
  const [r, g, b] = hexToRgbFloat('#00A8FF');
  assert.equal(r, 0);
  assert.ok(Math.abs(g - 168 / 255) < 0.001);
  assert.equal(b, 1);

  const shader = createFluidGridShader(null, '#D92332');
  assert.equal(shader.isWebGL(), false);
  shader.resize(1440, 900, 1);
  shader.setProfileColor('#00A8FF');
  shader.setCorePosition(0.25, 0.75);
  shader.triggerShockwave();
  shader.update(0.016, 0.5);
  shader.dispose();

  const css = await readFile(join(ROOT, 'site/style.css'), 'utf8');
  assert.equal(/\.ultron-grid-layer\s*\{[^}]*linear-gradient/s.test(css), false);

  const stageSrc = await readFile(join(ROOT, 'site/src/adaptive-stage.js'), 'utf8');
  assert.match(stageSrc, /preferredCorner:\s*lockedCorner/);
});
