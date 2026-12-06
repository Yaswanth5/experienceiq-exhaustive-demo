/** Turns what happened on the page into approved events. */
import {
  type EventType,
  isApproved,
  isElement,
  isPage,
  pageOf,
  type Properties,
  SCHEMA_VERSION,
  SOURCE,
} from "./contract";
import type { Run } from "./handoff";
import { LIMITS, Sender } from "./sender";
import { loadState, type State, saveState } from "./state";

export interface Report {
  recording: boolean;
  ended: boolean;
  stopped: string | null;
  accepted: number; // the server said it stored these
  duplicates: number; // the server said it already had these
  refused: Record<string, number>;
  unconfirmed: number; // no answer yet: these may or may not be stored
  dropped: number;
}

/** What the test browser may use. It cannot reach the token. */
export interface Control {
  report: () => Report;
  finish: (reason: "completed" | "left") => Promise<Report>;
}

export interface Shown {
  statement: string;
  period: string;
}

interface Click {
  eventId: string;
  element: string;
  at: number;
}

const NAVIGATION: Record<string, string> = {
  "nav.home": "home",
  "nav.financials": "financials",
  "nav.help": "support",
  "home.cta.financials": "financials",
  "home.search.result": "financials",
};
const SEARCH_BUTTON = "home.search.submit";
const DEFAULT_CHOICE: Shown = { statement: "income_statement", period: "annual" };

/** How many of the visitor's statement choices differ from what a new visitor sees. */
const changedChoices = (shown: Shown) =>
  Number(shown.statement !== DEFAULT_CHOICE.statement) + Number(shown.period !== DEFAULT_CHOICE.period);

export type Route = "financials.get" | "export.get";

interface Request {
  route: Route;
  at: number;
}
const MAX_ERRORS = 20;
const SCROLL_MS = 250; // at most 4 samples a second

const clock = () => performance.timeOrigin + performance.now();
const round = (value: number) => Math.round(value * 10) / 10;
const within = (value: number, low: number, high: number) => Math.min(high, Math.max(low, value));
const since = (moment: number) => round(Math.max(0, performance.now() - moment));

/** Runs once the browser has drawn the current content. Waits while the page is hidden. */
function afterPaint(action: () => void): void {
  requestAnimationFrame(() => setTimeout(action, 0));
}

function newState(run: Run): State {
  return {
    version: 1,
    runId: run.runId,
    sessionId: run.sessionId,
    startedAt: clock(),
    nextSequence: 1,
    lastPage: null,
    device: innerWidth < 768 ? "mobile" : "desktop",
    dropped: 0,
    ended: false,
    stopped: null,
    accepted: 0,
    duplicates: 0,
    refused: {},
    queue: [],
  };
}

export class Tracker {
  #state: State;
  readonly #storage: Storage;
  readonly #sender: Sender;
  readonly #pageLoadId = crypto.randomUUID();
  #page: string | null = null;
  #firstPage = true;
  #navigationFrom = 0; // when the current move between pages began
  #visibleSince = performance.now();
  #lastY = 0;
  #scrollTimer: ReturnType<typeof setTimeout> | undefined;
  #errors = 0;
  #activeClick: Click | null = null; // only until this click has been fully handled
  #navigationClick: Click | null = null;
  #shown: Shown | null = null;
  #panel: Element | null = null;
  #openGoal = false; // the statement on show has not been seen yet
  readonly #compared = new Set<string>();
  #leftWith: Shown | null = null; // the choices on show when the statements last went away
  readonly #requests = new Map<number, Request>();
  #nextRequest = 1;

  /** Null if recording would not be safe. */
  static start(run: Run, storage: Storage, fetcher: typeof fetch): Tracker | null {
    try {
      const saved = loadState(storage, run.runId, run.sessionId);
      // Counting from 1 again would create false conflicts, so do not record at all.
      if (saved === "damaged") return null;
      const state = saved === "none" ? newState(run) : saved;
      saveState(storage, state);
      const tracker = new Tracker(run, state, storage, fetcher);
      if (state.queue.length > 0) void tracker.#sender.flush(); // left over from before a reload
      return tracker;
    } catch {
      return null; // no tab storage: a reload could not continue the numbering
    }
  }

  private constructor(run: Run, state: State, storage: Storage, fetcher: typeof fetch) {
    this.#state = state;
    this.#storage = storage;
    this.#sender = new Sender(
      () => this.#state,
      () => this.#save(),
      run.token,
      fetcher,
    );
  }

  report(): Report {
    const { ended, stopped, accepted, duplicates, refused, queue, dropped } = this.#state;
    return {
      recording: this.#recording(),
      ended,
      stopped,
      accepted,
      duplicates,
      refused: { ...refused },
      unconfirmed: queue.length,
      dropped,
    };
  }

  /** Something went wrong here. Saved, so a reload does not carry on with a wrong record. */
  fail(): void {
    this.#state.stopped ??= "tracker_fault";
    this.#save();
  }

  /** The planned end of a visit. A reload or a closed tab never comes here. */
  async finish(reason: "completed" | "left"): Promise<Report> {
    if (this.#recording() && this.#state.nextSequence > 1) {
      const page = this.#page ?? this.#state.lastPage;
      // A request the visitor did not wait for ends here, unanswered (status 0).
      for (const [id, request] of this.#requests) {
        this.#requests.delete(id);
        this.#endRequest(request, 0, page);
      }
      this.#record("session_end", { reason, dropped_count: this.#state.dropped }, null, page);
      this.#state.ended = true;
      this.#save();
    }
    if (this.#state.stopped === null) await this.#sender.flush(true);
    return this.report();
  }

  // --- What the site tells the tracker, after React has changed the page ---

  pageShown(pathname: string): void {
    const page = pageOf(pathname);
    if (page === this.#page) return;
    const from = this.#state.lastPage;
    const started = this.#firstPage ? 0 : this.#navigationFrom;
    const click = this.#navigationClick;
    this.#firstPage = false;
    this.#navigationClick = null;
    this.#page = page;
    if (page === null) return; // the API does not accept this address: record nothing here
    this.#state.lastPage = page;
    if (this.#state.nextSequence === 1) this.#record("session_start", { entry_page: page });
    afterPaint(() => {
      if (this.#page !== page) return; // replaced before anyone could see it
      this.#lastY = scrollY;
      this.#record("page_view", { from_page: from, load_ms: since(started) });
      if (page === "support" && from !== null && from !== "support") {
        this.#record("help_open", { source_page: from });
      }
      if (click !== null && NAVIGATION[click.element] === page) this.#respond(click, "navigation");
    });
  }

  /** The statement table was drawn. Null when it is gone. */
  statementShown(now: Shown | null, panel: Element | null): void {
    const before = this.#shown;
    this.#shown = now;
    this.#panel = panel;
    if (now === null || panel === null) {
      if (before !== null) this.#leftWith = before;
      this.#compared.clear();
      return;
    }
    if (before === null && this.#leftWith !== null) {
      const lost = this.#leftWith;
      this.#leftWith = null;
      const kept = changedChoices(now);
      const had = changedChoices(lost);
      if (kept < had) {
        this.#record("state_loss", { state_kind: "filters", before_count: had, after_count: kept });
      }
    }
    const tab = `fin.tab.${now.statement}`;
    const length = `fin.period.${now.period}`;
    const tabChanged = before !== null && before.statement !== now.statement;
    const lengthChanged = before !== null && before.period !== now.period;
    const click = this.#activeClick;
    const caused =
      (tabChanged && click?.element === tab) || (lengthChanged && click?.element === length);
    if (before === null || tabChanged) this.#openGoal = true;
    if (tabChanged) {
      this.#record("tab_change", { from_tab: before.statement, to_tab: now.statement }, tab);
    }
    if (lengthChanged) {
      this.#record("filter_change", { filter_id: "period", active_count: 1 }, length);
    }
    const seen = () => {
      const visible =
        this.#shown === now &&
        panel.isConnected &&
        panel.checkVisibility() &&
        document.visibilityState === "visible";
      if (!visible) return;
      if (caused && click !== null) this.#respond(click, "content_change");
      if (lengthChanged) this.#record("goal_visible", { goal_type: "period_changed" }, length);
      this.checkGoals();
    };
    // A new page reports itself first; its table follows one drawing later.
    if (before === null) afterPaint(() => afterPaint(seen));
    else afterPaint(seen);
  }

  // --- Requests, search, downloads and covered controls (demo V2) ---

  /** Returns a number that requestEnded takes back. */
  requestStarted(route: Route): number {
    const id = this.#nextRequest;
    this.#nextRequest += 1;
    this.#requests.set(id, { route, at: performance.now() });
    return id;
  }

  requestEnded(id: number, status: number): void {
    const request = this.#requests.get(id);
    if (request === undefined) return;
    this.#requests.delete(id);
    this.#endRequest(request, status);
  }

  #endRequest(request: Request, status: number, page: string | null = this.#page): void {
    this.#record(
      "request_end",
      { route_id: request.route, status: within(Math.round(status), 0, 599), duration_ms: since(request.at) },
      null,
      page,
    );
  }

  /** The search code and length only: the typed words never reach the tracker. */
  searched(token: string, length: number, results: number, latencyMs: number): void {
    const click = this.#activeClick?.element === SEARCH_BUTTON ? this.#activeClick : null;
    this.#record("search_submit", { query_token: token, query_length: within(length, 0, 200) }, SEARCH_BUTTON);
    this.#record("search_result", { result_count: results, latency_ms: round(latencyMs) });
    if (click !== null) afterPaint(() => this.#respond(click, "content_change"));
  }

  resultOpened(rank: number, companyId: string): void {
    this.#record("result_open", { rank, company_id: companyId }, "home.search.result");
  }

  downloadStarted(): void {
    this.#record("download_attempt", { file_kind: "csv" }, "fin.download");
  }

  downloadEnded(ok: boolean): void {
    this.#record(
      "download_result",
      { result: ok ? "success" : "failure", error_code: ok ? null : "request_failed" },
      "fin.download",
    );
  }

  /** One control lies under another element. Ratio: the share of its area that is covered. */
  covered(coverId: string, targetId: string, ratio: number): void {
    this.#record("viewport_cover", {
      cover_id: coverId,
      target_id: targetId,
      cover_ratio: within(Math.round(ratio * 1000) / 1000, 0, 1),
    });
  }

  // --- What the browser tells the tracker ---

  clicked(event: MouseEvent): void {
    this.#activeClick = null;
    this.#navigationClick = null; // any newer click replaces an older one
    if (!event.isTrusted || !(event.target instanceof Element)) return;
    const at = performance.now();
    this.#navigationFrom = at;
    const target = event.target.closest("[data-track-id]");
    const element = target?.getAttribute("data-track-id");
    if (!target || !element || !isElement(element)) return;
    const eventId = this.#record(
      "click",
      {
        x: round(event.clientX),
        y: round(event.clientY),
        target_kind: kindOf(target),
        enabled: !target.matches(":disabled, [aria-disabled='true']"),
      },
      element,
    );
    if (eventId === null) return;
    const click = { eventId, element, at };
    if (element in NAVIGATION) this.#navigationClick = click;
    this.#activeClick = click;
    setTimeout(() => {
      if (this.#activeClick === click) this.#activeClick = null;
    }, 0);
  }

  historyMoved(): void {
    this.#navigationFrom = performance.now();
    this.#navigationClick = null; // Back or Forward caused this, not a click
  }

  scrolled(): void {
    if (this.#scrollTimer !== undefined) return;
    this.#scrollTimer = setTimeout(() => {
      this.#scrollTimer = undefined;
      const from = this.#lastY;
      this.#lastY = scrollY;
      if (from !== scrollY) {
        this.#record("scroll_sample", { from_y: round(from), to_y: round(scrollY) });
      }
      this.checkGoals(); // figures may have come into view
    }, SCROLL_MS);
  }

  layoutShifted(score: number, node: Node | null | undefined): void {
    const near = node instanceof Element ? node.closest("[data-track-id]") : null;
    const element = near?.getAttribute("data-track-id") ?? "";
    this.#record("layout_shift", {
      score: within(Math.round(score * 10_000) / 10_000, 0, 1000),
      nearby_element: isElement(element) ? element : null,
    });
  }

  /** The message and stack are never read: they could hold private text. */
  scriptFailed(): void {
    this.#errors += 1;
    if (this.#errors > MAX_ERRORS) return; // a loop must not fill the queue
    this.#record("client_error", { error_code: "script_error", component: "app" });
  }

  hidden(): void {
    this.#record("page_hidden", { visible_ms: since(this.#visibleSince) });
    this.#sender.exit();
  }

  visible(): void {
    this.#visibleSince = performance.now();
    this.checkGoals(); // figures drawn while the tab was hidden are seen only now
  }

  leaving(): void {
    this.#sender.exit();
  }

  /** Back from the browser's page cache: another page may have moved the numbers on. */
  restored(): void {
    this.#sender.reset();
    const saved = loadState(this.#storage, this.#state.runId, this.#state.sessionId);
    if (typeof saved === "object") this.#state = saved;
    else this.#state.stopped = "state_lost";
    if (this.#state.queue.length > 0) void this.#sender.flush();
  }

  // --- Recording ---

  #recording(): boolean {
    return !this.#state.ended && this.#state.stopped === null;
  }

  #respond(click: Click, kind: "navigation" | "content_change"): void {
    this.#record(
      "ui_response",
      { cause_event_id: click.eventId, response_kind: kind, delay_ms: since(click.at) },
      click.element,
    );
  }

  /** Goals are reached only by figures that are really on screen. */
  checkGoals(): void {
    const panel = this.#panel;
    if (this.#shown === null || !panel?.isConnected || document.visibilityState !== "visible") return;
    const { statement } = this.#shown;
    const tab = `fin.tab.${statement}`;
    const periods = mostPeriodsInOneRow(panel);
    if (periods >= 1 && this.#openGoal) {
      this.#openGoal = false;
      this.#record("goal_visible", { goal_type: "statement_opened" }, tab);
    }
    if (periods >= 2 && !this.#compared.has(statement)) {
      this.#compared.add(statement); // once per statement, until the visitor leaves the page
      this.#record("goal_visible", { goal_type: "periods_compared" }, tab);
    }
  }

  /** Returns the event's ID, or null if it was not recorded. */
  #record(
    type: EventType,
    properties: Properties,
    element: string | null = null,
    page: string | null = this.#page,
  ): string | null {
    if (!this.#recording() || page === null) return null;
    const state = this.#state;
    const eventId = crypto.randomUUID();
    const text = JSON.stringify({
      event_id: eventId,
      schema_version: SCHEMA_VERSION,
      data_class: "simulated",
      source: SOURCE,
      run_id: state.runId,
      session_id: state.sessionId,
      sequence_number: state.nextSequence,
      event_type: type,
      mono_ms: round(within(clock() - state.startedAt, 0, 86_400_000)),
      occurred_at: new Date().toISOString(),
      page_path: `/${page}`,
      page_load_id: this.#pageLoadId,
      element_id: element,
      device: state.device,
      viewport: {
        width: within(Math.round(innerWidth), 1, 20_000),
        height: within(Math.round(innerHeight), 1, 20_000),
      },
      event_properties: properties,
    });
    const approved =
      isPage(page) &&
      (element === null || isElement(element)) &&
      isApproved(type, properties) &&
      text.length <= LIMITS.eventBytes;
    const room = LIMITS.queue + (type === "session_end" ? 1 : 0);
    const kept = approved && state.queue.length < room;
    // A lost event still uses a number, so the server can see the gap.
    state.nextSequence += 1;
    if (kept) state.queue.push(text);
    else state.dropped += 1;
    this.#save();
    if (kept) this.#sender.added();
    return kept ? eventId : null;
  }

  #save(): void {
    try {
      saveState(this.#storage, this.#state);
    } catch {
      this.#state.stopped = "storage_failed"; // a reload could no longer continue safely
    }
  }
}

function kindOf(target: Element): "link" | "tab" | "button" | "other" {
  if (target.getAttribute("role") === "tab") return "tab";
  if (target.tagName === "A") return "link";
  return target.tagName === "BUTTON" ? "button" : "other";
}

/** How many different periods have a fully visible figure in the same row. */
function mostPeriodsInOneRow(panel: Element): number {
  let most = 0;
  for (const row of panel.querySelectorAll("tr")) {
    const periods = new Set<string>();
    for (const cell of row.querySelectorAll("td[data-period]")) {
      if (isOnScreen(cell)) periods.add(cell.getAttribute("data-period") ?? "");
    }
    most = Math.max(most, periods.size);
  }
  return most;
}

/** Looks at both ends of the cell, so scrolled-away and covered cells do not count. */
function isOnScreen(cell: Element): boolean {
  const { left, right, top, bottom } = cell.getBoundingClientRect();
  const middle = (top + bottom) / 2;
  return [left + 2, right - 2].every((x) => {
    const found = document.elementFromPoint(x, middle);
    return found !== null && cell.contains(found);
  });
}
