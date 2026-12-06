/** Pages that exist so far. Each path is one the event API accepts. */
export const PAGES = [
  { path: "/home", label: "Home", trackId: "nav.home" },
  { path: "/financials", label: "Financials", trackId: "nav.financials" },
  { path: "/support", label: "Support", trackId: "nav.help" },
] as const;

export type PagePath = (typeof PAGES)[number]["path"];

/** "/financials/" means "/financials". Null if the path is already exact, or unknown. */
export function exactPath(pathname: string): PagePath | null {
  const page = PAGES.find(({ path }) => pathname === `${path}/`);
  return page?.path ?? null;
}
