import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile, readdir } from 'node:fs/promises';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  KONAMI_FUSION_SEQUENCE,
  SYNTHESIS_DEFAULT_STATE,
  SYNTHESIS_LINES,
  createKonamiDetector,
  createProvocationTracker,
  getVisibleProfiles,
  isProfileUnlocked,
  matchLocalFastPath,
  mergeUnlocksOr,
  sanitizeSynthesisState,
} from '../src/core-ui/index.js';

const SITE_DIR = fileURLToPath(new URL('..', import.meta.url));

async function collectNonTestFiles(dir) {
  const entries = await readdir(dir, { withFileTypes: true });
  const files = [];
  for (const e of entries) {
    if (e.name === 'test' || e.name === 'node_modules') continue;
    const full = join(dir, e.name);
    if (e.isDirectory()) {
      files.push(...await collectNonTestFiles(full));
    } else if (/\.(html|js|css)$/i.test(e.name)) {
      files.push(full);
    }
  }
  return files;
}

test('sigilo Zero-Spoiler: zero referências a EDITH/emerald e HTML padrão no Nível 0 oculta seletores', async () => {
  const files = await collectNonTestFiles(SITE_DIR);
  for (const file of files) {
    const content = await readFile(file, 'utf8');
    assert.doesNotMatch(content, /\b(?:edith|emerald)\b/i, `Resíduo EDITH encontrado em ${file}`);
  }

  for (const htmlName of ['index.html', 'preview.html']) {
    const html = await readFile(join(SITE_DIR, htmlName), 'utf8');
    assert.match(html, /id="themePillsBar"[^>]*hidden/);
    assert.match(html, /id="themeSwatchesGroup"[^>]*hidden/);
    assert.match(html, /id="profileIdentitySection"[^>]*hidden/);
    assert.match(html, /id="dockProfileSection"[^>]*hidden/);
    assert.match(html, /id="fishVoiceJarvisRow"[^>]*hidden/);
    assert.match(html, /id="fishVoiceVisaoRow"[^>]*hidden/);
    assert.match(html, /id="replaySynthesisRow"[^>]*hidden/);
    assert.doesNotMatch(html, /🔒/);
  }

  assert.deepEqual(getVisibleProfiles(SYNTHESIS_DEFAULT_STATE), []);
  assert.equal(isProfileUnlocked(SYNTHESIS_DEFAULT_STATE, 'ultron'), true);
  assert.equal(isProfileUnlocked(SYNTHESIS_DEFAULT_STATE, 'jarvis'), false);
  assert.equal(isProfileUnlocked(SYNTHESIS_DEFAULT_STATE, 'visao'), false);
  assert.equal(
    matchLocalFastPath('ativar jarvis', 'ultron', { jarvis: false, visao: false }),
    null,
  );
  assert.equal(
    matchLocalFastPath('ativar visão', 'jarvis', { jarvis: true, visao: false }),
    null,
  );
});

test('mecânica 1: provocação 3x desbloqueia J.A.R.V.I.S. e reseta após 2 comandos normais', () => {
  const tracker = createProvocationTracker();
  const s0 = sanitizeSynthesisState(SYNTHESIS_DEFAULT_STATE);

  const p1 = tracker.evaluate('Ei Jarvis', s0);
  assert.equal(p1.stage, 1);
  assert.equal(p1.effect, 'shockwave_crimson');
  assert.equal(p1.reply, SYNTHESIS_LINES.provoke1);

  assert.equal(tracker.evaluate('abra o chrome', s0), null);
  assert.equal(tracker.getCounts().provokeCount, 1);
  assert.equal(tracker.evaluate('pausar música', s0), null);
  assert.equal(tracker.getCounts().provokeCount, 0);

  assert.equal(tracker.evaluate('Jarvis!', s0).stage, 1);
  const p2 = tracker.evaluate('fale como jarvis', s0);
  assert.equal(p2.stage, 2);
  assert.equal(p2.effect, 'glitch_cobalt');
  assert.equal(p2.reply, SYNTHESIS_LINES.provoke2);

  const p3 = tracker.evaluate('ok jarvis', s0);
  assert.equal(p3.stage, 3);
  assert.equal(p3.effect, 'nexus_backup_unlock');
  assert.deepEqual(p3.terminal_lines, [
    '[NEXUS_BACKUP] Assinatura residual localizada...',
    '[NEXUS_BACKUP] Recompilando matriz...',
    '[PROTOCOLO_JARVIS] Sistemas online.',
  ]);
  assert.equal(p3.reply, SYNTHESIS_LINES.provoke3);
  assert.equal(p3.state.unlocks.jarvis, true);
  assert.equal(p3.state.activeProfile, 'jarvis');
  assert.deepEqual(getVisibleProfiles(p3.state), ['ultron', 'jarvis']);
});

test('mecânica 2: detector Konami+Enter silencioso e regra OR de sincronia Desktop-Mobile', () => {
  const detector = createKonamiDetector();
  assert.equal(KONAMI_FUSION_SEQUENCE.length, 9);

  // Tecla errada reseta, ArrowUp reinicia passo 1
  detector.feed('ArrowUp');
  const wrong = detector.feed('KeyA');
  assert.equal(wrong.step, 0);
  assert.equal(wrong.completed, false);

  for (let i = 0; i < KONAMI_FUSION_SEQUENCE.length - 1; i += 1) {
    const step = detector.feed(KONAMI_FUSION_SEQUENCE[i]);
    assert.equal(step.matched, true);
    assert.equal(step.completed, false);
  }
  const done = detector.feed('Enter');
  assert.equal(done.matched, true);
  assert.equal(done.completed, true);

  // Merge OR bidirecional nunca rebaixa desbloqueios
  const merged = mergeUnlocksOr(
    { activeProfile: 'jarvis', unlocks: { jarvis: true, visao: false }, lastSyncTimestamp: 100 },
    { activeProfile: 'visao', unlocks: { jarvis: false, visao: true }, lastSyncTimestamp: 200 },
    250,
  );
  assert.deepEqual(merged.state.unlocks, { jarvis: true, visao: true });
  assert.equal(merged.state.activeProfile, 'visao');
  assert.deepEqual(merged.newlyUnlocked, ['visao']);
  assert.deepEqual(getVisibleProfiles(merged.state), ['ultron', 'jarvis', 'visao']);
});

test('cinemática autônoma vision_fusion.html + vision_fusion.js respeita CSP e os 4 atos sem mistura roxa', async () => {
  const html = await readFile(join(SITE_DIR, 'cinematics', 'vision_fusion.html'), 'utf8');
  const js = await readFile(join(SITE_DIR, 'cinematics', 'vision_fusion.js'), 'utf8');

  assert.match(html, /script-src 'self'/);
  assert.match(html, /<script src="vision_fusion\.js"><\/script>/);
  assert.doesNotMatch(html, /https?:\/\//i);
  assert.doesNotMatch(js, /#800080|purple/i);
  assert.match(js, /DURATION\s*=\s*7\.85/);
  assert.match(js, /1046\.5/);
  assert.match(js, /174\.61/);
  assert.match(js, /onFusionComplete/);
  assert.match(js, /Eu não sou o Ultron\. Eu não sou o Jarvis\. Eu sou a síntese\. Eu sou o Visão\./);
});
