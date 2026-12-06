/** Receives the run from the test browser once, then removes it from the page. */

export interface Run {
  runId: string;
  sessionId: string;
  token: string;
  ready?: (control: unknown) => void;
}

const NAME = "__veridaneRun";
const RUN_ID = /^RUN-[A-Z0-9-]{1,40}$/;
const SESSION_ID = /^SES-[A-Z0-9]{6,32}$/;
const TOKEN = /^eiq_rt_[A-Za-z0-9_-]{43}$/;

const matches = (value: unknown, pattern: RegExp): value is string =>
  typeof value === "string" && pattern.test(value);

/** Null means "do not track": nothing was given, or it is not usable. */
export function takeRun(page: Record<string, unknown>): Run | null {
  const given = page[NAME];
  if (typeof given !== "object" || given === null) return null;
  const fields = given as Record<string, unknown>;
  const { run_id, session_id, run_token, ready } = fields;
  try {
    delete fields["run_token"];
    delete page[NAME];
  } catch {
    return null; // it could not be removed, so do not use it
  }
  if (NAME in page || "run_token" in fields) return null;
  if (!matches(run_id, RUN_ID) || !matches(session_id, SESSION_ID)) return null;
  if (!matches(run_token, TOKEN)) return null;
  const run: Run = { runId: run_id, sessionId: session_id, token: run_token };
  if (typeof ready === "function") run.ready = ready as (control: unknown) => void;
  return run;
}
