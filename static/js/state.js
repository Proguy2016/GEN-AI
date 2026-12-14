// Shared application state plus a tiny publish/subscribe, so each stage module can
// re-render when something it shows has changed.

export const state = {
  config: null,          // /api/config
  inspection: null,      // the inspection shown in stage 1
  selected: new Set(),   // element ids the tester ticked in stage 1
  suite: null,           // full suite state from the server (plan, code, runs, reports)
  pendingFeedback: null, // feedback carried from a test result to the plan revision form
};

const listeners = new Set();

export function onChange(listener) {
  listeners.add(listener);
}

export function notify() {
  for (const listener of listeners) listener(state);
}

/** Most API calls return the whole suite state; store it and redraw. */
export function setSuite(suiteState) {
  state.suite = suiteState;
  notify();
}
