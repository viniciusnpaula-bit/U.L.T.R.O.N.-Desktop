const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const { redactCrashText, createCrashRecovery } = require('../ipc-guard');

test('redactCrashText mascara tokens Bearer, chaves de API e PINs em logs de crash', () => {
  const bruto = [
    'Authorization: Bearer abcdefghijk1234567890',
    'gemini=AIzaSyTestKey1234567890abcdef',
    'groq=gsk_supersecretkey1234567890',
    'openai=sk-proj-secret1234567890abcdef',
    'token="mysecrettoken98765"',
    'pin=654321',
  ].join(' | ');

  const limpo = redactCrashText(bruto);
  assert.equal(limpo.includes('abcdefghijk1234567890'), false);
  assert.equal(limpo.includes('AIzaSyTestKey1234567890abcdef'), false);
  assert.equal(limpo.includes('gsk_supersecretkey1234567890'), false);
  assert.equal(limpo.includes('sk-proj-secret1234567890abcdef'), false);
  assert.equal(limpo.includes('mysecrettoken98765'), false);
  assert.equal(limpo.includes('654321'), false);
  assert.match(limpo, /\*\*\*/);
});

test('createCrashRecovery grava electron-crash.log redigido, bloqueia sessão e abre disjuntor após 2 reloads em 60s', () => {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'ultron-crash-test-'));
  try {
    let clock = 100000;
    let lockedCount = 0;
    let reloadedCount = 0;
    const fatalDetails = [];

    const recovery = createCrashRecovery({
      fs,
      path,
      logDir: tmpDir,
      onLockSession: () => { lockedCount += 1; },
      onReload: () => { reloadedCount += 1; },
      onFatalState: (details) => { fatalDetails.push(details); },
      now: () => clock,
      maxReloads: 2,
      windowMs: 60000,
    });

    // 1º crash: loga com redação, bloqueia sessão e recarrega
    const r1 = recovery.handleRendererGone({ reason: 'crashed', extra: 'token=supersecreto1234' });
    assert.deepEqual(r1, { action: 'reloaded', recentCrashes: 1 });
    assert.equal(lockedCount, 1);
    assert.equal(reloadedCount, 1);
    assert.equal(fatalDetails.length, 0);

    // 2º crash dentro de 60s: recarrega mais uma vez
    clock += 15000;
    const r2 = recovery.handleRendererGone({ reason: 'oom', extra: 'AIzaSyFakeKey1234567890abcdef' });
    assert.deepEqual(r2, { action: 'reloaded', recentCrashes: 2 });
    assert.equal(lockedCount, 2);
    assert.equal(reloadedCount, 2);
    assert.equal(fatalDetails.length, 0);

    // 3º crash dentro de 60s: abre o circuit breaker (não recarrega em loop)
    clock += 10000;
    const r3 = recovery.handleRendererGone({ reason: 'crashed' });
    assert.deepEqual(r3, { action: 'circuit_open', recentCrashes: 2 });
    assert.equal(lockedCount, 3);
    assert.equal(reloadedCount, 2);
    assert.equal(fatalDetails.length, 1);

    const logContent = fs.readFileSync(path.join(tmpDir, 'electron-crash.log'), 'utf8');
    assert.match(logContent, /render-process-gone/);
    assert.equal(logContent.includes('supersecreto1234'), false);
    assert.equal(logContent.includes('AIzaSyFakeKey1234567890abcdef'), false);

    // Após janela de 60s expirar, novo crash volta a poder recarregar
    clock += 70000;
    const r4 = recovery.handleRendererGone({ reason: 'crashed' });
    assert.deepEqual(r4, { action: 'reloaded', recentCrashes: 1 });
    assert.equal(reloadedCount, 3);
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});
