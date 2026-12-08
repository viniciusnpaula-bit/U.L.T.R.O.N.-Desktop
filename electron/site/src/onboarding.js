/* Assistente de Primeiro Uso (Onboarding em 7 etapas) — Estética Obsidian Industrial, 100% PT-BR, Zero innerHTML, Zero-Spoiler. */

const PROVEDORES_IA = Object.freeze([
  { id: 'gemini', nome: 'Google Gemini' },
  { id: 'groq', nome: 'Groq Cloud' },
  { id: 'nvidia', nome: 'NVIDIA Build' },
  { id: 'openai', nome: 'OpenAI' },
  { id: 'openrouter', nome: 'OpenRouter' },
  { id: 'mistral', nome: 'Mistral' },
  { id: 'deepseek', nome: 'DeepSeek' },
  { id: 'cerebras', nome: 'Cerebras' },
  { id: 'together', nome: 'Together AI' },
  { id: 'xai', nome: 'xAI' },
]);

const ETAPAS = Object.freeze([
  { num: '01', titulo: 'Boas-vindas e Identidade' },
  { num: '02', titulo: 'Provedor de IA e Chave' },
  { num: '03', titulo: 'Teste Real de IA' },
  { num: '04', titulo: 'Microfone e Áudio' },
  { num: '05', titulo: 'Windows Hello ou PIN' },
  { num: '06', titulo: 'Diagnóstico do Sistema' },
  { num: '07', titulo: 'Primeiro Comando' },
]);

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

export function criarOnboarding({
  doc = document,
  transport,
  overlayId = 'onboardingOverlay',
  onComplete = () => {},
  onDiagnosticModeChange = () => {},
} = {}) {
  let currentStep = 0;
  let diagnosticMode = false;
  let selectedProvider = 'gemini';
  let hasAiKey = false;
  let textOnlyFallback = false;
  let hasPin = false;
  let helloAvailable = false;
  const skippedSteps = new Set();
  let lastAiTest = null;
  let lastMicTest = null;
  let lastDiagnostics = null;
  let micDevices = [{ id: null, name: 'Padrão do sistema' }];
  let selectedMicId = null;
  let busy = false;

  const getOverlay = () => doc.getElementById(overlayId);

  async function refreshStatus(initialStatus = null) {
    const st = initialStatus || (await transport.onboardingStatus?.()) || {};
    selectedProvider = String(st.primary_provider || 'gemini');
    hasAiKey = Boolean(st.has_ai_key);
    diagnosticMode = Boolean(st.diagnostic_mode || !hasAiKey);
    hasPin = Boolean(st.has_pin);
    helloAvailable = Boolean(st.hello_available);
    selectedMicId = st.microphone?.id ?? null;
    try {
      const m = await transport.listMicrophones?.();
      if (m && Array.isArray(m.devices)) {
        micDevices = m.devices;
        selectedMicId = m.selected_id ?? selectedMicId;
      }
    } catch {}
    onDiagnosticModeChange(diagnosticMode);
  }

  function render() {
    const root = getOverlay();
    if (!root) return;
    const body = doc.getElementById('onboardingBody') || root;
    const step = ETAPAS[currentStep];

    const stepBadge = doc.getElementById('onboardingStepBadge');
    const stepTitle = doc.getElementById('onboardingStepTitle');
    const progressEl = doc.getElementById('onboardingProgress');
    if (stepBadge) stepBadge.textContent = `ETAPA ${step.num} / 07`;
    if (stepTitle) stepTitle.textContent = step.titulo;
    if (progressEl) {
      const chips = ETAPAS.map((item, idx) => {
        const chip = el('span', 'onb-step-chip', item.num);
        if (idx === currentStep) chip.dataset.state = 'active';
        else if (idx < currentStep) chip.dataset.state = 'done';
        return chip;
      });
      progressEl.replaceChildren(...chips);
    }

    const content = doc.createDocumentFragment();

    if (currentStep === 0) {
      content.append(
        el('p', 'onb-lead', 'Bem-vindo ao U.L.T.R.O.N. Desktop.'),
        el('p', 'onb-desc', 'Assistente local para Windows com controle por voz, comandos rápidos, automação segura de sistema e armazenamento cifrado via Windows DPAPI.'),
        el('ul', 'onb-bullets')
      );
      const list = content.lastChild;
      for (const line of [
        'Nenhuma edição manual de arquivos .env ou uso de terminal é necessária.',
        'Suas chaves e PIN ficam protegidos localmente com AES-256-GCM + DPAPI.',
        'Você pode ajustar provedores, microfone e segurança a qualquer momento em Ajustes.',
      ]) {
        list.append(el('li', '', line));
      }
      const actions = el('div', 'onb-actions');
      const startBtn = el('button', 'solid', 'Iniciar configuração');
      startBtn.type = 'button';
      startBtn.id = 'onbNextBtn';
      startBtn.onclick = () => { currentStep = 1; render(); };
      actions.append(startBtn);
      content.append(actions);
    } else if (currentStep === 1) {
      const info = el('p', 'onb-desc', 'Escolha seu provedor de IA e salve a chave de API no Cofre DPAPI. A chave nunca é exibida por completo.');
      const rowProv = el('div', 'onb-field');
      const lblProv = el('label', '', 'Provedor primário');
      const selProv = el('select');
      selProv.id = 'onbProviderSelect';
      for (const p of PROVEDORES_IA) {
        const opt = el('option', '', p.nome);
        opt.value = p.id;
        if (p.id === selectedProvider) opt.selected = true;
        selProv.append(opt);
      }
      selProv.onchange = () => { selectedProvider = selProv.value; };
      rowProv.append(lblProv, selProv);

      const rowKey = el('div', 'onb-field');
      const lblKey = el('label', '', 'Chave de API');
      const inpKey = doc.createElement('input');
      inpKey.id = 'onbApiKeyInput';
      inpKey.type = 'password';
      inpKey.autocomplete = 'off';
      inpKey.spellcheck = false;
      inpKey.placeholder = hasAiKey ? 'Chave já configurada (cole outra para substituir)' : 'Cole a chave do provedor selecionado';
      rowKey.append(lblKey, inpKey);

      const statusMsg = el('p', 'onb-status', hasAiKey ? `Provedor ativo: ${selectedProvider}.` : 'Nenhuma chave de IA configurada ainda.');
      statusMsg.id = 'onbProviderMsg';

      const actions = el('div', 'onb-actions');
      const saveBtn = el('button', 'solid', 'Salvar no Cofre e avançar');
      saveBtn.type = 'button';
      saveBtn.id = 'onbSaveProviderBtn';
      saveBtn.disabled = busy;
      saveBtn.onclick = async () => {
        const rawKey = inpKey.value.trim();
        if (!rawKey && !hasAiKey) {
          statusMsg.textContent = 'Informe uma chave válida ou clique em Continuar em Modo de Diagnóstico.';
          return;
        }
        busy = true;
        saveBtn.disabled = true;
        try {
          const res = await transport.onboardingSetProvider(selectedProvider, rawKey, true);
          inpKey.value = '';
          hasAiKey = Boolean(res?.status?.has_ai_key ?? (rawKey.length > 0 || hasAiKey));
          diagnosticMode = !hasAiKey;
          skippedSteps.delete('ia');
          onDiagnosticModeChange(diagnosticMode);
          currentStep = 2;
        } catch (err) {
          statusMsg.textContent = `Falha ao salvar credencial: ${err?.message || 'erro local'}`;
        } finally {
          inpKey.value = '';
          busy = false;
          render();
        }
      };

      const diagBtn = el('button', 'ghost', 'Continuar em Modo de Diagnóstico');
      diagBtn.type = 'button';
      diagBtn.id = 'onbSkipAiBtn';
      diagBtn.onclick = () => {
        diagnosticMode = true;
        skippedSteps.add('ia');
        onDiagnosticModeChange(true);
        currentStep = 3;
        render();
      };

      const backBtn = el('button', 'ghost', 'Voltar');
      backBtn.type = 'button';
      backBtn.onclick = () => { currentStep = 0; render(); };

      actions.append(backBtn, diagBtn, saveBtn);
      content.append(info, rowProv, rowKey, statusMsg, actions);
    } else if (currentStep === 2) {
      content.append(
        el('p', 'onb-desc', `Executa uma chamada mínima real ao provedor (${selectedProvider}) para medir conectividade e latência.`),
      );
      const statusMsg = el('p', 'onb-status', lastAiTest ? lastAiTest.mensagem : 'Clique em Testar conexão para validar a chave.');
      statusMsg.id = 'onbAiTestMsg';
      const detail = el('p', 'onb-detail');
      detail.id = 'onbAiTestDetail';
      if (lastAiTest) {
        detail.textContent = lastAiTest.ok
          ? `Latência medida: ${lastAiTest.latency_ms} ms · Resposta: ${lastAiTest.resposta || 'OK'}`
          : 'Sem resposta válida da nuvem. Você pode revisar a chave ou usar o Modo de Diagnóstico.';
      }

      const actions = el('div', 'onb-actions');
      const backBtn = el('button', 'ghost', 'Voltar');
      backBtn.type = 'button';
      backBtn.onclick = () => { currentStep = 1; render(); };

      const testBtn = el('button', 'solid', busy ? 'Testando…' : 'Testar conexão e resposta');
      testBtn.type = 'button';
      testBtn.id = 'onbTestAiBtn';
      testBtn.disabled = busy;
      testBtn.onclick = async () => {
        busy = true;
        render();
        try {
          lastAiTest = await transport.onboardingTestAi(selectedProvider);
          if (lastAiTest?.ok) {
            diagnosticMode = false;
            onDiagnosticModeChange(false);
          }
        } catch (err) {
          lastAiTest = { ok: false, mensagem: err?.message || 'Falha no teste de conexão.' };
        } finally {
          busy = false;
          render();
        }
      };

      const diagBtn = el('button', 'ghost', 'Entrar em Modo de Diagnóstico');
      diagBtn.type = 'button';
      diagBtn.id = 'onbDiagFallbackBtn';
      diagBtn.onclick = () => {
        diagnosticMode = true;
        skippedSteps.add('ai_test');
        onDiagnosticModeChange(true);
        currentStep = 3;
        render();
      };

      const nextBtn = el('button', lastAiTest?.ok ? 'solid' : 'ghost', 'Avançar');
      nextBtn.type = 'button';
      nextBtn.id = 'onbAiNextBtn';
      nextBtn.onclick = () => { currentStep = 3; render(); };

      actions.append(backBtn, testBtn, diagBtn, nextBtn);
      content.append(statusMsg, detail, actions);
    } else if (currentStep === 3) {
      content.append(el('p', 'onb-desc', 'Selecione o dispositivo de entrada e faça um teste rápido do nível RMS do microfone.'));
      const rowMic = el('div', 'onb-field');
      const lblMic = el('label', '', 'Dispositivo de microfone');
      const selMic = doc.createElement('select');
      selMic.id = 'onbMicSelect';
      for (const dev of micDevices) {
        const opt = el('option', '', dev.name || 'Dispositivo');
        opt.value = dev.id === null || dev.id === undefined ? '__default__' : String(dev.id);
        if ((dev.id ?? null) === selectedMicId) opt.selected = true;
        selMic.append(opt);
      }
      selMic.onchange = async () => {
        selectedMicId = selMic.value === '__default__' ? null : selMic.value;
        try { await transport.selectMicrophone?.(selectedMicId); } catch {}
      };
      rowMic.append(lblMic, selMic);

      const meterWrap = el('div', 'onb-meter-wrap');
      const meterBar = el('div', 'onb-meter-bar');
      meterBar.id = 'onbMicMeter';
      const rmsPct = lastMicTest ? Math.min(100, Math.round(Number(lastMicTest.nivel || 0) * 160)) : 0;
      meterBar.style.width = `${rmsPct}%`;
      meterWrap.append(meterBar);

      const statusMsg = el(
        'p',
        'onb-status',
        textOnlyFallback
          ? 'Modo texto selecionado para comandos.'
          : (lastMicTest
            ? `Nível RMS: ${Number(lastMicTest.nivel || 0).toFixed(4)} (${lastMicTest.qualidade || 'medido'})`
            : 'Fale normalmente ao clicar em Testar microfone.'),
      );
      statusMsg.id = 'onbMicMsg';

      const actions = el('div', 'onb-actions');
      const backBtn = el('button', 'ghost', 'Voltar');
      backBtn.type = 'button';
      backBtn.onclick = () => { currentStep = diagnosticMode ? 1 : 2; render(); };

      const testMicBtn = el('button', 'ghost', busy ? 'Medindo…' : 'Testar microfone (RMS)');
      testMicBtn.type = 'button';
      testMicBtn.id = 'onbTestMicBtn';
      testMicBtn.disabled = busy;
      testMicBtn.onclick = async () => {
        busy = true;
        render();
        try {
          lastMicTest = await transport.microfoneTestar?.();
          textOnlyFallback = false;
        } catch (err) {
          lastMicTest = { ok: false, nivel: 0, qualidade: 'erro', mensagem: err?.message || 'Erro no microfone.' };
        } finally {
          busy = false;
          render();
        }
      };

      const textFallbackBtn = el('button', 'ghost', 'Usar modo texto');
      textFallbackBtn.type = 'button';
      textFallbackBtn.id = 'onbTextOnlyBtn';
      textFallbackBtn.onclick = () => {
        textOnlyFallback = true;
        skippedSteps.add('mic');
        currentStep = 4;
        render();
      };

      const nextBtn = el('button', 'solid', 'Avançar');
      nextBtn.type = 'button';
      nextBtn.id = 'onbMicNextBtn';
      nextBtn.onclick = () => { currentStep = 4; render(); };

      actions.append(backBtn, testMicBtn, textFallbackBtn, nextBtn);
      content.append(rowMic, meterWrap, statusMsg, actions);
    } else if (currentStep === 4) {
      content.append(
        el('p', 'onb-desc', helloAvailable
          ? 'Windows Hello detectado neste computador. Você também pode definir um PIN PBKDF2-SHA256 de reserva no Cofre DPAPI.'
          : 'Crie um PIN numérico ou alfanumérico (mínimo 6 caracteres) para desbloqueio local e confirmação de ações críticas.'),
      );
      let rowCurrentPin = null;
      let inpCurrentPin = null;
      if (hasPin) {
        rowCurrentPin = el('div', 'onb-field');
        const lblCurrentPin = el('label', '', 'PIN atual (obrigatório para alterar o PIN)');
        inpCurrentPin = doc.createElement('input');
        inpCurrentPin.id = 'onbCurrentPinInput';
        inpCurrentPin.type = 'password';
        inpCurrentPin.autocomplete = 'off';
        inpCurrentPin.maxLength = 64;
        inpCurrentPin.placeholder = 'Informe seu PIN atual para confirmar alteração';
        rowCurrentPin.append(lblCurrentPin, inpCurrentPin);
      }

      const rowPin = el('div', 'onb-field');
      const lblPin = el('label', '', hasPin ? 'Novo PIN (opcional se já configurado)' : 'Criar PIN de acesso (6+ caracteres)');
      const inpPin = doc.createElement('input');
      inpPin.id = 'onbPinInput';
      inpPin.type = 'password';
      inpPin.autocomplete = 'off';
      inpPin.maxLength = 64;
      inpPin.placeholder = 'Mínimo 6 caracteres sem espaços';
      rowPin.append(lblPin, inpPin);

      const statusMsg = el('p', 'onb-status', hasPin ? 'PIN PBKDF2-SHA256 já configurado no Cofre.' : 'Defina seu PIN para proteger o acesso.');
      statusMsg.id = 'onbPinMsg';

      const actions = el('div', 'onb-actions');
      const backBtn = el('button', 'ghost', 'Voltar');
      backBtn.type = 'button';
      backBtn.onclick = () => { currentStep = 3; render(); };

      if (helloAvailable) {
        const helloBtn = el('button', 'ghost', 'Verificar Windows Hello');
        helloBtn.type = 'button';
        helloBtn.id = 'onbHelloBtn';
        helloBtn.onclick = async () => {
          busy = true;
          render();
          try {
            const res = await transport.unlockHello?.();
            statusMsg.textContent = res?.unlocked
              ? 'Windows Hello verificado com sucesso.'
              : 'Windows Hello não confirmou. Defina um PIN abaixo.';
          } catch (err) {
            statusMsg.textContent = `Windows Hello falhou: ${err?.message || 'indisponível'}`;
          } finally {
            busy = false;
            render();
          }
        };
        actions.append(helloBtn);
      }

      const savePinBtn = el('button', 'solid', hasPin ? 'Avançar' : 'Salvar PIN no Cofre e avançar');
      savePinBtn.type = 'button';
      savePinBtn.id = 'onbSavePinBtn';
      savePinBtn.disabled = busy;
      savePinBtn.onclick = async () => {
        const val = inpPin.value.trim();
        const currentVal = inpCurrentPin ? inpCurrentPin.value.trim() : '';
        if (val) {
          if (val.length < 6 || /\s/.test(val)) {
            statusMsg.textContent = 'O PIN deve ter pelo menos 6 caracteres e nenhum espaço.';
            return;
          }
          if (hasPin && !currentVal) {
            statusMsg.textContent = 'Informe o PIN atual para alterar o PIN de segurança.';
            return;
          }
          busy = true;
          savePinBtn.disabled = true;
          try {
            if (hasPin) {
              await transport.onboardingSetPin(val, currentVal);
            } else {
              await transport.onboardingSetPin(val);
            }
            hasPin = true;
          } catch (err) {
            statusMsg.textContent = `Erro ao salvar PIN: ${err?.message || 'inválido'}`;
            savePinBtn.disabled = false;
            return;
          } finally {
            inpPin.value = '';
            if (inpCurrentPin) inpCurrentPin.value = '';
            busy = false;
          }
        } else if (!hasPin) {
          statusMsg.textContent = 'Informe um PIN de 6 ou mais caracteres para proteger a sessão.';
          return;
        }
        currentStep = 5;
        await loadDiagnostics();
        render();
      };

      actions.prepend(backBtn);
      actions.append(savePinBtn);
      if (rowCurrentPin) content.append(rowCurrentPin);
      content.append(rowPin, statusMsg, actions);
    } else if (currentStep === 5) {
      content.append(el('p', 'onb-desc', 'Verificação objetiva entre componentes essenciais do sistema e integrações opcionais:'));
      const box = el('div', 'onb-diag-grid');
      box.id = 'onbDiagnosticsBox';
      if (!lastDiagnostics) {
        box.append(el('p', 'onb-status', 'Carregando diagnóstico…'));
      } else {
        const secReq = el('div', 'onb-diag-group');
        secReq.append(el('h4', '', 'Componentes essenciais'));
        for (const item of lastDiagnostics.obrigatorios || []) {
          const row = el('div', `onb-diag-row ${item.ok ? 'ok' : 'fail'}`);
          row.append(el('strong', '', `${item.ok ? 'OK' : 'FALHA'} · ${item.nome}`), el('span', '', item.detalhe));
          secReq.append(row);
        }
        const secOpt = el('div', 'onb-diag-group');
        secOpt.append(el('h4', '', 'Integrações opcionais'));
        for (const item of lastDiagnostics.opcionais || []) {
          const row = el('div', `onb-diag-row ${item.ok ? 'ok' : 'opt'}`);
          row.append(el('strong', '', `${item.ok ? 'ATIVO' : 'OPCIONAL'} · ${item.nome}`), el('span', '', item.detalhe));
          secOpt.append(row);
        }
        box.append(secReq, secOpt);
      }

      const actions = el('div', 'onb-actions');
      const backBtn = el('button', 'ghost', 'Voltar');
      backBtn.type = 'button';
      backBtn.onclick = () => { currentStep = 4; render(); };

      const recheckBtn = el('button', 'ghost', 'Reverificar');
      recheckBtn.type = 'button';
      recheckBtn.id = 'onbRecheckDiagBtn';
      recheckBtn.onclick = async () => { await loadDiagnostics(); render(); };

      const nextBtn = el('button', 'solid', 'Avançar para primeiro comando');
      nextBtn.type = 'button';
      nextBtn.id = 'onbDiagNextBtn';
      nextBtn.onclick = () => { currentStep = 6; render(); };

      actions.append(backBtn, recheckBtn, nextBtn);
      content.append(box, actions);
    } else {
      content.append(
        el('p', 'onb-desc', diagnosticMode
          ? 'Você está no Modo de Diagnóstico. Comandos locais Fast-Path funcionam normalmente; respostas de IA exigem uma chave configurada.'
          : 'Tudo pronto! Envie um primeiro comando de teste para validar o ciclo completo e entrar no ambiente principal.'),
      );
      const rowCmd = el('div', 'onb-field');
      const lblCmd = el('label', '', 'Primeiro comando');
      const inpCmd = doc.createElement('input');
      inpCmd.id = 'onbFirstCmdInput';
      inpCmd.value = diagnosticMode ? 'que horas são' : 'status do sistema';
      rowCmd.append(lblCmd, inpCmd);

      const statusMsg = el('p', 'onb-status', '');
      statusMsg.id = 'onbFinishMsg';

      const actions = el('div', 'onb-actions');
      const runCmdBtn = el('button', 'ghost', 'Executar teste');
      runCmdBtn.type = 'button';
      runCmdBtn.id = 'onbRunFirstCmdBtn';
      runCmdBtn.onclick = async () => {
        const txt = inpCmd.value.trim();
        if (!txt) return;
        try {
          await transport.command(txt);
          statusMsg.textContent = 'Comando enviado ao núcleo local.';
        } catch (err) {
          statusMsg.textContent = `Não foi possível enviar comando: ${err?.message || 'sessão bloqueada'}`;
        }
      };

      const finishBtn = el('button', 'solid', 'Concluir e entrar');
      finishBtn.type = 'button';
      finishBtn.id = 'onbCompleteBtn';
      finishBtn.disabled = busy;
      finishBtn.onclick = async () => {
        busy = true;
        finishBtn.disabled = true;
        try {
          const res = await transport.onboardingComplete(diagnosticMode, Array.from(skippedSteps));
          close();
          onComplete(res?.status || { completed: true, diagnostic_mode: diagnosticMode });
        } catch (err) {
          statusMsg.textContent = `Erro ao concluir assistente: ${err?.message || 'tente novamente'}`;
        } finally {
          busy = false;
          if (getOverlay() && !getOverlay().hidden) render();
        }
      };

      actions.append(runCmdBtn, finishBtn);
      content.append(rowCmd, statusMsg, actions);
    }

    body.replaceChildren(content);
  }

  async function loadDiagnostics() {
    try {
      lastDiagnostics = await transport.diagnosticsReport?.();
    } catch {
      lastDiagnostics = null;
    }
  }

  async function open(initialStatus = null, startStep = 0) {
    const root = getOverlay();
    if (!root) return;
    currentStep = Math.max(0, Math.min(ETAPAS.length - 1, Number(startStep) || 0));
    await refreshStatus(initialStatus);
    if (currentStep === 5) await loadDiagnostics();
    root.hidden = false;
    render();
  }

  function close() {
    const root = getOverlay();
    if (root) root.hidden = true;
  }

  return {
    open,
    close,
    render,
    setStep(idx) {
      currentStep = Math.max(0, Math.min(ETAPAS.length - 1, Number(idx) || 0));
      render();
    },
    getState() {
      return {
        currentStep,
        diagnosticMode,
        selectedProvider,
        hasAiKey,
        hasPin,
        textOnlyFallback,
        skippedSteps: Array.from(skippedSteps),
      };
    },
  };
}
