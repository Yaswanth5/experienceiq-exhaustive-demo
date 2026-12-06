import source from "./zvq7.json";

export type StatementId = "income_statement" | "balance_sheet" | "cash_flow";
export type PeriodId = "annual" | "quarterly";

/** A missing or null amount is shown as "Not available". It is never shown as zero. */
export type Amounts = Readonly<Record<string, number | null>>;
export type Period = Readonly<{ end: string } & Partial<Record<StatementId, Amounts>>>;

export interface Financials {
  readonly annual: readonly Period[];
  readonly quarterly: readonly Period[];
}

interface Line {
  id: string;
  label: string;
  total?: true;
}

export const DATA_LABEL = source.label;
export const COMPANY = source.company;
export const FINANCIALS: Financials = source;

export const PERIODS: readonly { id: PeriodId; label: string }[] = [
  { id: "annual", label: "Annual" },
  { id: "quarterly", label: "Quarterly" },
];

const COLUMNS_SHOWN = { annual: 3, quarterly: 4 } as const;

export const STATEMENTS: readonly { id: StatementId; label: string; lines: readonly Line[] }[] = [
  {
    id: "income_statement",
    label: "Income statement",
    lines: [
      { id: "revenue", label: "Revenue" },
      { id: "costOfSales", label: "Cost of sales" },
      { id: "grossProfit", label: "Gross profit", total: true },
      { id: "operatingCosts", label: "Operating costs" },
      { id: "operatingProfit", label: "Operating profit", total: true },
      { id: "interest", label: "Interest" },
      { id: "profitBeforeTax", label: "Profit before tax", total: true },
      { id: "tax", label: "Tax" },
      { id: "netIncome", label: "Net income", total: true },
    ],
  },
  {
    id: "balance_sheet",
    label: "Balance sheet",
    lines: [
      { id: "cash", label: "Cash" },
      { id: "receivables", label: "Owed by customers" },
      { id: "inventory", label: "Inventory" },
      { id: "equipment", label: "Equipment" },
      { id: "totalAssets", label: "Total assets", total: true },
      { id: "payables", label: "Owed to suppliers" },
      { id: "borrowings", label: "Borrowings" },
      { id: "totalLiabilities", label: "Total liabilities", total: true },
      { id: "shareCapital", label: "Share capital" },
      { id: "retainedEarnings", label: "Retained earnings" },
      { id: "totalEquity", label: "Total equity", total: true },
      { id: "totalLiabilitiesAndEquity", label: "Total liabilities and equity", total: true },
    ],
  },
  {
    id: "cash_flow",
    label: "Cash flow",
    lines: [
      { id: "netIncome", label: "Net income" },
      { id: "depreciation", label: "Depreciation" },
      { id: "receivablesChange", label: "Change in owed by customers" },
      { id: "inventoryChange", label: "Change in inventory" },
      { id: "payablesChange", label: "Change in owed to suppliers" },
      { id: "operatingCash", label: "Cash from operations", total: true },
      { id: "equipmentPurchases", label: "Equipment bought" },
      { id: "investingCash", label: "Cash used for investing", total: true },
      { id: "borrowingChange", label: "Change in borrowings" },
      { id: "dividends", label: "Dividends paid" },
      { id: "financingCash", label: "Cash from financing", total: true },
      { id: "netCashChange", label: "Net change in cash", total: true },
      { id: "openingCash", label: "Opening cash" },
      { id: "closingCash", label: "Closing cash", total: true },
    ],
  },
];

export interface StatementView {
  columns: { end: string; label: string }[];
  rows: { id: string; label: string; total: boolean; amounts: (number | null)[] }[];
}

/** The columns and rows to show, newest first. Null if the statement has no figures at all. */
export function viewStatement(
  data: Financials,
  statement: StatementId,
  period: PeriodId,
): StatementView | null {
  const periods = [...data[period]]
    .filter((item) => item[statement] !== undefined)
    .sort((a, b) => b.end.localeCompare(a.end))
    .slice(0, COLUMNS_SHOWN[period]);
  const lines = STATEMENTS.find(({ id }) => id === statement)?.lines ?? [];
  const rows = lines.map(({ id, label, total }) => ({
    id,
    label,
    total: total === true,
    amounts: periods.map((item) => item[statement]?.[id] ?? null),
  }));
  if (!rows.some(({ amounts }) => amounts.some((amount) => amount !== null))) return null;
  const columns = periods.map(({ end }) => ({ end, label: columnLabel(end, statement, period) }));
  return { columns, rows };
}

const MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ");

/** Works on the text itself, so the visitor's time zone cannot move the date. */
export function formatDate(iso: string): string {
  const [year = "", month = "", day = ""] = iso.split("-");
  return `${Number(day)} ${MONTHS[Number(month) - 1] ?? ""} ${year}`;
}

function columnLabel(end: string, statement: StatementId, period: PeriodId): string {
  if (statement === "balance_sheet") return `At ${formatDate(end)}`;
  return `${period === "annual" ? "Year" : "3 months"} to ${formatDate(end)}`;
}

/** 12345 -> "12,345", and -50 -> "\u221250" (a true minus sign, U+2212), the same on every computer. */
export function formatAmount(amount: number): string {
  const digits = Math.abs(amount)
    .toString()
    .replace(/\B(?=(\d{3})+$)/g, ",");
  return amount < 0 ? `\u2212${digits}` : digits;
}
