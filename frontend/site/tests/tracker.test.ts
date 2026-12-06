import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";

import { isApproved, isElement, pageOf } from "../src/tracker/contract";
import { takeRun } from "../src/tracker/handoff";
import { LIMITS, readReply, Sender } from "../src/tracker/sender";
import { loadState, saveState, type State } from "../src/tracker/state";

const TOKEN = `eiq_rt_${"T".repeat(43)}`;

function makeState(events = 0, size = 0): State {
  return {
    version: 1,
    runId: "RUN-A",
    sessionId: "SES-ABCDEF",
    startedAt: 1,
    nextSequence: events + 1,
    lastPage: null,
    device: "desktop",
    dropped: 0,
    ended: false,
    stopped: null,
    accepted: 0,
    duplicates: 0,
    refused: {},
    queue: Array.from({ length: events }, (_, n) => `{"n":${n},"pad":"${"x".repeat(size)}"}`),
  };
}

type Answer = number | "network" | { status: number; body: unknown } | "all" | "duplicates";

/** A pretend API. It gives each answer in turn, then keeps giving the last one. */
function makeSender(state: State, ...answers: Answer[]) {
  const sent: { body: string; init: RequestInit; count: number }[] = [];
  const fetcher = (async (_url: string, init: RequestInit) => {
    const body = String(init.body);
    const count = (JSON.parse(body) as { events: unknown[] }).events.length;
    sent.push({ body, init, count });
    const answer = answers.length > 1 ? answers.shift()! : answers[0]!;
    if (answer === "network") throw new TypeError("failed");
    if (typeof answer === "number") return new Response("{}", { status: answer });
    if (typeof answer === "object") {
      return new Response(JSON.stringify(answer.body), { status: answer.status });
    }
    const [accepted, duplicates] = answer === "all" ? [count, 0] : [0, count];
    return new Response(JSON.stringify({ accepted, duplicates, rejected: [] }), { status: 202 });
  }) as unknown as typeof fetch;
  const save = vi.fn();
  return { sender: new Sender(() => state, save, TOKEN, fetcher), sent, save };
}

const pass = (ms: number) => vi.advanceTimersByTimeAsync(ms);

beforeEach(() => void vi.useFakeTimers());
afterEach(() => void vi.useRealTimers());

describe("batches", () => {
  test("a few events wait two seconds, then go together", async () => {
    const state = makeState(3);
    const { sender, sent } = makeSender(state, "all");
    sender.added();
    await pass(LIMITS.waitMs - 1);
    expect(sent).toHaveLength(0);
    await pass(1);
    expect(sent.map(({ count }) => count)).toEqual([3]);
    expect([state.queue.length, state.accepted]).toEqual([0, 3]);
  });

  test("twenty events go at once, and more go in later batches, in order", async () => {
    const state = makeState(45);
    const all = [...state.queue];
    const { sender, sent } = makeSender(state, "all");
    sender.added();
    await pass(0);
    expect(sent.map(({ count }) => count)).toEqual([20, 20, 5]);
    expect(sent.flatMap(({ body }) => JSON.parse(body).events)).toEqual(all.map((e) => JSON.parse(e)));
  });

  test("a batch never passes the byte limit", async () => {
    const { sender, sent } = makeSender(makeState(40, 1_900), "all");
    sender.added();
    await pass(0);
    expect(sent.length).toBeGreaterThan(2);
    for (const { body } of sent) expect(body.length).toBeLessThanOrEqual(LIMITS.bytes);
    expect(sent.reduce((sum, { count }) => sum + count, 0)).toBe(40);
  });

  test("all unfinished batches together stay under 64 KB, however often the page hides", async () => {
    const state = makeState(200, 1_900);
    const { sender, sent } = makeSender(state, "all");
    const done = sender.flush();
    for (let n = 0; n < 5; n += 1) sender.exit();
    const [normal, exit] = sent;
    expect(sent.reduce((sum, { body }) => sum + body.length, 0)).toBeLessThanOrEqual(LIMITS.totalBytes);
    expect(normal!.body.length + exit!.body.length).toBeLessThan(65_536);
    expect(exit!.count).toBeLessThanOrEqual(LIMITS.exitEvents);
    const first = new Set(JSON.parse(normal!.body).events.map((e: { n: number }) => e.n));
    expect(JSON.parse(exit!.body).events.some((e: { n: number }) => first.has(e.n))).toBe(false);
    await done;
    expect([state.queue.length, state.accepted]).toEqual([0, 200]); // the room is given back
  });

  test("every request is limited, private, and keeps the token in the header", async () => {
    const { sender, sent } = makeSender(makeState(1), "all");
    await sender.flush();
    const { init, body } = sent[0]!;
    expect(init).toMatchObject({
      method: "POST", keepalive: true, credentials: "omit", redirect: "error", referrerPolicy: "no-referrer",
    });
    expect(init.headers).toEqual({ "Content-Type": "application/json", "X-Run-Token": TOKEN });
    expect(body).not.toContain("eiq_rt_");
    expect(Object.keys(JSON.parse(body))).toEqual(["run_id", "session_id", "events"]);
  });
});

describe("retries", () => {
  test.each<Answer>(["network", 429, 500, 502, 503, 504])("%s is tried again with the same text", async (problem) => {
    const state = makeState(2);
    const { sender, sent } = makeSender(state, problem, problem, "all");
    const done = sender.flush();
    await pass(5_000);
    await done;
    expect(sent).toHaveLength(3);
    expect(new Set(sent.map(({ body }) => body)).size).toBe(1);
    expect([state.queue.length, state.accepted]).toEqual([0, 2]);
  });

  test("a new event does not change a batch that is being retried", async () => {
    const state = makeState(2);
    const { sender, sent } = makeSender(state, 503, "all");
    const done = sender.flush();
    await pass(0);
    state.queue.push('{"n":99}');
    sender.added();
    await pass(1_000);
    await done;
    expect(sent.map(({ count }) => count)).toEqual([2, 2, 1]);
    expect(sent[0]!.body).toBe(sent[1]!.body);
  });

  test("after four tries it pauses, keeps the events, and tries again later", async () => {
    const state = makeState(2);
    const { sender, sent } = makeSender(state, 503, 503, 503, 503, "all");
    const done = sender.flush();
    await pass(4_000);
    await done;
    expect([sent.length, state.queue.length, state.accepted, state.stopped]).toEqual([4, 2, 0, null]);
    sender.added();
    void sender.flush();
    await pass(5_000);
    expect(sent).toHaveLength(4);
    await pass(LIMITS.pauseMs);
    expect([sent.length, state.queue.length, state.accepted]).toEqual([5, 0, 2]);
  });

  test("a duplicate answer after a lost reply is not counted as newly accepted", async () => {
    const state = makeState(2);
    const { sender } = makeSender(state, "network", "duplicates");
    const done = sender.flush();
    await pass(1_000);
    await done;
    expect([state.accepted, state.duplicates, state.queue.length]).toEqual([0, 2, 0]);
  });

  test.each([400, 401, 403, 404, 409, 413, 422])("%d is never tried again", async (status) => {
    const state = makeState(30);
    const { sender, sent, save } = makeSender(state, status);
    await sender.flush();
    sender.added();
    sender.exit();
    await sender.flush(true);
    await pass(60_000);
    expect(sent).toHaveLength(1);
    expect([state.stopped, state.queue.length, state.accepted]).toEqual([`http_${status}`, 30, 0]);
    expect(save).toHaveBeenCalled(); // so a reload does not try again either
  });
});

describe("reading the answer", () => {
  test("202 does not mean everything was accepted", async () => {
    const state = makeState(3);
    const rejected = [{ index: 1, reason_code: "UNKNOWN_ELEMENT", field: "x", sequence_error: false }];
    const { sender, sent } = makeSender(state, { status: 202, body: { accepted: 1, duplicates: 1, rejected } });
    await sender.flush();
    await pass(60_000);
    expect(state).toMatchObject({ accepted: 1, duplicates: 1, refused: { UNKNOWN_ELEMENT: 1 }, queue: [] });
    expect(sent).toHaveLength(1); // a refused event is not sent again
  });

  test.each([
    ["nothing", null],
    ["too few", { accepted: 1, duplicates: 0, rejected: [] }],
    ["too many", { accepted: 3, duplicates: 0, rejected: [] }],
    ["negative", { accepted: 3, duplicates: -1, rejected: [] }],
    ["no list", { accepted: 2, duplicates: 0 }],
    ["wrong index", { accepted: 1, duplicates: 0, rejected: [{ index: 2, reason_code: "A" }] }],
    ["same index twice", { accepted: 0, duplicates: 0, rejected: [{ index: 0, reason_code: "A" }, { index: 0, reason_code: "A" }] }],
    ["odd reason", { accepted: 1, duplicates: 0, rejected: [{ index: 0, reason_code: "<b>" }] }],
  ])("an answer with %s proves nothing", async (_name, body) => {
    expect(readReply(body, 2)).toBeNull();
    const state = makeState(2);
    const { sender } = makeSender(state, { status: 202, body });
    const done = sender.flush();
    await pass(5_000);
    await done;
    expect([state.accepted, state.queue.length]).toEqual([0, 2]);
  });

  test("an exit batch counts only when its answer arrives", async () => {
    const state = makeState(2);
    const { sender } = makeSender(state, "all");
    sender.exit();
    expect([state.accepted, state.queue.length]).toEqual([0, 2]);
    await pass(0);
    expect([state.accepted, state.queue.length]).toEqual([2, 0]);
  });

  test("a failed exit batch is kept and tried again if the page stays open", async () => {
    const state = makeState(2);
    const { sender, sent } = makeSender(state, "network", "all");
    sender.exit();
    await pass(0);
    expect(state.queue).toHaveLength(2);
    await pass(LIMITS.waitMs);
    expect([sent[0]!.body, state.accepted]).toEqual([sent[1]!.body, 2]);
  });

  test("answers for replaced state are ignored", async () => {
    const state = makeState(2);
    const { sender } = makeSender(state, "all");
    const done = sender.flush();
    sender.reset();
    await done;
    expect([state.accepted, state.queue.length]).toEqual([0, 2]);
  });
});

describe("approved events only", () => {
  const click = { x: 1.5, y: 2, target_kind: "tab", enabled: true };

  test("a good event passes", () => {
    expect(isApproved("click", click)).toBe(true);
    expect(isApproved("page_view", { from_page: null, load_ms: 0 })).toBe(true);
  });

  test.each([
    ["request_end", { route_id: "quote.get", status: 200, duration_ms: 1 }],
    ["request_end", { route_id: "financials.get", status: 600, duration_ms: 1 }],
    ["search_submit", { query_token: "zorvalune works", query_length: 15 }],
    ["search_submit", { query_token: "q_001", query_length: 3, text: "zvq7" }],
    ["result_open", { rank: 1, company_id: "ABCD1" }],
    ["form_start", { form_id: "register" }],
    ["key_press", { key: "a" }],
    ["constructor", {}],
    ["click", { ...click, value: "secret" }],
    ["click", { x: 1, y: 2, target_kind: "tab" }],
    ["click", { ...click, target_kind: "password" }],
    ["click", { ...click, x: Number.NaN }],
    ["click", { ...click, enabled: "true" }],
    ["page_view", { from_page: "/home", load_ms: 1 }],
    ["page_view", { from_page: "home", load_ms: -1 }],
    ["goal_visible", { goal_type: "f03" }],
    ["session_end", { reason: "timeout", dropped_count: 0 }],
    ["session_end", { reason: "completed", dropped_count: 0.5 }],
    ["ui_response", { cause_event_id: "x", response_kind: "navigation", delay_ms: 1 }],
  ])("%s %o is refused", (type, properties) => expect(isApproved(type, properties)).toBe(false));

  test("only approved elements and exact addresses", () => {
    expect(isElement("fin.table")).toBe(true);
    for (const word of ["fin.unknown", "", "constructor", "f03"]) expect(isElement(word)).toBe(false);
    expect(pageOf("/home")).toBe("home");
    for (const path of ["/", "home", "/home/", "/Home", "/search", "/financials/ZVQ7"]) {
      expect(pageOf(path)).toBeNull();
    }
  });
});

describe("handing over the run", () => {
  const good = { run_id: "RUN-A", session_id: "SES-ABCDEF", run_token: TOKEN };

  test("it is taken once and removed", () => {
    const given = { ...good };
    const page: Record<string, unknown> = { __veridaneRun: given };
    expect(takeRun(page)).toEqual({ runId: "RUN-A", sessionId: "SES-ABCDEF", token: TOKEN });
    expect(page).toEqual({});
    expect(given).not.toHaveProperty("run_token");
    expect(takeRun(page)).toBeNull();
  });

  test.each([
    ["nothing", undefined],
    ["text", TOKEN],
    ["no token", { ...good, run_token: undefined }],
    ["short token", { ...good, run_token: "eiq_rt_abc" }],
    ["wrong token", { ...good, run_token: `${TOKEN}x` }],
    ["bad run", { ...good, run_id: 'RUN-"' }],
    ["bad session", { ...good, session_id: "ses" }],
  ])("%s turns tracking off and leaves no token behind", (_name, given) => {
    const page: Record<string, unknown> = { __veridaneRun: given };
    expect(takeRun(page)).toBeNull();
    if (typeof given === "object") expect(page).toEqual({});
  });

  test("a run that cannot be removed is not used", () => {
    const page = Object.defineProperty({}, "__veridaneRun", { value: { ...good } });
    expect(takeRun(page)).toBeNull();
    expect(takeRun({ __veridaneRun: Object.freeze({ ...good }) })).toBeNull();
  });
});

describe("what survives a reload", () => {
  function storage(text: string | null = null) {
    let saved = text;
    return { getItem: () => saved, setItem: (_: string, value: string) => void (saved = value) } as unknown as Storage;
  }

  test("it comes back the same, without a token", () => {
    const store = storage();
    const state = makeState(2);
    saveState(store, state);
    expect(loadState(store, "RUN-A", "SES-ABCDEF")).toEqual(state);
    expect(store.getItem("")).not.toMatch(/token|eiq_rt_/i);
  });

  test("another visit starts fresh", () => {
    const store = storage(JSON.stringify(makeState(2)));
    expect(loadState(store, "RUN-A", "SES-OTHER1")).toBe("none");
    expect(loadState(store, "RUN-B", "SES-ABCDEF")).toBe("none");
    expect(loadState(storage(), "RUN-A", "SES-ABCDEF")).toBe("none");
  });

  test.each(["", "{", "null", "[]", "{}", JSON.stringify({ ...makeState(), nextSequence: 0 }), JSON.stringify({ ...makeState(), queue: [1] })])(
    "damaged text %s is not used",
    (text) => expect(loadState(storage(text), "RUN-A", "SES-ABCDEF")).toBe("damaged"),
  );
});
