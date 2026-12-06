/** Sends queued events. An event leaves the queue only when the server has answered for it. */
import type { State } from "./state";

const API = "http://127.0.0.1:8000/api/v1/events";

// Chromium allows 64 KB of unfinished keepalive data. Closing a page can cause two exit
// batches, so all unfinished batches together are kept below 56,000 bytes.
export const LIMITS = {
  events: 20,
  bytes: 24_000,
  exitEvents: 50,
  exitBytes: 32_000,
  totalBytes: 56_000,
  eventBytes: 2_000, // the API allows 8,192; ours are about 600
  queue: 500,
  waitMs: 2_000,
  retryMs: [500, 1_000, 2_000],
  pauseMs: 10_000,
  replyMs: 10_000,
} as const;

const OUTER_BYTES = 200; // room for the part of the body around the events

const TEMPORARY = new Set([429, 500, 502, 503, 504]);

type Outcome = "answered" | "temporary" | "permanent";

interface Reply {
  accepted: number;
  duplicates: number;
  rejected: { index: number; reason_code: string }[];
}

const isCount = (value: unknown): value is number => Number.isInteger(value) && Number(value) >= 0;

/** Null unless the reply accounts for every event that was sent. */
export function readReply(value: unknown, sent: number): Reply | null {
  if (typeof value !== "object" || value === null) return null;
  const { accepted, duplicates, rejected } = value as Partial<Reply>;
  if (!isCount(accepted) || !isCount(duplicates) || !Array.isArray(rejected)) return null;
  for (const item of rejected) {
    if (!isCount(item?.index) || item.index >= sent) return null;
    if (typeof item.reason_code !== "string" || !/^[A-Z_]{1,40}$/.test(item.reason_code)) {
      return null;
    }
  }
  if (new Set(rejected.map(({ index }) => index)).size !== rejected.length) return null;
  if (accepted + duplicates + rejected.length !== sent) return null;
  return { accepted, duplicates, rejected };
}

const wait = (ms: number) => new Promise<void>((done) => setTimeout(done, ms));

export class Sender {
  readonly #state: () => State;
  readonly #save: () => void;
  readonly #token: string;
  readonly #fetch: typeof fetch;
  readonly #claimed = new Set<string>(); // in a batch that is being sent
  #timer: ReturnType<typeof setTimeout> | undefined;
  #running: Promise<void> | null = null;
  #pausedUntil = 0;
  #generation = 0;
  #unfinishedBytes = 0;

  constructor(state: () => State, save: () => void, token: string, fetcher: typeof fetch) {
    this.#state = state;
    this.#save = save;
    this.#token = token;
    this.#fetch = fetcher;
  }

  /** Call after adding to the queue. */
  added(): void {
    if (this.#stopped()) return;
    if (this.#waiting() >= LIMITS.events) void this.flush();
    else this.#later(LIMITS.waitMs);
  }

  /** Send everything, one batch at a time. Gives up for a while if the server cannot be reached. */
  flush(force = false): Promise<void> {
    const pause = this.#pausedUntil - Date.now();
    if (pause > 0 && !force) {
      this.#later(pause);
      return Promise.resolve();
    }
    this.#running ??= this.#drain().finally(() => {
      this.#running = null;
      if (this.#waiting() > 0 && !this.#stopped()) {
        this.#later(Math.max(LIMITS.waitMs, this.#pausedUntil - Date.now()));
      }
    });
    return this.#running;
  }

  /** The page may be closing: send what is waiting now, without waiting for an answer. */
  exit(): void {
    if (this.#stopped()) return;
    const batch = this.#claim(LIMITS.exitEvents, LIMITS.exitBytes);
    // If the page stays open after all, the answer is handled as usual.
    if (batch.length > 0) void this.#deliver(batch, 0);
  }

  /** The saved state was replaced, so answers to older batches no longer apply here. */
  reset(): void {
    this.#claimed.clear();
    this.#unfinishedBytes = 0;
    this.#generation += 1;
  }

  #stopped(): boolean {
    return this.#state().stopped !== null;
  }

  #waiting(): number {
    return this.#state().queue.filter((item) => !this.#claimed.has(item)).length;
  }

  #later(ms: number): void {
    if (this.#timer !== undefined) return;
    this.#timer = setTimeout(() => {
      this.#timer = undefined;
      void this.flush();
    }, ms);
  }

  async #drain(): Promise<void> {
    clearTimeout(this.#timer);
    this.#timer = undefined;
    while (!this.#stopped()) {
      const batch = this.#claim(LIMITS.events, LIMITS.bytes);
      if (batch.length === 0) return;
      if ((await this.#deliver(batch, LIMITS.retryMs.length)) !== "answered") return;
    }
  }

  #claim(count: number, bytes: number): string[] {
    const batch: string[] = [];
    const limit = Math.min(bytes, LIMITS.totalBytes - this.#unfinishedBytes);
    let size = OUTER_BYTES;
    for (const item of this.#state().queue) {
      if (this.#claimed.has(item)) continue;
      if (batch.length === count || size + item.length + 1 > limit) break;
      size += item.length + 1; // events are plain ASCII, so length is bytes
      batch.push(item);
      this.#claimed.add(item);
    }
    if (batch.length > 0) this.#unfinishedBytes += size;
    return batch;
  }

  /** Every attempt sends exactly the same text. */
  async #deliver(batch: string[], retries: number): Promise<Outcome> {
    const { runId, sessionId } = this.#state();
    const body = `{"run_id":"${runId}","session_id":"${sessionId}","events":[${batch.join(",")}]}`;
    const generation = this.#generation;
    let outcome: Outcome = "temporary";
    for (let attempt = 0; attempt <= retries && outcome === "temporary"; attempt += 1) {
      if (attempt > 0) await wait(LIMITS.retryMs[attempt - 1] ?? 0);
      if (generation !== this.#generation || this.#stopped()) return "permanent";
      outcome = await this.#post(body, batch, generation);
    }
    if (generation !== this.#generation) return "permanent";
    for (const item of batch) this.#claimed.delete(item);
    this.#unfinishedBytes -= batch.reduce((sum, item) => sum + item.length + 1, OUTER_BYTES);
    if (outcome === "temporary") {
      if (retries > 0) this.#pausedUntil = Date.now() + LIMITS.pauseMs;
      else this.#later(LIMITS.waitMs);
    }
    return outcome;
  }

  async #post(body: string, batch: string[], generation: number): Promise<Outcome> {
    let status: number;
    let reply: Reply | null = null;
    try {
      const response = await this.#fetch(API, {
        method: "POST",
        body,
        headers: { "Content-Type": "application/json", "X-Run-Token": this.#token },
        keepalive: true,
        credentials: "omit",
        cache: "no-store",
        redirect: "error",
        referrerPolicy: "no-referrer",
        signal: AbortSignal.timeout(LIMITS.replyMs),
      });
      status = response.status;
      if (status === 202) reply = readReply(await response.json(), batch.length);
    } catch {
      return "temporary"; // no answer, or an answer that was cut short
    }
    if (generation !== this.#generation) return "permanent";
    if (status === 202) {
      if (reply === null) return "temporary"; // it does not say what happened to each event
      this.#settle(batch, reply);
      return "answered";
    }
    if (TEMPORARY.has(status)) return "temporary";
    this.#state().stopped = `http_${status}`;
    this.#save();
    return "permanent";
  }

  #settle(batch: string[], reply: Reply): void {
    const state = this.#state();
    const answered = new Set(batch);
    state.queue = state.queue.filter((item) => !answered.has(item));
    state.accepted += reply.accepted;
    state.duplicates += reply.duplicates;
    for (const { reason_code } of reply.rejected) {
      state.refused[reason_code] = (state.refused[reason_code] ?? 0) + 1;
    }
    this.#save();
  }
}
