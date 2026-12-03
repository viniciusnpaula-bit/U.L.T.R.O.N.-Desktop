export {
  OBSIDIAN_PALETTE,
  SFX_EVENTS,
  GLOBAL_ANTI_CHATBOT_RULES,
  PROFILES_CONFIG,
  normalizeProfileId,
  getProfileConfig,
  listProfilesConfig,
  buildProfileSystemPrompt,
  getProfileConfirmation,
  stripForbiddenSubservience,
} from './profiles-config.js';

export {
  THEME_TOKENS,
  normalizeThemeKey,
  getThemeTokens,
  listThemeProfiles,
  cssVarsForTheme,
} from './theme-tokens.js';

export {
  CORE_STATES,
  computeCoreState,
  createCoreStateMachine,
} from './core-state-machine.js';

export {
  CORNERS,
  DEFAULT_SPRING,
  computeStageBounds,
  overlapArea,
  selectAntiCollisionCorner,
  stepSpring,
} from './anti-collision-anchor.js';

export {
  createStageTabManager,
} from './stage-tab-manager.js';

export {
  normalizeIntentText,
  parseVoiceIntent,
} from './voice-intent-parser.js';

export {
  matchLocalFastPath,
} from './local-fast-path.js';

export {
  JARVIS_TAKEOVER_DURATION_MS,
  VISION_FUSION_DURATION_MS,
  SYNTHESIS_DEFAULT_STATE,
  SYNTHESIS_LINES,
  KONAMI_FUSION_SEQUENCE,
  sanitizeSynthesisState,
  isProfileUnlocked,
  getVisibleProfiles,
  mergeUnlocksOr,
  createProvocationTracker,
  createKonamiDetector,
  evaluateVisionFusion,
  createVisionFusionController,
} from './synthesis-protocol.js';
