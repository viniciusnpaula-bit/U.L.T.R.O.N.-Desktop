// Tela de carregamento pós-desbloqueio (exibida na janela principal após PIN/Hello).
// Controla 4 estágios reais (Núcleo, Cofre, Áudio AFE, Pronto), campo estelar e orbe 3D.
import { paintPersonaCore, personaIdFromTheme } from './persona-cores.js';
import { resolveActiveProfile } from './stage-modules/profile-adapter.js';

function buildEstagios(profile) {
  const wakeLabel = profile?.wakeWord || profile?.wakeWords?.[0] || profile?.shortDockLabel || 'comando de voz';
  return [
    {
      word: 'INICIALIZANDO',
      label: '1/4 · Núcleo Python & API local',
      hint: 'Confirmando canal com o núcleo local…',
      pct: 24,
    },
    {
      word: 'VERIFICANDO',
      label: '2/4 · Cofre cifrado & memória',
      hint: 'Carregando histórico local e diário de sessão…',
      pct: 52,
    },
    {
      word: 'CALIBRANDO',
      label: '3/4 · Audio Front-End (AEC + KWS)',
      hint: `Aquecendo loopback WASAPI, Silero VAD e "${wakeLabel}"…`,
      pct: 82,
    },
    {
      word: 'ONLINE',
      label: '4/4 · Sistemas operacionais',
      hint: profile?.onlineAnnouncement || 'Sistemas online.',
      pct: 100,
    },
  ];
}

const ESTADOS_VOZ_TERMINAIS = new Set(['ouvindo', 'capturando', 'pausado', 'desativado', 'erro']);
const ESTADOS_VOZ_AQUECENDO = new Set(['iniciando', 'aquecendo_afe', 'calibrando']);

function corHexParaRgb(hex) {
  const limpo = String(hex || '').trim().replace('#', '');
  if (/^[0-9a-fA-F]{6}$/.test(limpo)) {
    const n = parseInt(limpo, 16);
    return `${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}`;
  }
  return '255, 52, 70';
}

function avaliarProgresso(status, { historicoPronto = false } = {}) {
  const s = status || {};
  const estagio1 = s.api_running === true && s.core_running === true;
  const estagio2 = estagio1 && s.session_desbloqueada === true && historicoPronto === true;
  const micState = typeof s.microphone_state === 'string' ? s.microphone_state.toLowerCase() : '';
  const micIndisponivel = s.microphone_device_available === false || Boolean(s.microphone_error);
  const micAquecendo = ESTADOS_VOZ_AQUECENDO.has(micState);
  const micPronto = s.microphone_paused === true
    || ESTADOS_VOZ_TERMINAIS.has(micState)
    || (!micAquecendo && s.microphone_capturing === true)
    || micIndisponivel;
  const estagio3 = estagio2 && micPronto;

  let indice = 0;
  if (estagio3) indice = 3;
  else if (estagio2) indice = 2;
  else if (estagio1) indice = 1;

  const subs = [
    estagio1 ? 'Online' : 'Conectando',
    estagio2 ? 'Pronto' : (estagio1 ? 'Carregando' : 'Aguardando'),
    estagio3
      ? (micState === 'desativado' ? 'Desativado' : (micIndisponivel ? 'Fallback' : 'Ativo'))
      : (estagio2 ? (micState === 'aquecendo_afe' ? 'Aquecendo AFE' : 'Calibrando') : 'Aguardando'),
    estagio3 ? 'Pronto' : 'Aguardando',
  ];

  return { indice, estagio1, estagio2, estagio3, subs };
}

export function criarTelaCarregamento({
  doc = typeof document !== 'undefined' ? document : null,
  getProfile = null,
  aoConcluir = () => {},
  aoTentarNovamente = () => {},
  agoraMs = () => Date.now(),
  duracaoMinMs = 900,
  fadeMs = 280,
  timeoutMs = 12000,
} = {}) {
  const el = id => doc?.getElementById?.(id) || null;
  const overlay = el('bootOverlay');
  const stage = el('stage');
  const starsCanvas = el('bootStarsCanvas');
  const orbCanvas = el('bootOrbCanvas');
  const timerEl = el('bootTimer');
  const wordEl = el('bootStateWord');
  const hintEl = el('bootStateHint');
  const stageLabelEl = el('bootStageLabel');
  const pctEl = el('bootPctLabel');
  const fillEl = el('bootProgressFill');
  const sweepEl = el('bootProgressSweep');
  const errorBar = el('bootErrorBar');
  const errorText = el('bootErrorText');
  const retryBtn = el('bootRetryBtn');
  const bypassBtn = el('bootBypassBtn');
  const cards = [...(doc?.querySelectorAll?.('.boot-stage-card') || [])];

  let estado = 'idle'; // idle | booting | error | completing
  let inicioMs = 0;
  let prazoMs = 0;
  let indiceAtual = 0;
  let ultimoStatus = null;
  let ultimoExtras = { historicoPronto: false };
  let timerConcluir = null;
  let timerFade = null;
  let timerRelogio = null;
  let rafId = null;
  let tempoAnim = 0;
  let bootVel = 0.52;
  let bootSpin = 0;

  const stars = Array.from({ length: 48 }, (_, i) => ({
    x: ((i * 73) % 100) / 100,
    y: ((i * 37) % 100) / 100,
    r: 0.4 + (i % 3) * 0.35,
    a: 0.18 + (i % 4) * 0.12,
    sp: 0.00018 + (i % 5) * 0.00006,
  }));

  function movimentoReduzido() {
    try {
      return typeof window !== 'undefined'
        && window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches === true;
    } catch {
      return false;
    }
  }

  function rgbTema() {
    try {
      if (typeof window !== 'undefined' && doc?.documentElement) {
        const val = window.getComputedStyle(doc.documentElement).getPropertyValue('--core');
        if (val) return corHexParaRgb(val);
      }
    } catch { /* fallback */ }
    return '255, 52, 70';
  }

  function limparTimers() {
    if (timerConcluir) { clearTimeout(timerConcluir); timerConcluir = null; }
    if (timerFade) { clearTimeout(timerFade); timerFade = null; }
    if (timerRelogio) { clearInterval(timerRelogio); timerRelogio = null; }
    if (rafId && typeof cancelAnimationFrame === 'function') {
      cancelAnimationFrame(rafId);
      rafId = null;
    }
  }

  function atualizarCronometro() {
    if (!timerEl || estado === 'idle') return;
    const decorrido = Math.max(0, (agoraMs() - inicioMs) / 1000);
    timerEl.textContent = `${decorrido.toFixed(1)}s`;
  }

  function activeProfile() {
    if (typeof getProfile === 'function') {
      try {
        const p = getProfile();
        if (p) return resolveActiveProfile(p);
      } catch {}
    }
    return resolveActiveProfile(doc?.documentElement?.dataset?.theme || 'ultron');
  }

  function renderizarEstado(indice, subs, emErro = false, podePular = false) {
    indiceAtual = indice;
    const profile = activeProfile();
    const estagios = buildEstagios(profile);
    const info = estagios[indice];
    if (overlay) {
      overlay.dataset.bootState = emErro ? 'error' : (indice === 3 ? 'done' : 'loading');
      overlay.setAttribute?.('aria-label', `Inicializando ${profile.displayName}`);
      const brandB = overlay.querySelector?.('.boot-brand b');
      if (brandB) brandB.textContent = profile.displayName;
    }
    if (errorBar) errorBar.hidden = !emErro;
    if (bypassBtn) bypassBtn.hidden = !(emErro && podePular);
    if (sweepEl) sweepEl.hidden = emErro || info.pct >= 100;

    if (wordEl) wordEl.textContent = emErro ? 'FALHA DE CANAL' : info.word;
    if (hintEl) {
      hintEl.textContent = emErro
        ? 'Tempo limite excedido aguardando resposta do núcleo ou áudio.'
        : info.hint;
    }
    if (errorText && emErro) {
      errorText.textContent = podePular
        ? 'O Audio Front-End demorou para responder. Você pode tentar de novo ou entrar por texto.'
        : 'O núcleo local demorou para responder na porta interna.';
    }
    if (stageLabelEl) stageLabelEl.textContent = info.label;
    if (pctEl) pctEl.textContent = `${info.pct}%`;
    if (fillEl) fillEl.style.width = `${info.pct}%`;

    cards.forEach((card, i) => {
      const sub = card.querySelector?.('.boot-stage-sub');
      if (sub && subs[i] !== undefined) sub.textContent = subs[i];
      card.classList?.toggle?.('is-done', !emErro && (i < indice || indice === 3));
      card.classList?.toggle?.('is-active', !emErro && i === indice && indice < 3);
      card.classList?.toggle?.('is-error', emErro && i === indice);
    });
  }

  function desenharFrame() {
    if (estado === 'idle') return;
    const reduzido = movimentoReduzido();
    const dt = reduzido ? 0.004 : 0.016;
    tempoAnim += dt;
    const alvoVel = indiceAtual === 3 ? 0.24 : 0.52;
    bootVel += (alvoVel - bootVel) * (1 - Math.exp(-dt * 1.2));
    bootSpin += dt * bootVel;
    const rgb = estado === 'error'
      ? '255, 92, 92'
      : (indiceAtual === 3 ? '69, 214, 162' : rgbTema());

    if (starsCanvas?.getContext) {
      const sctx = starsCanvas.getContext('2d');
      if (sctx) {
        const w = starsCanvas.width || 640;
        const h = starsCanvas.height || 360;
        sctx.clearRect(0, 0, w, h);
        for (const st of stars) {
          if (!reduzido) {
            st.y -= st.sp;
            if (st.y < 0) st.y = 1;
          }
          sctx.fillStyle = `rgba(220, 230, 255, ${st.a})`;
          sctx.beginPath();
          sctx.arc(st.x * w, st.y * h, st.r, 0, Math.PI * 2);
          sctx.fill();
        }
      }
    }

    if (orbCanvas?.getContext) {
      const ctx = orbCanvas.getContext('2d');
      if (ctx) {
        const w = orbCanvas.width || 168;
        const h = orbCanvas.height || 168;
        ctx.clearRect(0, 0, w, h);
        const persona = personaIdFromTheme(doc?.documentElement?.dataset?.theme || 'ultron');
        paintPersonaCore(ctx, w, h, tempoAnim, {
          persona,
          energy: estado === 'error' ? 0.72 : (indiceAtual === 3 ? 0.45 : 0.30),
          spinPhase: bootSpin,
          camRotX: Math.sin(tempoAnim * 0.7) * 0.25 + 0.14,
          camRotY: bootSpin * 0.22,
          pulse: 0,
        });
      }
    }

    if (typeof requestAnimationFrame === 'function' && estado !== 'idle') {
      rafId = requestAnimationFrame(desenharFrame);
    }
  }

  function encerrarComSucesso() {
    if (estado === 'idle') return;
    estado = 'idle';
    limparTimers();
    if (overlay) {
      overlay.classList?.remove?.('is-fading');
      overlay.hidden = true;
    }
    if (stage) stage.inert = false;
    aoConcluir();
  }

  function agendarConclusao() {
    if (estado === 'completing' || estado === 'idle') return;
    estado = 'completing';
    const restante = Math.max(0, (inicioMs + duracaoMinMs) - agoraMs());
    const esperaOnline = restante + 320;
    timerConcluir = setTimeout(() => {
      if (estado !== 'completing') return;
      if (fadeMs > 0 && overlay) {
        overlay.classList?.add?.('is-fading');
        timerFade = setTimeout(encerrarComSucesso, fadeMs);
      } else {
        encerrarComSucesso();
      }
    }, esperaOnline);
  }

  function iniciar() {
    limparTimers();
    estado = 'booting';
    bootVel = 0.52;
    bootSpin = 0;
    inicioMs = agoraMs();
    prazoMs = inicioMs + timeoutMs;
    if (overlay) {
      overlay.classList?.remove?.('is-fading');
      overlay.hidden = false;
    }
    if (stage) stage.inert = true;
    renderizarEstado(0, ['Conectando', 'Aguardando', 'Aguardando', 'Aguardando'], false, false);
    atualizarCronometro();
    timerRelogio = setInterval(atualizarCronometro, 100);
    if (typeof requestAnimationFrame === 'function') {
      rafId = requestAnimationFrame(desenharFrame);
    }
  }

  function atualizar(status, extras = {}) {
    if (estado !== 'booting' && estado !== 'error') return;
    ultimoStatus = status;
    ultimoExtras = extras;
    atualizarCronometro();

    const prog = avaliarProgresso(status, extras);
    if (prog.estagio3) {
      renderizarEstado(3, prog.subs, false, false);
      agendarConclusao();
      return;
    }

    if (agoraMs() >= prazoMs) {
      estado = 'error';
      renderizarEstado(prog.indice, prog.subs, true, prog.estagio2);
      return;
    }

    if (estado === 'error') estado = 'booting';
    renderizarEstado(prog.indice, prog.subs, false, false);
  }

  function cancelar() {
    if (estado === 'idle') return;
    estado = 'idle';
    limparTimers();
    if (overlay) {
      overlay.classList?.remove?.('is-fading');
      overlay.hidden = true;
    }
    if (stage) stage.inert = false;
  }

  function tentarNovamente() {
    if (estado === 'idle') return;
    estado = 'booting';
    prazoMs = agoraMs() + timeoutMs;
    const prog = avaliarProgresso(ultimoStatus, ultimoExtras);
    renderizarEstado(prog.indice, prog.subs, false, false);
    aoTentarNovamente();
  }

  function entrarMesmoAssim() {
    if (estado === 'idle') return;
    encerrarComSucesso();
  }

  retryBtn?.addEventListener?.('click', tentarNovamente);
  bypassBtn?.addEventListener?.('click', entrarMesmoAssim);

  function destruir() {
    cancelar();
    retryBtn?.removeEventListener?.('click', tentarNovamente);
    bypassBtn?.removeEventListener?.('click', entrarMesmoAssim);
  }

  return Object.freeze({
    iniciar,
    atualizar,
    cancelar,
    destruir,
    ativa: () => estado !== 'idle',
  });
}
