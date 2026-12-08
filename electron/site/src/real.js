export class RealTransport {
  constructor({ bridge = window.ultron, onEvent = () => {} }) {
    this.bridge = bridge;
    this.onEvent = onEvent;
    this.mode = 'real';
    this.timer = null;
    this.polling = false;
    this.online = false;
    this._unsubPush = null;
    this.pushActive = false;
  }

  async connect({ poll = true } = {}) {
    if (!this.bridge) throw new Error('A ponte segura do ULTRON não está disponível.');
    try {
      await this.bridge.health();
      this.online = true;
      this.onEvent({ event: 'ULTRON_ONLINE', data: {} });
      if (typeof this.bridge.onPushEvent === 'function' && !this._unsubPush) {
        this._unsubPush = this.bridge.onPushEvent(msg => this._handlePushMessage(msg));
        this.pushActive = true;
      }
      await this.poll();
      if (!this.pushActive && poll && !this.timer) {
        this.timer = setInterval(() => this.poll(), 750);
      }
    } catch (error) {
      this.disconnect();
      this.online = false;
      this.onEvent({ event: 'ULTRON_OFFLINE', data: {} });
      throw error;
    }
  }

  _handlePushMessage(frame) {
    if (!frame || typeof frame !== 'object') return;
    const evName = String(frame.event || '').trim();
    const data = frame.data && typeof frame.data === 'object' ? frame.data : {};
    if (evName === 'ULTRON_ONLINE') {
      if (!this.online) {
        this.online = true;
        this.onEvent({ event: 'ULTRON_ONLINE', data: {} });
      }
      return;
    }
    if (evName === 'ULTRON_OFFLINE') {
      if (this.online) {
        this.online = false;
        this.onEvent({ event: 'ULTRON_OFFLINE', data: {} });
      }
      return;
    }
    if (!this.online) {
      this.online = true;
      this.onEvent({ event: 'ULTRON_ONLINE', data: {} });
    }
    if (evName === 'system_status') {
      this.onEvent({ event: 'SYSTEM_STATUS', data });
      return;
    }
    const islandMap = {
      'island:lifecycle': 'ISLAND_LIFECYCLE',
      'island:ai_stream': 'ISLAND_AI_STREAM',
      'island:media_live': 'ISLAND_MEDIA_LIVE',
      'island:shelf_drop': 'ISLAND_SHELF_DROP',
      'island:notices': 'ISLAND_NOTICES',
      'island:system_badges': 'ISLAND_SYSTEM_BADGES',
      'island:live_activity': 'ISLAND_LIVE_ACTIVITY',
    };
    if (Object.hasOwn(islandMap, evName)) {
      this.onEvent({ event: islandMap[evName], data });
      return;
    }
    this._mapBackendEvent({ type: evName, ...data });
  }

  _mapBackendEvent(event) {
    if (!event || typeof event !== 'object') return;
    if (event.type === 'command_result') {
      const data = { response: event.response };
      if (typeof event.workflow_id === 'string') data.workflow_id = event.workflow_id;
      this.onEvent({ event: 'COMMAND_RESULT', request_id: event.operation_id, data });
    } else if (event.type === 'notification') {
      this.onEvent({ event: 'NOTIFICATION', data: { message: event.message } });
    } else if (event.type === 'conversation_turn') {
      // bat-papo de voz: fala reconhecida ou resposta do núcleo
      this.onEvent({
        event: 'CONVERSATION_TURN',
        data: { role: event.role, text: event.text, source: event.source, at: event.at },
      });
    } else if (event.type === 'speech_confirm') {
      this.onEvent({ event: 'SPEECH_CONFIRM', data: event });
    } else if (event.type === 'confirmation_request') {
      this.onEvent({
        event: 'CONFIRMATION_REQUIRED',
        request_id: event.request_id,
        data: {
          message: event.message,
          risk: event.risk,
          requires_pin: event.requires_pin,
          operation_digest: event.operation_digest,
        },
      });
    } else if (event.type === 'session_locked') {
      this.onEvent({ event: 'SESSION_LOCKED', data: { motivo: event.motivo } });
    } else if (event.type === 'palco_show') {
      this.onEvent({ event: 'PALCO_SHOW', data: event.palco || null });
    } else if (event.type === 'palco_hide') {
      this.onEvent({ event: 'PALCO_HIDE', data: {} });
    } else if (event.type === 'task_update') {
      this.onEvent({ event: 'TASK_UPDATE', data: event.tarefa || null });
    } else if (event.type === 'control_active') {
      this.onEvent({ event: 'CONTROL_ACTIVE', data: event.control || null });
    } else if (event.type === 'synthesis_event') {
      this.onEvent({ event: 'SYNTHESIS_EVENT', data: event });
    } else if (event.type === 'synthesis_state') {
      this.onEvent({ event: 'SYNTHESIS_STATE', data: event });
    } else if (event.type === 'telemetry_sample') {
      this.onEvent({ event: 'TELEMETRY_SAMPLE', data: event.sample || event.data || event });
    } else if (event.type === 'sfx_event') {
      this.onEvent({ event: 'SFX_EVENT', data: event });
    } else if (event.type === 'wake_detected') {
      this.onEvent({ event: 'WAKE_DETECTED', data: event });
    } else if (event.type === 'speech_end') {
      this.onEvent({ event: 'SPEECH_END', data: event });
    }
  }

  async poll() {
    if (this.polling) return;
    this.polling = true;
    try {
      const [status, result] = await Promise.all([this.bridge.status(), this.bridge.events()]);
      if (!this.online) this.onEvent({ event: 'ULTRON_ONLINE', data: {} });
      this.online = true;
      this.onEvent({ event: 'SYSTEM_STATUS', data: status });
      for (const event of result.events || []) {
        this._mapBackendEvent(event);
      }
    } catch {
      if (this.online) this.onEvent({ event: 'ULTRON_OFFLINE', data: {} });
      this.online = false;
    } finally {
      this.polling = false;
    }
  }

  command(text) { return this.bridge.command(text); }
  executarFluxo(id) { return this.bridge.executarFluxo(id); }
  setMicrophonePaused(paused) { return this.bridge.microphone(paused); }
  listMicrophones() { return this.bridge.microphones(); }
  conversation() { return this.bridge.conversation(); }
  clearConversation() { return this.bridge.clearConversation(); }
  selectMicrophone(deviceId) { return this.bridge.selectMicrophone(deviceId); }
  confirm(requestId, approved, pin, operationDigest) {
    if (operationDigest === undefined) {
      return this.bridge.confirmation(requestId, approved, pin);
    }
    return this.bridge.confirmation(requestId, approved, pin, operationDigest);
  }
  onboardingStatus() { return this.bridge.onboardingStatus ? this.bridge.onboardingStatus() : Promise.resolve(null); }
  onboardingSetProvider(provider, apiKey, makePrimary) {
    return this.bridge.onboardingSetProvider
      ? this.bridge.onboardingSetProvider(provider, apiKey, makePrimary)
      : Promise.resolve(null);
  }
  onboardingTestAi(provider) { return this.bridge.onboardingTestAi ? this.bridge.onboardingTestAi(provider) : Promise.resolve(null); }
  onboardingSetPin(pin, currentPin) {
    return this.bridge.onboardingSetPin ? this.bridge.onboardingSetPin(pin, currentPin) : Promise.resolve(null);
  }
  onboardingComplete(diagnosticMode, skippedSteps) {
    return this.bridge.onboardingComplete
      ? this.bridge.onboardingComplete(diagnosticMode, skippedSteps)
      : Promise.resolve(null);
  }
  onboardingReopen() { return this.bridge.onboardingReopen ? this.bridge.onboardingReopen() : Promise.resolve(null); }
  diagnosticsReport() { return this.bridge.diagnosticsReport ? this.bridge.diagnosticsReport() : Promise.resolve(null); }
  microfoneTestar() { return this.bridge.microfoneTestar ? this.bridge.microfoneTestar() : Promise.resolve(null); }
  unlockInfo() { return this.bridge.unlockInfo(); }
  undoList() { return this.bridge.undoList(); }
  tarefasListar() { return this.bridge.tarefasListar ? this.bridge.tarefasListar() : Promise.resolve({ tarefas: [], ativas: 0 }); }
  telemetriaResumo() { return this.bridge.telemetriaResumo ? this.bridge.telemetriaResumo() : Promise.resolve(null); }
  tarefaCancelar(id) { return this.bridge.tarefaCancelar ? this.bridge.tarefaCancelar(id) : Promise.resolve(null); }
  unlockHello() { return this.bridge.unlockHello(); }
  unlockPin(pin) { return this.bridge.unlockPin(pin); }
  lock() { return this.bridge.lock(); }
  onSessionLocked(callback) {
    return typeof this.bridge.onSessionLocked === 'function'
      ? this.bridge.onSessionLocked(callback)
      : () => {};
  }
  emergencyStop() { return this.bridge.emergencyStop(); }
  palcoFechar() { return this.bridge.palcoFechar(); }
  palcoAbrir(id) { return this.bridge.palcoAbrir(id); }
  shutdown() { return this.bridge.shutdown(); }
  bloco1Status() { return this.bridge.bloco1Status ? this.bridge.bloco1Status() : Promise.resolve(null); }
  bloco1Salvar(config) { return this.bridge.bloco1Salvar ? this.bridge.bloco1Salvar(config) : Promise.resolve(null); }
  bloco1Executar(acao, params) { return this.bridge.bloco1Executar ? this.bridge.bloco1Executar(acao, params) : Promise.resolve(null); }
  bloco2Status() { return this.bridge.bloco2Status ? this.bridge.bloco2Status() : Promise.resolve(null); }
  bloco2Salvar(config) { return this.bridge.bloco2Salvar ? this.bridge.bloco2Salvar(config) : Promise.resolve(null); }
  bloco2Executar(acao, params) { return this.bridge.bloco2Executar ? this.bridge.bloco2Executar(acao, params) : Promise.resolve(null); }
  personalidadePrevia() { return this.bridge.personalidadePrevia?.(); }
  synthesisInfo() { return this.bridge.synthesisInfo ? this.bridge.synthesisInfo() : Promise.resolve(null); }
  synthesisUpdate(data) { return this.bridge.synthesisUpdate ? this.bridge.synthesisUpdate(data) : Promise.resolve(null); }
  synthesisProvoke(text) { return this.bridge.synthesisProvoke ? this.bridge.synthesisProvoke(text) : Promise.resolve(null); }
  mobilePairingQr() { return this.bridge.mobilePairingQr ? this.bridge.mobilePairingQr() : Promise.resolve(null); }
  mobilePairingStatus() { return this.bridge.mobilePairingStatus ? this.bridge.mobilePairingStatus() : Promise.resolve(null); }
  mobilePairingRotate(deviceId, killswitchSeparado) {
    return this.bridge.mobilePairingRotate ? this.bridge.mobilePairingRotate(deviceId, killswitchSeparado) : Promise.resolve(null);
  }
  mobilePairingRevoke(deviceId) {
    return this.bridge.mobilePairingRevoke ? this.bridge.mobilePairingRevoke(deviceId) : Promise.resolve(null);
  }
  configureMobileFirewall() {
    return this.bridge.configureMobileFirewall ? this.bridge.configureMobileFirewall() : Promise.resolve(null);
  }
  telemetrySubscribe(action, opts) {
    return this.bridge.mobileTelemetrySubscribe
      ? this.bridge.mobileTelemetrySubscribe(action, opts)
      : Promise.resolve({ subscribed: action === 'subscribe', intervalMs: 1000, fallback: true });
  }

  disconnect() {
    if (typeof this._unsubPush === 'function') {
      this._unsubPush();
      this._unsubPush = null;
    }
    this.pushActive = false;
    clearInterval(this.timer);
    this.timer = null;
  }
}
