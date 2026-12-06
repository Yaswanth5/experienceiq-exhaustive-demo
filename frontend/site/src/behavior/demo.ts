/** The demo V2 switch: which release the site behaves as, and which test stressors are on.
 *
 * Like the first-click switch, it is off unless an automated browser sets it before the page
 * starts. There is no address, saved setting, build setting, or button for it, and it knows
 * nothing about the tracker. Ordinary visitors always get DEFAULT_DEMO.
 *
 * Stressors are causes a test applies (a planted problem). Improvements are fixes that a person
 * approved after review; each one is off unless the test switch lists it.
 */

export const STRESSORS = ["mobile_notice"] as const;
export const IMPROVEMENTS = ["loading_feedback", "keep_selection", "name_search", "notice_in_flow"] as const;

export type Stressor = (typeof STRESSORS)[number];
export type Improvement = (typeof IMPROVEMENTS)[number];

export interface Demo {
  readonly release: "1.0" | "1.1";
  readonly stressors: ReadonlySet<Stressor>;
  readonly improvements: ReadonlySet<Improvement>;
}

const NAME = "__veridaneDemo";

/** What every ordinary visitor gets: release 1.0 code, no stressors, no improvements. */
export const DEFAULT_DEMO: Demo = Object.freeze({
  release: "1.0",
  stressors: new Set<Stressor>(),
  improvements: new Set<Improvement>(),
});

function listOf<T extends string>(value: unknown, allowed: readonly T[]): Set<T> | null {
  if (!Array.isArray(value) || value.length > allowed.length) return null;
  const found = new Set<T>();
  for (const item of value) {
    if (typeof item !== "string" || !(allowed as readonly string[]).includes(item)) return null;
    found.add(item as T);
  }
  return found.size === value.length ? found : null;
}

/** Exactly {version: 2, release, stressors, improvements} in an automated browser, or the default. */
export function takeDemo(page: Record<string, unknown>, automated: boolean): Demo {
  const given = page[NAME];
  if (given === undefined) return DEFAULT_DEMO;
  try {
    delete page[NAME];
  } catch {
    return DEFAULT_DEMO;
  }
  if (NAME in page || !automated || typeof given !== "object" || given === null) return DEFAULT_DEMO;
  const { version, release, stressors, improvements, ...others } = given as Record<string, unknown>;
  if (version !== 2 || Object.keys(others).length > 0) return DEFAULT_DEMO;
  if (release !== "1.0" && release !== "1.1") return DEFAULT_DEMO;
  const on = listOf(stressors, STRESSORS);
  const fixed = listOf(improvements, IMPROVEMENTS);
  if (on === null || fixed === null) return DEFAULT_DEMO;
  if (release === "1.0" && fixed.size > 0) return DEFAULT_DEMO; // release 1.0 has no fixes
  return Object.freeze({ release, stressors: on, improvements: fixed });
}

let current: Demo = DEFAULT_DEMO;

/** Call once per page load, before React starts. */
export function startDemo(): void {
  current = takeDemo(window as unknown as Record<string, unknown>, navigator.webdriver === true);
}

export const demo = (): Demo => current;
export const stressed = (name: Stressor): boolean => current.stressors.has(name);
export const improved = (name: Improvement): boolean => current.improvements.has(name);

/** For tests only. */
export function setDemoForTest(value: Demo): void {
  current = value;
}
