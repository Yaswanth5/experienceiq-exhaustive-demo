import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, test } from "vitest";

import { StatementTable } from "../src/components/StatementTable";
import { Statements } from "../src/components/Statements";
import source from "../src/data/zvq7.json";
import {
  DATA_LABEL,
  type Financials,
  FINANCIALS,
  formatAmount,
  formatDate,
  PERIODS,
  STATEMENTS,
  viewStatement,
} from "../src/data/financials";

const oldestFirst = <T extends { end: string }>(list: T[]) =>
  [...list].sort((a, b) => a.end.localeCompare(b.end));
const years = oldestFirst(source.annual);
const quarters = oldestFirst(source.quarterly);
const opening = source.openingBalance;
const all = [
  ...years.map((p, i) => ["year", p, years[i - 1]?.balance_sheet ?? opening] as const),
  ...quarters.map((p, i) => ["quarter", p, quarters[i - 1]?.balance_sheet ?? opening] as const),
].map(([kind, p, before]) => ({ name: `${kind} to ${p.end}`, p, before }));

test("the data file has not changed by accident", () => {
  const text = readFileSync(join(import.meta.dirname, "../src/data/zvq7.json"), "utf8");
  // Ignores line endings, which Git may change on Windows.
  const hash = createHash("sha256").update(text.replaceAll("\r\n", "\n")).digest("hex");
  expect(hash).toBe("7abaa5268cb87d3026b768fbd3a398ef03d4bcec20a4dc829cd6c8fbbea468f2");
});

test("periods are complete, unique, and newest first", () => {
  const ends = ["12-31", "09-30", "06-30", "03-31"];
  expect(source.annual.map(({ end }) => end)).toEqual(["2025-12-31", "2024-12-31", "2023-12-31"]);
  expect(source.quarterly.map(({ end }) => end)).toEqual(
    [2025, 2024, 2023].flatMap((year) => ends.map((end) => `${year}-${end}`)),
  );
});

test("every amount is a whole number, and every line is shown", () => {
  for (const { p } of all) {
    for (const { id, lines } of STATEMENTS) {
      expect(Object.values(p[id]).every(Number.isSafeInteger)).toBe(true);
      expect(Object.keys(p[id])).toEqual(lines.map((line) => line.id));
    }
  }
});

describe.each(all)("accounting: $name", ({ p, before }) => {
  const { income_statement: i, balance_sheet: b, cash_flow: c } = p;

  test("income statement adds up", () => {
    expect(i.grossProfit).toBe(i.revenue + i.costOfSales);
    expect(i.operatingProfit).toBe(i.grossProfit + i.operatingCosts);
    expect(i.profitBeforeTax).toBe(i.operatingProfit + i.interest);
    expect(i.netIncome).toBe(i.profitBeforeTax + i.tax);
  });

  test("balance sheet balances", () => {
    expect(b.totalAssets).toBe(b.cash + b.receivables + b.inventory + b.equipment);
    expect(b.totalLiabilities).toBe(b.payables + b.borrowings);
    expect(b.totalEquity).toBe(b.shareCapital + b.retainedEarnings);
    expect(b.totalLiabilitiesAndEquity).toBe(b.totalLiabilities + b.totalEquity);
    expect(b.totalAssets).toBe(b.totalLiabilitiesAndEquity);
  });

  test("cash flow adds up", () => {
    expect(c.operatingCash).toBe(
      c.netIncome + c.depreciation + c.receivablesChange + c.inventoryChange + c.payablesChange,
    );
    expect(c.investingCash).toBe(c.equipmentPurchases);
    expect(c.financingCash).toBe(c.borrowingChange + c.dividends);
    expect(c.netCashChange).toBe(c.operatingCash + c.investingCash + c.financingCash);
    expect(c.closingCash).toBe(c.openingCash + c.netCashChange);
  });

  test("the three statements agree", () => {
    expect(c.netIncome).toBe(i.netIncome);
    expect([c.openingCash, c.closingCash]).toEqual([before.cash, b.cash]);
    expect(c.receivablesChange).toBe(before.receivables - b.receivables);
    expect(c.inventoryChange).toBe(before.inventory - b.inventory);
    expect(c.payablesChange).toBe(b.payables - before.payables);
    expect(b.equipment).toBe(before.equipment - c.equipmentPurchases - c.depreciation);
    expect(c.borrowingChange).toBe(b.borrowings - before.borrowings);
    expect(b.retainedEarnings).toBe(before.retainedEarnings + i.netIncome + c.dividends);
    expect(b.shareCapital).toBe(before.shareCapital);
  });
});

test("the opening balance sheet balances", () => {
  expect(opening.totalAssets).toBe(opening.totalLiabilitiesAndEquity);
});

test.each(years)("the four quarters make the year to $end", (year) => {
  const parts = quarters.filter(({ end }) => end.slice(0, 4) === year.end.slice(0, 4));
  expect(parts).toHaveLength(4);
  const sum = (pick: (q: (typeof parts)[number]) => number) =>
    parts.reduce((total, q) => total + pick(q), 0);
  for (const [line, amount] of Object.entries(year.income_statement)) {
    expect(sum((q) => (q.income_statement as Record<string, number>)[line]!), line).toBe(amount);
  }
  for (const [line, amount] of Object.entries(year.cash_flow)) {
    if (line === "openingCash" || line === "closingCash") continue; // balances, not flows
    expect(sum((q) => (q.cash_flow as Record<string, number>)[line]!), line).toBe(amount);
  }
  expect(year.balance_sheet).toEqual(parts[3]!.balance_sheet);
});

// Typed by hand, so a mistake in the code cannot also change the expected answer.
test.each([
  ["income_statement", "annual", "revenue", [94200, 86700, 80100], "Year to 31 Dec 2025"],
  ["income_statement", "annual", "netIncome", [12270, 11056, 9993], "Year to 31 Dec 2025"],
  ["balance_sheet", "annual", "totalAssets", [74196, 64151, 53688], "At 31 Dec 2025"],
  ["cash_flow", "annual", "operatingCash", [14844, 13549, 11409], "Year to 31 Dec 2025"],
  ["income_statement", "quarterly", "revenue", [26250, 23650, 22900, 21400], "3 months to 31 Dec 2025"],
  ["balance_sheet", "quarterly", "cash", [28502, 27841, 25599, 24974], "At 31 Dec 2025"],
  ["cash_flow", "quarterly", "operatingCash", [3361, 3642, 3225, 4616], "3 months to 31 Dec 2025"],
] as const)("%s %s %s", (statement, period, line, amounts, firstColumn) => {
  const view = viewStatement(FINANCIALS, statement, period);
  expect(view?.rows.find(({ id }) => id === line)?.amounts).toEqual(amounts);
  expect(view?.columns[0]?.label).toBe(firstColumn);
});

test("the same view comes out every time, and the source is not changed", () => {
  const before = JSON.stringify(FINANCIALS);
  for (const { id } of STATEMENTS) {
    for (const period of PERIODS) {
      const first = viewStatement(FINANCIALS, id, period.id);
      expect(viewStatement(FINANCIALS, id, period.id)).toEqual(first);
    }
  }
  expect(JSON.stringify(FINANCIALS)).toBe(before);
  expect(renderToStaticMarkup(<Statements data={FINANCIALS} />)).toBe(
    renderToStaticMarkup(<Statements data={FINANCIALS} />),
  );
});

test("columns are newest first even if the file is not", () => {
  const shuffled = { ...FINANCIALS, annual: [...FINANCIALS.annual].reverse() };
  expect(viewStatement(shuffled, "cash_flow", "annual")).toEqual(
    viewStatement(FINANCIALS, "cash_flow", "annual"),
  );
});

describe("missing figures", () => {
  const draw = (data: Financials) =>
    renderToStaticMarkup(
      <StatementTable
        caption="Test"
        unitId="unit"
        view={viewStatement(data, "balance_sheet", "annual")}
      />,
    );

  test.each([
    ["no periods", { annual: [], quarterly: [] }],
    ["no statement", { annual: [{ end: "2025-12-31" }], quarterly: [] }],
    ["only empty values", { annual: [{ end: "2025-12-31", balance_sheet: { cash: null } }], quarterly: [] }],
  ] as [string, Financials][])("%s shows a message, not an empty table", (_name, data) => {
    expect(draw(data)).toBe('<p class="empty">Test: no figures are available.</p>');
  });

  test("a missing figure is not shown as zero, and zero is not shown as missing", () => {
    const html = draw({
      annual: [{ end: "2025-12-31", balance_sheet: { cash: 0, receivables: null } }],
      quarterly: [],
    });
    expect(html).toMatch(/Cash<\/th><td data-period="2025-12-31">0<\/td>/);
    expect(html).toMatch(/Owed by customers<\/th><td><span aria-hidden="true">—<\/span>/);
    expect(html).toContain("Not available");
  });

  test("a period without this statement is left out", () => {
    const data = { ...FINANCIALS, annual: [{ end: "2026-12-31" }, ...FINANCIALS.annual] };
    expect(viewStatement(data, "balance_sheet", "annual")?.columns[0]?.end).toBe("2025-12-31");
  });
});

test.each([
  [0, "0"],
  [7, "7"],
  [999, "999"],
  [1000, "1,000"],
  [1234567, "1,234,567"],
  [-54730, "−54,730"],
])("%d is written %s", (amount, text) => expect(formatAmount(amount)).toBe(text));

test("dates do not depend on the time zone", () => {
  expect(formatDate("2025-12-31")).toBe("31 Dec 2025");
  expect(formatDate("2025-03-01")).toBe("1 Mar 2025");
});

test("the label says the data is not real", () => {
  expect(DATA_LABEL).toBe(
    "Synthetic data: invented for this demonstration. Not real market data.",
  );
});
