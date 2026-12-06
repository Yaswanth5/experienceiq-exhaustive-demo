import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";
import type { Plugin } from "vite";

/** Public build settings the site may use. Add a full name here on purpose; none are needed. */
export const PUBLIC_VARIABLES: readonly string[] = [];

/** Only names that start like this can reach the site at all. VITE_ names cannot. */
export const PUBLIC_PREFIX = "VERIDANE_PUBLIC_";

const BUILT_IN = ["BASE_URL", "DEV", "MODE", "PROD", "SSR"];
const SENSITIVE_NAME = /TOKEN|SECRET|PASSW|CREDENTIAL|API_?KEY|PRIVATE|^EIQ_|^ANTHROPIC_|^VITE_/i;
const SENSITIVE_TEXT = [/eiq_rt_[\w-]{20,}/, /sk-ant-[\w-]{8,}/, /-----BEGIN [A-Z ]*PRIVATE KEY/];
const SHORTEST_SECRET = 8; // shorter values, such as "true", would match by chance

/** Stop if any variable that is not on the list could reach the site. */
export function checkEnvironment(
  names: readonly string[],
  allowed: readonly string[] = PUBLIC_VARIABLES,
): void {
  for (const name of allowed) {
    if (!name.startsWith(PUBLIC_PREFIX) || SENSITIVE_NAME.test(name)) {
      throw new Error("The public variable list contains a name that is not allowed.");
    }
  }
  const extra = names.filter((name) => !BUILT_IN.includes(name) && !allowed.includes(name));
  if (extra.length > 0) {
    throw new Error(`Not on the public variable list: ${extra.join(", ")}`);
  }
}

/** Describe what is wrong without repeating any secret value. */
export function findLeaks(text: string, environment: NodeJS.ProcessEnv): string[] {
  const leaks = SENSITIVE_TEXT.filter((pattern) => pattern.test(text)).map(
    () => "text that looks like a token or key",
  );
  for (const [name, value] of Object.entries(environment)) {
    if (!SENSITIVE_NAME.test(name)) continue;
    if (text.includes(name)) leaks.push(`the name ${name}`);
    if (!value || value.length < SHORTEST_SECRET) continue;
    const escaped = JSON.stringify(value).slice(1, -1); // how code files write it
    if (text.includes(value) || text.includes(escaped)) {
      leaks.push(`the value of ${name}`);
    }
  }
  return leaks;
}

function checkText(fileName: string, text: string, environment: NodeJS.ProcessEnv): void {
  const leaks = findLeaks(text, environment);
  if (leaks.length > 0) {
    throw new Error(`Build stopped. ${fileName} contains ${leaks.join(" and ")}.`);
  }
}

export function checkFolder(folder: string, environment: NodeJS.ProcessEnv): void {
  for (const entry of readdirSync(folder, { recursive: true, withFileTypes: true })) {
    if (!entry.isFile()) continue;
    checkText(entry.name, readFileSync(join(entry.parentPath, entry.name), "utf8"), environment);
  }
}

/** Checks settings before any start, and everything in a build before it is written. */
export function secretGuard(): Plugin {
  let folder = "";
  let publicFolder = "";
  return {
    name: "veridane-secret-guard",
    enforce: "post",
    configResolved(config) {
      checkEnvironment(Object.keys(config.env));
      if (config.command === "build") {
        if (Object.keys(config.define ?? {}).length > 0) {
          throw new Error("Build-time replacements (define) are not allowed.");
        }
        folder = resolve(config.root, config.build.outDir);
        publicFolder = config.publicDir;
      }
    },
    buildStart() {
      if (publicFolder && existsSync(publicFolder)) checkFolder(publicFolder, process.env);
    },
    generateBundle: {
      order: "post",
      handler(_options, bundle) {
        for (const file of Object.values(bundle)) {
          const content = file.type === "chunk" ? file.code : file.source;
          const text = typeof content === "string" ? content : Buffer.from(content).toString("utf8");
          checkText(file.fileName, text, process.env);
        }
      },
    },
    closeBundle: {
      order: "post",
      handler() {
        if (folder && existsSync(folder)) checkFolder(folder, process.env); // a second look
      },
    },
  };
}
