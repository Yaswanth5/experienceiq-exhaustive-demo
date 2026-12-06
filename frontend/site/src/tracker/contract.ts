/** What the tracker may send. A Python test checks contract.json against the real API rules. */
import contract from "./contract.json";

export type EventType = keyof typeof contract.events;
export type Properties = Readonly<Record<string, string | number | boolean | null>>;

interface Rule {
  words?: string[];
  number?: number[];
  whole?: number[];
  page?: boolean;
  element?: boolean;
  yes_no?: boolean;
  uuid?: boolean;
  empty?: boolean;
}

export const SCHEMA_VERSION = contract.schema_version;
export const SOURCE = contract.source;

const PAGES = new Set(contract.pages);
const ELEMENTS = new Set(contract.elements);
const EVENTS = new Map<string, Record<string, Rule>>(Object.entries(contract.events));
const UUID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/;

export const isPage = (value: string) => PAGES.has(value);
export const isElement = (value: string) => ELEMENTS.has(value);

/** "/home" gives "home". Null for any address the API would refuse. */
export function pageOf(pathname: string): string | null {
  const page = pathname.slice(1);
  return pathname.startsWith("/") && isPage(page) ? page : null;
}

function fits(value: unknown, rule: Rule): boolean {
  if (value === null) return rule.empty === true;
  if (rule.yes_no) return typeof value === "boolean";
  if (rule.number ?? rule.whole) {
    const [low = 0, high = 0] = rule.number ?? rule.whole ?? [];
    if (typeof value !== "number" || !(value >= low && value <= high)) return false;
    return rule.number !== undefined || Number.isInteger(value);
  }
  if (typeof value !== "string") return false;
  if (rule.page) return isPage(value);
  if (rule.element) return isElement(value);
  if (rule.uuid) return UUID.test(value);
  return rule.words?.includes(value) ?? false;
}

/** True only for an approved event type with exactly its approved properties. */
export function isApproved(type: string, properties: Properties): boolean {
  const rules = EVENTS.get(type);
  if (rules === undefined) return false;
  const names = Object.keys(properties);
  return (
    names.length === Object.keys(rules).length &&
    names.every((name) => {
      const rule = Object.hasOwn(rules, name) ? rules[name] : undefined;
      return rule !== undefined && fits(properties[name], rule);
    })
  );
}
