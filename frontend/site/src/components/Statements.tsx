import { type KeyboardEvent, useLayoutEffect, useRef, useState } from "react";

import { improved } from "../behavior/demo";
import { ignoresTabClick } from "../behavior/firstTabClick";
import {
  COMPANY,
  type Financials,
  type PeriodId,
  PERIODS,
  type StatementId,
  STATEMENTS,
  viewStatement,
} from "../data/financials";
import { statementShown } from "../tracker";
import { StatementTable } from "./StatementTable";
import { SyntheticLabel } from "./SyntheticLabel";

const tabId = (id: StatementId) => `tab-${id}`;

/** The last choices on show, kept for this page load only. Used only when the approved
 * "keep selection" fix is on; release 1.0 starts again from the first statement, yearly. */
const remembered = new Map<string, { statement: StatementId; period: PeriodId }>();

/** Forgets every kept choice (tests only; a fresh visit starts with an empty page memory). */
export function forgetChoicesForTest(): void {
  remembered.clear();
}

export function Statements({ data }: { data: Financials }) {
  const keep = improved("keep_selection");
  const kept = keep ? remembered.get(COMPANY.ticker) : undefined;
  const [statement, setStatement] = useState<StatementId>(kept?.statement ?? "income_statement");
  const [period, setPeriod] = useState<PeriodId>(kept?.period ?? "annual");
  const tabs = useRef<HTMLDivElement>(null);
  const panel = useRef<HTMLDivElement>(null);

  // Runs after React has changed the page, so an ignored click reports nothing.
  useLayoutEffect(() => {
    statementShown({ statement, period }, panel.current);
    if (keep) remembered.set(COMPANY.ticker, { statement, period });
  }, [statement, period, keep]);
  useLayoutEffect(() => () => statementShown(null, null), []);

  const label = (list: readonly { id: string; label: string }[], id: string) =>
    list.find((item) => item.id === id)?.label ?? "";
  const caption = `${label(STATEMENTS, statement)}, ${label(PERIODS, period).toLowerCase()}`;

  function moveTab(event: KeyboardEvent) {
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    const last = STATEMENTS.length - 1;
    const now = STATEMENTS.findIndex(({ id }) => id === statement);
    const targets: Record<string, number> = {
      ArrowRight: now === last ? 0 : now + 1,
      ArrowLeft: now === 0 ? last : now - 1,
      Home: 0,
      End: last,
    };
    const next = STATEMENTS[targets[event.key] ?? -1];
    if (next === undefined) return;
    event.preventDefault();
    setStatement(next.id);
    tabs.current?.querySelector<HTMLElement>(`#${tabId(next.id)}`)?.focus();
  }

  return (
    <>
      <div className="controls">
        <div className="choices" role="tablist" aria-label="Statement" ref={tabs} onKeyDown={moveTab}>
          {STATEMENTS.map(({ id, label }) => (
            <button
              key={id}
              id={tabId(id)}
              type="button"
              role="tab"
              data-track-id={`fin.tab.${id}`}
              aria-selected={id === statement}
              aria-controls="statement-panel"
              tabIndex={id === statement ? 0 : -1}
              onClick={({ nativeEvent }) => {
                if (!ignoresTabClick(id !== statement, nativeEvent.isTrusted)) setStatement(id);
              }}
            >
              {label}
            </button>
          ))}
        </div>
        <div className="choices" role="group" aria-label="Period">
          {PERIODS.map(({ id, label }) => (
            <button
              key={id}
              type="button"
              data-track-id={`fin.period.${id}`}
              aria-pressed={id === period}
              onClick={() => setPeriod(id)}
            >
              {label}
            </button>
          ))}
        </div>
      </div>
      <SyntheticLabel />
      <p id="table-unit">{COMPANY.unit}. Newest period first.</p>
      <p className="visually-hidden" role="status">
        Showing {caption}
      </p>
      <div id="statement-panel" ref={panel} role="tabpanel" aria-labelledby={tabId(statement)}>
        <StatementTable
          key={caption} // a new table starts unscrolled
          caption={caption}
          view={viewStatement(data, statement, period)}
          unitId="table-unit"
        />
      </div>
    </>
  );
}
