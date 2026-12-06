/** The site's only door to the tracker. Without a valid run, every call does nothing. */
import { takeRun } from "./handoff";
import { type Control, type Route, type Shown, Tracker } from "./tracker";

let tracker: Tracker | null = null;

interface LayoutShift extends PerformanceEntry {
  value: number;
  hadRecentInput: boolean;
  sources?: { node?: Node | null }[];
}

/** A fault in the tracker must never break the site. */
function safely(action: () => void): void {
  try {
    action();
  } catch {
    tracker?.fail(); // stop recording rather than record something wrong
    tracker = null;
  }
}

export function startTracker(): void {
  safely(() => {
    const run = takeRun(window as unknown as Record<string, unknown>);
    if (run === null) return;
    tracker = Tracker.start(run, sessionStorage, fetch.bind(window));
    if (tracker === null) return;
    const started = tracker;
    listen();
    const control: Control = {
      report: () => started.report(),
      finish: (reason) => started.finish(reason),
    };
    run.ready?.(Object.freeze(control));
  });
}

export function pageShown(pathname: string): void {
  safely(() => tracker?.pageShown(pathname));
}

export function statementShown(now: Shown | null, panel: Element | null): void {
  safely(() => tracker?.statementShown(now, panel));
}

/** Returns a number for requestEnded, or 0 when nothing is recorded. */
export function requestStarted(route: Route): number {
  let id = 0;
  safely(() => {
    id = tracker?.requestStarted(route) ?? 0;
  });
  return id;
}

export function requestEnded(id: number, status: number): void {
  if (id !== 0) safely(() => tracker?.requestEnded(id, status));
}

export function searched(token: string, length: number, results: number, latencyMs: number): void {
  safely(() => tracker?.searched(token, length, results, latencyMs));
}

export function resultOpened(rank: number, companyId: string): void {
  safely(() => tracker?.resultOpened(rank, companyId));
}

export function downloadStarted(): void {
  safely(() => tracker?.downloadStarted());
}

export function downloadEnded(ok: boolean): void {
  safely(() => tracker?.downloadEnded(ok));
}

export function covered(coverId: string, targetId: string, ratio: number): void {
  safely(() => tracker?.covered(coverId, targetId, ratio));
}

function listen(): void {
  const on = (target: EventTarget, name: string, action: (event: Event) => void, capture = false) =>
    target.addEventListener(name, (event) => safely(() => action(event)), {
      capture,
      passive: true,
    });
  on(document, "click", (event) => tracker?.clicked(event as MouseEvent), true);
  on(window, "popstate", () => tracker?.historyMoved());
  on(window, "scroll", () => tracker?.scrolled(), true); // also inside the table's own box
  on(window, "resize", () => tracker?.checkGoals());
  on(window, "error", () => tracker?.scriptFailed());
  on(window, "unhandledrejection", () => tracker?.scriptFailed());
  on(document, "visibilitychange", () => {
    if (document.visibilityState === "hidden") tracker?.hidden();
    else tracker?.visible();
  });
  on(window, "pagehide", () => tracker?.leaving());
  on(window, "pageshow", (event) => {
    if ((event as PageTransitionEvent).persisted) tracker?.restored();
  });
  new PerformanceObserver((list) => {
    for (const entry of list.getEntries() as LayoutShift[]) {
      if (entry.hadRecentInput) continue;
      safely(() => tracker?.layoutShifted(entry.value, entry.sources?.[0]?.node));
    }
  }).observe({ type: "layout-shift" });
}
