import { type Financials, STATEMENTS } from "./financials";

/** One row per statement line and period, oldest period first. Invented figures only. */
export function toCsv(data: Financials): string {
  const rows = ["statement,line,period,end,amount"];
  for (const period of ["annual", "quarterly"] as const) {
    const periods = [...data[period]].sort((a, b) => a.end.localeCompare(b.end));
    for (const { id: statement, lines } of STATEMENTS) {
      for (const item of periods) {
        const amounts = item[statement];
        if (amounts === undefined) continue;
        for (const { id } of lines) {
          const amount = amounts[id];
          rows.push(`${statement},${id},${period},${item.end},${amount ?? ""}`);
        }
      }
    }
  }
  return `${rows.join("\n")}\n`;
}
