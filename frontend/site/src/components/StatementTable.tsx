import { formatAmount, type StatementView } from "../data/financials";
import { Placeholder } from "./Placeholder";

interface StatementTableProps {
  caption: string;
  view: StatementView | null;
  unitId: string;
}

export function StatementTable({ caption, view, unitId }: StatementTableProps) {
  if (view === null) {
    return <p className="empty">{caption}: no figures are available.</p>;
  }
  return (
    // Can scroll sideways on a phone, so the keyboard must be able to reach it.
    <div
      className="table-scroll"
      role="region"
      aria-labelledby="table-caption"
      tabIndex={0}
      data-track-id="fin.table"
    >
      <table aria-describedby={unitId}>
        <caption id="table-caption">{caption}</caption>
        <thead>
          <tr>
            <th scope="col">Line</th>
            {view.columns.map(({ end, label }) => (
              <th key={end} scope="col">
                {label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {view.rows.map(({ id, label, total, amounts }) => (
            <tr key={id} className={total ? "total" : undefined}>
              <th scope="row">{label}</th>
              {amounts.map((amount, index) => (
                <td
                  key={view.columns[index]?.end}
                  data-period={amount === null ? undefined : view.columns[index]?.end}
                >
                  {amount === null ? <Placeholder /> : formatAmount(amount)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
