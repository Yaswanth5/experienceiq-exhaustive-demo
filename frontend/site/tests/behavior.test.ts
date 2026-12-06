import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";

import { takeSwitch } from "../src/behavior/firstTabClick";

const GOOD = { version: 1, first_tab_click: "ignore" };

describe("turning the switch on", () => {
  test("the exact request works in an automated browser, and is removed", () => {
    const page: Record<string, unknown> = { __veridaneBehavior: { ...GOOD } };
    expect(takeSwitch(page, true)).toBe(true);
    expect(page).toEqual({});
    expect(takeSwitch(page, true)).toBe(false);
  });

  test("the same request does nothing in an ordinary browser", () => {
    const page: Record<string, unknown> = { __veridaneBehavior: { ...GOOD } };
    expect(takeSwitch(page, false)).toBe(false);
    expect(page).toEqual({});
  });

  test.each([
    true,
    "ignore",
    1,
    null,
    [],
    {},
    { first_tab_click: "ignore" },
    { version: 1 },
    { version: 2, first_tab_click: "ignore" },
    { version: "1", first_tab_click: "ignore" },
    { version: 1, first_tab_click: true },
    { version: 1, first_tab_click: "IGNORE" },
    { ...GOOD, extra: 1 },
  ])("%o leaves it off", (given) => {
    expect(takeSwitch({ __veridaneBehavior: given }, true)).toBe(false);
  });

  test("a request that cannot be removed leaves it off", () => {
    const page = Object.defineProperty({}, "__veridaneBehavior", { value: { ...GOOD } });
    expect(takeSwitch(page, true)).toBe(false);
  });
});

describe("which click is ignored", () => {
  async function load(on: boolean, webdriver: unknown = true) {
    vi.resetModules();
    vi.stubGlobal("window", on ? { __veridaneBehavior: { ...GOOD } } : {});
    vi.stubGlobal("navigator", { webdriver });
    return import("../src/behavior/firstTabClick");
  }

  beforeEach(() => void vi.useFakeTimers());
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  test("off: never", async () => {
    const { ignoresTabClick, startSwitch } = await load(false);
    expect(ignoresTabClick(true, true)).toBe(false); // even before it is started
    startSwitch();
    for (let n = 0; n < 5; n += 1) expect(ignoresTabClick(true, true)).toBe(false);
  });

  test.each([false, null, "true", 1])("webdriver %o: never", async (webdriver) => {
    const { ignoresTabClick, startSwitch } = await load(true, webdriver);
    startSwitch();
    expect(ignoresTabClick(true, true)).toBe(false);
  });

  test("on: exactly the first one, whatever the time or number of clicks", async () => {
    for (const ms of [0, 1, 60_000, 86_400_000]) {
      const { ignoresTabClick, startSwitch } = await load(true);
      startSwitch();
      await vi.advanceTimersByTimeAsync(ms);
      expect(ignoresTabClick(true, true)).toBe(true);
      for (let n = 0; n < 5; n += 1) expect(ignoresTabClick(true, true)).toBe(false);
    }
  });

  test("a click on the chosen tab, or by a script, does not use it up", async () => {
    const { ignoresTabClick, startSwitch } = await load(true);
    startSwitch();
    expect(ignoresTabClick(false, true)).toBe(false);
    expect(ignoresTabClick(true, false)).toBe(false);
    expect(ignoresTabClick(true, true)).toBe(true);
  });

  test("starting again without a new request turns it off", async () => {
    const { ignoresTabClick, startSwitch } = await load(true);
    startSwitch();
    startSwitch();
    expect(ignoresTabClick(true, true)).toBe(false);
  });
});
