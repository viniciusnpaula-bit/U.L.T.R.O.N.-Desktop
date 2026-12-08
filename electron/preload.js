const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('ultron', Object.freeze({
  health: () => ipcRenderer.invoke('api:health'),
  status: () => ipcRenderer.invoke('api:status'),
  events: () => ipcRenderer.invoke('api:events'),
  unlockInfo: () => ipcRenderer.invoke('unlock:info'),
  unlockHello: () => ipcRenderer.invoke('unlock:hello'),
  unlockPin: pin => ipcRenderer.invoke('unlock:pin', pin),
  lock: () => ipcRenderer.invoke('unlock:lock'),
  undoList: () => ipcRenderer.invoke('undo:list'),
  command: text => ipcRenderer.invoke('api:command', text),
  microphone: paused => ipcRenderer.invoke('api:microphone', paused),
  microphones: () => ipcRenderer.invoke('api:microphones'),
  conversation: () => ipcRenderer.invoke('api:conversation'),
  clearConversation: () => ipcRenderer.invoke('api:conversation-clear'),
  cofreStatus: () => ipcRenderer.invoke('cofre:status'),
  cofreGuardar: (nome, valor) => ipcRenderer.invoke('cofre:guardar', nome, valor),
  cofreRemover: nome => ipcRenderer.invoke('cofre:remover', nome),
  cofreTestar: nome => ipcRenderer.invoke('cofre:testar', nome),
  abrirLink: url => ipcRenderer.invoke('link:abrir', url),
  abrirExterno: url => ipcRenderer.invoke('link:externo', url),
  palcoFechar: () => ipcRenderer.invoke('palco:fechar'),
  palcoAbrir: id => ipcRenderer.invoke('palco:abrir', id),
  fatosListar: busca => ipcRenderer.invoke('mem:fatos', busca),
  fatoCorrigir: (id, texto) => ipcRenderer.invoke('mem:fato-corrigir', id, texto),
  fatoApagar: id => ipcRenderer.invoke('mem:fato-apagar', id),
  lembreteCancelar: (numero, trecho) => ipcRenderer.invoke('mem:lembrete-cancelar', numero, trecho),
  agendaListar: () => ipcRenderer.invoke('agenda:listar'),
  agendaCancelar: (numero, trecho) => ipcRenderer.invoke('agenda:cancelar', numero, trecho),
  fluxosListar: () => ipcRenderer.invoke('fluxos:listar'),
  executarFluxo: id => ipcRenderer.invoke('fluxos:executar', id),
  skillsListar: () => ipcRenderer.invoke('skills:listar'),
  skillsAprovar: nome => ipcRenderer.invoke('skills:aprovar', nome),
  skillsDescartar: nome => ipcRenderer.invoke('skills:descartar', nome),
  tarefasListar: () => ipcRenderer.invoke('tarefas:listar'),
  telemetriaResumo: () => ipcRenderer.invoke('api:telemetria'),
  tarefaCancelar: id => ipcRenderer.invoke('tarefas:cancelar', id),
  lembretesListar: () => ipcRenderer.invoke('mem:lembretes'),
  vozInfo: () => ipcRenderer.invoke('voz:info'),
  vozSalvar: valores => ipcRenderer.invoke('voz:salvar', valores),
  vozRestaurar: () => ipcRenderer.invoke('voz:restaurar'),
  vozTestar: texto => ipcRenderer.invoke('voz:testar', texto),
  microfoneTestar: () => ipcRenderer.invoke('voz:testar-microfone'),
  personalidadeInfo: () => ipcRenderer.invoke('voz:personalidade'),
  personalidadeSalvar: valores => ipcRenderer.invoke('voz:personalidade-salvar', valores),
  personalidadeRestaurar: () => ipcRenderer.invoke('voz:personalidade-restaurar'),
  personalidadePrevia: () => ipcRenderer.invoke('voz:personalidade-previa'),
  synthesisInfo: () => ipcRenderer.invoke('synthesis:info'),
  synthesisUpdate: data => ipcRenderer.invoke('synthesis:update', data),
  synthesisProvoke: text => ipcRenderer.invoke('synthesis:provoke', text),
  updateInfo: () => ipcRenderer.invoke('update:info'),
  updateCheck: () => ipcRenderer.invoke('update:check'),
  updateApply: restartAfter => ipcRenderer.invoke('update:apply', restartAfter === true),
  updateLaunch: () => ipcRenderer.invoke('update:launch'),
  updateRollback: () => ipcRenderer.invoke('update:rollback'),
  bloco1Status: () => ipcRenderer.invoke('bloco1:status'),
  bloco1Salvar: config => ipcRenderer.invoke('bloco1:salvar', config),
  bloco1Executar: (acao, params) => ipcRenderer.invoke('bloco1:executar', acao, params),
  bloco2Status: () => ipcRenderer.invoke('bloco2:status'),
  bloco2Salvar: config => ipcRenderer.invoke('bloco2:salvar', config),
  bloco2Executar: (acao, params) => ipcRenderer.invoke('bloco2:executar', acao, params),
  mobilePairingQr: () => ipcRenderer.invoke('mobile:pairing-qr'),
  mobilePairingStatus: () => ipcRenderer.invoke('mobile:pairing-status'),
  mobilePairingRotate: (deviceId, killswitchSeparado) => ipcRenderer.invoke('mobile:pairing-rotate', deviceId, killswitchSeparado === true),
  mobilePairingRevoke: deviceId => ipcRenderer.invoke('mobile:pairing-revoke', deviceId),
  configureMobileFirewall: () => ipcRenderer.invoke('mobile:firewall-configure'),
  mobileTelemetrySubscribe: (action, opts) => ipcRenderer.invoke('mobile:telemetry-subscribe', action, opts),
  setZoom: enabled => ipcRenderer.invoke('view:zoom', enabled === true),
  selectMicrophone: deviceId => ipcRenderer.invoke('api:microphone-device', deviceId),
  confirmation: (requestId, approved, pin, operationDigest) =>
    ipcRenderer.invoke('api:confirmation', requestId, approved, pin, operationDigest),
  emergencyStop: () => ipcRenderer.invoke('api:emergency-stop'),
  onboardingStatus: () => ipcRenderer.invoke('onboarding:status'),
  onboardingSetProvider: (provider, apiKey, makePrimary) =>
    ipcRenderer.invoke('onboarding:set-provider', provider, apiKey, makePrimary),
  onboardingTestAi: provider => ipcRenderer.invoke('onboarding:test-ai', provider),
  onboardingSetPin: (pin, currentPin) => ipcRenderer.invoke('onboarding:set-pin', pin, currentPin),
  onboardingComplete: (diagnosticMode, skippedSteps) =>
    ipcRenderer.invoke('onboarding:complete', diagnosticMode, skippedSteps),
  onboardingReopen: () => ipcRenderer.invoke('onboarding:reopen'),
  diagnosticsReport: () => ipcRenderer.invoke('api:diagnostics'),
  setAutostart: enabled => ipcRenderer.invoke('api:autostart', enabled === true),
  shutdown: () => ipcRenderer.invoke('api:shutdown'),
  quitApp: () => ipcRenderer.invoke('app:quit'),
  toggleHud: () => ipcRenderer.invoke('hud:toggle'),
  publishHudSnapshot: snapshot => ipcRenderer.invoke('hud:publish', snapshot),
  setIslandVisibility: payload => ipcRenderer.invoke('island:visibility', payload),
  audioMixer: () => ipcRenderer.invoke('audio:mixer'),
  setAudioMixer: payload => ipcRenderer.invoke('audio:mixer-set', payload),
  mediaControl: action => ipcRenderer.invoke('media:control', action),
  mediaLyrics: () => ipcRenderer.invoke('media:lyrics'),
  skillsGraph: () => ipcRenderer.invoke('api:skills-graph'),
  setKeepAwake: enabled => ipcRenderer.invoke('system:keep-awake', enabled === true),
  onPushEvent: callback => {
    const listener = (_event, payload) => callback(payload);
    ipcRenderer.on('api:push-event', listener);
    return () => ipcRenderer.removeListener('api:push-event', listener);
  },
  onHudVisibility: callback => {
    const listener = (_event, visible) => callback(visible === true);
    ipcRenderer.on('hud:visibility', listener);
    return () => ipcRenderer.removeListener('hud:visibility', listener);
  },
  onHudAction: callback => {
    const listener = (_event, request) => callback(request);
    ipcRenderer.on('hud:run-action', listener);
    return () => ipcRenderer.removeListener('hud:run-action', listener);
  },
  onHudCommand: callback => {
    const listener = (_event, request) => callback(request);
    ipcRenderer.on('hud:run-command', listener);
    return () => ipcRenderer.removeListener('hud:run-command', listener);
  },
  hudActionResult: (requestId, accepted) => ipcRenderer.send('hud:action-result', requestId, accepted === true),
  version: '3.5.0',
  onSessionLocked: callback => {
    const listener = () => callback();
    ipcRenderer.on('session:locked', listener);
    return () => ipcRenderer.removeListener('session:locked', listener);
  },
}));
