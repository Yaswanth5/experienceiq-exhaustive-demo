import { type FormEvent, useId, useState } from "react";
import { Link } from "react-router";

import { improved } from "../behavior/demo";
import { COMPANY } from "../data/financials";
import { matches, phraseCode } from "../data/phrases";
import { resultOpened, searched } from "../tracker";

type Outcome = { found: boolean; count: number } | null;

/** Finds the one fictional company. Release 1.0 matches the exact ticker only. */
export function CompanySearch() {
  const inputId = useId();
  const [typed, setTyped] = useState("");
  const [outcome, setOutcome] = useState<Outcome>(null);
  const [count, setCount] = useState(0);

  function submit(event: FormEvent) {
    event.preventDefault();
    const started = performance.now();
    const found = matches(typed, improved("name_search"));
    searched(phraseCode(typed), typed.trim().length, found ? 1 : 0, performance.now() - started);
    setCount(count + 1); // a repeated search still redraws its answer
    setOutcome({ found, count: count + 1 });
  }

  return (
    <form role="search" aria-label="Companies" className="search" onSubmit={submit}>
      <label htmlFor={inputId}>Company name or ticker</label>
      <div className="search-row">
        <input
          id={inputId}
          type="search"
          autoComplete="off"
          value={typed}
          onChange={(event) => setTyped(event.target.value)}
        />
        <button type="submit" data-track-id="home.search.submit">
          Search
        </button>
      </div>
      <div className="search-results" aria-live="polite">
        {outcome !== null && outcome.found && (
          <ol key={outcome.count}>
            <li>
              <Link
                to="/financials"
                data-track-id="home.search.result"
                onClick={() => resultOpened(1, COMPANY.ticker)}
              >
                {COMPANY.name} ({COMPANY.ticker})
              </Link>
            </li>
          </ol>
        )}
        {outcome !== null && !outcome.found && (
          <p key={outcome.count}>No companies found.</p>
        )}
      </div>
    </form>
  );
}
