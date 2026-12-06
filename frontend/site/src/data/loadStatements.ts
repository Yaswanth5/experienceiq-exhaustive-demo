import { requestEnded, requestStarted } from "../tracker";
import type { Financials } from "./financials";

export const STATEMENTS_URL = "/data/zvq7.json";
export const EXPORT_URL = "/data/zvq7-statements.csv";
export const EXPORT_NAME = "zvq7-statements.csv";

/** Fetches the statements. Every request is reported to the tracker with its status. */
export async function loadStatements(fetcher: typeof fetch = fetch): Promise<Financials> {
  const id = requestStarted("financials.get");
  let response: Response;
  try {
    response = await fetcher(STATEMENTS_URL, { cache: "no-store" });
  } catch (error) {
    requestEnded(id, 0);
    throw error;
  }
  requestEnded(id, response.status);
  if (!response.ok) throw new Error(`statements request failed (${response.status})`);
  const data = (await response.json()) as Financials;
  if (!Array.isArray(data?.annual) || !Array.isArray(data?.quarterly)) {
    throw new Error("statements have an unexpected shape");
  }
  return data;
}

/** Fetches the CSV export. Null when the request failed. */
export async function fetchExport(fetcher: typeof fetch = fetch): Promise<Blob | null> {
  const id = requestStarted("export.get");
  try {
    const response = await fetcher(EXPORT_URL, { cache: "no-store" });
    requestEnded(id, response.status);
    return response.ok ? await response.blob() : null;
  } catch {
    requestEnded(id, 0);
    return null;
  }
}
