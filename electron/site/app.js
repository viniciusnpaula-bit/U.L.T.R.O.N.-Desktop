import { RealTransport } from './src/real.js';
import { criarOrbe, criarCampo, estadoDoOrbe, normalizarModo } from './src/orb.js';
import { criarDesbloqueio } from './src/unlock.js';
import { criarOnboarding } from './src/onboarding.js';
import { criarTelaCarregamento } from './src/boot-screen.js';
import { criarGerenciadorSkills } from './src/skills.js';
import { criarPainelPersonalidade } from './src/personalidade-painel.js';
import { criarPainelMemoria } from './src/memoria-painel.js';
import { criarPainelBlocos } from './src/bloco12-painel.js';
import { renderPalcoNoticias } from './src/palco-noticias.js';
import { renderPalcoClima, renderPalcoPainel } from './src/palco-visual.js';
import { criarPalcoAdaptativo } from './src/adaptive-stage.js';
import { createSfxPlayer, SFX_EVENTS } from './src/sfx-player.js';
import { resolveActiveProfile } from './src/stage-modules/profile-adapter.js';
import { getProfileConfig } from './src/core-ui/profiles-config.js';
import {
  SYNTHESIS_DEFAULT_STATE,
  SYNTHESIS_LINES,
  createKonamiDetector,
  createProvocationTracker,
  getVisibleProfiles,
  isProfileUnlocked,
  mergeUnlocksOr,
  sanitizeSynthesisState,
} from './src/core-ui/synthesis-protocol.js';
import {
  createSynthesisAudio,
  launchVisionFusionCinematic,
  runCobaltMicroGlitch,
  runNexusBackupSequence,
} from './src/synthesis-cinematics.js';

/* Uma tela só. Nada aqui inventa estado: tudo desenhado vem do núcleo. */
// Elemento ausente devolve um stub inerte: a interface nunca morre por causa de um id.
const VAZIO = { textContent: '', value: '', hidden: true, dataset: {}, style: {}, className: '',
  classList: { add() {}, remove() {}, toggle() {}, contains: () => false },
  setAttribute() {}, removeAttribute() {}, getAttribute: () => null, append() {}, appendChild() {},
  prepend() {}, replaceChildren() {}, remove() {}, addEventListener() {}, removeEventListener() {},
  focus() {}, blur() {}, click() {}, querySelector: () => null, querySelectorAll: () => [],
  getBoundingClientRect: () => ({ top: 0, left: 0, right: 0, bottom: 0, width: 0, height: 0 }),
  children: [], hidden: true, isConnected: false };
const $ = id => document.getElementById(id) || VAZIO;
const hudActions = Object.freeze({
  browser: 'Abra o navegador', spotify: 'Abra o Spotify', media: 'Pause ou retome a música',
  volume: 'Aumente o volume do PC', vol_up: 'Aumente o volume do PC', vol_down: 'Diminua o volume do PC',
  rocket: 'Abra o Rocket League', game: 'Ative o modo jogo', minimize: 'Minimize tudo',
  mic: '__TOGGLE_MIC__', stop: '__EMERGENCY_STOP__',
});
const ISLAND_STYLES = ['island', 'orb'];
const ISLAND_MODES = ['auto', 'hover', 'click', 'activity'];
const ISLAND_POSITIONS = ['top-center', 'top-left', 'top-right', 'right', 'left'];
const ORB_TELEPORT_OPTIONS = [0, 5, 10, 15, 30, 60];
let islandStyle = 'island';
let islandMode = 'auto';
let islandPos = 'top-center';
let orbTeleportSec = 10;
try {
  const estiloSalvo = localStorage.getItem('ultron-island-style');
  if (ISLAND_STYLES.includes(estiloSalvo)) islandStyle = estiloSalvo;
  const salvo = localStorage.getItem('ultron-island-mode');
  if (ISLAND_MODES.includes(salvo)) islandMode = salvo;
  const posSalva = localStorage.getItem('ultron-island-pos');
  if (ISLAND_POSITIONS.includes(posSalva)) islandPos = posSalva;
  const teleSalvo = localStorage.getItem('ultron-orb-teleport-sec');
  if (teleSalvo !== null) {
    const numTele = Number(teleSalvo);
    if (ORB_TELEPORT_OPTIONS.includes(numTele)) orbTeleportSec = numTele;
  }
} catch {}
const THEMES = ['ultron', 'jarvis', 'amber'];
const PERFIL_POR_TEMA = { ultron: 'ultron', jarvis: 'jarvis', amber: 'visao' };
const TEMA_POR_PERFIL = { ultron: 'ultron', jarvis: 'jarvis', visao: 'amber' };
const SYNTHESIS_STORAGE_KEY = 'ultron-synthesis-state';

function readStoredSynthesis() {
  try {
    const raw = localStorage.getItem(SYNTHESIS_STORAGE_KEY);
    return raw ? sanitizeSynthesisState(JSON.parse(raw)) : sanitizeSynthesisState(SYNTHESIS_DEFAULT_STATE);
  } catch {
    return sanitizeSynthesisState(SYNTHESIS_DEFAULT_STATE);
  }
}

let synthesisState = readStoredSynthesis();
const provocationTracker = createProvocationTracker();
const konamiDetector = createKonamiDetector();
const synthAudio = createSynthesisAudio();
let fusionActive = false;

function saveStoredSynthesis(next) {
  synthesisState = sanitizeSynthesisState(next);
  try {
    localStorage.setItem(SYNTHESIS_STORAGE_KEY, JSON.stringify(synthesisState));
  } catch {}
  palcoAdaptativo?.setSynthesisState?.(synthesisState);
  return synthesisState;
}
const state = {
  connected: false, paused: false, history: [], commands: new Map(),
  pending: null, pendingDigest: null, status: {}, lastResponse: '',
  turns: [],          // bate-papo: {role, text, source, at}, últimas 15
  turnKeys: new Set(),
  writing: 0,         // turnos que vieram do campo de texto nesta sessão
  palco: null,        // mídia exibida no lugar do núcleo
  palcoIgnorado: null, // id fechado localmente: não reabre por um status atrasado
  undo: [], undoErro: false, undoBusy: false, // diário read-only do dock direito
  tasks: [], tasksBusy: false, // tarefas longas em segundo plano (subagentes)
};
const transport = new RealTransport({ onEvent: handleEvent });
let historicoPronto = false;
async function carregarPosDesbloqueio() {
  try {
    await Promise.allSettled([carregarHistorico(), carregarDiario(), carregarTarefas()]);
  } finally {
    historicoPronto = state.status.session_desbloqueada === true;
    if (bootScreen.ativa()) bootScreen.atualizar(state.status, { historicoPronto });
  }
}
const bootScreen = criarTelaCarregamento({
  getProfile: () => activeProfileConfig(),
  aoTentarNovamente: () => {
    refreshStatus();
    carregarPosDesbloqueio();
  },
  aoConcluir: () => {
    const cfg = activeProfileConfig();
    if (!state.lastResponse && $('responseText')) {
      $('responseText').textContent = cfg.onlineAnnouncement;
    }
    if ($('commandInput') && !gavetaAberta) $('commandInput').focus();
  },
});
const desbloqueio = criarDesbloqueio({
  transport,
  aoMudarSessao: desbloqueada => {
    const botao = $('sessionButton');
    botao.textContent = desbloqueada ? 'liberado' : 'bloqueado';
    botao.dataset.state = desbloqueada ? 'on' : 'off';
    if (desbloqueada === true) {
      state.status.session_desbloqueada = true;
      historicoPronto = false;
      bootScreen.iniciar();
      bootScreen.atualizar(state.status, { historicoPronto });
      refreshStatus();
      carregarPosDesbloqueio();
    } else {
      historicoPronto = false;
      bootScreen.cancelar();
    }
  },
});

/* ── cena ────────────────────────────────────────────────────────────────── */
const CHAVE_MODO = 'ultron-core';
function lerModoNucleo() {
  try { return normalizarModo(localStorage.getItem(CHAVE_MODO)); } catch { return '3d'; }
}
let modoNucleo = lerModoNucleo();
const orb = criarOrbe($('orbCanvas'), { modo: modoNucleo, interativo: true });
const campo = criarCampo($('field'));
const orbMem = {};
orb.iniciar();
campo.iniciar();
let palcoAdaptativo = null;
const sfxPlayer = createSfxPlayer({
  initialProfile: 'ultron',
  discreetMode: (() => {
    try { return localStorage.getItem('ultron-discreet-mode') === 'true'; } catch { return false; }
  })(),
});

function perfilAtivo() {
  const tema = document.documentElement.dataset.theme || 'ultron';
  return PERFIL_POR_TEMA[tema] || 'ultron';
}

function activeProfileConfig() {
  return resolveActiveProfile(document.documentElement.dataset.theme || 'ultron');
}

function aplicarEstado(status) {
  const e = estadoDoOrbe(status, orbMem, performance.now(), perfilAtivo());
  orb.definir(e);
  $('stateWord').textContent = e.rotulo;
  $('stateHint').textContent = e.dica;
  $('chamber').dataset.state = e.rotulo.toLowerCase();
  if ($('orbState')) $('orbState').textContent = e.rotulo;
}

/* ── tema ────────────────────────────────────────────────────────────────── */
function wakeAtivo() {
  return activeProfileConfig().wakeWord;
}

function aplicarVisibilidadeSintese() {
  const { jarvis, visao } = synthesisState.unlocks;
  const mostrarSeletor = getVisibleProfiles(synthesisState).length > 1;
  if ($('themePillsBar')) $('themePillsBar').hidden = !mostrarSeletor;
  if ($('themeSwatchesGroup')) $('themeSwatchesGroup').hidden = !mostrarSeletor;
  if ($('profileIdentitySection')) $('profileIdentitySection').hidden = !mostrarSeletor;
  if ($('dockProfileSection')) $('dockProfileSection').hidden = !mostrarSeletor;
  if ($('fishVoiceJarvisRow')) $('fishVoiceJarvisRow').hidden = !jarvis;
  if ($('fishVoiceVisaoRow')) $('fishVoiceVisaoRow').hidden = !visao;

  for (const el of document.querySelectorAll('[data-theme-pill="jarvis"], [data-theme="jarvis"], [data-profile="jarvis"]')) {
    el.hidden = !jarvis;
  }
  for (const el of document.querySelectorAll('[data-theme-pill="amber"], [data-theme="amber"], [data-profile="visao"]')) {
    el.hidden = !visao;
  }

  const emVisao = visao && perfilAtivo() === 'visao';
  if ($('replaySynthesisRow')) $('replaySynthesisRow').hidden = !emVisao;
  if ($('replaySynthesisBtn')) $('replaySynthesisBtn').hidden = !emVisao;
  palcoAdaptativo?.setSynthesisState?.(synthesisState);
}

function falarSintese(texto) {
  const clean = String(texto || '').trim();
  if (!clean) return;
  if (state.connected && window.ultron?.vozTestar) {
    window.ultron.vozTestar(clean).catch(() => {});
    return;
  }
  try {
    if (window.speechSynthesis && typeof SpeechSynthesisUtterance === 'function') {
      window.speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(clean);
      u.lang = 'pt-BR';
      u.pitch = 0.90;
      u.rate = 0.91;
      window.speechSynthesis.speak(u);
    }
  } catch {}
}

function applyTheme(theme) {
  let selected = THEMES.includes(theme) ? theme : 'ultron';
  if (!isProfileUnlocked(synthesisState, selected)) {
    selected = TEMA_POR_PERFIL[synthesisState.activeProfile] || 'ultron';
  }
  const cfg = resolveActiveProfile(selected);
  document.documentElement.dataset.theme = selected;
  sfxPlayer.setProfile(cfg);
  if (typeof orb?.definirPersona === 'function') {
    orb.definirPersona(cfg.id);
    if (typeof orb.pulsar === 'function') orb.pulsar();
  }
  try { localStorage.setItem('ultron-theme', selected); } catch {}
  document.querySelectorAll('#themeSwatches .swatch').forEach(node => node.setAttribute('aria-checked', String(node.dataset.theme === selected)));
  document.querySelectorAll('[data-theme-pill]').forEach(node => {
    node.setAttribute('aria-pressed', String(node.dataset.themePill === selected));
  });
  if (document.title) document.title = cfg.displayName;
  const bridgeH1 = document.querySelector?.('.bridge-id h1');
  if (bridgeH1) bridgeH1.textContent = cfg.displayName;
  const input = $('commandInput');
  if (input) input.placeholder = cfg.inputPlaceholder;
  const cmdLabel = document.querySelector?.('label[for="commandInput"]');
  if (cmdLabel) cmdLabel.textContent = `Comando para ${cfg.displayName}`;
  const reply = $('responseText');
  if (reply && !state.lastResponse) {
    reply.textContent = cfg.onlineAnnouncement;
  }
  const emptyCommsSpan = $('commsEmpty')?.querySelector?.('span');
  if (emptyCommsSpan) {
    emptyCommsSpan.textContent = `${cfg.inputPlaceholder} Cada mensagem, de voz ou texto, aparece aqui.`;
  }
  const palcoEl = $('palco');
  if (palcoEl?.setAttribute) palcoEl.setAttribute('aria-label', `Palco de ${cfg.displayName}`);
  const orbCanvas = $('orbCanvas');
  if (orbCanvas?.setAttribute) orbCanvas.setAttribute('aria-label', `Núcleo animado de ${cfg.displayName}`);
  const ctrlLbl = $('activeControlLabel');
  if (ctrlLbl) ctrlLbl.textContent = `${cfg.displayName} EM CONTROLE ATIVO`;
  const unlockTitle = $('unlockTitle');
  if (unlockTitle?.firstChild && unlockTitle.firstChild.nodeType === 3) {
    unlockTitle.firstChild.textContent = `${cfg.displayName} `;
  }
  const voiceCards = $('voiceCards');
  if (voiceCards?.setAttribute) voiceCards.setAttribute('aria-label', `Voz de ${cfg.displayName}`);
  const aboutMuted = $('paneAbout')?.querySelector?.('p.muted');
  if (aboutMuted) {
    aboutMuted.textContent = `Opcional. Define como ${cfg.displayName} chama você e registra suas preferências.`;
  }
  const quitBtn = $('quitAppButton');
  if (quitBtn) quitBtn.textContent = `encerrar ${cfg.shortDockLabel}`;
  const updateBtn = $('updateAction');
  if (updateBtn && !updateUi?.busy) updateBtn.textContent = `atualizar ${cfg.shortDockLabel}`;
  const defaultVoiceOpt = $('voiceSelect')?.querySelector?.('option[value=""]');
  if (defaultVoiceOpt) defaultVoiceOpt.textContent = `voz padrão (${cfg.displayName})`;
  const pairBtn = $('pairPhoneButton');
  if (pairBtn) pairBtn.title = `Conectar o aplicativo ${cfg.displayName} do celular via QR Code`;
  const pairAppName = $('mobilePairAppName');
  if (pairAppName) pairAppName.textContent = cfg.displayName;
  const pairQrImg = $('mobilePairQrImg');
  if (pairQrImg?.setAttribute) pairQrImg.setAttribute('alt', `QR Code de pareamento de ${cfg.displayName}`);
  if (state.status) aplicarEstado(state.status);
  palcoAdaptativo?.setTheme(selected);
  aplicarVisibilidadeSintese();
  publishHudSnapshot();
}

/* ── núcleo 3D/2D ────────────────────────────────────────────────────────── */
/* A preferência é local e vale mais que o padrão: o chip e os botões da
   gaveta leem o mesmo estado, e o orbe só troca de ramo, sem recriar canvas. */
function aplicarModoNucleo(modo, { avisar = false } = {}) {
  modoNucleo = normalizarModo(modo);
  orb.definirModo(modoNucleo);
  try { localStorage.setItem(CHAVE_MODO, modoNucleo); } catch {}
  const chip = $('coreMode');
  chip.textContent = modoNucleo.toUpperCase();
  chip.setAttribute('aria-pressed', String(modoNucleo === '3d'));
  chip.title = `Alternar núcleo ${modoNucleo === '3d' ? '3D' : '2D'}`;
  document.querySelectorAll('[data-core]').forEach(node => {
    node.setAttribute('aria-checked', String(node.dataset.core === modoNucleo));
  });
  if (avisar) toast(`Núcleo ${modoNucleo.toUpperCase()}`);
}

/* ── Dynamic Island (modo segundo plano) ─────────────────────────────────── */
function resumoPalcoAtual(palcoAtual) {
  if (!palcoAtual || typeof palcoAtual !== 'object') return '';
  if (typeof palcoAtual.conteudo === 'string' && palcoAtual.conteudo.trim()) {
    if (palcoAtual.tipo === 'noticias') {
      try {
        const parsed = JSON.parse(palcoAtual.conteudo);
        if (Array.isArray(parsed?.itens) && parsed.itens.length) {
          return parsed.itens.slice(0, 3).map(it => it?.titulo).filter(Boolean).join(' · ').slice(0, 300);
        }
      } catch {}
    }
    return palcoAtual.conteudo.trim().replace(/\s+/g, ' ').slice(0, 300);
  }
  if (Array.isArray(palcoAtual.itens) && palcoAtual.itens.length) {
    return palcoAtual.itens.slice(0, 3).map(it => it?.titulo).filter(Boolean).join(' · ').slice(0, 300);
  }
  return '';
}

function publishHudSnapshot() {
  if (!window.ultron?.publishHudSnapshot) return;
  const st = state.status || {};
  const threshold = Number(st.microphone_threshold);
  const level = Number(st.microphone_level);
  const micLevel = Number.isFinite(threshold) && threshold > 0 && Number.isFinite(level) && level >= 0
    ? Math.min(100, Math.round(level / threshold * 100))
    : 0;
  const palcoAtual = state.palco || st.palco || null;
  const cfg = activeProfileConfig();
  window.ultron.publishHudSnapshot({
    core: typeof st.core_running === 'boolean' ? (st.core_running ? 'Online' : 'Parado') : 'Indisponível',
    api: typeof st.api_running === 'boolean' ? (st.api_running ? 'Conectada' : 'Parada') : 'Indisponível',
    microphone: $('micVal')?.textContent || 'Indisponível',
    response: state.lastResponse || 'Indisponível',
    theme: document.documentElement.dataset.theme || 'ultron',
    persona: cfg.id,
    displayName: cfg.displayName,
    speakingHudCaption: cfg.speakingHudCaption,
    inputPlaceholder: cfg.inputPlaceholder,
    discreetMode: sfxPlayer.isDiscreetMode(),
    wake: cfg.wakeWord,
    islandStyle,
    islandMode,
    islandPos,
    orbTeleportSec,
    paused: state.paused === true,
    capturing: st.microphone_capturing === true,
    speaking: st.speaking === true,
    processing: String(st.microphone_state || '').toLowerCase() === 'processando',
    micLevel,
    cpu: typeof st.cpu_percent === 'number' ? Math.round(st.cpu_percent) : null,
    ram: typeof st.ram_percent === 'number' ? Math.round(st.ram_percent) : null,
    palcoTipo: palcoAtual?.tipo || '',
    palcoTitulo: palcoAtual?.titulo || '',
    palcoResumo: resumoPalcoAtual(palcoAtual),
    fullscreen: st.fullscreen_active === true,
  }).catch(() => {});
}

/* ── utilidades ──────────────────────────────────────────────────────────── */
function toast(message) {
  const node = $('toast');
  node.textContent = message;
  node.classList.add('show');
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => node.classList.remove('show'), 3200);
}

function setLed(id, status) {
  const node = $(id);
  if (!node) return;
  node.classList.remove('online', 'warn', 'error');
  if (status) node.classList.add(status);
}

function setMetric(name, value) {
  const node = $(name);
  if (node) node.textContent = value;
}

/* A resposta grande fica na câmara; a conversa guarda o mesmo texto. */
function responder(text) {
  const node = $('responseText');
  const clean = String(text || '').trim();
  node.textContent = clean || 'O núcleo recebeu o comando.';
  node.classList.toggle('long', node.textContent.length > 220);
  const reply = $('reply');
  reply.classList.remove('arriving');
  void reply.offsetWidth;      // reinicia a animação de chegada
  reply.classList.add('arriving');
  state.lastResponse = clean.slice(0, 500);
  if ($('orbResponse')) $('orbResponse').textContent = node.textContent;
  publishHudSnapshot();
}

/* ── bate-papo ────────────────────────────────────────────────────────────── */

/* Mesmo limite do núcleo: as 15 últimas mensagens, de voz ou de texto. */
const LIMITE_TURNOS = 15;

/* Identidade estável por turno: a API e o evento podem trazer a mesma fala. */
function chaveTurno(turno) {
  return `${turno.role}|${Math.round(Number(turno.at) || 0)}|${String(turno.text || '').slice(0, 40)}`;
}

function horaDe(segundos) {
  const d = Number(segundos) ? new Date(Number(segundos) * 1000) : new Date();
  return d.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' });
}

function bolha(turno) {
  const usuario = turno.role === 'user';
  const item = document.createElement('article');
  item.className = `msg ${usuario ? 'user' : 'ultron'}`;
  item.dataset.key = chaveTurno(turno);

  const head = document.createElement('div');
  head.className = 'msg-head';
  const quem = document.createElement('span');
  const activeSpeaker = activeProfileConfig().shortDockLabel.toLowerCase();
  quem.textContent = usuario ? (turno.source === 'texto' ? 'você · escrito' : 'você · voz') : activeSpeaker;
  const ponto = document.createElement('i');
  const time = document.createElement('time');
  time.textContent = horaDe(turno.at);
  head.append(quem, ponto, time);

  const corpo = document.createElement('p');
  corpo.textContent = String(turno.text || '');
  item.append(head, corpo);
  return item;
}

function adicionarTurno(turno, { fresh = true } = {}) {
  if (!turno || !turno.text || (turno.role !== 'user' && turno.role !== 'assistant')) return false;
  const key = chaveTurno(turno);
  if (state.turnKeys.has(key)) return false;
  state.turnKeys.add(key);
  state.turns.push(turno);
  while (state.turns.length > LIMITE_TURNOS) {
    state.turnKeys.delete(chaveTurno(state.turns.shift()));
  }

  const lista = $('commsList');
  $('commsEmpty')?.remove();
  const item = bolha(turno);
  if (fresh) item.classList.add('fresh');
  lista.append(item);
  while (lista.children.length > LIMITE_TURNOS) lista.firstElementChild.remove();
  const perto = lista.scrollHeight - lista.scrollTop - lista.clientHeight < 90;
  if (perto || turno.role === 'assistant') lista.scrollTop = lista.scrollHeight;
  $('commsCount').textContent = `${state.turns.length} ${state.turns.length === 1 ? 'mensagem' : 'mensagens'}`;
  return true;
}

function renderTurnos(turnos) {
  const lista = $('commsList');
  lista.replaceChildren();
  state.turns = [];
  state.turnKeys.clear();
  if (!turnos?.length) {
    const vazio = document.createElement('div');
    vazio.className = 'comms-empty';
    vazio.id = 'commsEmpty';
    const tituloVazio = document.createElement('b');
    tituloVazio.textContent = 'Ainda não há mensagens.';
    const descVazio = document.createElement('span');
    descVazio.textContent = `${activeProfileConfig().inputPlaceholder} Cada mensagem, de voz ou texto, aparece aqui.`;
    vazio.append(tituloVazio, descVazio);
    lista.append(vazio);
    $('commsCount').textContent = '0 mensagens';
    return;
  }
  for (const turno of turnos.slice(-LIMITE_TURNOS)) adicionarTurno(turno, { fresh: false });
  lista.scrollTop = lista.scrollHeight;
}

async function carregarConversa() {
  try {
    const dados = await transport.conversation();
    renderTurnos(dados?.turns || []);
  } catch { /* a API pode não ter a rota em versões antigas: a fita ainda mostra tudo */ }
}

/* ── diário do dock direito: GET /api/v1/undo, somente leitura ───────────── */
/* Cada linha é o que o núcleo já fez. Não há botão por linha: o comando real
   desfaz a última operação, não a linha clicada. Com a sessão bloqueada a lista
   é limpa e não volta a ser buscada, pois o diário contém caminhos do usuário. */
function linhaDesfazer(item) {
  const linha = document.createElement('article');
  linha.className = 'undo-row';
  linha.dataset.done = String(item?.desfeito === true);
  const cab = document.createElement('div');
  cab.className = 'undo-head';
  const op = document.createElement('b');
  op.textContent = String(item?.operacao || 'operação');
  op.title = op.textContent;
  const hora = document.createElement('time');
  hora.textContent = horaDe(item?.criado);
  cab.append(op, hora);
  if (item?.desfeito) {
    const selo = document.createElement('span');
    selo.className = 'undo-tag';
    selo.textContent = 'desfeito';
    cab.append(selo);
  }
  const resumo = document.createElement('p');
  resumo.textContent = String(item?.resumo || '');
  resumo.title = resumo.textContent;
  linha.append(cab, resumo);
  return linha;
}

function pintarDiario() {
  const lista = $('undoList');
  lista.replaceChildren();
  $('undoAction').disabled = state.undo.length === 0;
  if (state.undoErro) {
    const aviso = document.createElement('p');
    aviso.className = 'undo-empty err';
    aviso.textContent = 'diário indisponível';
    lista.append(aviso);
  } else if (!state.undo.length) {
    const vazio = document.createElement('p');
    vazio.className = 'undo-empty';
    vazio.textContent = 'nada para desfazer';
    lista.append(vazio);
  } else {
    for (const item of state.undo) lista.append(linhaDesfazer(item));
  }
  $('undoNote').textContent = state.undoErro ? 'diário indisponível'
    : state.undo.length ? `somente leitura · ${state.undo.length} de 10` : 'nada para desfazer';
}

function limparDiario() {
  state.undo = [];
  state.undoErro = false;
  pintarDiario();
}

async function carregarDiario() {
  if (state.status.session_desbloqueada !== true || state.undoBusy) return;
  state.undoBusy = true;
  try {
    const dados = await transport.undoList();
    state.undo = Array.isArray(dados?.itens) ? dados.itens : [];
    state.undoErro = dados?.indisponivel === true;
  } catch {
    state.undo = [];
    state.undoErro = true;
  } finally {
    state.undoBusy = false;
    pintarDiario();
  }
}

function pintarTarefas() {
  const card = $('tasksCard');
  const lista = $('tasksList');
  const contador = $('tasksCount');
  if (!card || !lista) return;
  lista.replaceChildren();
  const visiveis = state.tasks.slice(0, 8);
  const emAndamento = visiveis.filter(t => t && (t.status === 'executando' || t.status === 'na_fila'));
  const aguardando = visiveis.filter(t => t && t.status === 'aguardando_aprovacao');
  const concluidas = visiveis.filter(t => t && t.status !== 'executando' && t.status !== 'na_fila' && t.status !== 'aguardando_aprovacao');
  card.hidden = visiveis.length === 0;
  if (contador) {
    if (aguardando.length > 0 && emAndamento.length > 0) {
      contador.textContent = `${aguardando.length} aguardando · ${emAndamento.length} ativa${emAndamento.length === 1 ? '' : 's'}`;
    } else if (aguardando.length > 0) {
      contador.textContent = `${aguardando.length} aguardando`;
    } else if (emAndamento.length > 0) {
      contador.textContent = `${emAndamento.length} ativa${emAndamento.length === 1 ? '' : 's'}`;
    } else {
      contador.textContent = `${visiveis.length} recente${visiveis.length === 1 ? '' : 's'}`;
    }
    contador.dataset.state = (emAndamento.length > 0 || aguardando.length > 0) ? 'on' : 'off';
  }
  const grupos = [
    ['Em andamento', emAndamento],
    ['Aguardando aprovação', aguardando],
    ['Concluído', concluidas],
  ];
  for (const [rotulo, itens] of grupos) {
    if (!itens.length) continue;
    const grp = document.createElement('div');
    grp.className = 'task-group-title';
    grp.textContent = rotulo;
    lista.append(grp);
    for (const tarefa of itens) {
      const row = document.createElement('div');
      row.className = `task-item is-${String(tarefa.status || 'desconhecido')}`;
      const head = document.createElement('div');
      head.className = 'task-head';
      const titulo = document.createElement('b');
      titulo.textContent = String(tarefa.perfil_nome || tarefa.perfil || 'Subagente');
      const st = document.createElement('span');
      st.className = 'task-status';
      st.textContent = tarefa.status === 'aguardando_aprovacao' ? 'aprovação' : String(tarefa.status || '');
      head.append(titulo, st);

      const obj = document.createElement('p');
      obj.className = 'task-obj';
      obj.textContent = String(tarefa.objetivo || '');

      const etapa = document.createElement('small');
      etapa.className = 'task-stage';
      etapa.textContent = tarefa.status === 'aguardando_aprovacao' && tarefa.aprovacao_motivo
        ? String(tarefa.aprovacao_motivo)
        : String(tarefa.etapa || tarefa.resumo || '');

      row.append(head, obj, etapa);
      if (tarefa.status === 'executando' || tarefa.status === 'na_fila') {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'ghost tiny task-cancel';
        btn.textContent = 'cancelar';
        btn.onclick = () => cancelarTarefa(tarefa.id);
        row.append(btn);
      }
      lista.append(row);
    }
  }
}

function atualizarTarefaLocal(tarefa) {
  if (!tarefa || typeof tarefa.id !== 'string') return;
  const idx = state.tasks.findIndex(item => item && item.id === tarefa.id);
  if (idx >= 0) state.tasks[idx] = tarefa;
  else state.tasks.unshift(tarefa);
  if (state.tasks.length > 20) state.tasks.length = 20;
  pintarTarefas();
}

async function carregarTarefas() {
  if (state.tasksBusy) return;
  state.tasksBusy = true;
  try {
    const dados = await transport.tarefasListar();
    state.tasks = Array.isArray(dados?.tarefas) ? dados.tarefas : [];
  } catch {
    state.tasks = [];
  } finally {
    state.tasksBusy = false;
    pintarTarefas();
  }
}

async function cancelarTarefa(id) {
  if (typeof id !== 'string' || !id) return;
  try {
    const res = await transport.tarefaCancelar(id);
    if (Array.isArray(res?.tarefas)) {
      state.tasks = res.tarefas;
      pintarTarefas();
    } else {
      await carregarTarefas();
    }
    toast('Tarefa em segundo plano cancelada.');
  } catch (error) {
    toast(`Não consegui cancelar a tarefa (${error.message})`);
  }
}

async function carregarHistorico() {
  const alvo = $('dockHistorico');
  if (state.status.session_desbloqueada !== true) { alvo.textContent = 'histórico local'; return; }
  try {
    const info = await transport.unlockInfo();
    const historico = info?.historico;
    alvo.textContent = historico
      ? `AES-256-GCM · ${historico.chave === 'indisponivel' ? 'chave indisponível' : 'cifrado'}`
      : 'histórico local';
  } catch {
    alvo.textContent = 'histórico local';
  }
}

/* ── relógio ─────────────────────────────────────────────────────────────── */
function updateClock() {
  const now = new Date();
  $('clockTime').textContent = now.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' });
  $('clockDate').textContent = now.toLocaleDateString('pt-BR', { weekday: 'short', day: '2-digit', month: 'short' }).replace('.', '');
}

/* ── conexão ─────────────────────────────────────────────────────────────── */
function connection(online) {
  if (!online) { state.status.api_running = undefined; state.status.core_running = undefined; }
  state.connected = online && state.status.core_running === true && state.status.api_running === true;
  if ($('sideStatus')) $('sideStatus').textContent = online ? 'CONECTADO' : 'DESCONECTADO';
  if ($('sideInfo')) $('sideInfo').textContent = online ? 'API local autenticada' : 'API local indisponível';
  $('sideDot')?.classList.toggle('offline', !online);
  if ($('heroStatus')) $('heroStatus').textContent = online ? 'API CONECTADA' : 'AGUARDANDO CONEXÃO';
  if ($('systemBadge')) $('systemBadge').textContent = online ? 'API CONECTADA' : 'API INDISPONÍVEL';
  setLed('headerLed', online ? 'online' : 'error');
  publishHudSnapshot();
}

let wasSpeakingHud = false;
function updateStatus(data) {
  const sessaoAntes = state.status.session_desbloqueada;
  data = state.status = { ...state.status, ...data };
  state.connected = data.api_running === true && data.core_running === true;
  state.paused = data.microphone_paused === true;
  const speakingNow = data.speaking === true;
  if (!wasSpeakingHud && speakingNow) {
    sfxPlayer.play(SFX_EVENTS.ttsStart);
  } else if (wasSpeakingHud && !speakingNow) {
    sfxPlayer.play(SFX_EVENTS.ttsEnd);
  }
  wasSpeakingHud = speakingNow;
  if (typeof data.execution_route === 'string' || typeof data.last_route === 'string') {
    palcoAdaptativo?.setExecutionRoute?.(data.execution_route || data.last_route);
  }
  const emJogo = data.fullscreen_active === true;
  document.documentElement.dataset.gameMode = emJogo ? 'on' : 'off';
  orb.definirPausaJogo?.(emJogo);
  campo.definirPausaJogo?.(emJogo);
  palcoAdaptativo?.setGamePaused?.(emJogo);
  sincronizarPalco(data.palco || null);
  palcoAdaptativo?.onStatus(data);
  atualizarControleAtivo(data.active_control || null);
  if (data.mobile_connection) atualizarBotaoParear(data.mobile_connection);
  desbloqueio.definirSessao(data.session_desbloqueada === true);
  const sessaoBotao = $('sessionButton');
  sessaoBotao.textContent = data.session_desbloqueada === true ? 'liberado' : 'bloqueado';
  sessaoBotao.dataset.state = data.session_desbloqueada === true ? 'on' : 'off';

  const mic = data.microphone_error ? 'erro' : state.paused ? 'pausado'
    : data.microphone_capturing ? 'capturando'
    : typeof data.microphone_state === 'string' && data.microphone_state ? data.microphone_state.toLowerCase()
    : 'indisponível';
  setMetric('micVal', mic);
  setMetric('coreVal', typeof data.core_running === 'boolean' ? (data.core_running ? 'Online' : 'Parado') : 'Indisponível');
  setMetric('apiServiceVal', typeof data.api_running === 'boolean' ? (data.api_running ? 'Conectada' : 'Parada') : 'Indisponível');
  setMetric('dockCore', $('coreVal').textContent);
  setMetric('dockApi', $('apiServiceVal').textContent);
  setMetric('dockMic', mic);
  $('dockSession').textContent = data.session_desbloqueada === true ? 'liberado' : 'bloqueado';
  setMetric('systemMicVal', mic);
  setMetric('coreState', data.core_running === true ? 'OPERACIONAL' : data.core_running === false ? 'NÚCLEO PARADO' : 'DESCONHECIDO');
  setMetric('signalCoreText', $('coreVal').textContent);
  const signalAdmin = $('signalAdmin');
  if (signalAdmin) signalAdmin.hidden = !data.admin_elevated;
  const autostartAtivo = typeof data.autostart_installed === 'boolean' ? data.autostart_installed : null;
  setMetric('autostartVal', autostartAtivo === null ? 'início indefinido' : (autostartAtivo ? 'início automático ativo' : 'início automático desligado'));
  const autostartBtn = $('autostartToggle');
  if (autostartBtn && autostartAtivo !== null) {
    autostartBtn.setAttribute('aria-checked', String(autostartAtivo));
    autostartBtn.textContent = autostartAtivo ? 'iniciar com o Windows: ativo' : 'iniciar com o Windows: desligado';
  }
  if ($('authStatus') && data.api_running) $('authStatus').textContent = 'sessão autenticada';
  if ($('uptime')) $('uptime').textContent = data.core_running && data.api_running ? 'CORE + API ONLINE' : 'AGUARDANDO NÚCLEO';

  setLed('headerLed', state.connected ? 'online' : data.api_running === false ? 'error' : 'warn');
  setLed('coreLed', data.core_running === true ? 'online' : data.core_running === false ? 'error' : 'warn');
  setLed('voiceLed', data.microphone_error ? 'error' : state.paused ? 'warn' : data.microphone_capturing ? 'online' : 'warn');

  /* nível do microfone vira uma linha fina sob a linha de comando */
  const threshold = Number(data.microphone_threshold);
  const level = Number(data.microphone_level);
  const hasLevel = Number.isFinite(threshold) && threshold > 0 && Number.isFinite(level) && level >= 0;
  const percent = hasLevel ? Math.min(100, Math.round(level / threshold * 100)) : null;
  const bar = $('micLevelBar');
  const meter = $('micMeter');
  bar.style.width = `${percent ?? 0}%`;
  meter.classList.toggle('live', percent !== null && !state.paused);
  setMetric('micLevelVal', percent === null ? '--' : `${percent}%`);
  const cfgAtivo = activeProfileConfig();
  const detalheMic = data.microphone_error || (state.paused ? 'Escuta pausada' : speakingNow ? cfgAtivo.speakingHudCaption : data.microphone_capturing ? 'Capturando áudio' : data.microphone_state || 'indisponível');
  if ($('micDetail')) $('micDetail').textContent = detalheMic;
  // #voiceSubStatus vive dentro do #reply[aria-live]: só escrever quando muda,
  // senão o polling de 750ms reanuncia a mesma frase a cada tique.
  const subVoz = $('voiceSubStatus');
  if (subVoz && subVoz.textContent !== detalheMic) subVoz.textContent = detalheMic;

  for (const [valueId, barId, value] of [['cpuVal', 'cpuBar', data.cpu_percent], ['ramVal', 'ramBar', data.ram_percent], ['diskVal', 'diskBar', data.disk_percent]]) {
    const n = value == null || !Number.isFinite(Number(value)) ? null : Math.max(0, Math.min(100, Number(value)));
    setMetric(valueId, n === null ? '--' : `${Math.round(n)}%`);
    const fill = $(barId);
    if (fill) fill.style.width = `${n ?? 0}%`;
  }

  const botao = $('micButton');
  const rotulo = $('micButtonLabel');
  botao.classList.toggle('active', !state.paused && Boolean(data.microphone_capturing));
  botao.setAttribute('aria-pressed', String(state.paused));
  botao.title = state.paused ? 'Retomar escuta contínua' : 'Pausar escuta contínua';
  botao.setAttribute('aria-label', botao.title);
  rotulo.textContent = state.paused ? 'pausado' : 'escutando';
  const live = $('commsLive');
  if (live) {
    const ativo = data.microphone_capturing && !state.paused && !data.microphone_error;
    live.classList.toggle('on', Boolean(ativo));
    live.textContent = ativo ? 'ao vivo' : state.paused ? 'pausado' : 'sem escuta';
    live.title = ativo ? 'Escuta contínua ativa' : state.paused ? 'Escuta pausada' : 'Microfone sem captura';
  }
  const voz = $('voiceStart');
  if (voz) voz.textContent = state.paused ? 'retomar escuta' : 'pausar escuta';
  setMetric('voicePageStatus', data.microphone_error || mic);

  if (state.pending === null) aplicarEstado(data);
  if (data.session_desbloqueada === true && sessaoAntes !== true) {
    carregarPosDesbloqueio();
  }
  if (data.session_desbloqueada !== true) {
    historicoPronto = false;
    bootScreen.cancelar();
  }
  if (data.session_desbloqueada !== true && (state.undo.length || state.undoErro)) limparDiario();
  if (data.session_desbloqueada !== true) $('dockHistorico').textContent = 'histórico local';
  if (bootScreen.ativa()) bootScreen.atualizar(data, { historicoPronto });
  publishHudSnapshot();
}

/* ── confirmação de segurança ────────────────────────────────────────────── */
function confirmation(event) {
  state.pending = event.request_id;
  state.pendingDigest = event.data?.operation_digest || null;
  const data = event.data || {};
  const backdrop = document.createElement('div');
  backdrop.className = 'modal-backdrop';
  const modal = document.createElement('div');
  modal.className = 'modal';

  const label = document.createElement('span');
  label.className = 'eyebrow';
  label.textContent = 'o núcleo precisa da sua autorização';
  const title = document.createElement('h2');
  title.textContent = 'Autorizar ação?';
  const message = document.createElement('p');
  message.textContent = data.message || 'O núcleo solicita autorização para continuar.';
  const risk = document.createElement('p');
  risk.className = 'muted';
  risk.textContent = `risco ${String(data.risk || 'não informado').toLowerCase()}`;

  const actions = document.createElement('div');
  actions.className = 'modal-actions';
  const deny = document.createElement('button');
  deny.className = 'ghost';
  deny.textContent = 'cancelar';
  const approve = document.createElement('button');
  approve.className = 'solid';
  approve.textContent = 'confirmar ação';

  let pin = null;
  if (data.requires_pin) {
    const pinLabel = document.createElement('label');
    pinLabel.textContent = 'PIN de segurança';
    pin = document.createElement('input');
    pin.type = 'password';
    pin.autocomplete = 'off';
    pin.inputMode = 'numeric';
    pin.maxLength = 64;
    pinLabel.append(pin);
    modal.append(pinLabel);
  }

  const answer = async approved => {
    approve.disabled = deny.disabled = true;
    const pinValue = approved ? pin?.value : undefined;
    if (pin) pin.value = '';
    try { await transport.confirm(state.pending, approved, pinValue, state.pendingDigest || undefined); }
    catch (error) { toast(`Não foi possível registrar a confirmação: ${error.message}`); }
    finally {
      if (pin) pin.value = '';
      backdrop.remove();
      state.pending = null;
      state.pendingDigest = null;
    }
  };
  deny.onclick = () => answer(false);
  approve.onclick = () => answer(true);
  modal.addEventListener('keydown', ev => { if (ev.key === 'Escape') answer(false); });

  actions.append(deny, approve);
  modal.prepend(label);
  modal.append(title, message, risk, actions);
  backdrop.append(modal);
  document.body.append(backdrop);
  (pin || approve).focus();
}

/* ── palco: vídeo, imagem, PDF, site, notícias ou texto no lugar do núcleo ─ */
const PALCO_ROTULO = Object.freeze({ video: 'vídeo', imagem: 'imagem', pdf: 'PDF', site: 'site', texto: 'texto', noticias: 'notícias', clima: 'clima', painel: 'painel' });
// Vídeo começa mudo (autoplay confiável e sem susto). Em player de outra origem
// o som só liga recarregando sem o parâmetro de mudo, por isso o estado fixo.
let palcoSomLigado = false;
let palcoSaindo = 0;

function palcoElemento(tag, atributos = {}) {
  const node = document.createElement(tag);
  for (const [nome, valor] of Object.entries(atributos)) {
    if (valor === undefined || valor === null || valor === false) continue;
    node.setAttribute(nome, String(valor));
  }
  return node;
}

function palcoAviso(texto) {
  const aviso = document.createElement('p');
  aviso.className = 'palco-aviso';
  aviso.textContent = texto;
  return aviso;
}

function ocultarPalcoVisual() {
  state.palco = null;
  palcoSomLigado = false;
  const painel = $('palco');
  if (!palcoAdaptativo?.hasTabs()) $('chamber').dataset.palco = 'off';
  $('palcoSound').hidden = true;
  $('palcoSound').disabled = false;
  $('palcoSound').textContent = 'som';
  $('palcoSound').setAttribute('aria-pressed', 'false');
  $('palcoSound').title = 'Ligar o som do vídeo';
  $('palcoExternal').hidden = true;
  $('palcoExternal').dataset.url = '';
  $('palcoExternal').dataset.id = '';
  $('palcoExternal').textContent = 'abrir no navegador';
  $('palcoKind').textContent = 'palco';
  $('palcoTitle').textContent = '--';
  $('palcoNote').textContent = '--';
  $('palcoSource').textContent = '';
  // sai com o mesmo fade da gaveta; reabrir no meio cancela a saída
  clearTimeout(palcoSaindo);
  palcoSaindo = 0;
  const terminar = () => {
    painel.hidden = true;
    painel.classList.remove('saindo');
    $('palcoBody').replaceChildren();
  };
  if (painel.hidden || window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches) {
    terminar();
  } else {
    painel.classList.add('saindo');
    palcoSaindo = setTimeout(terminar, 150);
  }
}

function esconderPalco({ avisar = false } = {}) {
  const prevId = state.palco?.id;
  if (prevId) state.palcoIgnorado = prevId;
  if (prevId && palcoAdaptativo?.hasTabs()) {
    palcoAdaptativo.closeTab(prevId);
    if (!palcoAdaptativo.hasTabs()) ocultarPalcoVisual();
  } else if (!palcoAdaptativo?.hasNonBackendTab?.()) {
    ocultarPalcoVisual();
  }
  if (avisar) transport.palcoFechar().catch(() => {});
}

function renderPalcoBackend(dados) {
  if (!dados || typeof dados !== 'object') return;
  const tipo = Object.hasOwn(PALCO_ROTULO, dados.tipo) ? dados.tipo : '';
  if (!tipo) return;
  const fonte = typeof dados.fonte === 'string' ? dados.fonte : '';
  const titulo = typeof dados.titulo === 'string' && dados.titulo
    ? dados.titulo : (PALCO_ROTULO[tipo] || 'palco');
  const local = fonte.startsWith('ultron-palco://media/');
  const corpo = $('palcoBody');
  corpo.replaceChildren();
  const botaoSom = $('palcoSound');
  palcoSomLigado = false;
  botaoSom.hidden = tipo !== 'video';
  botaoSom.disabled = false;
  botaoSom.textContent = 'som';
  botaoSom.setAttribute('aria-pressed', 'false');
  botaoSom.title = 'Ligar o som do vídeo';

  if (tipo === 'texto') {
    const pre = document.createElement('pre');
    pre.textContent = String(dados.conteudo || '');
    corpo.append(pre);
  } else if (tipo === 'video') {
    if (dados.embed && /^https:\/\//i.test(fonte)) {
      corpo.append(palcoElemento('iframe', {
        src: fonte, title: titulo, allowfullscreen: '',
        allow: 'autoplay; encrypted-media; picture-in-picture; fullscreen',
        referrerpolicy: 'strict-origin-when-cross-origin',
        sandbox: 'allow-scripts allow-same-origin allow-presentation',
      }));
    } else {
      const video = palcoElemento('video', {
        src: fonte, controls: '', autoplay: '', playsinline: '', preload: 'metadata', muted: '',
      });
      video.muted = true;
      video.addEventListener('error', () => corpo.replaceChildren(palcoAviso('Não consegui abrir este vídeo.')));
      corpo.append(video);
    }
  } else if (tipo === 'imagem') {
    const img = palcoElemento('img', { src: fonte, alt: titulo, decoding: 'async' });
    img.addEventListener('error', () => corpo.replaceChildren(palcoAviso('Não consegui abrir esta imagem.')));
    corpo.append(img);
  } else if (tipo === 'pdf') {
    // O visualizador embutido do Electron não abre o esquema ultron-palco.
    // O cartão diz o que é e o botão abre no visualizador do sistema, pelo id
    // opaco: o caminho do arquivo nunca chega ao renderer.
    const cartao = document.createElement('div');
    cartao.className = 'palco-doc';
    const selo = document.createElement('span');
    selo.className = 'palco-doc-selo';
    selo.textContent = 'PDF';
    const nome = document.createElement('p');
    nome.className = 'palco-doc-nome';
    nome.textContent = titulo;
    const dica = document.createElement('p');
    dica.className = 'palco-doc-dica';
    dica.textContent = local
      ? 'Abre no visualizador de PDF do Windows, fora do ULTRON.'
      : 'Abre no navegador do sistema, fora do ULTRON.';
    cartao.append(selo, nome, dica);
    corpo.append(cartao);
  } else if (tipo === 'site') {
    corpo.append(palcoElemento('iframe', {
      src: fonte, title: titulo, referrerpolicy: 'no-referrer',
      sandbox: 'allow-scripts allow-same-origin allow-forms',
    }));
  } else if (tipo === 'noticias') {
    const abrirMateria = async url => {
      if (!url) return false;
      try {
        const aberto = await window.ultron.abrirExterno(url);
        if (!aberto) toast('Não abri esse endereço: ele não passou na verificação de segurança.');
        return aberto;
      } catch {
        toast('Não foi possível abrir o navegador do sistema.');
        return false;
      }
    };
    renderPalcoNoticias({
      corpo,
      dados,
      abrirExterno: abrirMateria,
      onSelectItem: item => {
        const link = typeof item?.url === 'string' && /^https?:\/\//i.test(item.url) ? item.url : '';
        const botaoExterno = $('palcoExternal');
        botaoExterno.hidden = !link;
        botaoExterno.textContent = 'abrir no navegador';
        botaoExterno.dataset.url = link;
        botaoExterno.dataset.id = '';
        $('palcoSource').textContent = link
          ? (() => { try { return new URL(link).hostname; } catch { return ''; } })()
          : '';
      },
    });
  } else if (tipo === 'clima') {
    renderPalcoClima({ corpo, dados });
  } else if (tipo === 'painel') {
    renderPalcoPainel({ corpo, dados });
  }

  $('palcoKind').textContent = PALCO_ROTULO[tipo] || 'palco';
  $('palcoTitle').textContent = titulo;
  $('palcoNote').textContent = typeof dados.nota === 'string' ? dados.nota : '';
  if (tipo !== 'noticias') {
    const externo = typeof dados.url === 'string' && /^https?:\/\//i.test(dados.url) ? dados.url : '';
    const abrirPdf = tipo === 'pdf' && local && Boolean(dados.id);
    const botaoExterno = $('palcoExternal');
    botaoExterno.hidden = !(externo || abrirPdf);
    botaoExterno.textContent = abrirPdf ? 'abrir PDF' : 'abrir no navegador';
    botaoExterno.dataset.url = externo;
    botaoExterno.dataset.id = abrirPdf ? String(dados.id) : '';
    $('palcoSource').textContent = externo
      ? (() => { try { return new URL(externo).hostname; } catch { return ''; } })()
      : (local ? 'arquivo local' : '');
  }
  state.palco = dados;
  state.palcoIgnorado = null;
  const painel = $('palco');
  clearTimeout(palcoSaindo);
  palcoSaindo = 0;
  painel.classList.remove('saindo');
  painel.hidden = false;
  $('chamber').dataset.palco = 'on';
}

function mostrarPalco(dados) {
  if (!dados || typeof dados !== 'object') return;
  if (palcoAdaptativo) {
    const bargeIn = Boolean(state.status.speaking || palcoAdaptativo.hasTabs());
    palcoAdaptativo.openBackendCard(dados, { bargeIn });
    return;
  }
  renderPalcoBackend(dados);
}

function palcoSom() {
  if (!state.palco || state.palco.tipo !== 'video' || palcoSomLigado) return;
  const botao = $('palcoSound');
  const corpo = $('palcoBody');
  const video = corpo.querySelector('video');
  if (video) {
    video.muted = !video.muted;
    botao.textContent = video.muted ? 'som' : 'mudo';
    botao.setAttribute('aria-pressed', String(!video.muted));
    botao.title = video.muted ? 'Ligar o som do vídeo' : 'Silenciar o vídeo';
    return;
  }
  const iframe = corpo.querySelector('iframe');
  const comSom = state.palco.fonte_com_som;
  if (!iframe || typeof comSom !== 'string' || !comSom) {
    botao.hidden = true;
    return;
  }
  // Player de outra origem: o áudio não pode ser mudado por dentro. Recarregar
  // sem o parâmetro de mudo é o caminho suportado pelos embeds.
  iframe.src = comSom;
  palcoSomLigado = true;
  botao.textContent = 'som ligado';
  botao.setAttribute('aria-pressed', 'true');
  botao.disabled = true;
  botao.title = 'Som ligado';
  $('palcoNote').textContent = 'som ligado';
}

function sincronizarPalco(dados) {
  if (!dados) {
    state.palcoIgnorado = null;
    if (state.palco && !palcoAdaptativo?.hasNonBackendTab?.()) esconderPalco();
    return;
  }
  if (state.palco && state.palco.id === dados.id) return;
  if (state.palcoIgnorado && state.palcoIgnorado === dados.id) return;
  mostrarPalco(dados);
}

function fecharPalco() {
  if (palcoAdaptativo?.hasTabs()) {
    palcoAdaptativo.closeActiveOrAll();
    return;
  }
  if (!state.palco) return;
  esconderPalco({ avisar: true });
}

/* ── eventos do núcleo ───────────────────────────────────────────────────── */
function handleEvent(event) {
  if (event.event === 'ULTRON_ONLINE') {
    connection(true);
    aplicarEstado({ core_running: true, api_running: true });
  }
  if (event.event === 'ULTRON_OFFLINE') connection(false);
  if (event.event === 'SYSTEM_STATUS') updateStatus(event.data || {});
  if (event.event === 'ISLAND_LIFECYCLE') {
    const fs = event.data?.fullscreen === true || event.data?.state === 'hidden_fullscreen';
    if (typeof state.status.fullscreen_active !== 'boolean' || state.status.fullscreen_active !== fs) {
      updateStatus({ fullscreen_active: fs });
    }
  }
  if (event.event === 'ISLAND_AI_STREAM') {
    const st = event.data || {};
    palcoAdaptativo?.onAiStream?.(st);
    if (st.phase === 'delta' && typeof st.text === 'string' && st.text.trim()) {
      const node = $('responseText');
      if (node) node.textContent = st.text;
    }
  }
  if (event.event === 'ISLAND_MEDIA_LIVE') {
    const m = event.data || {};
    state.status = {
      ...state.status,
      media_title: m.title || '',
      media_artist: m.artist || '',
      media_album: m.album || '',
      media_cover: m.cover_data_url || '',
      spotify_track: m.title || '',
      spotify_artist: m.artist || '',
      spotify_playing: Boolean(m.playing),
    };
    palcoAdaptativo?.onStatus?.(state.status);
  }
  if (event.event === 'ISLAND_SYSTEM_BADGES') {
    const b = event.data || {};
    const patch = {};
    if (typeof b.mic_muted === 'boolean') patch.microphone_paused = b.mic_muted;
    if (typeof b.mic_capturing === 'boolean') patch.microphone_capturing = b.mic_capturing;
    if (Number.isFinite(b.mic_level)) patch.microphone_level = b.mic_level;
    if (Number.isFinite(b.mic_threshold)) patch.microphone_threshold = b.mic_threshold;
    if (typeof b.speaking === 'boolean') patch.speaking = b.speaking;
    if (typeof b.fullscreen === 'boolean') patch.fullscreen_active = b.fullscreen;
    if (typeof b.cpu_percent === 'number') patch.cpu_percent = b.cpu_percent;
    if (typeof b.ram_percent === 'number') patch.ram_percent = b.ram_percent;
    if (typeof b.disk_percent === 'number') patch.disk_percent = b.disk_percent;
    if (Object.keys(patch).length) updateStatus(patch);
  }
  if (event.event === 'NOTIFICATION') {
    const message = event.data.message || 'Notificação do núcleo.';
    const atividade = document.getElementById('activityText');
    if (atividade) atividade.textContent = message;
    toast(message);
  }
  if (event.event === 'ISLAND_NOTICES') {
    const n = event.data || {};
    if (!n.clear && n.source !== 'pc' && (n.message || n.title)) {
      const prefix = n.title ? `${n.title}: ` : '';
      toast(`${prefix}${n.message || ''}`.trim());
    }
  }
  if (event.event === 'ISLAND_LIVE_ACTIVITY') {
    const la = event.data || {};
    state.status = {
      ...state.status,
      keep_awake: Boolean(la.keep_awake),
      live_timers_count: Array.isArray(la.timers) ? la.timers.length : 0,
    };
  }
  if (event.event === 'CONVERSATION_TURN') {
    const turno = event.data || {};
    adicionarTurno({ role: turno.role, text: turno.text, source: turno.source || 'voz', at: turno.at || Date.now() / 1000 });
    if (turno.role === 'user' && turno.source !== 'texto' && turno.text) {
      const bargeIn = Boolean(state.status.speaking || palcoAdaptativo?.hasTabs?.());
      palcoAdaptativo?.handleVoiceOrText(turno.text, { fromVoice: true, bargeIn });
    }
  }
  if (event.event === 'CONFIRMATION_REQUIRED') confirmation(event);
  if (event.event === 'SESSION_LOCKED') sessaoBloqueada();
  if (event.event === 'SPEECH_CONFIRM') confirmarFala(event);
  if (event.event === 'PALCO_SHOW') mostrarPalco(event.data || {});
  if (event.event === 'PALCO_HIDE') esconderPalco();
  if (event.event === 'TASK_UPDATE') atualizarTarefaLocal(event.data);
  if (event.event === 'CONTROL_ACTIVE') atualizarControleAtivo(event.data);
  if (event.event === 'TELEMETRY_SAMPLE') {
    palcoAdaptativo?.onMobileTelemetrySample?.(event.data);
  }
  if (event.event === 'SFX_EVENT') {
    const cue = event.data?.sfxEvent || event.data?.event;
    if (cue) sfxPlayer.play(cue);
  }
  if (event.event === 'WAKE_DETECTED') {
    sfxPlayer.play(SFX_EVENTS.wakeDetected);
  }
  if (event.event === 'SPEECH_END') {
    sfxPlayer.play(SFX_EVENTS.speechEnd);
  }
  if (event.event === 'SYNTHESIS_STATE') {
    const remoteState = event.data?.state;
    if (remoteState) {
      const merged = mergeUnlocksOr(synthesisState, remoteState).state;
      saveStoredSynthesis(merged);
      aplicarVisibilidadeSintese();
      if (merged.activeProfile && isProfileUnlocked(merged, merged.activeProfile)) {
        const targetTheme = TEMA_POR_PERFIL[merged.activeProfile] || 'ultron';
        if (document.documentElement.dataset.theme !== targetTheme) {
          applyTheme(targetTheme);
          pintarPerfil(merged.activeProfile);
        }
      }
    }
  }
  if (event.event === 'SYNTHESIS_EVENT') {
    executarEfeitoProvocacao(event.data, { speak: false });
  }
  if (event.event === 'COMMAND_RESULT') {
    const workflowId = event.data?.workflow_id;
    if (typeof workflowId === 'string') {
      fluxosEmExecucao.delete(workflowId);
      document.querySelectorAll('[data-fluxo]').forEach(botao => {
        if (botao.dataset.fluxo === workflowId) botao.disabled = false;
      });
      const value = event.data?.response;
      const text = typeof value === 'string' && value ? value : 'O fluxo terminou sem resultado válido.';
      const nota = $('fluxoNote');
      nota.textContent = text;
      nota.className = text.includes(' concluído (') ? 'micro nano ok' : 'micro nano err';
      responder(text);
      carregarDiario();
      if (gavetaAberta) carregarSkills();
      return;
    }
    const command = state.commands.get(event.request_id) || 'comando por voz';
    state.commands.delete(event.request_id);
    if (event.data?.execution_route || event.data?.route) {
      palcoAdaptativo?.setExecutionRoute?.(event.data.execution_route || event.data.route);
    }
    sfxPlayer.play(SFX_EVENTS.actionDone);
    const value = event.data?.response;
    const text = typeof value === 'string' && value ? value : 'O núcleo recebeu o comando.';
    responder(text);
    carregarDiario();
    if (gavetaAberta) carregarSkills();
    const escrito = state.writing > 0;
    if (escrito) state.writing -= 1;
    if (escrito) adicionarTurno({ role: 'assistant', text, source: 'texto', at: Date.now() / 1000 });
  }
}

function atualizarControleAtivo(ctrl) {
  const frame = $('activeControlFrame');
  const label = $('activeControlLabel');
  if (!frame) return;
  const ativo = Boolean(ctrl && ctrl.ativo);
  frame.hidden = !ativo;
  if (label) {
    const name = activeProfileConfig().displayName;
    const acao = ativo && typeof ctrl?.acao === 'string' && ctrl.acao ? ctrl.acao : '';
    label.textContent = acao ? `${name} EM CONTROLE ATIVO · ${acao}` : `${name} EM CONTROLE ATIVO`;
  }
}

/* ── envio ───────────────────────────────────────────────────────────────── */
async function executarEfeitoProvocacao(res, { speak = true } = {}) {
  if (!res || !res.handled) return;
  if (res.stage === 1) {
    palcoAdaptativo?.triggerColoredShockwave?.('#D92332');
    orb?.pulsar?.();
    responder(res.reply);
    if (speak) falarSintese(res.reply);
    return;
  }
  if (res.stage === 2) {
    await runCobaltMicroGlitch({
      chamberEl: $('chamber'),
      coreEl: $('core'),
      audio: synthAudio,
      durationMs: 165,
    });
    responder(res.reply);
    if (speak) falarSintese(res.reply);
    return;
  }
  if (res.stage === 3) {
    const merged = mergeUnlocksOr(synthesisState, res.state || {
      activeProfile: 'jarvis',
      unlocks: { ...synthesisState.unlocks, jarvis: true },
      lastSyncTimestamp: Date.now(),
    }).state;
    merged.activeProfile = 'jarvis';
    saveStoredSynthesis(merged);
    sfxPlayer.play(SFX_EVENTS.jarvisTakeover, { profile: 'jarvis' });
    await runNexusBackupSequence({
      doc: document,
      overlayEl: $('nexusBackupOverlay'),
      terminalEl: $('nexusTerminalLines'),
      coreEl: $('core'),
      audio: synthAudio,
      lines: res.terminal_lines,
      onSwitchToJarvis: async () => {
        aplicarVisibilidadeSintese();
        await sincronizarTemaEPerfil('jarvis');
      },
      onTriggerShockwave: color => palcoAdaptativo?.triggerColoredShockwave?.(color),
      onSpeakJarvis: texto => {
        responder(texto);
        if (speak) falarSintese(texto);
      },
      onComplete: () => {
        aplicarVisibilidadeSintese();
      },
    });
  }
}

async function iniciarCinematicaVisao({ replay = false } = {}) {
  if (fusionActive) return;
  if (!synthesisState.unlocks.jarvis) {
    palcoAdaptativo?.triggerColoredShockwave?.('#D92332');
    orb?.pulsar?.();
    responder(SYNTHESIS_LINES.lockedFusion);
    falarSintese(SYNTHESIS_LINES.lockedFusion);
    return;
  }
  fusionActive = true;
  sfxPlayer.play(SFX_EVENTS.visionFusion, { profile: 'visao' });
  launchVisionFusionCinematic({
    doc: document,
    win: window,
    overlayEl: $('visionFusionOverlay'),
    onSpeakVision: text => falarSintese(text),
    onComplete: async () => {
      fusionActive = false;
      const unlockedState = saveStoredSynthesis({
        activeProfile: 'visao',
        unlocks: { jarvis: true, visao: true },
        lastSyncTimestamp: Date.now(),
      });
      if (!replay && state.connected && transport.synthesisUpdate) {
        try {
          await transport.synthesisUpdate({ unlock: 'visao', activeProfile: 'visao' });
        } catch {}
      } else if (state.connected && transport.synthesisUpdate) {
        try {
          await transport.synthesisUpdate({ activeProfile: 'visao' });
        } catch {}
      }
      aplicarVisibilidadeSintese();
      sincronizarTemaEPerfil(TEMA_POR_PERFIL[unlockedState.activeProfile] || 'amber');
      responder(SYNTHESIS_LINES.visionAwakening);
      carregarPersonalidade();
    },
  });
}

async function send(text) {
  text = String(text || '').trim();
  if (!text) return false;
  if (!synthesisState.unlocks.jarvis) {
    let prov = null;
    if (state.connected && transport.synthesisProvoke) {
      try { prov = await transport.synthesisProvoke(text); } catch { prov = null; }
    }
    if (!prov) {
      prov = provocationTracker.evaluate(text, synthesisState);
    } else if (!prov.handled) {
      prov = null;
    }
    if (prov && prov.handled) {
      adicionarTurno({ role: 'user', text, source: 'texto', at: Date.now() / 1000 });
      adicionarTurno({ role: 'assistant', text: prov.reply, source: 'nucleo', at: Date.now() / 1000 });
      await executarEfeitoProvocacao(prov, { speak: true });
      return true;
    }
  }
  if (palcoAdaptativo?.handleVoiceOrText(text, { fromVoice: false, bargeIn: Boolean(state.status.speaking || palcoAdaptativo?.hasTabs?.()) })) {
    adicionarTurno({ role: 'user', text, source: 'texto', at: Date.now() / 1000 });
    responder('Interface adaptativa atualizada.');
    sfxPlayer.play(SFX_EVENTS.actionDone);
    return true;
  }
  if (!state.connected) { toast('O núcleo está desconectado.'); return false; }
  state.writing += 1;
  adicionarTurno({ role: 'user', text, source: 'texto', at: Date.now() / 1000 });
  responder('Enviado. Aguardando o núcleo…');
  $('stateWord').textContent = 'TRABALHANDO';
  orb.definir({ rotulo: 'TRABALHANDO', energia: 0.5, brilho: 1, humor: 'trabalhando', dica: 'Executando o pedido…' });
  try {
    const result = await transport.command(text);
    state.commands.set(result.operation_id, text);
    return true;
  } catch (error) {
    if (state.writing > 0) state.writing -= 1;
    responder(error.message);
    toast(error.message);
    aplicarEstado(state.status);
    return false;
  }
}

async function toggleMicrophone() {
  try {
    const result = await transport.setMicrophonePaused(!state.paused);
    state.paused = result.paused;
    updateStatus({ core_running: true, microphone_paused: state.paused, microphone_state: state.paused ? 'pausado' : 'ativo' });
    const cfg = activeProfileConfig();
    toast(state.paused ? 'Escuta pausada.' : `Escuta retomada. ${cfg.inputPlaceholder}`);
  } catch (error) { toast(`Não foi possível alterar o microfone: ${error.message}`); }
}

async function refreshMicrophones() {
  const select = $('microphoneSelect');
  const status = $('microphoneDeviceStatus');
  try {
    const result = await transport.listMicrophones();
    select.replaceChildren();
    if (!result.selected_available) {
      const missing = document.createElement('option');
      missing.value = '__missing__';
      missing.textContent = `indisponível: ${result.selected_name}`;
      select.append(missing);
    }
    for (const device of result.devices || []) {
      const option = document.createElement('option');
      option.value = device.id ?? '';
      option.textContent = device.name;
      select.append(option);
    }
    select.value = result.selected_available ? (result.selected_id ?? '') : '__missing__';
    status.textContent = result.selected_available
      ? `ativo: ${result.active_name || result.selected_name}`
      : `O microfone salvo "${result.selected_name}" não está conectado. Escolha outra entrada.`;
  } catch (error) {
    status.textContent = `não foi possível listar as entradas: ${error.message}`;
  }
}

async function saveMicrophone() {
  const id = $('microphoneSelect').value;
  if (id === '__missing__') { toast('Escolha uma entrada disponível antes de aplicar.'); return; }
  $('saveMicrophone').disabled = true;
  try {
    const result = await transport.selectMicrophone(id || null);
    $('microphoneDeviceStatus').textContent = `ativo: ${result.active_name || result.selected_name}`;
    toast(`Microfone: ${result.selected_name}.`);
    await refreshMicrophones();
  } catch (error) {
    $('microphoneDeviceStatus').textContent = `não foi possível aplicar: ${error.message}`;
  } finally {
    $('saveMicrophone').disabled = false;
  }
}

async function refreshStatus(show = false) {
  try {
    const [health, status] = await Promise.all([window.ultron.health(), window.ultron.status()]);
    if (!health.ok || !status.core_running) throw new Error('Núcleo local indisponível.');
    connection(true);
    updateStatus(status);
    if (show) toast('Conexão com o núcleo confirmada.');
  } catch (error) {
    connection(false);
    if (show) toast(error.message);
  }
}


/* ── voz e jeito: testar microfone, escolher voz, estilo e dados ─────────── */
let vozCache = null;
let vozEscolhida = '';

function vozNota(texto, classe = '') {
  const alvo = $('testResult');
  if (!alvo) return;
  alvo.textContent = texto;
  alvo.className = `micro nano ${classe}`;
}

function separarRotulo(rotulo) {
  const texto = String(rotulo || '').trim();
  const achado = texto.match(/^(.+?)\s*\((.+)\)$/);
  return achado ? { nome: achado[1].trim(), detalhe: achado[2].trim() } : { nome: texto, detalhe: '' };
}

function pintarVoz(id) {
  vozEscolhida = id || '';
  const select = $('voiceSelect');
  if (select) select.value = vozEscolhida;
  document.querySelectorAll('#voiceCards [data-voz]').forEach(node => {
    node.setAttribute('aria-checked', String(node.dataset.voz === vozEscolhida));
  });
}

function renderVoiceCards(vozes, atual) {
  const grade = $('voiceCards');
  if (!grade) return;
  grade.replaceChildren();
  if (!vozes.length) {
    const vazio = document.createElement('p');
    vazio.className = 'choice-empty';
    vazio.textContent = 'nenhuma voz disponível agora. A reserva local continua funcionando.';
    grade.append(vazio);
    return;
  }
  for (const voz of vozes) {
    const { nome, detalhe } = separarRotulo(voz.rotulo || voz.id);
    const cartao = document.createElement('button');
    cartao.type = 'button';
    cartao.className = 'choice-card';
    cartao.dataset.voz = voz.id;
    cartao.setAttribute('role', 'radio');
    cartao.setAttribute('aria-checked', 'false');
    const titulo = document.createElement('b');
    titulo.textContent = nome || voz.id;
    const nota = document.createElement('span');
    nota.textContent = detalhe || voz.id;
    cartao.append(titulo, nota);
    cartao.addEventListener('click', () => escolherVoz(voz.id));
    grade.append(cartao);
  }
  pintarVoz(atual);
}

async function carregarVoz() {
  try {
    vozCache = await window.ultron.vozInfo();
    const select = $('voiceSelect');
    select.replaceChildren();
    const padrao = document.createElement('option');
    padrao.value = '';
    padrao.textContent = `voz padrão (${activeProfileConfig().displayName})`;
    select.append(padrao);
    for (const voz of vozCache.vozes || []) {
      const opcao = document.createElement('option');
      opcao.value = voz.id;
      opcao.textContent = voz.rotulo || voz.id;
      select.append(opcao);
    }
    const atual = vozCache.preferencias?.voz || vozCache.ativas?.id || '';
    select.value = [...select.options].some(o => o.value === atual) ? atual : '';
    renderVoiceCards(vozCache.vozes || [], atual);
    const modoAtual = vozCache.preferencias?.modo || vozCache.ativas?.modo || 'auto';
    const modeSelect = $('voiceModeSelect');
    if (modeSelect && modeSelect.isConnected) modeSelect.value = modoAtual;
    const bargeAtivo = vozCache.preferencias?.barge_in_livre !== false;
    const bargeBtn = $('bargeInToggle');
    if (bargeBtn && bargeBtn.isConnected) {
      bargeBtn.setAttribute('aria-pressed', String(bargeAtivo));
      bargeBtn.textContent = bargeAtivo
        ? 'interrupção por voz (barge-in): ativo'
        : 'interrupção por voz (barge-in): só palavra de despertar';
    }
    const liveOk = vozCache.ativas?.live_disponivel === true;
    const note = $('voiceModeNote');
    if (note) {
      note.textContent = liveOk
        ? `modo: ${modoAtual} · Gemini Live disponível`
        : `modo: ${modoAtual} · adicione GEMINI_API_KEY no Cofre para ativar Gemini Live`;
    }
    const vozesNuvem = vozCache.preferencias?.vozes_nuvem || {};
    for (const [perfil, elId] of [
      ['ultron', 'fishVoiceUltron'],
      ['jarvis', 'fishVoiceJarvis'],
      ['visao', 'fishVoiceVisao'],
    ]) {
      const campo = $(elId);
      if (campo) campo.value = vozesNuvem[perfil] || '';
    }
    const nuvemAtiva = vozCache.ativas?.nuvem_ativa === true;
    const chaveNuvemOk = vozCache.ativas?.nuvem_chave_configurada === true;
    const perfilAtivo = String(vozCache.ativas?.perfil || 'ultron').toUpperCase();
    const nuvemIdAtivo = vozCache.ativas?.nuvem_id || '';
    const fishStatus = $('fishVoiceStatus');
    if (fishStatus) {
      fishStatus.className = `micro nano ${nuvemAtiva ? 'ok' : ''}`;
      if (!chaveNuvemOk) {
        fishStatus.textContent = 'chave Fish Audio ausente (configure VOZ_NUVEM_CHAVE no Cofre ou .env).';
      } else if (nuvemAtiva) {
        fishStatus.textContent = `Fish Audio pronto para ${perfilAtivo} (ID: ${nuvemIdAtivo.slice(0, 12)}…).`;
      } else {
        fishStatus.textContent = `chave Fish Audio configurada · sem ID para ${perfilAtivo} (usando Edge TTS).`;
      }
    }
    $('voiceActive').textContent = nuvemAtiva
      ? `voz ativa: Fish Audio (${perfilAtivo}) · reserva: ${vozCache.ativas?.id || atual || '--'} · modo: ${modoAtual}`
      : `voz ativa: ${vozCache.ativas?.id || atual || '--'} · modo: ${modoAtual}`;
  } catch (error) {
    vozNota(`não consegui ler as vozes (${error.message})`, 'err');
  }
}

async function salvarModoVoz() {
  const modo = $('voiceModeSelect').value || 'auto';
  try {
    await window.ultron.vozSalvar({ modo });
    await carregarVoz();
    vozNota(`modo de áudio atualizado para: ${modo}.`, 'ok');
  } catch (error) {
    vozNota(`não consegui salvar o modo de áudio (${error.message})`, 'err');
  }
}

async function alternarBargeIn() {
  const btn = $('bargeInToggle');
  const novo = btn.getAttribute('aria-pressed') !== 'true';
  try {
    await window.ultron.vozSalvar({ barge_in_livre: novo });
    await carregarVoz();
    vozNota(novo ? 'barge-in por fala livre ativado.' : 'barge-in restrito à palavra de despertar.', 'ok');
  } catch (error) {
    vozNota(`não consegui alterar o barge-in (${error.message})`, 'err');
  }
}

async function escolherVoz(id) {
  if (!id) return;
  pintarVoz(id);
  vozNota('salvando a voz…');
  try {
    await window.ultron.vozSalvar({ voz: id });
    await carregarVoz();
    vozNota('voz salva. ouça o teste…');
    const r = await window.ultron.vozTestar('Olá. Esta é a minha voz.');
    if (r.ok) vozNota(`voz em uso: ${r.voz?.id || id}`, 'ok');
    else vozNota(r.erro || 'a voz foi salva, mas o teste não respondeu', 'err');
  } catch (error) {
    vozNota(`não consegui salvar a voz (${error.message})`, 'err');
  }
}

async function testarMicrofone() {
  vozNota('medindo o nível do microfone (1,2 s)…');
  try {
    const r = await window.ultron.microfoneTestar();
    if (r.ok) vozNota(`microfone ok · nível ${r.nivel} · limiar sugerido ${r.limiar_padrao}`, 'ok');
    else vozNota(r.erro || 'o microfone não respondeu', 'err');
  } catch (error) {
    vozNota(`falha no teste de microfone (${error.message})`, 'err');
  }
}

async function testarVoz() {
  vozNota('gerando o áudio de teste…');
  try {
    const cfg = activeProfileConfig();
    const r = await window.ultron.vozTestar(`${cfg.displayName}, teste de voz concluído.`);
    if (r.ok) vozNota(`${r.aviso || ''} voz: ${r.voz?.id || '--'}`, 'ok');
    else vozNota(r.erro || 'não consegui falar', 'err');
  } catch (error) {
    vozNota(`falha no teste de voz (${error.message})`, 'err');
  }
}

async function salvarVoz() {
  const voz = $('voiceSelect').value;
  if (!voz) { vozNota('escolha uma voz na lista antes de aplicar.'); return; }
  try {
    await window.ultron.vozSalvar({ voz });
    await carregarVoz();
    vozNota('voz salva. Use "testar voz" para ouvir.', 'ok');
  } catch (error) {
    vozNota(`não consegui salvar a voz (${error.message})`, 'err');
  }
}

async function salvarVozesNuvem() {
  const vozes_nuvem = {
    ultron: ($('fishVoiceUltron')?.value || '').trim(),
    jarvis: ($('fishVoiceJarvis')?.value || '').trim(),
    visao: ($('fishVoiceVisao')?.value || '').trim(),
  };
  const statusEl = $('fishVoiceStatus');
  if (Object.values(vozes_nuvem).some(v => /\s/.test(v))) {
    if (statusEl) {
      statusEl.className = 'micro nano err';
      statusEl.textContent = 'os IDs do Fish Audio não podem conter espaços.';
    }
    return;
  }
  try {
    await window.ultron.vozSalvar({ vozes_nuvem });
    await carregarVoz();
    vozNota('IDs Fish Audio por personalidade salvos.', 'ok');
  } catch (error) {
    if (statusEl) {
      statusEl.className = 'micro nano err';
      statusEl.textContent = `não consegui salvar os IDs (${error.message})`;
    }
    vozNota(`não consegui salvar os IDs Fish Audio (${error.message})`, 'err');
  }
}

/* ── personalidade: identidade, jeito, dados do usuário e saudação ────────── */
const painelPersonalidade = criarPainelPersonalidade({
  $,
  onPerfilMudou: perfil => {
    applyTheme(TEMA_POR_PERFIL[perfil] || 'ultron');
    carregarVoz();
  },
  isProfileUnlocked: perfil => isProfileUnlocked(synthesisState, perfil),
});
const pintarPerfil = painelPersonalidade.pintarPerfil;
const selecionarPerfil = painelPersonalidade.selecionarPerfil;
const carregarPersonalidade = painelPersonalidade.carregarPersonalidade;
const salvarPersonalidade = painelPersonalidade.salvarPersonalidade;
const alternarSaudacao = painelPersonalidade.alternarSaudacao;
const previaPersonalidade = painelPersonalidade.previaPersonalidade;
const restaurarPersonalidade = painelPersonalidade.restaurarPersonalidade;

async function sincronizarTemaEPerfil(tema) {
  const perfilAlvo = PERFIL_POR_TEMA[tema] || 'ultron';
  if (!isProfileUnlocked(synthesisState, perfilAlvo)) return;
  applyTheme(tema);
  saveStoredSynthesis({ ...synthesisState, activeProfile: perfilAlvo, lastSyncTimestamp: Date.now() });
  if (state.connected && transport.synthesisUpdate) {
    transport.synthesisUpdate({ activeProfile: perfilAlvo }).catch(() => {});
  }
  await selecionarPerfil(perfilAlvo);
}

/* abas internas: voz · jeito · microfone · sobre você */
function mostrarAba(nome) {
  const abas = { voz: 'paneVoice', jeito: 'paneStyle', microfone: 'paneMic', sobre: 'paneAbout' };
  const botoes = { voz: 'tabVoice', jeito: 'tabStyle', microfone: 'tabMic', sobre: 'tabAbout' };
  for (const [chave, idPainel] of Object.entries(abas)) {
    const painel = $(idPainel);
    const botao = $(botoes[chave]);
    const ativo = chave === nome;
    if (painel) painel.hidden = !ativo;
    if (botao) botao.setAttribute('aria-selected', String(ativo));
  }
}

/* categorias da gaveta de sistema: nucleo · cofre · memoria · skills · automacao */
function mostrarCategoriaDrawer(categoria) {
  const selecionada = categoria || 'nucleo';
  document.querySelectorAll('[data-drawer-tab]').forEach(botao => {
    botao.setAttribute('aria-selected', String(botao.dataset.drawerTab === selecionada));
  });
  document.querySelectorAll('#drawer [data-drawer-cat]').forEach(bloco => {
    bloco.hidden = bloco.dataset.drawerCat !== selecionada;
  });
  const corpo = $('drawer')?.querySelector('.drawer-body');
  if (corpo) corpo.scrollTop = 0;
}


/* Confirmação de fala incerta: mostramos as interpretações e NADA é executado
   sem escolha. Cancelar significa não executar. */
function confirmarFala(event) {
  const dados = event.data || {};
  const opcoes = Array.isArray(dados.alternativas) && dados.alternativas.length ? dados.alternativas : [dados.fala];
  const linha = opcoes.map((opcao, indice) => `${indice + 1}. ${opcao}`).join('\n');
  const aceito = window.confirm(`Não entendi com certeza. ${dados.motivo || ''}\n\n${linha}\n\nExecutar a primeira interpretação?`);
  toast(aceito ? `confirmado: ${opcoes[0]}` : `descartado: ${opcoes[0]}`);
  // responde pelo canal oficial de confirmações (sem PIN: não é ação crítica)
  if (dados.request_id) {
    transport.confirm(dados.request_id, aceito).catch(() => {});
  }
}



/* ── cofre de chaves: salvar cifrado, testar e remover ───────────────────── */
/* A chave NUNCA volta para a tela: o status traz só o final mascarado e a fonte. */
let cofreStatusAtual = null;
let cofreFiltro = 'all';

function notaCofre(texto, classe = '') {
  const alvo = $('cofreNote');
  alvo.textContent = texto;
  alvo.className = `micro nano ${classe}`;
}

function pintarCofre(status) {
  cofreStatusAtual = status;
  const itens = Array.isArray(status?.itens) ? status.itens : [];
  const configuradas = itens.filter(i => i.configurada).length;
  const contador = $('cofreCount');
  if (contador) contador.textContent = `${configuradas} de ${itens.length} ativas`;

  const visiveis = cofreFiltro === 'active' ? itens.filter(i => i.configurada) : itens;
  const lista = $('cofreList');
  lista.replaceChildren();
  if (!visiveis.length) {
    const vazio = document.createElement('span');
    vazio.className = 'micro nano';
    vazio.textContent = cofreFiltro === 'active'
      ? 'nenhuma credencial ativa ainda'
      : 'nenhuma credencial listada';
    lista.append(vazio);
  }
  for (const item of visiveis) {
    const linha = document.createElement('div');
    linha.className = 'cofre-item';
    const info = document.createElement('div');
    info.className = 'cofre-item-info';
    info.title = 'Selecionar no formulário acima';
    info.onclick = () => {
      const select = $('cofreNome');
      if (select && [...select.options].some(o => o.value === item.nome)) {
        select.value = item.nome;
      }
      $('cofreValor')?.focus();
    };
    const dot = document.createElement('i');
    dot.className = `cofre-dot ${item.configurada ? 'ok' : ''}`;
    const nome = document.createElement('span');
    nome.textContent = item.rotulo;
    info.append(dot, nome);

    const estado = document.createElement('b');
    estado.className = item.configurada ? 'ok' : 'nok';
    estado.textContent = item.configurada
      ? `${item.fonte === 'cofre' ? 'cofre' : '.env'} · ${item.dica || '••••'}`
      : 'pendente';
    const acoes = document.createElement('div');

    if (item.link) {
      const link = document.createElement('button');
      link.type = 'button';
      link.textContent = 'obter';
      link.title = 'Abrir a página oficial no navegador';
      link.onclick = async () => {
        try {
          const aberto = await window.ultron.abrirLink(item.link);
          if (!aberto) notaCofre('não consegui abrir o link oficial.', 'err');
        } catch (error) { notaCofre(`falha ao abrir o link (${error.message})`, 'err'); }
      };
      acoes.append(link);
    }
    if (item.testavel) {
      const testar = document.createElement('button');
      testar.type = 'button';
      testar.textContent = 'testar';
      testar.disabled = !item.configurada;
      testar.onclick = async () => {
        notaCofre('testando a chave com o provedor…');
        try {
          const r = await window.ultron.cofreTestar(item.nome);
          notaCofre(r.mensagem, r.ok ? 'ok' : 'err');
        } catch (error) { notaCofre(`falha no teste (${error.message})`, 'err'); }
      };
      acoes.append(testar);
    }
    if (item.fonte === 'cofre') {
      const remover = document.createElement('button');
      remover.type = 'button';
      remover.textContent = 'remover';
      remover.onclick = async () => {
        if (!window.confirm(`Remover a credencial ${item.rotulo} do cofre?\n\nSe houver chave no .env, ela volta a ser usada.`)) return;
        try {
          const novo = await window.ultron.cofreRemover(item.nome);
          pintarCofre(novo);
          notaCofre('credencial removida do cofre.', 'ok');
        } catch (error) { notaCofre(`não consegui remover (${error.message})`, 'err'); }
      };
      acoes.append(remover);
    }
    linha.append(info, estado, acoes);
    lista.append(linha);
  }
  $('cofreProtecao').textContent = `proteção: ${status.protecao} · precedência: ${status.precedencia}`;
  $('cofreArquivo').textContent = status.arquivo || 'dados/cofre.json';
}

async function carregarCofre() {
  try {
    pintarCofre(await window.ultron.cofreStatus());
  } catch (error) {
    notaCofre(`não consegui ler o cofre (${error.message})`, 'err');
  }
}

async function salvarNoCofre() {
  const nome = $('cofreNome').value;
  const campo = $('cofreValor');
  const valor = campo.value.trim();
  if (!valor) { notaCofre('cole a chave antes de salvar.'); return; }
  notaCofre('salvando cifrado…');
  try {
    const status = await window.ultron.cofreGuardar(nome, valor);
    campo.value = '';                    // o valor não fica na tela
    pintarCofre(status);
    notaCofre('credencial guardada cifrada. Use "testar" para confirmar que o provedor aceita.', 'ok');
    carregarVoz();
  } catch (error) {
    notaCofre(`não consegui salvar (${error.message})`, 'err');
  }
}

/* ── memória: consultar, corrigir e apagar fatos ─────────────────────────── */
const painelMemoria = criarPainelMemoria({ $ });
const carregarFatos = painelMemoria.carregarFatos;
const carregarLembretes = painelMemoria.carregarLembretes;
const carregarAgenda = painelMemoria.carregarAgenda;

/* Fluxos: a lista e a execução usam os contratos diretos do núcleo. */
const fluxosEmExecucao = new Set();
async function carregarFluxos() {
  const lista = $("fluxosList");
  const nota = $("fluxoNote");
  if (!lista) return;
  const carregando = document.createElement("span");
  carregando.className = "micro nano";
  carregando.textContent = "carregando fluxos…";
  lista.replaceChildren(carregando);
  try {
    const resposta = await window.ultron.fluxosListar();
    const fluxos = Array.isArray(resposta?.fluxos) ? resposta.fluxos : [];
    const validos = fluxos.filter(fluxo => fluxo && typeof fluxo.id === "string" &&
      /^[a-z0-9][a-z0-9._-]{0,39}$/.test(fluxo.id));
    if (!validos.length) {
      const vazio = document.createElement("span");
      vazio.className = "micro nano";
      vazio.textContent = "nenhum fluxo disponível";
      lista.replaceChildren(vazio);
      if (nota) nota.textContent = "";
      return;
    }
    const fragmento = document.createDocumentFragment();
    for (const fluxo of validos) {
      const botao = document.createElement("button");
      const titulo = typeof fluxo.titulo === "string" && fluxo.titulo.trim() ? fluxo.titulo : fluxo.id;
      const quantidade = Array.isArray(fluxo.etapas) ? fluxo.etapas.length : 0;
      botao.type = "button";
      botao.className = "ghost";
      botao.dataset.fluxo = fluxo.id;
      botao.disabled = fluxosEmExecucao.has(fluxo.id);
      botao.textContent = `${titulo} (${quantidade} etapa${quantidade === 1 ? "" : "s"})`;
      botao.title = typeof fluxo.descricao === "string" ? fluxo.descricao : titulo;
      botao.addEventListener("click", () => rodarFluxo(fluxo.id));
      fragmento.append(botao);
    }
    lista.replaceChildren(fragmento);
    if (nota) nota.textContent = `${validos.length} fluxo(s) disponível(is).`;
  } catch {
    const erro = document.createElement("span");
    erro.className = "micro nano err";
    erro.textContent = "não consegui carregar os fluxos";
    lista.replaceChildren(erro);
    if (nota) nota.textContent = "verifique a conexão com o núcleo";
  }
}
const skillsManager = criarGerenciadorSkills({
  confirmar: mensagem => window.confirm(mensagem),
});
function carregarSkills() {
  return skillsManager.carregar();
}
async function rodarFluxo(id) {
  if (typeof id !== 'string' || !/^[a-z0-9][a-z0-9._-]{0,39}$/.test(id) || fluxosEmExecucao.has(id)) return;
  const nota = $('fluxoNote');
  if (!state.connected) {
    nota.textContent = 'o núcleo está desconectado';
    nota.className = 'micro nano err';
    return;
  }
  fluxosEmExecucao.add(id);
  document.querySelectorAll('[data-fluxo]').forEach(botao => {
    if (botao.dataset.fluxo === id) botao.disabled = true;
  });
  nota.textContent = 'iniciando fluxo diretamente…';
  nota.className = 'micro nano';
  try {
    const resultado = await transport.executarFluxo(id);
    if (!resultado || typeof resultado.operation_id !== 'string' || !/^[a-f0-9]{32}$/.test(resultado.operation_id)) {
      throw new Error('Resposta inválida do núcleo.');
    }
    if (fluxosEmExecucao.has(id)) nota.textContent = 'fluxo em execução…';
  } catch (error) {
    fluxosEmExecucao.delete(id);
    document.querySelectorAll('[data-fluxo]').forEach(botao => {
      if (botao.dataset.fluxo === id) botao.disabled = false;
    });
    nota.textContent = `não consegui iniciar o fluxo (${error.message})`;
    nota.className = 'micro nano err';
  }
}

/* ── automações de disco (bloco 1) e processos/hardware (bloco 2) ────────── */
const painelBlocos = criarPainelBlocos({ $, transport, toast });
const carregarBloco1 = painelBlocos.carregarBloco1;
const carregarBloco2 = painelBlocos.carregarBloco2;
painelBlocos.vincularControles();

/* ── atualização pelo GitHub ─────────────────────────────────────────────── */
/* Fluxo do botão "atualizar ULTRON":
     1. verificar se há versão nova no GitHub;
     2. baixar, conferir o SHA-256 e aplicar;
     3. se sobrar arquivo em uso, pedir o reinício (ou reiniciar na hora, se o
        usuário confirmar). O progresso aparece na própria barra.               */
const updateUi = { job: null, timer: null, version: window.ultron?.version || '3.5.0', busy: false };

function updateLinha(texto, classe = '') {
  const alvo = $('updateState');
  alvo.textContent = texto;
  alvo.className = classe;
}

function progresso(percent) {
  const caixa = $('updateProgress');
  const barra = $('updateProgressBar');
  const valor = Number.isFinite(percent) ? Math.max(0, Math.min(100, percent)) : null;
  caixa.hidden = valor === null;
  barra.style.width = `${valor ?? 0}%`;
}

function botaoAtualizar(estado) {
  const botao = $('updateAction');
  botao.disabled = estado === 'ocupado';
  botao.textContent = estado === 'ocupado' ? 'atualizando…' : `atualizar ${activeProfileConfig().shortDockLabel}`;
}

function mostrarVersao(info) {
  if (!info) return;
  if (info.current_version) {
    updateUi.version = info.current_version;
    $('updateVersion').textContent = info.current_version;
    $('dockVersion').textContent = info.current_version;
  }
  const check = info.last_check;
  if (check?.status === 'erro') updateLinha(check.message || 'não foi possível verificar', 'err');
  else if (check?.status === 'sem_release') updateLinha('sem release no GitHub');
  else if (check?.update_available) updateLinha(`versão ${check.latest_version} disponível`, 'warn');
  else if (check) updateLinha('atualizado', 'ok');
  if (info.needs_restart) {
    $('updateRestart').hidden = false;
    updateLinha('reinicie para concluir', 'warn');
  }
}

async function acompanharAtualizacao() {
  clearInterval(updateUi.timer);
  updateUi.timer = setInterval(async () => {
    try {
      const info = await window.ultron.updateInfo();
      const job = info?.job;
      if (!job) return;
      updateUi.job = job;
      progresso(job.percent);
      if (job.status === 'baixando' || job.status === 'aplicando') {
        updateLinha(job.message || 'baixando…', 'warn');
      } else if (job.status === 'pronto') {
        clearInterval(updateUi.timer);
        updateUi.timer = null;
        progresso(100);
        botaoAtualizar('livre');
        if (job.needs_restart) {
          updateLinha(job.message || 'reinicie para concluir', 'warn');
          $('updateRestart').hidden = false;
          $('updateRollback').hidden = false;
          pedirReinicio(job);
        } else {
          updateLinha(job.message || 'atualização aplicada', 'ok');
        }
      } else if (job.status === 'erro') {
        clearInterval(updateUi.timer);
        updateUi.timer = null;
        botaoAtualizar('livre');
        progresso(null);
        updateLinha(job.message || 'falhou', 'err');
      } else if (job.status === 'atualizado') {
        clearInterval(updateUi.timer);
        updateUi.timer = null;
        botaoAtualizar('livre');
        updateLinha(job.message || 'já está atualizado', 'ok');
      }
    } catch { /* núcleo ocupado: tenta de novo no próximo tique */ }
  }, 900);
}

/* Passo 3: perguntar antes de reiniciar (com opção de depois). */
function pedirReinicio(job) {
  const versao = job?.version ? ` ${job.version}` : '';
  if (window.confirm(`Atualização${versao} aplicada.\n\nReiniciar ${activeProfileConfig().displayName} agora para concluir?`)) {
    reiniciarAgora();
  } else {
    updateLinha('reinicie quando quiser para concluir', 'warn');
  }
}

async function reiniciarAgora() {
  $('updateRestart').disabled = true;
  updateLinha('aplicando e reiniciando…', 'warn');
  try { await window.ultron.updateLaunch(); }
  catch (error) {
    updateLinha(`não consegui reiniciar: ${error.message}`, 'err');
    $('updateRestart').disabled = false;
  }
}

/* Passo 1 + 2: um clique faz tudo. */
async function atualizarUltron() {
  if (updateUi.busy) return;
  updateUi.busy = true;
  botaoAtualizar('ocupado');
  progresso(4);
  updateLinha('verificando no GitHub…');
  try {
    const info = await window.ultron.updateCheck();
    if (info.status === 'erro') { updateLinha(info.message || 'falha ao consultar', 'err'); progresso(null); return; }
    if (info.status === 'sem_release') { updateLinha('ainda não há release publicado', 'warn'); progresso(null); return; }
    if (!info.update_available) {
      progresso(100);
      updateLinha(`você já está na versão mais recente (${info.current_version})`, 'ok');
      return;
    }
    updateLinha(`versão ${info.latest_version} encontrada · baixando…`, 'warn');
    progresso(12);
    await window.ultron.updateApply(false);
    acompanharAtualizacao();
  } catch (error) {
    updateLinha(`falha na atualização (${error.message})`, 'err');
    progresso(null);
  } finally {
    updateUi.busy = false;
    if (!updateUi.timer) botaoAtualizar('livre');
  }
}

async function desfazerAtualizacao() {
  try {
    await window.ultron.updateRollback();
    updateLinha('backup restaurado', 'ok');
    toast('Versão anterior restaurada.');
  } catch {
    updateLinha('não há backup para restaurar', 'err');
  }
}

/* ── barras recolhíveis (bate-papo e diário) ──────────────────────────────── */
/* Nascem abertas nos docks, lembram a escolha e recolhem para 46px. O diário
   começa recolhido abaixo de 1280px; a preferência salva vence o padrão. */
const RAILS = {
  chat: { chave: 'ultron-chat-aberto', attr: 'data-chat', botoes: ['collapseChat'],
    alternador: 'toggleChat', rotulo: 'bate-papo', tecla: 'Ctrl+1', painel: 'drawerChat' },
  sys: { chave: 'ultron-sys-aberto', attr: 'data-sys', botoes: ['collapseSystem'],
    alternador: 'toggleSystem', rotulo: 'diário', tecla: 'Ctrl+2', painel: 'sidePanel' },
};

function aplicarRail(nome, aberto, { persistir = true } = {}) {
  const rail = RAILS[nome];
  document.documentElement.setAttribute(rail.attr, aberto ? 'on' : 'off');
  const titulo = `${aberto ? 'Recolher' : 'Abrir'} ${rail.rotulo} (${rail.tecla})`;
  for (const id of rail.botoes) {
    const botao = $(id);
    botao.setAttribute('aria-pressed', String(aberto));
    botao.setAttribute('aria-expanded', String(aberto));
    botao.title = titulo;
  }
  const alternador = $(rail.alternador);
  alternador.setAttribute('aria-expanded', String(aberto));
  alternador.title = titulo;
  const painel = $(rail.painel);
  painel.setAttribute('aria-hidden', String(!aberto));
  // só a escolha do usuário é lembrada; o padrão por largura não vira preferência
  if (persistir) { try { localStorage.setItem(rail.chave, aberto ? '1' : '0'); } catch {} }
  if (nome === 'sys' && aberto) carregarDiario();
  return aberto;
}

function railAberto(nome) {
  return document.documentElement.getAttribute(RAILS[nome].attr) !== 'off';
}

function alternarRail(nome) {
  return aplicarRail(nome, !railAberto(nome));
}

function restaurarRails() {
  const padrao = { chat: '1', sys: window.innerWidth >= 1280 ? '1' : '0' };
  for (const nome of Object.keys(RAILS)) {
    let salvo = null;
    try { salvo = localStorage.getItem(RAILS[nome].chave); } catch {}
    aplicarRail(nome, (salvo ?? padrao[nome]) !== '0', { persistir: false });
  }
}


/* Mesma família do bate-papo: entra pela direita, encostada na câmara, sem
   cobrir o conteúdo. Fecha pela seta "fechar", pelo Esc ou clicando fora. */
let gavetaAberta = false;
let gavetaSaindo = 0;

function posicionarBarra() {
  // a barra nasce abaixo da ponte e acompanha a altura real da câmara
  const topo = document.querySelector('.bridge')?.getBoundingClientRect().bottom ?? 64;
  document.documentElement.style.setProperty('--stage-top', `${Math.round(topo + 8)}px`);
}

function drawer(open, { focar = true } = {}) {
  const painel = $('drawer');
  const fundo = $('drawerBackdrop');
  gavetaAberta = Boolean(open);
  document.documentElement.dataset.drawer = open ? 'on' : 'off';
  painel.setAttribute('aria-hidden', String(!open));
  $('openSettings').setAttribute('aria-expanded', String(Boolean(open)));
  $('openSettings').setAttribute('aria-pressed', String(Boolean(open)));

  // reabrir cancela uma saída em curso: o painel volta de onde está
  clearTimeout(gavetaSaindo);
  gavetaSaindo = 0;
  painel.classList.remove('closing');

  if (open) {
    painel.hidden = false;
    fundo.hidden = false;
    // um quadro no estado inicial antes de aplicar .open: é isso que faz a
    // transição existir (sem depender de @starting-style)
    void painel.offsetWidth;
    painel.classList.add('open');
    // abrir ajustes começa pelo topo: o painel é longo e a primeira coisa
    // que se procura é o tema, não o fim da lista
    const corpo = painel.querySelector('.drawer-body');
    if (corpo) corpo.scrollTop = 0;
    posicionarBarra();
    refreshMicrophones();
    carregarVoz();
    carregarPersonalidade();
    carregarFatos();
    carregarLembretes();
    carregarAgenda();
    carregarFluxos();
    carregarSkills();
    carregarCofre();
    carregarBloco1();
    carregarBloco2();
    // ao abrir sozinha no carregamento não há interação: focar aqui desenharia
    // um anel de foco que ninguém pediu
    if (focar) $('closeDrawer')?.focus();
    return;
  }

  const esconder = () => {
    painel.hidden = true;
    painel.classList.remove('open', 'closing');
    fundo.hidden = true;
  };
  const semMovimento = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
  if (painel.hidden || semMovimento) {
    esconder();
  } else {
    // sai pelo mesmo lado que entrou, mais rápido do que veio
    painel.classList.remove('open');
    painel.classList.add('closing');
    fundo.hidden = true;
    gavetaSaindo = setTimeout(esconder, 170);
  }
  $('openSettings')?.focus();
}

function fecharGaveta() {
  if (gavetaAberta || !$('drawer').hidden) drawer(false);
}

/* ── ligação dos controles ───────────────────────────────────────────────── */
applyTheme((() => { try { return localStorage.getItem('ultron-theme') || 'ultron'; } catch { return 'ultron'; } })());
aplicarModoNucleo(modoNucleo);
$('coreMode').onclick = () => aplicarModoNucleo(modoNucleo === '3d' ? '2d' : '3d', { avisar: true });
document.querySelectorAll('[data-core]').forEach(node => node.onclick = () => aplicarModoNucleo(node.dataset.core, { avisar: true }));
document.querySelectorAll('[data-theme-pill]').forEach(node => node.onclick = () => sincronizarTemaEPerfil(node.dataset.themePill));
document.querySelectorAll('#themeSwatches .swatch').forEach(node => node.onclick = () => sincronizarTemaEPerfil(node.dataset.theme));
document.querySelectorAll('[data-command]').forEach(button => button.onclick = () => send(button.dataset.command));

$('consoleForm').addEventListener('submit', event => {
  event.preventDefault();
  const input = $('commandInput');
  const text = input.value;
  input.value = '';
  send(text);
});
$('commandInput').addEventListener('keydown', event => {
  if (event.key === 'Escape') { event.target.value = ''; event.target.blur(); }
});
$('micButton').onclick = toggleMicrophone;
$('voiceStart').onclick = toggleMicrophone;
$('refreshMicrophones').onclick = () => refreshMicrophones();
$('saveMicrophone').onclick = saveMicrophone;
$('testConnection').onclick = () => refreshStatus(true);
if ($('autostartToggle')) {
  $('autostartToggle').onclick = async () => {
    const btn = $('autostartToggle');
    if (!window.ultron?.setAutostart) {
      if ($('settingsResult')) $('settingsResult').textContent = 'Controle de início automático disponível apenas no app.';
      return;
    }
    const proximo = btn.getAttribute('aria-checked') !== 'true';
    btn.disabled = true;
    try {
      const res = await window.ultron.setAutostart(proximo);
      const ativo = Boolean(res?.autostart_installed);
      btn.setAttribute('aria-checked', String(ativo));
      btn.textContent = ativo ? 'iniciar com o Windows: ativo' : 'iniciar com o Windows: desligado';
      setMetric('autostartVal', ativo ? 'início automático ativo' : 'início automático desligado');
      if ($('settingsResult')) {
        $('settingsResult').textContent = ativo
          ? 'Início automático com o Windows ativado.'
          : 'Início automático com o Windows desligado.';
      }
    } catch (erro) {
      if ($('settingsResult')) $('settingsResult').textContent = erro?.message || 'Não consegui alterar o início automático.';
    } finally {
      btn.disabled = false;
    }
  };
}

$('cofreSalvar').onclick = salvarNoCofre;
$('cofreValor').addEventListener('keydown', event => { if (event.key === 'Enter') salvarNoCofre(); });
document.querySelectorAll('[data-cofre-filter]').forEach(botao => {
  botao.addEventListener('click', () => {
    cofreFiltro = botao.dataset.cofreFilter || 'all';
    document.querySelectorAll('[data-cofre-filter]').forEach(b => {
      b.setAttribute('aria-pressed', String(b === botao));
    });
    if (cofreStatusAtual) pintarCofre(cofreStatusAtual);
  });
});
$('factsRefresh').onclick = carregarFatos;
$('skillsRefresh').onclick = carregarSkills;
$('factsSearch').addEventListener('keydown', event => { if (event.key === 'Enter') carregarFatos(); });
$('testMic').onclick = testarMicrofone;
$('testVoice').onclick = testarVoz;
$('saveVoice').onclick = salvarVoz;
if ($('saveFishVoices')) $('saveFishVoices').onclick = salvarVozesNuvem;
document.querySelectorAll('[data-profile]').forEach(node => node.onclick = () => {
  const p = node.dataset.profile;
  if (!isProfileUnlocked(synthesisState, p)) return;
  selecionarPerfil(p);
});
if ($('replaySynthesisBtn')) {
  $('replaySynthesisBtn').onclick = () => iniciarCinematicaVisao({ replay: true });
}
$('savePersonality').onclick = () => salvarPersonalidade({ usuario: true, saudacao: true });
$('greetingToggle').onclick = alternarSaudacao;
$('tabVoice').onclick = () => mostrarAba('voz');
$('tabStyle').onclick = () => mostrarAba('jeito');
$('tabMic').onclick = () => mostrarAba('microfone');
$('tabAbout').onclick = () => mostrarAba('sobre');
document.querySelectorAll('[data-drawer-tab]').forEach(botao => {
  botao.addEventListener('click', () => mostrarCategoriaDrawer(botao.dataset.drawerTab));
});
$('updateAction').onclick = atualizarUltron;
$('previewPersonality').onclick = previaPersonalidade;
$('resetPersonality').onclick = restaurarPersonalidade;
$('updateRestart').onclick = reiniciarAgora;
$('updateRollback').onclick = desfazerAtualizacao;
$('scrollLatest').onclick = () => { const lista = $('commsList'); lista.scrollTop = lista.scrollHeight; };
$('clearHistory').onclick = async () => {
  let confirmado = true;
  try { await transport.clearConversation(); } catch { confirmado = false; }
  state.history = [];
  renderTurnos([]);
  if ($('memoryList')) $('memoryList').replaceChildren();
  if ($('recentList')) $('recentList').replaceChildren();
  toast(confirmado ? 'Sessão limpa.' : 'Tela limpa. O núcleo não confirmou a limpeza.');
};
$('toggleChat')?.addEventListener('click', () => alternarRail('chat'));
$('toggleSystem')?.addEventListener('click', () => alternarRail('sys'));
$('sessionButton').addEventListener('click', async () => {
  if (state.status.session_desbloqueada === true) {
    try { await transport.lock(); } catch { /* o polling reconcilia */ }
    state.status.session_desbloqueada = false;
    historicoPronto = false;
    bootScreen.cancelar();
    limparDiario();
  }
  desbloqueio.abrir();
});
function sessaoBloqueada() {
  // bloqueio vindo do Windows (tela bloqueada/suspensão) ou por inatividade:
  // o diário não fica na tela
  state.status.session_desbloqueada = false;
  historicoPronto = false;
  bootScreen.cancelar();
  limparDiario();
  desbloqueio.abrir();
}
transport.onSessionLocked(sessaoBloqueada);
$('collapseChat').onclick = () => alternarRail('chat');
$('collapseSystem').onclick = () => alternarRail('sys');
$('undoAction').onclick = async () => {
  $('undoAction').disabled = true;          // duplo clique não envia o comando duas vezes
  await send('Desfazer a última operação');
  pintarDiario();                           // reabilita conforme a lista real
};
$('openSettings').onclick = () => drawer(!gavetaAberta);

/* ── pareamento rápido com o celular (fora das configurações) ─────────────── */
let mobilePairLinkAtual = '';
let mobilePairDadosAtual = null;
let mobilePairModoAtivo = 'lan';
let mobilePairFirewallCmd = '';

function limparQrPareamento() {
  mobilePairLinkAtual = '';
  mobilePairDadosAtual = null;
  mobilePairFirewallCmd = '';
  $('mobilePairQrImg').removeAttribute('src');
  $('mobilePairQrBox').hidden = true;
  $('mobilePairModeRow').hidden = true;
  $('mobilePairFirewall').hidden = true;
  $('mobilePairCopyFirewall').hidden = true;
  $('mobilePairCopyLink').hidden = true;
  $('mobilePairManual').hidden = true;
  $('mobilePairManual').open = false;
  $('mobilePairManualUrl').textContent = '--';
  $('mobilePairManualDevice').textContent = '--';
  $('mobilePairManualSecret').textContent = '--';
}

function atualizarBotaoParear(info) {
  const conn = info?.connection || (typeof info?.connected === 'boolean' ? info : null);
  const configured = Boolean(info?.configured || conn?.configured || info?.device_id);
  const conectado = Boolean(conn?.connected);
  const btn = $('pairPhoneButton');
  const dockBadge = $('dockPairState');
  const dockUri = $('dockPairUri');
  const devNome = conn?.device_id || (Array.isArray(info?.devices) ? info.devices.map(d => d?.device_id).filter(Boolean)[0] : '');

  if (conectado) {
    const age = Number.isFinite(conn?.last_seen_age_s) ? conn.last_seen_age_s : 0;
    const evt = conn?.last_event === 'ping' ? 'ping' : (conn?.last_event === 'poll' ? 'poll' : 'sinal');
    btn.dataset.state = 'on';
    btn.textContent = `mobile conectado · há ${age}s`;
    btn.title = `Celular ${devNome || 'pareado'} ativo (último ${evt} há ${age}s)`;
    dockBadge.dataset.state = 'on';
    dockBadge.textContent = `conectado · há ${age}s`;
  } else if (configured) {
    btn.dataset.state = 'waiting';
    btn.textContent = 'aguardando celular';
    btn.title = 'Pareamento salvo; aguardando conexão do U.L.T.R.O.N. Mobile na rede LAN ou Tailscale';
    dockBadge.dataset.state = 'waiting';
    dockBadge.textContent = 'aguardando conexão';
  } else {
    btn.dataset.state = 'off';
    btn.textContent = 'parear celular';
    btn.title = 'Conectar o aplicativo ULTRON do celular via QR Code';
    dockBadge.dataset.state = 'off';
    dockBadge.textContent = 'desconectado';
  }
  const urlPref = info?.preferred_url || info?.lan_url;
  if (urlPref) {
    dockUri.textContent = configured ? `ultron://pair · ${urlPref}` : 'ultron://pair · LAN/Tailscale HMAC';
  } else if (!configured) {
    dockUri.textContent = 'ultron://pair · LAN/Tailscale HMAC';
  }
}

function selecionarModoQr(modo) {
  const dados = mobilePairDadosAtual;
  if (!dados) return;
  const variants = dados.qr_variants && typeof dados.qr_variants === 'object' ? dados.qr_variants : {};
  const escolhido = variants[modo] || variants[dados.preferred_mode] || Object.values(variants)[0] || null;
  mobilePairModoAtivo = escolhido?.mode || 'lan';

  const temLan = Boolean(variants.lan);
  const temTs = Boolean(variants.tailscale);
  $('mobilePairModeRow').hidden = !(temLan && temTs);
  $('mobilePairModeLan').hidden = !temLan;
  $('mobilePairModeTailscale').hidden = !temTs;
  $('mobilePairModeLan').setAttribute('aria-pressed', String(mobilePairModoAtivo === 'lan'));
  $('mobilePairModeTailscale').setAttribute('aria-pressed', String(mobilePairModoAtivo === 'tailscale'));

  const uri = escolhido?.pairing_uri || dados.pairing_uri || '';
  const qr = escolhido?.qr_data_uri || dados.qr_data_uri || '';
  const url = escolhido?.url || dados.lan_url || '--';
  mobilePairLinkAtual = uri;
  if (qr) $('mobilePairQrImg').src = qr;
  $('mobilePairQrBox').hidden = !qr;
  $('mobilePairCopyLink').hidden = !uri;
  $('mobilePairManual').hidden = !uri;
  $('mobilePairManualUrl').textContent = url;
  $('mobilePairManualDevice').textContent = dados.device_id || '--';
  $('mobilePairManualSecret').textContent = dados.shared_secret || '--';

  const conn = dados.connection || null;
  const srvTxt = dados.mobile_server_running ? `Servidor 0.0.0.0:${dados.port || 8765} ativo (${url})` : `Endereço ${url}`;
  if (conn?.connected) {
    const age = Number.isFinite(conn.last_seen_age_s) ? conn.last_seen_age_s : 0;
    $('mobilePairStatus').textContent = `Mobile conectado (${conn.device_id || dados.device_id}) · último ${conn.last_event || 'sinal'} há ${age}s`;
  } else {
    $('mobilePairStatus').textContent = `${srvTxt} · Aguardando leitura ou conexão do celular.`;
  }
}

function atualizarPainelFirewall(fw) {
  const box = $('mobilePairFirewall');
  const txt = $('mobilePairFirewallText');
  const cfgBtn = $('mobilePairConfigureFirewall');
  const btn = $('mobilePairCopyFirewall');
  if (!fw || fw.supported === false) {
    box.hidden = true;
    return;
  }
  box.hidden = false;
  mobilePairFirewallCmd = String(fw.command || '');
  if (fw.configured) {
    box.dataset.ok = 'true';
    txt.textContent = `Firewall liberado (porta TCP ${fw.port || 8765})`;
    if (cfgBtn) cfgBtn.hidden = true;
    btn.hidden = true;
  } else {
    box.dataset.ok = 'false';
    txt.textContent = `Se o celular não conectar, libere a porta TCP ${fw.port || 8765} no Firewall do Windows (PowerShell Admin).`;
    if (cfgBtn) cfgBtn.hidden = false;
    btn.hidden = !mobilePairFirewallCmd;
  }
}

function exibirDadosQrPareamento(dados) {
  mobilePairDadosAtual = dados;
  $('mobilePairRevoke').hidden = false;
  $('mobilePairGenerate').textContent = 'gerar novo segredo';
  atualizarPainelFirewall(dados.firewall);
  selecionarModoQr(dados.preferred_mode || 'lan');
  atualizarBotaoParear({ configured: true, ...dados });
}

function fecharModalPareamento() {
  limparQrPareamento();
  $('mobilePairBackdrop').hidden = true;
}

async function rotacionarQrPareamento({ confirmar = false } = {}) {
  if (confirmar && mobilePairDadosAtual?.device_id) {
    const ok = window.confirm(
      'Gerar um novo segredo vai desconectar o celular pareado atualmente até você escanear o novo QR Code.\n\nDeseja rotacionar o segredo agora?',
    );
    if (!ok) return;
  }
  $('mobilePairGenerate').disabled = true;
  $('mobilePairStatus').textContent = 'Gerando novo segredo HMAC seguro…';
  try {
    const dados = await transport.mobilePairingRotate(null, false);
    if (!dados || !dados.pairing_uri || !dados.qr_data_uri) {
      $('mobilePairStatus').textContent = dados?.message || 'Não foi possível gerar o QR Code agora.';
      return;
    }
    exibirDadosQrPareamento(dados);
    toast('Novo segredo Mobile gerado.');
  } catch (err) {
    $('mobilePairStatus').textContent = err?.message || 'Erro ao gerar pareamento. Verifique sua rede Wi-Fi/Ethernet ou Tailscale.';
  } finally {
    $('mobilePairGenerate').disabled = false;
  }
}

async function abrirModalPareamento() {
  if (gavetaAberta) fecharGaveta();
  limparQrPareamento();
  $('mobilePairBackdrop').hidden = false;
  $('mobilePairStatus').textContent = 'Carregando pareamento persistido e interfaces de rede…';
  try {
    const dados = await transport.mobilePairingQr();
    if (!dados || dados.error) {
      $('mobilePairStatus').textContent = dados?.message || 'Conecte o PC a uma rede Wi-Fi/Ethernet ou Tailscale para parear.';
      return;
    }
    if (dados.configured === false || dados.paired === false) {
      $('mobilePairRevoke').hidden = true;
      $('mobilePairGenerate').textContent = 'gerar QR Code';
      $('mobilePairStatus').textContent = 'Nenhum dispositivo pareado ainda. Clique em "gerar QR Code" para criar um pareamento seguro.';
      atualizarPainelFirewall(dados.firewall);
      atualizarBotaoParear({ configured: false });
      return;
    }
    if (!dados.pairing_uri || !dados.qr_data_uri) {
      $('mobilePairStatus').textContent = 'Nenhum IP alcançável (LAN ou Tailscale) encontrado.';
      return;
    }
    exibirDadosQrPareamento(dados);
  } catch (err) {
    $('mobilePairStatus').textContent = err?.message || 'Erro ao abrir pareamento. Verifique se o núcleo local está ativo.';
  }
}
$('pairPhoneButton').onclick = abrirModalPareamento;
$('dockPairOpen').onclick = abrirModalPareamento;
$('mobilePairClose').onclick = fecharModalPareamento;
$('mobilePairModeLan').onclick = () => selecionarModoQr('lan');
$('mobilePairModeTailscale').onclick = () => selecionarModoQr('tailscale');
$('mobilePairGenerate').onclick = () => rotacionarQrPareamento({ confirmar: true });
$('mobilePairCopyLink').onclick = async () => {
  if (!mobilePairLinkAtual) return;
  try {
    await navigator.clipboard.writeText(mobilePairLinkAtual);
    toast('Link ultron://pair copiado.');
  } catch {
    toast('Não consegui copiar automaticamente. Abra os dados manuais.');
  }
};
if ($('mobilePairConfigureFirewall')) {
  $('mobilePairConfigureFirewall').onclick = async () => {
    const btn = $('mobilePairConfigureFirewall');
    btn.disabled = true;
    try {
      const res = await transport.configureMobileFirewall();
      if (res?.firewall) atualizarPainelFirewall(res.firewall);
      toast(res?.ok ? 'Regra de Firewall do ULTRON Mobile configurada.' : 'Não foi possível liberar o firewall automaticamente.');
    } catch (err) {
      toast(err?.message || 'Configuração de firewall cancelada ou negada.');
    } finally {
      btn.disabled = false;
    }
  };
}
$('mobilePairCopyFirewall').onclick = async () => {
  if (!mobilePairFirewallCmd) return;
  try {
    await navigator.clipboard.writeText(mobilePairFirewallCmd);
    toast('Comando do Firewall copiado para o PowerShell.');
  } catch {
    toast('Copie a regra no terminal administrativo.');
  }
};
$('mobilePairRevoke').onclick = async () => {
  $('mobilePairRevoke').disabled = true;
  try {
    await transport.mobilePairingRevoke(null);
    limparQrPareamento();
    $('mobilePairRevoke').hidden = true;
    $('mobilePairGenerate').textContent = 'gerar QR Code';
    $('mobilePairStatus').textContent = 'Pareamento revogado. Nenhum celular conectado.';
    atualizarBotaoParear({ configured: false });
    toast('Pareamento Mobile revogado.');
  } catch {
    toast('Não foi possível revogar agora.');
  } finally {
    $('mobilePairRevoke').disabled = false;
  }
};
$('mobilePairBackdrop').addEventListener('pointerdown', event => {
  if (event.target === $('mobilePairBackdrop')) fecharModalPareamento();
});
/* fechar: seta, clique fora (o backdrop cobre o resto da tela) e Esc */
$('closeDrawer').addEventListener('click', event => { event.preventDefault(); fecharGaveta(); });
$('drawerBackdrop').addEventListener('pointerdown', event => { event.preventDefault(); fecharGaveta(); });
/* botões com data-fechar (usados em blocos) também fecham */
document.querySelectorAll('[data-fechar]').forEach(botao => botao.addEventListener('click', fecharGaveta));
$('toggleHud').onclick = () => window.ultron.toggleHud();
$('palcoClose').onclick = () => fecharPalco();
$('palcoSound').onclick = () => palcoSom();
$('palcoExternal').onclick = async () => {
  const botao = $('palcoExternal');
  const id = botao.dataset.id || '';
  if (id) {
    try {
      const aberto = await transport.palcoAbrir(id);
      if (!aberto) toast('Não consegui abrir este PDF.');
    } catch {
      toast('Não foi possível abrir o visualizador de PDF.');
    }
    return;
  }
  const url = botao.dataset.url || '';
  if (!url) return;
  try {
    const aberto = await window.ultron.abrirExterno(url);
    if (!aberto) toast('Não abri esse endereço: ele não passou na verificação de segurança.');
  } catch {
    toast('Não foi possível abrir o navegador do sistema.');
  }
};
window.ultron.onHudVisibility(visible => {
  $('toggleHud').textContent = visible ? 'ocultar island' : 'dynamic island';
  $('toggleHud').title = visible ? 'Ocultar Dynamic Island' : 'Mostrar Dynamic Island';
});
window.ultron.onHudAction(async request => {
  if (!request || !Number.isSafeInteger(request.requestId) || !Object.hasOwn(hudActions, request.actionId)) return;
  if (request.actionId === 'mic') {
    await toggleMicrophone();
    window.ultron.hudActionResult(request.requestId, true);
    return;
  }
  if (request.actionId === 'stop') {
    await pararTudo();
    window.ultron.hudActionResult(request.requestId, true);
    return;
  }
  window.ultron.hudActionResult(request.requestId, await send(hudActions[request.actionId]));
});
if (typeof window.ultron.onHudCommand === 'function') {
  window.ultron.onHudCommand(async request => {
    if (!request || !Number.isSafeInteger(request.requestId) || typeof request.text !== 'string') return;
    window.ultron.hudActionResult(request.requestId, await send(request.text));
  });
}
function atualizarVisibilidadePosicaoIsland() {
  const row = $('islandPosRow');
  if (row && row.isConnected) row.hidden = islandStyle === 'orb';
  const teleRow = $('orbTeleportRow');
  if (teleRow && teleRow.isConnected) teleRow.hidden = islandStyle !== 'orb';
}
const islandStyleSelect = $('islandStyleSelect');
if (islandStyleSelect && islandStyleSelect.isConnected) {
  islandStyleSelect.value = islandStyle;
  atualizarVisibilidadePosicaoIsland();
  islandStyleSelect.onchange = () => {
    const escolhido = islandStyleSelect.value;
    islandStyle = ISLAND_STYLES.includes(escolhido) ? escolhido : 'island';
    try { localStorage.setItem('ultron-island-style', islandStyle); } catch {}
    atualizarVisibilidadePosicaoIsland();
    publishHudSnapshot();
    if ($('settingsResult')) {
      $('settingsResult').textContent = islandStyle === 'orb'
        ? 'Núcleo Solto (Orbe 3D) selecionado — arraste para qualquer lugar da tela.'
        : 'Dynamic Island selecionada.';
    }
  };
}
const islandModeSelect = $('islandModeSelect');
if (islandModeSelect && islandModeSelect.isConnected) {
  islandModeSelect.value = islandMode;
  islandModeSelect.onchange = () => {
    const escolhido = islandModeSelect.value;
    islandMode = ISLAND_MODES.includes(escolhido) ? escolhido : 'auto';
    try { localStorage.setItem('ultron-island-mode', islandMode); } catch {}
    publishHudSnapshot();
    if ($('settingsResult')) $('settingsResult').textContent = 'Modo da Dynamic Island atualizado.';
  };
}
const islandPosSelect = $('islandPosSelect');
if (islandPosSelect && islandPosSelect.isConnected) {
  islandPosSelect.value = islandPos;
  islandPosSelect.onchange = () => {
    const escolhida = islandPosSelect.value;
    islandPos = ISLAND_POSITIONS.includes(escolhida) ? escolhida : 'top-center';
    try { localStorage.setItem('ultron-island-pos', islandPos); } catch {}
    publishHudSnapshot();
    if ($('settingsResult')) $('settingsResult').textContent = 'Posição da Dynamic Island atualizada.';
  };
}
const orbTeleportSelect = $('orbTeleportSelect');
if (orbTeleportSelect && orbTeleportSelect.isConnected) {
  orbTeleportSelect.value = String(orbTeleportSec);
  orbTeleportSelect.onchange = () => {
    const escolhido = Number(orbTeleportSelect.value);
    orbTeleportSec = ORB_TELEPORT_OPTIONS.includes(escolhido) ? escolhido : 10;
    try { localStorage.setItem('ultron-orb-teleport-sec', String(orbTeleportSec)); } catch {}
    publishHudSnapshot();
    if ($('settingsResult')) {
      $('settingsResult').textContent = orbTeleportSec > 0
        ? `Teleporte do núcleo definido para ${orbTeleportSec} segundos.`
        : 'Teleporte do núcleo desligado (posição fixa).';
    }
  };
}
$('emergencyStopButton').onclick = async () => {
  if (!window.confirm(`Acionar a parada de emergência de ${activeProfileConfig().displayName}?`)) return;
  pararTudo();
};
$('voiceModeSelect').onchange = salvarModoVoz;
$('bargeInToggle').onclick = alternarBargeIn;
$('quitAppButton').onclick = async () => {
  if (!window.confirm(`Encerrar completamente ${activeProfileConfig().displayName} e liberar o microfone?`)) return;
  await window.ultron?.quitApp?.();
};

/* parada de emergência sem confirmação: usada pelo botão e pelo Esc duplo */
async function pararTudo() {
  try { await transport.emergencyStop(); toast('Parada de emergência enviada ao núcleo.'); }
  catch (error) { toast(`A parada de emergência falhou: ${error.message}`); }
}

/* atalhos: Ctrl+1 bate-papo · Ctrl+2 diário · Ctrl+, ajustes · Ctrl+K comando · Ctrl+M modo foco · Ctrl+Tab abas · Esc · Esc Esc para tudo */
let ultimoEsc = 0;
function atalhos(event) {
  if (fusionActive) return;
  if (event.ctrlKey && event.key === ',') { event.preventDefault(); event.stopPropagation(); drawer(!gavetaAberta); return; }
  if (event.ctrlKey && (event.key === '1' || event.key === '!')) { event.preventDefault(); event.stopPropagation(); alternarRail('chat'); return; }
  if (event.ctrlKey && (event.key === '2' || event.key === '@')) { event.preventDefault(); event.stopPropagation(); alternarRail('sys'); return; }
  if (event.ctrlKey && event.key.toLowerCase() === 'k') { event.preventDefault(); $('commandInput').focus(); return; }
  if (event.ctrlKey && event.key.toLowerCase() === 'm') { event.preventDefault(); event.stopPropagation(); palcoAdaptativo?.toggleLayoutMode(); return; }
  if (event.ctrlKey && event.key === 'Tab' && palcoAdaptativo?.hasTabs()) {
    event.preventDefault();
    event.stopPropagation();
    if (event.shiftKey) palcoAdaptativo.prevTab();
    else palcoAdaptativo.nextTab();
    return;
  }
  const alvoTecla = event.target;
  const digitando = Boolean(
    alvoTecla
    && ((typeof alvoTecla.tagName === 'string' && /^(INPUT|TEXTAREA|SELECT)$/.test(alvoTecla.tagName))
      || alvoTecla.isContentEditable),
  );
  if (!digitando && !event.ctrlKey && !event.altKey && !event.metaKey) {
    const seqRes = konamiDetector.feed(event.key);
    if (seqRes.completed) {
      event.preventDefault();
      event.stopPropagation();
      iniciarCinematicaVisao({ replay: false });
      return;
    }
    if (seqRes.matched) {
      palcoAdaptativo?.pulseGridAudio?.(0.25, 120);
      synthAudio.playTactileTick();
    }
  }
  if (event.key === 'Escape') {
    const agora = Date.now();
    if (agora - ultimoEsc < 1200) {
      ultimoEsc = 0;
      event.preventDefault();
      event.stopPropagation();
      pararTudo();
      return;
    }
    ultimoEsc = agora;
    const alvo = event.target;
    const digitando = Boolean(alvo && typeof alvo.tagName === 'string' &&
      /^(INPUT|TEXTAREA|SELECT)$/.test(alvo.tagName));
    if (!$('mobilePairBackdrop').hidden) { event.preventDefault(); event.stopPropagation(); fecharModalPareamento(); return; }
    if (!$('drawer').hidden) { event.preventDefault(); event.stopPropagation(); fecharGaveta(); return; }
    if ((state.palco || palcoAdaptativo?.hasTabs()) && !digitando) { event.preventDefault(); event.stopPropagation(); fecharPalco(); }
  }
}
/* captura: funciona mesmo quando o foco está num select/botão dentro da barra */
window.addEventListener('keydown', atalhos, { capture: true });

/* ── ciclo de vida ───────────────────────────────────────────────────────── */
palcoAdaptativo = criarPalcoAdaptativo({
  $,
  toast,
  playSfx: (eventName, opts) => sfxPlayer.play(eventName, opts),
  onDiscreetModeChange: on => {
    sfxPlayer.setDiscreetMode(on);
    publishHudSnapshot();
  },
  subscribeTelemetry: opts => transport.telemetrySubscribe('subscribe', opts),
  unsubscribeTelemetry: opts => transport.telemetrySubscribe('unsubscribe', opts),
  sendCommand: text => send(text),
  openExternal: url => window.ultron?.abrirExterno?.(url),
  onSelectTheme: tema => sincronizarTemaEPerfil(tema),
  onReplaySynthesis: () => iniciarCinematicaVisao({ replay: true }),
  onOpenFullSettings: () => drawer(!gavetaAberta),
  onShowBackendCard: dados => renderPalcoBackend(dados),
  onHideStage: () => ocultarPalcoVisual(),
  onBackendClear: () => {
    if (state.palco?.id) state.palcoIgnorado = state.palco.id;
    ocultarPalcoVisual();
    transport.palcoFechar().catch(() => {});
  },
  loadGraphData: async () => {
    const [fatosR, skillsR, tarefasR] = await Promise.allSettled([
      window.ultron?.fatosListar?.(''),
      window.ultron?.skillsListar?.(),
      window.ultron?.tarefasListar?.(),
    ]);
    let quickNotes = [];
    try {
      const raw = localStorage.getItem('ultron-quick-notes');
      const parsed = raw ? JSON.parse(raw) : [];
      if (Array.isArray(parsed)) quickNotes = parsed;
    } catch {}
    return {
      fatos: fatosR.status === 'fulfilled' ? (fatosR.value?.itens || fatosR.value || []) : [],
      skills: skillsR.status === 'fulfilled' ? (skillsR.value?.ativas || skillsR.value || []) : [],
      tasks: tarefasR.status === 'fulfilled' ? (tarefasR.value?.tarefas || tarefasR.value || []) : [],
      notes: quickNotes,
    };
  },
  loadSkillsGraph: () => window.ultron?.skillsGraph?.(),
  loadAgenda: async () => {
    const [agR, lemR] = await Promise.allSettled([
      window.ultron?.agendaListar?.(),
      window.ultron?.lembretesListar?.(),
    ]);
    return {
      eventos: agR.status === 'fulfilled' ? (agR.value?.itens || agR.value || []) : [],
      lembretes: lemR.status === 'fulfilled' ? (lemR.value?.itens || lemR.value || []) : [],
    };
  },
});
palcoAdaptativo.setSynthesisState?.(synthesisState);
palcoAdaptativo.setTheme(document.documentElement.dataset.theme || 'ultron');
aplicarVisibilidadeSintese();
restaurarRails();
updateClock();
const clockTimer = setInterval(updateClock, 1000);
let conversaTimer = 0;
let statusFallbackTimer = 0;
window.addEventListener('resize', () => { if (gavetaAberta) posicionarBarra(); });
document.addEventListener('visibilitychange', () => {
  window.ultron?.setIslandVisibility?.({ main_visible: !document.hidden })?.catch?.(() => {});
  if (!document.hidden) aplicarEstado(state.status);
});
const warmupSfx = () => { sfxPlayer.warmup(); };
window.addEventListener('pointerdown', warmupSfx, { once: true, passive: true });
window.addEventListener('keydown', warmupSfx, { once: true, passive: true });

window.addEventListener('beforeunload', () => {
  clearInterval(clockTimer);
  clearInterval(conversaTimer);
  clearInterval(statusFallbackTimer);
  clearInterval(updateUi.timer);
  updateUi.timer = null;
  sfxPlayer.destroy();
  palcoAdaptativo?.destruir();
  (orb.destruir || orb.parar).call(orb);
  campo.parar();
  bootScreen.destruir();
  desbloqueio.parar();
  transport.disconnect();
});

const onboarding = criarOnboarding({
  transport,
  onDiagnosticModeChange: ativo => {
    $('diagnosticBanner').hidden = !ativo;
  },
  onComplete: status => {
    $('diagnosticBanner').hidden = !status?.diagnostic_mode;
    carregarPosDesbloqueio();
  },
});

$('diagnosticConfigureBtn').onclick = () => onboarding.open(null, 1);
$('onboardingCloseBtn').onclick = () => onboarding.close();
$('settingsReopenOnboarding').onclick = async () => {
  try { await transport.onboardingReopen?.(); } catch {}
  await onboarding.open(null, 0);
};
$('settingsPrimaryProvider').onchange = async ev => {
  const prov = ev.target?.value;
  if (!prov) return;
  try {
    await transport.onboardingSetProvider?.(prov, '', true);
    $('settingsResult').textContent = `Provedor primário atualizado para ${prov}.`;
  } catch (err) {
    $('settingsResult').textContent = `Não foi possível trocar provedor: ${err?.message || 'erro'}`;
  }
};
$('settingsPinSave').onclick = async () => {
  const atual = $('settingsPinCurrent').value.trim();
  const novo = $('settingsPinNew').value.trim();
  if (novo.length < 6 || /\s/.test(novo)) {
    $('settingsResult').textContent = 'O novo PIN deve ter ao menos 6 caracteres sem espaços.';
    return;
  }
  try {
    await transport.onboardingSetPin?.(novo, atual || undefined);
    $('settingsPinCurrent').value = '';
    $('settingsPinNew').value = '';
    $('settingsResult').textContent = 'PIN atualizado com segurança no Cofre DPAPI.';
  } catch (err) {
    $('settingsResult').textContent = `Falha ao atualizar PIN: ${err?.message || 'verifique o PIN atual'}`;
  }
};

(async () => {
  // AO ABRIR: a câmara aparece inteira; ajustes só quando forem pedidos.
  // A conexão com o núcleo chega depois e não deve segurar a interface vazia.
  desbloqueio.abrir();
  pintarDiario();
  try {
    await transport.connect();
    connection(true);
    try {
      const onb = await transport.onboardingStatus?.();
      if (onb) {
        $('diagnosticBanner').hidden = !onb.diagnostic_mode;
        if (onb.primary_provider && $('settingsPrimaryProvider')) {
          $('settingsPrimaryProvider').value = onb.primary_provider;
        }
        if (onb.completed === false) {
          await onboarding.open(onb, 0);
        }
      }
    } catch {}
    transport.mobilePairingStatus().then(atualizarBotaoParear).catch(() => {});
    if (transport.synthesisInfo) {
      transport.synthesisInfo().then(remote => {
        if (!remote) return;
        const merged = mergeUnlocksOr(synthesisState, remote).state;
        saveStoredSynthesis(merged);
        if ((synthesisState.unlocks.jarvis && !remote.unlocks?.jarvis) || (synthesisState.unlocks.visao && !remote.unlocks?.visao)) {
          transport.synthesisUpdate?.({ sync: merged }).catch(() => {});
        }
        aplicarVisibilidadeSintese();
        const temaSync = TEMA_POR_PERFIL[merged.activeProfile] || 'ultron';
        applyTheme(temaSync);
      }).catch(() => {});
    }
    carregarPersonalidade();
    carregarHistorico();
  } catch (est) {
    if (est && typeof est.message === 'string') {
      $('updateState').textContent = 'aguardando o núcleo local... (abra pelo atalho ULTRON Desktop)';
    }
  }
  // catch protegida pelo bloco externo; não quebra a inicialização
  aplicarEstado(state.status);
  carregarConversa();                       // falas que aconteceram antes do painel abrir
  window.ultron?.updateInfo?.().then(info => {
    mostrarVersao(info);
    if (info?.needs_restart) $('updateRestart').hidden = false;
  }).catch(() => {});
  conversaTimer = setInterval(carregarConversa, 20000);     // reconcilia se algum evento se perder
  statusFallbackTimer = setInterval(() => { if (!state.connected) refreshStatus(); }, 5000);
})();
