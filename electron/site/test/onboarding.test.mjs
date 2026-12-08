import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import path from 'node:path';
import { criarOnboarding } from '../src/onboarding.js';

function criarNo(tag = 'div', id = '') {
  const node = {
    tagName: tag.toUpperCase(),
    id,
    className: '',
    textContent: '',
    value: '',
    type: '',
    autocomplete: '',
    spellcheck: false,
    placeholder: '',
    maxLength: 0,
    hidden: false,
    disabled: false,
    selected: false,
    dataset: {},
    style: {},
    children: [],
    onclick: null,
    onchange: null,
    _flatten(items) {
      const out = [];
      for (const item of items) {
        if (!item) continue;
        if (item._isFragment) out.push(...item.children);
        else out.push(item);
      }
      return out;
    },
    append(...items) {
      this.children.push(...this._flatten(items));
    },
    prepend(...items) {
      this.children.unshift(...this._flatten(items));
    },
    replaceChildren(...items) {
      this.children = this._flatten(items);
    },
    get lastChild() {
      return this.children[this.children.length - 1] || null;
    },
  };
  return node;
}

function findById(node, id) {
  if (!node) return null;
  if (node.id === id) return node;
  for (const child of node.children || []) {
    const hit = findById(child, id);
    if (hit) return hit;
  }
  return null;
}

function collectText(node) {
  if (!node) return '';
  const parts = [];
  if (node.textContent) parts.push(String(node.textContent));
  for (const child of node.children || []) {
    const t = collectText(child);
    if (t) parts.push(t);
  }
  return parts.join(' ');
}

function criarDocumentoFalso() {
  const ids = [
    'onboardingOverlay',
    'onboardingBody',
    'onboardingStepBadge',
    'onboardingStepTitle',
    'onboardingProgress',
  ];
  const roots = Object.fromEntries(ids.map((id) => [id, criarNo('div', id)]));
  roots.onboardingOverlay.hidden = true;
  return {
    roots,
    createElement(tag) {
      return criarNo(tag);
    },
    createDocumentFragment() {
      return {
        _isFragment: true,
        children: [],
        append(...items) {
          for (const item of items) {
            if (!item) continue;
            if (item._isFragment) this.children.push(...item.children);
            else this.children.push(item);
          }
        },
        get lastChild() {
          return this.children[this.children.length - 1] || null;
        },
      };
    },
    getElementById(id) {
      if (roots[id]) return roots[id];
      return findById(roots.onboardingBody, id) || findById(roots.onboardingOverlay, id);
    },
  };
}

function criarTransporteFalso() {
  const calls = [];
  return {
    calls,
    onboardingStatus: async () => ({
      completed: false,
      diagnostic_mode: true,
      has_ai_key: false,
      primary_provider: 'gemini',
      has_pin: false,
      hello_available: false,
      microphone: { id: null, name: 'Padrão do sistema' },
    }),
    listMicrophones: async () => ({
      devices: [
        { id: null, name: 'Padrão do sistema' },
        { id: 'mic-usb-1', name: 'Microfone USB Studio' },
      ],
      selected_id: null,
    }),
    onboardingSetProvider: async (provider, key, primary) => {
      calls.push(['setProvider', provider, Boolean(key), primary]);
      return { ok: true, status: { has_ai_key: Boolean(key), diagnostic_mode: !key } };
    },
    onboardingTestAi: async (provider) => {
      calls.push(['testAi', provider]);
      return { ok: true, latency_ms: 142, resposta: 'OK', mensagem: 'Conexão validada.' };
    },
    selectMicrophone: async (id) => {
      calls.push(['selectMic', id]);
      return { ok: true, selected_id: id };
    },
    microfoneTestar: async () => {
      calls.push(['testMic']);
      return { ok: true, nivel: 0.25, qualidade: 'bom' };
    },
    onboardingSetPin: async (pin) => {
      calls.push(['setPin', pin.length]);
      return { ok: true };
    },
    diagnosticsReport: async () => {
      calls.push(['diagnostics']);
      return {
        obrigatorios: [{ nome: 'Cofre DPAPI', ok: true, detalhe: 'Operacional' }],
        opcionais: [{ nome: 'Obsidian Vault', ok: false, detalhe: 'Não configurado' }],
      };
    },
    command: async (txt) => {
      calls.push(['command', txt]);
      return { queued: true };
    },
    onboardingComplete: async (diagnosticMode, skippedSteps) => {
      calls.push(['complete', diagnosticMode, skippedSteps]);
      return { status: { completed: true, diagnostic_mode: diagnosticMode } };
    },
  };
}

test('onboarding percorre todas as 7 etapas PT-BR com DPAPI, teste IA, mic RMS, PIN, diagnóstico e comando inicial', async () => {
  const prevDoc = globalThis.document;
  const doc = criarDocumentoFalso();
  globalThis.document = doc;
  const transport = criarTransporteFalso();
  const diagStates = [];
  let completedPayload = null;

  try {
    const onb = criarOnboarding({
      doc,
      transport,
      onComplete: (st) => { completedPayload = st; },
      onDiagnosticModeChange: (flag) => { diagStates.push(flag); },
    });

    // Etapa 01 — Boas-vindas
    await onb.open();
    assert.equal(doc.roots.onboardingOverlay.hidden, false);
    assert.equal(doc.roots.onboardingStepBadge.textContent, 'ETAPA 01 / 07');
    await doc.getElementById('onbNextBtn').onclick();

    // Etapa 02 — Provedor e chave no Cofre DPAPI
    assert.equal(doc.roots.onboardingStepBadge.textContent, 'ETAPA 02 / 07');
    const selProv = doc.getElementById('onbProviderSelect');
    selProv.value = 'groq';
    selProv.onchange();
    doc.getElementById('onbApiKeyInput').value = 'gsk_TesteOnboarding1234567890';
    await doc.getElementById('onbSaveProviderBtn').onclick();

    // Etapa 03 — Teste real de IA
    assert.equal(doc.roots.onboardingStepBadge.textContent, 'ETAPA 03 / 07');
    await doc.getElementById('onbTestAiBtn').onclick();
    assert.match(doc.getElementById('onbAiTestDetail').textContent, /142 ms/);
    await doc.getElementById('onbAiNextBtn').onclick();

    // Etapa 04 — Microfone e RMS
    assert.equal(doc.roots.onboardingStepBadge.textContent, 'ETAPA 04 / 07');
    const selMic = doc.getElementById('onbMicSelect');
    selMic.value = 'mic-usb-1';
    await selMic.onchange();
    await doc.getElementById('onbTestMicBtn').onclick();
    assert.match(doc.getElementById('onbMicMsg').textContent, /Nível RMS: 0\.2500 \(bom\)/);
    await doc.getElementById('onbMicNextBtn').onclick();

    // Etapa 05 — PIN PBKDF2-SHA256
    assert.equal(doc.roots.onboardingStepBadge.textContent, 'ETAPA 05 / 07');
    doc.getElementById('onbPinInput').value = '654321';
    await doc.getElementById('onbSavePinBtn').onclick();

    // Etapa 06 — Diagnóstico (Componentes essenciais vs Integrações opcionais)
    assert.equal(doc.roots.onboardingStepBadge.textContent, 'ETAPA 06 / 07');
    const diagText = collectText(doc.getElementById('onbDiagnosticsBox'));
    assert.match(diagText, /Componentes essenciais/);
    assert.match(diagText, /Integrações opcionais/);
    assert.match(diagText, /Cofre DPAPI/);
    assert.match(diagText, /Obsidian Vault/);
    await doc.getElementById('onbDiagNextBtn').onclick();

    // Etapa 07 — Primeiro comando e conclusão
    assert.equal(doc.roots.onboardingStepBadge.textContent, 'ETAPA 07 / 07');
    await doc.getElementById('onbRunFirstCmdBtn').onclick();
    await doc.getElementById('onbCompleteBtn').onclick();

    assert.equal(doc.roots.onboardingOverlay.hidden, true);
    assert.deepEqual(completedPayload, { completed: true, diagnostic_mode: false });
    assert.deepEqual(transport.calls, [
      ['setProvider', 'groq', true, true],
      ['testAi', 'groq'],
      ['selectMic', 'mic-usb-1'],
      ['testMic'],
      ['setPin', 6],
      ['diagnostics'],
      ['command', 'status do sistema'],
      ['complete', false, []],
    ]);
    assert.equal(diagStates.at(-1), false);
  } finally {
    globalThis.document = prevDoc;
  }
});

test('onboarding suporta pular para Modo de Diagnóstico e fallback para modo texto no microfone', async () => {
  const prevDoc = globalThis.document;
  const doc = criarDocumentoFalso();
  globalThis.document = doc;
  const transport = criarTransporteFalso();
  const diagStates = [];

  try {
    const onb = criarOnboarding({
      doc,
      transport,
      onDiagnosticModeChange: (flag) => { diagStates.push(flag); },
    });
    await onb.open(null, 1);
    assert.equal(doc.roots.onboardingStepBadge.textContent, 'ETAPA 02 / 07');

    // Pula IA -> entra em Modo de Diagnóstico na etapa 04
    doc.getElementById('onbSkipAiBtn').onclick();
    assert.equal(doc.roots.onboardingStepBadge.textContent, 'ETAPA 04 / 07');
    assert.equal(onb.getState().diagnosticMode, true);
    assert.equal(diagStates.at(-1), true);

    // Seleciona modo texto no lugar de áudio
    doc.getElementById('onbTextOnlyBtn').onclick();
    assert.equal(doc.roots.onboardingStepBadge.textContent, 'ETAPA 05 / 07');
    assert.equal(onb.getState().textOnlyFallback, true);
    assert.deepEqual(onb.getState().skippedSteps, ['ia', 'mic']);
  } finally {
    globalThis.document = prevDoc;
  }
});

test('onboarding.js não usa innerHTML/eval e respeita Zero-Spoiler antes do desbloqueio', async () => {
  const here = path.dirname(fileURLToPath(import.meta.url));
  const src = await readFile(path.join(here, '..', 'src', 'onboarding.js'), 'utf8');
  assert.equal(/\.innerHTML\b/i.test(src), false, 'onboarding.js não pode usar innerHTML');
  assert.equal(/\beval\s*\(|new\s+Function\b/.test(src), false, 'onboarding.js não pode usar eval');
  assert.equal(/\b(jarvis|visao|visão|sexta)\b/i.test(src), false, 'Zero-Spoiler violado em onboarding.js');
});

test('etapa 05 exige current_pin ao alterar PIN existente e limpa campos mesmo em erro', async () => {
  const prevDoc = globalThis.document;
  const doc = criarDocumentoFalso();
  globalThis.document = doc;
  const baseTransport = criarTransporteFalso();
  const pinCalls = [];
  let shouldReject = true;
  const transport = {
    ...baseTransport,
    onboardingStatus: async () => ({
      completed: false,
      diagnostic_mode: false,
      has_ai_key: true,
      primary_provider: 'gemini',
      has_pin: true,
      hello_available: false,
      microphone: { id: null, name: 'Padrão do sistema' },
    }),
    onboardingSetPin: async (novo, atual) => {
      pinCalls.push([novo, atual]);
      if (shouldReject) throw new Error('PIN atual inválido');
      return { ok: true };
    },
  };

  try {
    const onb = criarOnboarding({ doc, transport });
    await onb.open(null, 4);
    assert.equal(doc.roots.onboardingStepBadge.textContent, 'ETAPA 05 / 07');

    const inpCurrent = doc.getElementById('onbCurrentPinInput');
    const inpNew = doc.getElementById('onbPinInput');
    assert.ok(inpCurrent, 'Campo #onbCurrentPinInput deve existir quando has_pin=true');

    // Sem PIN atual -> bloqueia antes de enviar
    inpNew.value = '654321';
    inpCurrent.value = '';
    await doc.getElementById('onbSavePinBtn').onclick();
    assert.equal(pinCalls.length, 0);
    assert.match(doc.getElementById('onbPinMsg').textContent, /Informe o PIN atual/);

    // Em falha no transporte -> limpa ambos os campos no finally
    inpNew.value = '654321';
    inpCurrent.value = '999999';
    await doc.getElementById('onbSavePinBtn').onclick();
    assert.deepEqual(pinCalls, [['654321', '999999']]);
    assert.equal(inpNew.value, '');
    assert.equal(inpCurrent.value, '');
    assert.match(doc.getElementById('onbPinMsg').textContent, /PIN atual inválido/);

    // Em sucesso -> envia (novo, atual) e avança para Etapa 06
    shouldReject = false;
    inpNew.value = '654321';
    inpCurrent.value = '123456';
    await doc.getElementById('onbSavePinBtn').onclick();
    assert.deepEqual(pinCalls, [['654321', '999999'], ['654321', '123456']]);
    assert.equal(doc.roots.onboardingStepBadge.textContent, 'ETAPA 06 / 07');
  } finally {
    globalThis.document = prevDoc;
  }
});
