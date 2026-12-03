// Via Expressa Local (Fast-Path < 150ms) — roteamento instantâneo para comandos de interface e sistema (@ultron/core-ui).
import { getProfileConfig, getProfileConfirmation, normalizeProfileId } from './profiles-config.js';
import { normalizeIntentText, parseVoiceIntent } from './voice-intent-parser.js';

const COMPLEX_GUARD_RE = /\?|(?:\b(?:e\s+(?:tambem|depois|explique|me\s+diga|responda|pesquise|fale|resuma)|porque|por\s+que|como\s+funciona|qual\s+e|quais|me\s+explique)\b)/;

const SWITCH_PROFILE_RE = /^(?:(?:trocar|mudar|alternar|ativar|usar|colocar|mude|troque|ative)\s+(?:para\s+(?:o\s+|a\s+)?)?(?:perfil|modo|voz|personalidade)?\s*|perfil\s+)(ultron|jarvis|visao|vision)$/;

const SYSTEM_RULES = [
  {
    action: 'media_pause',
    confirmationKey: 'media_pause',
    commandText: 'Pause a música',
    re: /^(?:pausar|pause|pausa|parar)\s+(?:a\s+)?(?:musica|midia|reproducao|som|spotify)$|^pausar$/,
  },
  {
    action: 'media_resume',
    confirmationKey: 'media_resume',
    commandText: 'Retome a música',
    re: /^(?:retomar|retome|continuar|continue|tocar|play)\s+(?:a\s+)?(?:musica|midia|reproducao)$/,
  },
  {
    action: 'media_next',
    confirmationKey: 'media_next',
    commandText: 'Próxima música',
    re: /^(?:proxima|pular|avancar|passar)\s+(?:a\s+)?(?:faixa|musica)$/,
  },
  {
    action: 'media_prev',
    confirmationKey: 'media_prev',
    commandText: 'Música anterior',
    re: /^(?:faixa|musica)\s+anterior$|^(?:voltar|retroceder)\s+(?:a\s+)?(?:faixa|musica)$/,
  },
  {
    action: 'volume_up',
    confirmationKey: 'volume_up',
    commandText: 'Aumente o volume do PC',
    re: /^(?:aumentar|aumenta|aumente|subir|sobe|elevar)\s+(?:o\s+)?volume(?:\s+do\s+pc)?$/,
  },
  {
    action: 'volume_down',
    confirmationKey: 'volume_down',
    commandText: 'Diminua o volume do PC',
    re: /^(?:diminuir|diminui|diminua|abaixar|abaixa|baixar|reduzir)\s+(?:o\s+)?volume(?:\s+do\s+pc)?$/,
  },
  {
    action: 'volume_mute',
    confirmationKey: 'volume_mute',
    commandText: 'Silencie o volume do PC',
    re: /^(?:mutar|muda|silenciar|silencie|tirar\s+o\s+som)(?:\s+(?:o\s+)?(?:pc|volume|audio))?$/,
  },
  {
    action: 'minimize_all',
    confirmationKey: 'minimize_all',
    commandText: 'Minimize tudo',
    re: /^(?:minimizar|minimize|minimiza|recolher|recolha)\s+(?:tudo|todas(?:\s+as)?\s+janelas)$/,
  },
  {
    action: 'open_spotify',
    confirmationKey: 'open_app',
    commandText: 'Abra o Spotify',
    detail: 'Spotify',
    re: /^(?:abrir|abra|abre|iniciar|inicie)\s+(?:o\s+)?spotify$/,
  },
  {
    action: 'open_browser',
    confirmationKey: 'open_app',
    commandText: 'Abra o navegador',
    detail: 'Navegador',
    re: /^(?:abrir|abra|abre|iniciar|inicie)\s+(?:o\s+)?(?:navegador|chrome|edge|browser)$/,
  },
];

export function matchLocalFastPath(rawText, activeProfileId = 'ultron', unlocks = null) {
  const text = String(rawText || '').trim();
  if (!text || text.length > 100) return null;

  const norm = normalizeIntentText(text)
    .replace(/^(?:ei|ok|ola|hey)\s+(?:ultron|jarvis|visao|vision)\s+/, '')
    .replace(/^(?:ultron|jarvis|visao|vision)\s+/, '')
    .trim();
  if (!norm) return null;
  if (COMPLEX_GUARD_RE.test(text) || COMPLEX_GUARD_RE.test(norm)) return null;

  const mProf = norm.match(SWITCH_PROFILE_RE);
  if (mProf && mProf[1]) {
    const profileId = normalizeProfileId(mProf[1]);
    if (unlocks && profileId !== 'ultron' && unlocks[profileId] !== true) {
      return null;
    }
    const targetCfg = getProfileConfig(profileId);
    return {
      matched: true,
      layer: 'ui',
      intent: { type: 'SWITCH_PROFILE', profileId, cssTheme: targetCfg.cssTheme },
      confirmation: targetCfg.confirmations.profile_switched,
    };
  }

  const intent = parseVoiceIntent(text);
  if (intent) {
    const mapKey = {
      CLEAR_STAGE: 'clear_stage',
      NEXT_TAB: 'next_tab',
      PREV_TAB: 'prev_tab',
      CLOSE_TAB: 'close_tab',
    };
    let confirmation = '';
    if (intent.type === 'SET_MODE') {
      confirmation = getProfileConfirmation(activeProfileId, intent.mode === 'focus' ? 'focus_on' : 'tactical_on');
    } else if (mapKey[intent.type]) {
      confirmation = getProfileConfirmation(activeProfileId, mapKey[intent.type]);
    }
    return {
      matched: true,
      layer: 'ui',
      intent,
      confirmation,
    };
  }

  for (const rule of SYSTEM_RULES) {
    if (rule.re.test(norm)) {
      return {
        matched: true,
        layer: 'system',
        action: rule.action,
        commandText: rule.commandText,
        confirmation: getProfileConfirmation(activeProfileId, rule.confirmationKey, rule.detail || ''),
      };
    }
  }

  return null;
}
