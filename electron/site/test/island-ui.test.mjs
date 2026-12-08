import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';
import { resolveActiveProfile } from '../src/stage-modules/profile-adapter.js';
import { createSvgIcon } from '../src/stage-modules/svg-icons.js';

const require = createRequire(import.meta.url);
const { createApiClient } = require('../../api.js');

const ROOT = fileURLToPath(new URL('../..', import.meta.url));

test('Estética Obsidian, CSP fechada, zero scrollbars nativos e paridade index/preview/package', async () => {
  const css = await readFile(join(ROOT, 'site/mini-hud.css'), 'utf8');
  const miniHtml = await readFile(join(ROOT, 'site/mini-hud.html'), 'utf8');
  const indexHtml = await readFile(join(ROOT, 'site/index.html'), 'utf8');
  const previewHtml = await readFile(join(ROOT, 'site/preview.html'), 'utf8');
  const pkg = JSON.parse(await readFile(join(ROOT, 'package.json'), 'utf8'));

  assert.match(css, /rgba\(8,\s*11,\s*16,\s*0\.78\)/);
  assert.match(css, /backdrop-filter:\s*blur\(24px\)/);
  assert.match(css, /rgba\(255,\s*255,\s*255,\s*0\.10\)/);
  assert.match(css, /font-variant-numeric:\s*tabular-nums/);
  assert.match(css, /cubic-bezier\(0\.22,\s*1,\s*0\.36,\s*1\)/);
  assert.match(css, /appearance:\s*none/);
  assert.match(css, /::-webkit-scrollbar\s*\{\s*width:\s*4px/);
  assert.match(css, /::-webkit-scrollbar-button\s*\{\s*display:\s*none/);
  assert.match(css, /--core:\s*#D92332/);
  assert.match(css, /--core:\s*#3E8FBF/);
  assert.match(css, /--core:\s*#F5A623/);

  for (const html of [miniHtml, indexHtml, previewHtml]) {
    assert.match(html, /connect-src 'none'/);
  }

  const ids = html => new Set([...html.matchAll(/\sid="([^"]+)"/g)].map(m => m[1]));
  const missing = [...ids(indexHtml)].filter(id => !ids(previewHtml).has(id));
  assert.deepEqual(missing, []);

  assert.ok(pkg.build.files.includes('site/mini-hud.html'));
  assert.ok(pkg.build.files.includes('site/mini-hud.css'));
  assert.ok(pkg.build.files.includes('site/mini-hud.js'));
  assert.ok(pkg.build.files.includes('site/src/stage-modules/svg-icons.js'));
});

test('Segurança e higiene: zero innerHTML/eval, zero setInterval(90), rAF cancelado e zero Ultron/EDITH hardcoded', async () => {
  const miniJs = await readFile(join(ROOT, 'site/mini-hud.js'), 'utf8');
  const miniHtml = await readFile(join(ROOT, 'site/mini-hud.html'), 'utf8');
  const svgJs = await readFile(join(ROOT, 'site/src/stage-modules/svg-icons.js'), 'utf8');

  assert.equal(/\.innerHTML\s*=|\.outerHTML\s*=|\beval\s*\(/.test(miniJs), false);
  assert.equal(/\.innerHTML\s*=|\.outerHTML\s*=|\beval\s*\(/.test(svgJs), false);
  assert.doesNotMatch(miniJs, /setInterval\s*\([^)]*90\s*\)/);
  assert.match(miniJs, /cancelAnimationFrame\s*\(\s*spectrumRaf\s*\)/);
  assert.doesNotMatch(miniJs, /TITULO_POR_TEMA|Ei,\s*Ultron/i);
  assert.doesNotMatch(miniJs, /\b(?:edith|emerald)\b/i);
  assert.doesNotMatch(miniHtml, /\b(?:edith|emerald)\b/i);
  assert.match(miniJs, /resolveActiveProfile/);
  assert.match(miniJs, /LOCAL \/\/ FAST-PATH|fastPathLabel/);
  assert.match(miniJs, /island:ai_stream/);
  assert.match(miniJs, /island:media_live/);
  assert.match(miniJs, /audioMixer/);
  assert.match(miniJs, /mediaLyrics/);
});

test('createSvgIcon gera SVGs monocromáticos com createElementNS e stroke-width 1.5', () => {
  const created = [];
  const origDoc = globalThis.document;
  globalThis.document = {
    createElementNS(ns, tag) {
      const attrs = {};
      const node = {
        ns,
        tag,
        attrs,
        children: [],
        setAttribute(k, v) { attrs[k] = String(v); },
        appendChild(c) { node.children.push(c); },
      };
      created.push(node);
      return node;
    },
  };
  try {
    for (const icon of ['sliders', 'lyrics', 'chat', 'micOff', 'volume', 'power']) {
      const svg = createSvgIcon(icon, { size: 14 });
      assert.equal(svg.ns, 'http://www.w3.org/2000/svg');
      assert.equal(svg.attrs['stroke-width'], '1.5');
      assert.equal(svg.attrs.stroke, 'currentColor');
    }
    assert.ok(created.length >= 6);
  } finally {
    globalThis.document = origDoc;
  }
});

test('api.js valida rotas /audio/mixer, /media/control e /media/lyrics', async () => {
  const calls = [];
  const client = createApiClient({
    baseUrl: 'http://127.0.0.1:3900',
    token: 't'.repeat(40),
    fetchImpl: async (url, init) => {
      calls.push({ url, method: init.method, body: init.body });
      return { ok: true, status: 200, text: async () => JSON.stringify({ ok: true }) };
    },
  });

  await client.audioMixer();
  await client.setAudioMixer({ target: 'spotify', volume: 72 });
  await client.mediaControl('play_pause');
  await client.mediaLyrics();

  assert.equal(calls[0].url, 'http://127.0.0.1:3900/api/v1/audio/mixer');
  assert.equal(calls[0].method, 'GET');
  assert.equal(calls[1].url, 'http://127.0.0.1:3900/api/v1/audio/mixer');
  assert.equal(calls[1].method, 'POST');
  assert.deepEqual(JSON.parse(calls[1].body), { target: 'spotify', volume: 72 });
  assert.equal(calls[2].url, 'http://127.0.0.1:3900/api/v1/media/control');
  assert.deepEqual(JSON.parse(calls[2].body), { action: 'play_pause' });
  assert.equal(calls[3].url, 'http://127.0.0.1:3900/api/v1/media/lyrics');

  assert.throws(() => client.setAudioMixer({ target: 'spotify', volume: 150 }), /Volume inválido/);
  assert.throws(() => client.mediaControl('invalid'), /Ação de mídia inválida/);
});

test('resolveActiveProfile mantém identidade viva nos 3 perfis sem referências hardcoded', () => {
  const u = resolveActiveProfile('ultron');
  const j = resolveActiveProfile('jarvis');
  const v = resolveActiveProfile('visao');
  assert.equal(u.primaryHex, '#D92332');
  assert.equal(j.primaryHex, '#3E8FBF');
  assert.equal(v.primaryHex, '#F5A623');
  assert.equal(j.fastPathLabel, 'LOCAL // FAST-PATH');
});
