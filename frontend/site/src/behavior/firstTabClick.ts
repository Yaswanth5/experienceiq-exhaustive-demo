/** A test switch: the first click that would change the statement does nothing.
 *
 * It is off unless an automated browser asks for it before the page starts. There is no
 * address, saved setting, build setting, or button for it. It knows nothing about the tracker.
 */

const NAME = "__veridaneBehavior";

let waiting = false;

/** True only for exactly {version: 1, first_tab_click: "ignore"} in an automated browser. */
export function takeSwitch(page: Record<string, unknown>, automated: boolean): boolean {
  const given = page[NAME];
  if (given === undefined) return false;
  try {
    delete page[NAME];
  } catch {
    return false;
  }
  if (NAME in page || !automated || typeof given !== "object" || given === null) return false;
  const { version, first_tab_click, ...others } = given as Record<string, unknown>;
  return version === 1 && first_tab_click === "ignore" && Object.keys(others).length === 0;
}

/** Call once per page load. Moving between pages does not set it again; a reload does. */
export function startSwitch(): void {
  // Browsers set webdriver only while a program controls them.
  waiting = takeSwitch(window as unknown as Record<string, unknown>, navigator.webdriver === true);
}

/** True at most once per page load. No timing or chance is involved. */
export function ignoresTabClick(wouldChange: boolean, byVisitor: boolean): boolean {
  if (!waiting || !wouldChange || !byVisitor) return false;
  waiting = false;
  return true;
}
