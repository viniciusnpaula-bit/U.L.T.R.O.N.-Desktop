const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const { isSender, registerGuardedHandlers } = require('../ipc-guard');

function makeWindow({ destroyed = false } = {}) {
  const mainFrame = { id: 1, name: 'main' };
  const webContents = { id: 100, mainFrame };
  return {
    isDestroyed: () => destroyed,
    webContents,
    mainFrame,
  };
}

test('isSender rejeita janela ausente/destruída, sender estranho e subframe iframe', () => {
  const win = makeWindow();
  assert.equal(isSender(null, win), false);
  assert.equal(isSender({ sender: win.webContents, senderFrame: win.mainFrame }, null), false);

  const destroyedWin = makeWindow({ destroyed: true });
  assert.equal(
    isSender({ sender: destroyedWin.webContents, senderFrame: destroyedWin.mainFrame }, destroyedWin),
    false,
  );

  // Outro WebContents (ex: janela secundária ou DevTools)
  assert.equal(
    isSender({ sender: { id: 999 }, senderFrame: win.mainFrame }, win),
    false,
  );

  // Subframe / iframe tentando invocar canal privilegiado
  assert.equal(
    isSender({ sender: win.webContents, senderFrame: { id: 2, name: 'iframe' } }, win),
    false,
  );

  // Apenas o mainFrame exato da janela principal passa
  assert.equal(
    isSender({ sender: win.webContents, senderFrame: win.mainFrame }, win),
    true,
  );
});

test('registerGuardedHandlers protege canais api:* contra remetentes não autorizados e encaminha válidos', () => {
  const win = makeWindow();
  const handlers = {};
  const fakeIpcMain = {
    handle(channel, fn) {
      handlers[channel] = fn;
    },
  };

  const apiChannels = [
    'api:status', 'api:events', 'api:unlockInfo', 'api:unlockHello', 'api:unlockPin',
    'api:lock', 'api:command', 'api:confirmation', 'api:onboardingStatus',
    'api:onboardingSetProvider', 'api:onboardingTestAi', 'api:onboardingSetPin',
    'api:onboardingComplete', 'api:onboardingReopen', 'api:diagnosticsReport',
  ];
  const methods = {};
  for (const ch of apiChannels) {
    methods[ch] = (_event, payload) => ({ channel: ch, payload });
  }

  registerGuardedHandlers(fakeIpcMain, () => win, methods);

  for (const ch of apiChannels) {
    assert.ok(typeof handlers[ch] === 'function', `canal ${ch} deve ser registrado`);

    // Remetente estrangeiro e iframe devem falhar fail-closed
    assert.throws(
      () => handlers[ch]({ sender: { id: 777 }, senderFrame: win.mainFrame }, { a: 1 }),
      TypeError,
    );
    assert.throws(
      () => handlers[ch]({ sender: win.webContents, senderFrame: { id: 99 } }, { a: 1 }),
      TypeError,
    );

    // Remetente legítimo passa e recebe retorno
    const res = handlers[ch]({ sender: win.webContents, senderFrame: win.mainFrame }, { ok: true });
    assert.deepEqual(res, { channel: ch, payload: { ok: true } });
  }
});

test('main.js usa registerGuardedHandlers e exige isSender em todo ipcMain.handle', () => {
  const mainSrc = fs.readFileSync(path.join(__dirname, '..', 'main.js'), 'utf8');
  assert.match(mainSrc, /registerGuardedHandlers\(\s*ipcMain\s*,/);
  const matches = [...mainSrc.matchAll(/ipcMain\.handle\(\s*(['"][^'"]+['"])/g)];
  assert.ok(matches.length > 0, 'Deve haver handlers IPC registrados');
  for (const m of matches) {
    const channel = m[1];
    const slice = mainSrc.slice(m.index, m.index + 260);
    assert.ok(slice.includes('isSender('), `Canal ${channel} precisa validar isSender`);
  }
});
