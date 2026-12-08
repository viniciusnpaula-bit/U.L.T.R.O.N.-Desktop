import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';
import { createSvgIcon } from '../src/stage-modules/svg-icons.js';

const require = createRequire(import.meta.url);
const { createApiClient } = require('../../api.js');

const ROOT = fileURLToPath(new URL('../..', import.meta.url));

test('Lote 3 API client: setKeepAwake e shelfDrop validam entrada e payload', async () => {
  const calls = [];
  const client = createApiClient({
    baseUrl: 'http://127.0.0.1:3900',
    token: 't'.repeat(32),
    fetchImpl: async (url, init) => {
      calls.push({ url, method: init.method, body: JSON.parse(init.body || '{}') });
      return {
        ok: true,
        status: 200,
        async text() { return JSON.stringify({ ok: true }); },
      };
    },
  });

  await client.setKeepAwake(true);
  await client.shelfDrop('obsidian', ['C:\\nota.txt']);

  assert.equal(calls[0].url, 'http://127.0.0.1:3900/api/v1/system/keep-awake');
  assert.deepEqual(calls[0].body, { enabled: true });
  assert.equal(calls[1].url, 'http://127.0.0.1:3900/api/v1/island/shelf');
  assert.deepEqual(calls[1].body, { action: 'obsidian', paths: ['C:\\nota.txt'] });

  assert.throws(() => client.setKeepAwake('yes'), TypeError);
  assert.throws(() => client.shelfDrop('bad', ['C:\\a.txt']), TypeError);
  assert.throws(() => client.shelfDrop('analyze', []), TypeError);
  assert.throws(() => client.shelfDrop('analyze', ['1', '2', '3', '4', '5', '6']), TypeError);
});

test('Lote 3 Preload/Main/Mock: webUtils.getPathForFile, drag state e paridade de canais', async () => {
  const miniPreload = await readFile(join(ROOT, 'mini-preload.js'), 'utf8');
  const preload = await readFile(join(ROOT, 'preload.js'), 'utf8');
  const mainJs = await readFile(join(ROOT, 'main.js'), 'utf8');
  const mockJs = await readFile(join(ROOT, 'site/preview-mock.js'), 'utf8');

  assert.match(miniPreload, /webUtils\.getPathForFile/);
  assert.match(miniPreload, /setDragActive/);
  assert.match(miniPreload, /submitShelfDrop/);
  assert.match(miniPreload, /setKeepAwake/);
  assert.match(preload, /setKeepAwake/);
  assert.match(mockJs, /setKeepAwake/);
  assert.match(mockJs, /submitShelfDrop/);

  assert.match(mainJs, /miniDragActive/);
  assert.match(mainJs, /ipcMain\.on\('hud:drag-state'/);
  assert.match(mainJs, /ipcMain\.handle\('hud:shelf-drop'/);
  assert.match(mainJs, /ipcMain\.handle\('system:keep-awake'/);
});

test('Lote 3 Renderer UI: Shelf 3 zonas, Keep-Awake, Timer zero idle ticking, Notices e zero innerHTML', async () => {
  const miniHtml = await readFile(join(ROOT, 'site/mini-hud.html'), 'utf8');
  const miniCss = await readFile(join(ROOT, 'site/mini-hud.css'), 'utf8');
  const miniJs = await readFile(join(ROOT, 'site/mini-hud.js'), 'utf8');

  for (const id of [
    'islandTimerPill',
    'islandTimerText',
    'islandKeepAwakeBtn',
    'islandShelf',
    'shelfAnalyzeLabel',
    'islandNotices',
  ]) {
    assert.ok(miniHtml.includes(`id="${id}"`), `Faltando #${id} em mini-hud.html`);
  }
  for (const action of ['analyze', 'obsidian', 'mobile']) {
    assert.ok(miniHtml.includes(`data-shelf-action="${action}"`), `Faltando zona ${action}`);
  }

  assert.match(miniCss, /\.island\[data-shelf="true"\]/);
  assert.match(miniCss, /\.island-notices/);
  assert.match(miniJs, /island:live_activity/);
  assert.match(miniJs, /island:notices/);
  assert.match(miniJs, /island:shelf_drop/);
  assert.match(miniJs, /mobile_bridge_disconnected/);
  assert.match(miniJs, /activeProfileCfg\.shortDockLabel/);
  assert.match(miniJs, /pararTimerInterval/);
  assert.equal(/\.innerHTML\s*=|\.outerHTML\s*=|\beval\s*\(/.test(miniJs), false);
  assert.doesNotMatch(miniJs, /\b(?:edith|emerald)\b/i);
});

test('Lote 3 SVG icons usam createElementNS e stroke-width 1.5 sem emojis', () => {
  const origDoc = globalThis.document;
  globalThis.document = {
    createElementNS(_ns, tag) {
      return {
        tagName: tag,
        attrs: {},
        children: [],
        setAttribute(k, v) { this.attrs[k] = v; },
        appendChild(c) { this.children.push(c); },
      };
    },
  };
  try {
    for (const iconName of ['sun', 'folder', 'smartphone', 'sparkles', 'bell', 'wifiOff']) {
      const svg = createSvgIcon(iconName, { size: 14 });
      assert.equal(svg.attrs['stroke-width'], '1.5');
      assert.ok(svg.children.length > 0, `Ícone ${iconName} vazio`);
    }
  } finally {
    globalThis.document = origDoc;
  }
});
