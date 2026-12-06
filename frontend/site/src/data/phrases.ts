/** A fixed list of search phrases the tracker may report, by code. Anything else is "unlisted".
 * The typed words themselves never leave the page. */
const PHRASES: Record<string, string> = {
  zvq7: "q_001",
  "zorvalune works": "q_002",
  zorvalune: "q_003",
  "zorvalune works ltd": "q_004",
  zvq: "q_005",
  zorv: "q_006",
};

export const normalise = (typed: string) => typed.trim().toLowerCase().replace(/\s+/g, " ");

/** For matching only: also drops a final full stop or comma ("Zorvalune Works Ltd."). */
const forMatching = (typed: string) => normalise(typed).replace(/[.,]+$/, "");

export function phraseCode(typed: string): string {
  return PHRASES[normalise(typed)] ?? "unlisted";
}

const TICKER = "zvq7";
const NAME = "zorvalune works";

/** Release 1.0 finds a company by its exact ticker only. With name search (approved change T3),
 * the name, the name with "ltd" or "limited", and the start of the name or ticker (3+ letters)
 * also match. Nothing shorter, and no word from the middle of the name, matches. */
export function matches(typed: string, nameSearch: boolean): boolean {
  const q = normalise(typed);
  if (q === TICKER) return true;
  if (!nameSearch) return false;
  const loose = forMatching(typed);
  if (loose.length < 3) return false;
  const name = loose.replace(/ (ltd|limited)$/, "");
  return NAME.startsWith(name) || TICKER.startsWith(loose);
}
