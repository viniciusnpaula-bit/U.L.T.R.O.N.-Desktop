const { contextBridge, ipcRenderer, webUtils } = require('electron');

contextBridge.exposeInMainWorld('ultron', Object.freeze({
  getHudSnapshot: () => ipcRenderer.invoke('hud:snapshot'),
  onHudSnapshot: callback => {
    const listener = (_event, snapshot) => callback(snapshot);
    ipcRenderer.on('hud:snapshot', listener);
    return () => ipcRenderer.removeListener('hud:snapshot', listener);
  },
  onIslandEvent: callback => {
    const listener = (_event, payload) => callback(payload);
    ipcRenderer.on('island:event', listener);
    return () => ipcRenderer.removeListener('island:event', listener);
  },
  setHitRects: rects => ipcRenderer.send('hud:hit-rects', rects),
  setMousePassthrough: ignore => ipcRenderer.send('hud:mouse-passthrough', ignore !== false),
  setDragActive: active => ipcRenderer.send('hud:drag-state', active === true),
  submitShelfDrop: (action, filesOrPaths) => {
    const paths = [];
    for (const item of Array.from(filesOrPaths || []).slice(0, 5)) {
      if (typeof item === 'string' && item.trim()) {
        paths.push(item.trim());
      } else if (item && webUtils && typeof webUtils.getPathForFile === 'function') {
        const p = webUtils.getPathForFile(item);
        if (p) paths.push(p);
      }
    }
    return ipcRenderer.invoke('hud:shelf-drop', { action, paths });
  },
  audioMixer: () => ipcRenderer.invoke('audio:mixer'),
  setAudioMixer: payload => ipcRenderer.invoke('audio:mixer-set', payload),
  mediaControl: action => ipcRenderer.invoke('media:control', action),
  mediaLyrics: () => ipcRenderer.invoke('media:lyrics'),
  setKeepAwake: enabled => ipcRenderer.invoke('system:keep-awake', enabled === true),
  returnToMain: () => ipcRenderer.invoke('hud:return'),
  setIslandExpanded: expanded => ipcRenderer.invoke('hud:expand', expanded === true),
  moveOrb: (dx, dy, commit) => ipcRenderer.invoke('hud:move', { dx, dy, commit: commit === true }),
  runHudAction: actionId => ipcRenderer.invoke('hud:action', actionId),
  sendHudCommand: text => ipcRenderer.invoke('hud:command', text),
  quitApp: () => ipcRenderer.invoke('hud:quit'),
  version: '3.5.0',
}));
