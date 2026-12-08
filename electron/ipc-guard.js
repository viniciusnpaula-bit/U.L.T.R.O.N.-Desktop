const nodeFs = require('node:fs');
const nodePath = require('node:path');

function isSender(event, targetWindow) {
  if (!targetWindow || (typeof targetWindow.isDestroyed === 'function' && targetWindow.isDestroyed())) {
    return false;
  }
  if (!event || !targetWindow.webContents || event.sender !== targetWindow.webContents) {
    return false;
  }
  if (targetWindow.webContents.mainFrame && event.senderFrame !== targetWindow.webContents.mainFrame) {
    return false;
  }
  return true;
}

function registerGuardedHandlers(ipcMain, getMainWindow, methods) {
  for (const [channel, handler] of Object.entries(methods)) {
    ipcMain.handle(channel, (event, ...args) => {
      if (!isSender(event, getMainWindow())) {
        throw new TypeError('Janela do ULTRON inválida.');
      }
      return handler(event, ...args);
    });
  }
}

function redactCrashText(text) {
  let out = String(text || '');
  out = out.replace(/(Bearer\s+)[A-Za-z0-9._\-~+/]+=*/gi, '$1***');
  out = out.replace(/(AIza[0-9A-Za-z\-_]{16,}|gsk_[A-Za-z0-9]{16,}|sk-[A-Za-z0-9\-_]{16,}|nvapi-[A-Za-z0-9\-_]{16,}|xai-[A-Za-z0-9\-_]{16,})/g, '***');
  out = out.replace(/((?:api[_-]?key|token|pin|secret)\s*[:=]\s*["']?)[^\s"'`]{4,}/gi, '$1***');
  return out;
}

function createCrashRecovery({
  fs = nodeFs,
  path = nodePath,
  logDir = '',
  onLockSession = null,
  onReload = null,
  onFatalState = null,
  now = () => Date.now(),
  maxReloads = 2,
  windowMs = 60000,
} = {}) {
  const reloadTimestamps = [];

  function writeCrashLog(source, errOrInfo) {
    if (!logDir) return false;
    try {
      fs.mkdirSync(logDir, { recursive: true });
      const raw = errOrInfo instanceof Error
        ? (errOrInfo.stack || errOrInfo.message)
        : (typeof errOrInfo === 'string' ? errOrInfo : JSON.stringify(errOrInfo || {}));
      const clean = redactCrashText(raw);
      const line = `[${new Date(now()).toISOString()}] [${source}] ${clean}\n`;
      fs.appendFileSync(path.join(logDir, 'electron-crash.log'), line, 'utf8');
      return true;
    } catch {
      return false;
    }
  }

  function handleRendererGone(details) {
    writeCrashLog('render-process-gone', details || 'unknown');
    if (typeof onLockSession === 'function') {
      try {
        Promise.resolve(onLockSession()).catch(() => {});
      } catch {}
    }
    const ts = Number(now());
    while (reloadTimestamps.length > 0 && ts - reloadTimestamps[0] > windowMs) {
      reloadTimestamps.shift();
    }
    if (reloadTimestamps.length < maxReloads) {
      reloadTimestamps.push(ts);
      if (typeof onReload === 'function') onReload();
      return { action: 'reloaded', recentCrashes: reloadTimestamps.length };
    }
    if (typeof onFatalState === 'function') onFatalState(details);
    return { action: 'circuit_open', recentCrashes: reloadTimestamps.length };
  }

  return {
    writeCrashLog,
    handleRendererGone,
    getReloadCount: () => reloadTimestamps.length,
  };
}

module.exports = {
  isSender,
  registerGuardedHandlers,
  redactCrashText,
  createCrashRecovery,
};
