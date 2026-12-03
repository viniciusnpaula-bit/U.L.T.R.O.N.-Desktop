// Máquina de estados pura para o ciclo de vida visual do núcleo (@ultron/core-ui).

export const CORE_STATES = Object.freeze({
  IDLE_CENTER: 'IDLE_CENTER',
  LISTENING: 'LISTENING',
  DOCKED_CORNER: 'DOCKED_CORNER',
  TACTICAL_FULL: 'TACTICAL_FULL',
});

export function computeCoreState({
  layoutMode = 'tactical',
  hasActiveStage = false,
  isListening = false,
  isSpeaking = false,
} = {}) {
  if (hasActiveStage) return CORE_STATES.DOCKED_CORNER;
  if (layoutMode === 'tactical') return CORE_STATES.TACTICAL_FULL;
  if (isListening || isSpeaking) return CORE_STATES.LISTENING;
  return CORE_STATES.IDLE_CENTER;
}

export function createCoreStateMachine(initialState = CORE_STATES.TACTICAL_FULL) {
  let current = Object.values(CORE_STATES).includes(initialState)
    ? initialState
    : CORE_STATES.TACTICAL_FULL;
  const listeners = new Set();

  return {
    getState() {
      return current;
    },
    transition(signals = {}) {
      const next = computeCoreState(signals);
      if (next !== current) {
        const prev = current;
        current = next;
        for (const fn of listeners) {
          try {
            fn(current, prev, signals);
          } catch {}
        }
      }
      return current;
    },
    subscribe(listener) {
      if (typeof listener !== 'function') return () => {};
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
  };
}
