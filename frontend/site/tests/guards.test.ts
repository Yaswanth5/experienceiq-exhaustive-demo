import { cpSync, existsSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { afterAll, beforeEach, describe, expect, test } from "vitest";

import { checkEnvironment, findLeaks, PUBLIC_VARIABLES } from "../build/guards";
import config from "../vite.config";

const SITE = resolve(import.meta.dirname, "..");
const CANARY = "canary-value-7731";
// Inside the project so node_modules is found; removed afterwards and ignored by Git.
const work = mkdtempSync(join(SITE, "node_modules", ".guard-"));
const COPIED = ["build", "index.html", "package.json", "public", "src", "tsconfig.json", "vite.config.ts"];

afterAll(() => rmSync(work, { recursive: true, force: true }));

function build(changes: Record<string, string>, environment: Record<string, string> = {}) {
  const site = mkdtempSync(join(work, "site-"));
  for (const name of COPIED) cpSync(join(SITE, name), join(site, name), { recursive: true });
  for (const [name, text] of Object.entries(changes)) {
    const file = join(site, name);
    const before = existsSync(file) && name.startsWith("src/") ? readFileSync(file, "utf8") : "";
    writeFileSync(file, before + text);
  }
  const vite = join(SITE, "node_modules", "vite", "bin", "vite.js");
  // Not inherited: Vitest sets NODE_ENV and variables that belong to the tests.
  const env = { PATH: process.env.PATH, SystemRoot: process.env.SystemRoot, TEMP: tmpdir(), ...environment };
  const run = spawnSync(process.execPath, [vite, "build"], { cwd: site, env: env as NodeJS.ProcessEnv, encoding: "utf8" });
  const dist = join(site, "dist");
  const files = existsSync(dist)
    ? readdirSync(dist, { recursive: true, withFileTypes: true }).filter((f) => f.isFile())
    : [];
  const output = files.map((f) => readFileSync(join(f.parentPath, f.name), "utf8")).join("\n");
  return { ok: run.status === 0, output, message: run.stdout + run.stderr };
}

describe("settings", () => {
  test("no public variable is approved, and VITE_ is not a public prefix", () => {
    expect(PUBLIC_VARIABLES).toEqual([]);
    expect(config.envPrefix).toBe("VERIDANE_PUBLIC_");
    expect(config.envDir).toBe(false);
  });

  test("only listed names pass", () => {
    expect(() => checkEnvironment(["MODE", "DEV"])).not.toThrow();
    expect(() => checkEnvironment(["VERIDANE_PUBLIC_A"])).toThrow("VERIDANE_PUBLIC_A");
    expect(() => checkEnvironment(["VERIDANE_PUBLIC_A"], ["VERIDANE_PUBLIC_A"])).not.toThrow();
  });

  test.each(["VERIDANE_PUBLIC_RUN_TOKEN", "VERIDANE_PUBLIC_API_KEY", "VITE_MODE", "PATH"])(
    "%s can never be listed",
    (name) => expect(() => checkEnvironment([], [name])).toThrow("not allowed"),
  );
});

describe("finding leaks", () => {
  test.each(["EIQ_DATABASE_PATH", "ANTHROPIC_API_KEY", "VITE_X", "MY_SECRET", "DB_PASSWORD", "RUN_TOKEN"])(
    "the name and value of %s are found, and the value is not repeated",
    (name) => {
      expect(findLeaks(name, { [name]: CANARY })).toEqual([`the name ${name}`]);
      const found = findLeaks(`x="${CANARY}"`, { [name]: CANARY });
      expect(found).toEqual([`the value of ${name}`]);
      expect(found.join()).not.toContain(CANARY);
    },
  );

  test("values written with escapes are found", () => {
    const value = 'C:\\private\\"file"';
    expect(findLeaks(JSON.stringify(value), { EIQ_DATABASE_PATH: value })).toHaveLength(1);
  });

  test("token shapes are found without knowing the value", () => {
    expect(findLeaks(`eiq_rt_${"A".repeat(43)}`, {})).toHaveLength(1);
    expect(findLeaks(`sk-ant-${"A".repeat(20)}`, {})).toHaveLength(1);
  });

  test("ordinary text passes", () => {
    expect(findLeaks("Veridane Markets", { EIQ_LOG_LEVEL: "INFO", PATH: "Veridane" })).toEqual([]);
  });
});

describe("real builds", { timeout: 60_000 }, () => {
  let shown = "";
  beforeEach(() => {
    shown = "\nconsole.log(import.meta.env);\n";
  });

  test("a clean build passes", () => {
    const { ok, output, message } = build({});
    expect(message).not.toContain("Build stopped");
    expect(ok).toBe(true);
    expect(output).toContain("Veridane Markets");
  });

  test("secrets in the terminal and in .env files stay out, names and values", () => {
    const names = ["VITE_RUN_TOKEN", "VITE_PLAIN", "EIQ_RUN_TOKEN", "ANTHROPIC_API_KEY"];
    const environment = Object.fromEntries(names.map((name) => [name, CANARY]));
    const { ok, output } = build(
      { ".env": "VITE_FILE_TOKEN=file-canary-99\n", "src/main.tsx": shown },
      environment,
    );
    expect(ok).toBe(true);
    for (const text of [...names, CANARY, "VITE_FILE_TOKEN", "file-canary-99"]) {
      expect(output).not.toContain(text);
    }
  });

  test("a public name that is not listed stops the build", () => {
    const { ok, output, message } = build({}, { VERIDANE_PUBLIC_RUN_TOKEN: CANARY });
    expect([ok, output]).toEqual([false, ""]);
    expect(message).toContain("Not on the public variable list");
    expect(message).not.toContain(CANARY);
  });

  test.each(["src/main.tsx", "public/notes.txt"])("a secret pasted into %s stops the build", (file) => {
    const { ok, output, message } = build({ [file]: `\nconsole.log("${CANARY}");\n` }, { EIQ_RUN_TOKEN: CANARY });
    expect(ok).toBe(false);
    expect(output).not.toContain(CANARY); // stopped before that file was written
    expect(message).toContain("Build stopped");
    expect(message).not.toContain(CANARY);
  });

  test("a pasted run token stops the build", () => {
    const { ok, output } = build({ "src/main.tsx": `\nconsole.log("eiq_rt_${"A".repeat(43)}");\n` });
    expect(ok).toBe(false);
    expect(output).not.toContain("eiq_rt_");
  });

  test("a secret read by the code is empty in the build, and its name is removed", () => {
    const { ok, output } = build(
      { "src/main.tsx": "\nconsole.log((import.meta.env as any).EIQ_RUN_TOKEN);\n" },
      { EIQ_RUN_TOKEN: CANARY },
    );
    expect(ok).toBe(true);
    expect(output).not.toContain("EIQ_RUN_TOKEN");
    expect(output).not.toContain(CANARY);
  });

  test("a sensitive name written as text stops the build", () => {
    const { ok, output, message } = build(
      { "src/main.tsx": '\nconsole.log("EIQ_RUN_TOKEN");\n' },
      { EIQ_RUN_TOKEN: CANARY },
    );
    expect(ok).toBe(false);
    expect(message).toContain("Build stopped");
    expect(output).not.toContain("EIQ_RUN_TOKEN");
  });
});
