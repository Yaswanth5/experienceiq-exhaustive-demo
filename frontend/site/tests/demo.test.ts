import { readFileSync } from "node:fs";

import { describe, expect, test } from "vitest";

import { DEFAULT_DEMO, takeDemo } from "../src/behavior/demo";
import { toCsv } from "../src/data/exportCsv";
import { FINANCIALS } from "../src/data/financials";
import { matches, phraseCode } from "../src/data/phrases";

const read = (path: string) => readFileSync(new URL(path, import.meta.url), "utf8");
const good = { version: 2, release: "1.1", stressors: ["mobile_notice"], improvements: ["keep_selection"] };

describe("the demo switch", () => {
  test("an automated browser with an exact switch gets it, once", () => {
    const page: Record<string, unknown> = { __veridaneDemo: { ...good } };
    const demo = takeDemo(page, true);
    expect(demo.release).toBe("1.1");
    expect([...demo.stressors]).toEqual(["mobile_notice"]);
    expect([...demo.improvements]).toEqual(["keep_selection"]);
    expect("__veridaneDemo" in page).toBe(false);
    expect(takeDemo(page, true)).toBe(DEFAULT_DEMO);
  });

  test("an ordinary visitor always gets release 1.0 with nothing switched on", () => {
    expect(takeDemo({ __veridaneDemo: { ...good } }, false)).toBe(DEFAULT_DEMO);
    expect(takeDemo({}, true)).toBe(DEFAULT_DEMO);
    expect(DEFAULT_DEMO.release).toBe("1.0");
    expect(DEFAULT_DEMO.stressors.size + DEFAULT_DEMO.improvements.size).toBe(0);
  });

  test.each([
    { ...good, version: 1 },
    { ...good, release: "2.0" },
    { ...good, stressors: ["unknown"] },
    { ...good, stressors: ["mobile_notice", "mobile_notice"] },
    { ...good, improvements: "keep_selection" },
    { ...good, extra: true },
    { ...good, release: "1.0" }, // release 1.0 has no fixes
    null,
    "release 1.1",
  ])("%o is refused", (given) => {
    expect(takeDemo({ __veridaneDemo: given }, true)).toBe(DEFAULT_DEMO);
  });
});

describe("search", () => {
  test("release 1.0 finds the exact ticker only", () => {
    for (const typed of ["ZVQ7", " zvq7 ", "zVq7"]) expect(matches(typed, false)).toBe(true);
    for (const typed of ["Zorvalune Works", "zorvalune", "zvq", "", "zv"]) expect(matches(typed, false)).toBe(false);
  });

  test("the name-search fix also finds the name and its start", () => {
    for (const typed of ["Zorvalune Works", "zorvalune", "Zorvalune Works Ltd", "zor", "zvq", "ZVQ7"]) {
      expect(matches(typed, true)).toBe(true);
    }
    for (const typed of ["", "zv", "works", "harbour"]) expect(matches(typed, true)).toBe(false);
  });

  test("only fixed codes leave the page, never the words", () => {
    expect(phraseCode("Zorvalune Works")).toBe("q_002");
    expect(phraseCode("  ZVQ7 ")).toBe("q_001");
    expect(phraseCode("my private words")).toBe("unlisted");
  });
});

describe("served data", () => {
  test("the fetched statements are the same as the built-in ones", () => {
    expect(JSON.parse(read("../public/data/zvq7.json"))).toEqual(FINANCIALS);
  });

  test("the CSV export matches the statements", () => {
    expect(read("../public/data/zvq7-statements.csv")).toBe(toCsv(FINANCIALS));
  });
});

describe("release 1.1 name search (approved change T3) against the fictional catalogue", () => {
  const finds = (typed: string) => matches(typed, true);
  test("finds the company by name, variants and the start of the name or ticker", () => {
    for (const q of ["ZVQ7", "zvq", "Zorvalune", "zorvalune works", "Zorvalune Works Ltd", "Zorvalune Works Limited",
                     "Zorvalune Works Ltd.", "  ZORVALUNE  ", "zorv", "zor"]) expect(finds(q), q).toBe(true);
  });
  test("does not match unrelated, too short or mid-name queries", () => {
    for (const q of ["", "z", "zo", "works", "works ltd", "ltd", "veridane", "zorb", "zvq8", "zorvalune industries",
                     "apple", "zvq7 zorvalune", "valune"]) expect(finds(q), q).toBe(false);
  });
  test("leaves release 1.0 on the exact ticker only", () => {
    expect(matches("zvq7", false)).toBe(true);
    for (const q of ["Zorvalune", "zvq", "Zorvalune Works Ltd."]) expect(matches(q, false), q).toBe(false);
  });
});
