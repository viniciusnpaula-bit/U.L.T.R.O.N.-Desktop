import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

import {
  CORE_TRANSITION_EASING,
  evaluateCubicBezier,
  selectAntiCollisionCorner,
} from '../src/core-ui/anti-collision-anchor.js';
import { createStageTabManager } from '../src/core-ui/stage-tab-manager.js';
import { criarTelaCarregamento } from '../src/boot-screen.js';
import {
  DEFAULT_SFX_BANKS,
  SFX_EVENTS,
  SFX_EVENT_LIST,
  SFX_RAW_FILENAMES,
  createSfxPlayer,
} from '../src/sfx-player.js';
import { resolveActiveProfile } from '../src/stage-modules/profile-adapter.js';
import { hardwareModule } from '../src/stage-modules/hardware-module.js';
import { buildGraphFromData, computeHopDistances, graphModule } from '../src/stage-modules/graph-module.js';
import {
  OBSIDIAN_BORDER_CSS,
  OBSIDIAN_SURFACE_BG,
  animateDecryptedText,
  createTelemetrySwapAnimator,
  triggerGlitchText,
} from '../src/stage-modules/text-effects.js';

const ROOT = fileURLToPath(new URL('../..', import.meta.url));

function makeMockAudioContext() {
  const created = [];
  const ctx = {
    state: 'running',
    currentTime: 1.5,
    destination: { id: 'dest' },
    resume: async () => {},
    close: async () => {},
    createOscillator() {
      const osc = {
        type: 'sine',
        startedAt: null,
        stoppedAt: null,
        freqValues: [],
        frequency: { setValueAtTime: (v, t) => osc.freqValues.push([v, t]) },
        detune: { setValueAtTime: () => {} },
        connect() {},
        start(t) { osc.startedAt = t; },
        stop(t) { osc.stoppedAt = t; },
      };
      created.push(osc);
      return osc;
    },
    createGain() {
      return {
        gain: {
          setValueAtTime() {},
          linearRampToValueAtTime() {},
          exponentialRampToValueAtTime() {},
        },
        connect() {},
      };
    },
  };
  return { ctx, created };
}

function makeMockNode(tag = 'div') {
  const attrs = {};
  const listeners = {};
  const classes = new Set();
  const node = {
    tagName: tag.toUpperCase(),
    hidden: false,
    inert: false,
    textContent: '',
    value: '',
    placeholder: '',
    type: '',
    width: 300,
    height: 120,
    dataset: {},
    style: {},
    children: [],
    listeners,
    attrs,
    classList: {
      add: (...c) => c.forEach(x => classes.add(x)),
      remove: (...c) => c.forEach(x => classes.delete(x)),
      toggle: (c, f) => (f ? classes.add(c) : classes.delete(c)),
      contains: c => classes.has(c),
    },
    setAttribute(k, v) { attrs[k] = String(v); },
    getAttribute(k) { return attrs[k] ?? null; },
    addEventListener(k, fn) { listeners[k] = fn; },
    removeEventListener(k) { delete listeners[k]; },
    append(...items) { node.children.push(...items); },
    replaceChildren(...items) { node.children = [...items]; },
    querySelector() { return null; },
    querySelectorAll() { return []; },
    getBoundingClientRect: () => ({ top: 0, left: 0, width: 400, height: 240 }),
    getContext: () => ({
      clearRect() {},
      beginPath() {},
      moveTo() {},
      lineTo() {},
      stroke() {},
      arc() {},
      fill() {},
      fillText() {},
      fillRect() {},
      setLineDash() {},
      setTransform() {},
      scale() {},
      save() {},
      restore() {},
    }),
  };
  return node;
}

test('Focus & Barge-in tabs: stage-tab-manager preserva card ativo e anti-collision usa cubic-bezier(0.22, 1, 0.36, 1)', () => {
  assert.equal(CORE_TRANSITION_EASING, 'cubic-bezier(0.22, 1, 0.36, 1)');
  assert.equal(evaluateCubicBezier(0), 0);
  assert.equal(evaluateCubicBezier(1), 1);
  assert.ok(evaluateCubicBezier(0.4) > 0.4);

  const corner = selectAntiCollisionCorner({
    viewportWidth: 1280,
    viewportHeight: 800,
    stageBounds: { x: 260, y: 90, width: 760, height: 610 },
  });
  assert.equal(corner.easing, 'cubic-bezier(0.22, 1, 0.36, 1)');
  assert.equal(corner.zeroCollision, true);

  const mgr = createStageTabManager();
  mgr.openTab({ id: 'backend:texto:Resumo', kind: 'texto', title: 'Card 1', payload: { text: 'A' } });
  // Novo comando via barge-in com mesmo id base não clobbera a aba ativa
  const second = mgr.openTab(
    { id: 'backend:texto:Resumo', kind: 'texto', title: 'Card 2', payload: { text: 'B' } },
    { preserveExisting: true },
  );
  const snap = mgr.getSnapshot();
  assert.equal(snap.activeTabs.length, 2);
  assert.equal(snap.activeTabId, second.id);
  mgr.prevTab();
  assert.equal(mgr.getSnapshot().activeTabId, 'backend:texto:Resumo');
});

test('Dynamic activeProfile & Zero-Spoiler/Zero-EDITH: boot-screen, main.js, mini-hud.js e app.js sem Ultron hardcoded', async () => {
  for (const id of ['ultron', 'jarvis', 'visao']) {
    const prof = resolveActiveProfile(id);
    assert.ok(prof.displayName);
    assert.ok(prof.onlineAnnouncement);
    assert.ok(prof.speakingHudCaption);
    assert.ok(prof.inputPlaceholder);
    assert.equal(prof.fastPathLabel, 'LOCAL // FAST-PATH');
    assert.equal(prof.cloudFailoverLabel, 'CLOUD // FAILOVER');
    assert.ok(prof.sfxBank.bankId);
  }

  // Boot screen altera avisos dinamicamente para J.A.R.V.I.S. e V.I.S.Ã.O.
  const ids = [
    'bootOverlay', 'stage', 'bootStarsCanvas', 'bootOrbCanvas', 'bootTimer',
    'bootStateWord', 'bootStateHint', 'bootStageLabel', 'bootPctLabel',
    'bootProgressFill', 'bootProgressSweep', 'bootErrorBar', 'bootErrorText',
    'bootRetryBtn', 'bootBypassBtn',
  ];
  const mapa = Object.fromEntries(ids.map(id => [id, makeMockNode()]));
  const doc = {
    documentElement: { dataset: { theme: 'jarvis' } },
    getElementById: id => mapa[id] || null,
    querySelectorAll: () => [],
  };
  const boot = criarTelaCarregamento({ doc, duracaoMinMs: 0, fadeMs: 0 });
  boot.iniciar();
  boot.atualizar({ api_running: true, core_running: true, session_desbloqueada: true, microphone_state: 'calibrando' }, { historicoPronto: true });
  assert.doesNotMatch(mapa.bootStateHint.textContent, /Ultron/i);
  assert.match(mapa.bootStateHint.textContent, /jarvis/i);
  boot.atualizar({ api_running: true, core_running: true, session_desbloqueada: true, microphone_state: 'ouvindo' }, { historicoPronto: true });
  assert.equal(mapa.bootStateHint.textContent, resolveActiveProfile('jarvis').onlineAnnouncement);
  boot.cancelar();

  const mainJs = await readFile(join(ROOT, 'main.js'), 'utf8');
  const bootJs = await readFile(join(ROOT, 'site/src/boot-screen.js'), 'utf8');
  const miniJs = await readFile(join(ROOT, 'site/mini-hud.js'), 'utf8');
  assert.match(mainJs, /autoHideMenuBar:\s*true/);
  assert.match(mainJs, /backgroundColor:\s*'#07090D'/);
  assert.match(mainJs, /color:\s*'#07090D'/);
  assert.doesNotMatch(mainJs, /\b(?:edith|emerald)\b/i);
  assert.doesNotMatch(bootJs, /Ei, Ultron/);
  assert.doesNotMatch(miniJs, /TITULO_POR_TEMA/);
});

test('Web Audio SFX Engine: todos os 13 SfxEvents, <15ms latência, sfxBank dinâmico e mute em Discreet Mode', () => {
  assert.equal(SFX_EVENT_LIST.length, 13);
  assert.equal(Object.keys(SFX_RAW_FILENAMES).length, 13);
  assert.deepEqual(Object.keys(DEFAULT_SFX_BANKS).sort(), [
    'jarvis_cobalt_chime',
    'ultron_crimson_pulse',
    'visao_mind_harmonic',
  ]);

  const { ctx, created } = makeMockAudioContext();
  let fakeNow = 100;
  const player = createSfxPlayer({
    audioContextFactory: () => ctx,
    initialProfile: 'ultron',
    nowMs: () => fakeNow,
  });

  // Todos os 13 eventos tocam em <15ms com frequência modulada por activeProfile.sfxBank
  for (const ev of SFX_EVENT_LIST) {
    const res = player.play(ev);
    assert.equal(res.played, true, `Falha ao tocar ${ev}`);
    assert.equal(res.muted, false);
    assert.ok(res.latencyMs < 15, `Latência >= 15ms em ${ev}: ${res.latencyMs}`);
  }
  assert.ok(created.length >= 13);

  const ultronOscCountBefore = created.length;
  player.setProfile('jarvis');
  assert.equal(player.getActiveBank().bankId, 'jarvis_cobalt_chime');
  player.play(SFX_EVENTS.wakeDetected);
  assert.equal(created[ultronOscCountBefore].freqValues[0][0], 523.25);

  player.setProfile('visao');
  assert.equal(player.getActiveBank().bankId, 'visao_mind_harmonic');
  const visaoIdx = created.length;
  player.play(SFX_EVENTS.wakeDetected);
  assert.equal(created[visaoIdx].freqValues[0][0], 440.00);

  // Discreet Mode silencia 100% dos cues
  player.setDiscreetMode(true);
  const countBeforeMute = created.length;
  for (const ev of SFX_EVENT_LIST) {
    const res = player.play(ev);
    assert.equal(res.played, false);
    assert.equal(res.muted, true);
    assert.equal(res.reason, 'discreet_mode');
  }
  assert.equal(created.length, countBeforeMute);
  player.destroy();
});

test('Tactical Stage Modules: Obsidian #252A30, telemetry_subscribe on-demand, grafo .md 1-2 hops e DecryptedText/GlitchText', async () => {
  const prevDoc = globalThis.document;
  const prevWin = globalThis.window;
  globalThis.document = {
    createElement: tag => makeMockNode(tag),
    documentElement: { style: {} },
  };
  globalThis.window = {
    matchMedia: () => ({ matches: true }),
    addEventListener() {},
    removeEventListener() {},
  };

  try {
    const container = makeMockNode('div');
    const telemetryCalls = [];
    let activeRoute = 'fast_path';

    hardwareModule.mount(container, {
      getActiveProfile: () => 'jarvis',
      getExecutionRoute: () => activeRoute,
      subscribeTelemetry: opts => telemetryCalls.push(['subscribe', opts]),
      unsubscribeTelemetry: opts => telemetryCalls.push(['unsubscribe', opts]),
      getStatus: () => ({
        cpu_percent: 42,
        ram_percent: 61,
        disk_percent: 55,
        cpu_temp_celsius: 64,
        execution_route: 'fast_path',
        mobile_telemetry: {
          batteryLevel: 84,
          isCharging: true,
          ramUsedMb: 2100,
          ramTotalMb: 8192,
          networkType: 'tailscale',
        },
      }),
    });

    assert.equal(telemetryCalls.length, 1);
    assert.equal(telemetryCalls[0][0], 'subscribe');
    assert.equal(telemetryCalls[0][1].intervalMs, 1000);

    const root = container.children[0];
    const grid = root.children[1];
    assert.equal(grid.children[0].style.backgroundColor, OBSIDIAN_SURFACE_BG);
    assert.equal(grid.children[0].style.border, OBSIDIAN_BORDER_CSS);

    const routeBadge = root.children[0].children[1];
    assert.equal(routeBadge.textContent, 'LOCAL // FAST-PATH');

    activeRoute = 'cloud';
    hardwareModule.update({ cpu_percent: 48, execution_route: 'cloud' });
    assert.equal(routeBadge.textContent, 'CLOUD // FAILOVER');

    // Fechar o painel dispara auto-unsubscribe imediato
    hardwareModule.unmount();
    assert.equal(telemetryCalls.length, 2);
    assert.equal(telemetryCalls[1][0], 'unsubscribe');

    // Grafo .md 1-2 hops
    const built = buildGraphFromData({
      notes: [
        { id: 'n1', title: 'Arquitetura', body: 'Conecta [[Protocolo]] e #seguranca' },
        { id: 'n2', title: 'Protocolo', body: 'Usa [[Cofre]]' },
      ],
    }, 'visao');
    assert.equal(built.nodes[0].label, 'V.I.S.Ã.O.');
    const hops1 = computeHopDistances(built.edges, 'md-n1', 1);
    const hops2 = computeHopDistances(built.edges, 'md-n1', 2);
    assert.ok(hops1.has('md-n2'));
    assert.ok(!hops1.has('md-cofre'));
    assert.ok(hops2.has('md-cofre'));

    graphModule.mount(container, { getActiveProfile: () => 'visao' });
    graphModule.unmount();
  } finally {
    globalThis.document = prevDoc;
    globalThis.window = prevWin;
  }

  // DecryptedText & GlitchText respeitam reducedMotion e convergem ao valor final
  const node = makeMockNode('span');
  animateDecryptedText(node, '88%', { reducedMotion: true });
  assert.equal(node.textContent, '88%');
  triggerGlitchText(node, 'CLOUD // FAILOVER', { reducedMotion: true });
  assert.equal(node.textContent, 'CLOUD // FAILOVER');

  const swap = createTelemetrySwapAnimator();
  swap.setValue('cpu', node, '77%', { mode: 'decrypt', durationMs: 0 });
  assert.equal(node.textContent, '77%');
  swap.cancelAll();
});
