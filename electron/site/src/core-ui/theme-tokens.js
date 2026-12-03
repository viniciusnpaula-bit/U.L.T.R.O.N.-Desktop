// Tokens de design multi-perfil portáveis (@ultron/core-ui).
// Puro ES Module (zero dependência de DOM/Electron) para reuso direto no Mobile.
import {
  PROFILES_CONFIG,
  normalizeProfileId,
  getProfileConfig,
  listProfilesConfig,
} from './profiles-config.js';

export const OBSIDIAN_PALETTE = Object.freeze({
  bgPrimary: '#07090D',
  bgSecondary: '#080A0F',
  surfaceSteel: '#252A30',
  borderSteelHex: '#BFC7CE',
  borderAlpha: 0.12,
  borderCss: 'rgba(191, 199, 206, 0.12)',
  borderStrongCss: 'rgba(191, 199, 206, 0.15)',
});

const CANONICAL_VISUALS = Object.freeze({
  ultron: Object.freeze({
    primaryHex: '#D92332',
    glowHex: '#FF4A57',
    darkHex: '#280B10',
    borderHex: '#4D161F',
  }),
  jarvis: Object.freeze({
    primaryHex: '#3E8FBF',
    glowHex: '#6EC4F7',
    darkHex: '#0D202C',
    borderHex: '#1E4B66',
  }),
  visao: Object.freeze({
    primaryHex: '#F5A623',
    glowHex: '#FFD466',
    darkHex: '#2E1E06',
    borderHex: '#61400E',
  }),
});

function enrichProfileToken(profile) {
  const canon = CANONICAL_VISUALS[profile.id] || CANONICAL_VISUALS.ultron;
  const primary = canon.primaryHex;
  const glow = canon.glowHex;
  return Object.freeze({
    ...profile,
    primary,
    accent: glow,
    glow,
    primaryHex: primary,
    glowHex: glow,
    darkHex: profile.darkHex || canon.darkHex,
    borderHex: profile.borderHex || canon.borderHex,
    bgBase: OBSIDIAN_PALETTE.bgPrimary,
    surfaceSteel: OBSIDIAN_PALETTE.surfaceSteel,
    gridLine: profile.gridLine || OBSIDIAN_PALETTE.borderSteelHex,
  });
}

export const THEME_TOKENS = Object.freeze({
  ultron: enrichProfileToken(PROFILES_CONFIG.ultron),
  jarvis: enrichProfileToken(PROFILES_CONFIG.jarvis),
  visao: enrichProfileToken(PROFILES_CONFIG.visao),
});

export function normalizeThemeKey(raw) {
  return normalizeProfileId(raw);
}

export function getThemeTokens(themeOrProfile) {
  const id = normalizeProfileId(themeOrProfile);
  return THEME_TOKENS[id] || enrichProfileToken(getProfileConfig(id));
}

export function listThemeProfiles() {
  return listProfilesConfig().map((p) => THEME_TOKENS[p.id] || enrichProfileToken(p));
}

export function cssVarsForTheme(themeOrProfile) {
  const tok = getThemeTokens(themeOrProfile);
  return {
    '--core-primary': tok.primary,
    '--core-accent': tok.accent,
    '--profile-primary': tok.primary,
    '--profile-glow': tok.glow,
    '--core-dark': tok.darkHex,
    '--core-border': tok.borderHex,
    '--ink-focus': OBSIDIAN_PALETTE.bgPrimary,
    '--bg-void': OBSIDIAN_PALETTE.bgPrimary,
    '--bg-secondary': OBSIDIAN_PALETTE.bgSecondary,
    '--surface-steel': OBSIDIAN_PALETTE.surfaceSteel,
    '--border-steel': OBSIDIAN_PALETTE.borderCss,
    '--grid-bg': tok.gridBg,
    '--grid-line': tok.gridLine,
  };
}
