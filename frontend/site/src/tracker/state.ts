/** What must survive a page reload. It never holds the run token. */

export interface State {
  version: 1;
  runId: string;
  sessionId: string;
  startedAt: number; // milliseconds since 1970, from the steady browser clock
  nextSequence: number;
  lastPage: string | null;
  device: "desktop" | "mobile";
  dropped: number;
  ended: boolean;
  stopped: string | null;
  accepted: number;
  duplicates: number;
  refused: Record<string, number>;
  queue: string[]; // events the server has not answered for, as the exact text to send
}

const KEY = "veridane.tracker";

export type Saved = State | "none" | "damaged";

function isState(state: State): boolean {
  const counts = [state.nextSequence, state.dropped, state.accepted, state.duplicates];
  return (
    state.version === 1 &&
    counts.every((count) => Number.isSafeInteger(count) && count >= 0) &&
    state.nextSequence >= 1 &&
    Number.isFinite(state.startedAt) &&
    Array.isArray(state.queue) &&
    state.queue.every((item) => typeof item === "string") &&
    typeof state.ended === "boolean" &&
    (state.stopped === null || typeof state.stopped === "string") &&
    (state.lastPage === null || typeof state.lastPage === "string") &&
    (state.device === "desktop" || state.device === "mobile") &&
    typeof state.refused === "object" &&
    state.refused !== null
  );
}

export function loadState(storage: Storage, runId: string, sessionId: string): Saved {
  const text = storage.getItem(KEY);
  if (text === null) return "none";
  try {
    const state = JSON.parse(text) as State;
    if (state.runId && state.sessionId) {
      if (state.runId !== runId || state.sessionId !== sessionId) return "none"; // another visit
      if (isState(state)) return state;
    }
  } catch {
    // Not readable.
  }
  return "damaged";
}

export function saveState(storage: Storage, state: State): void {
  storage.setItem(KEY, JSON.stringify(state));
}
