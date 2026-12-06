import { useEffect, useState } from "react";
import { Link } from "react-router";

import { improved } from "../behavior/demo";
import { DownloadButton } from "../components/DownloadButton";
import { Page } from "../components/Page";
import { Section } from "../components/Section";
import { Statements } from "../components/Statements";
import { COMPANY, type Financials } from "../data/financials";
import { loadStatements } from "../data/loadStatements";

const FACTS = [
  { name: "Company", value: COMPANY.name },
  { name: "Ticker", value: COMPANY.ticker },
  { name: "Business", value: COMPANY.business },
  { name: "Financial year ends", value: COMPANY.yearEnd },
];

type Loaded = { kind: "loading" } | { kind: "ready"; data: Financials } | { kind: "failed" };

/** With loading feedback (approved change T1) the notice waits this long, so a fast load never
 * flashes a spinner, and a failed load offers a retry instead of asking for a page reload. */
export const NOTICE_DELAY_MS = 300;

export function FinancialsPage() {
  const [loaded, setLoaded] = useState<Loaded>({ kind: "loading" });
  const [attempt, setAttempt] = useState(0);
  const [slow, setSlow] = useState(false);
  const feedback = improved("loading_feedback");

  useEffect(() => {
    let live = true;
    setSlow(false);
    const timer = setTimeout(() => live && setSlow(true), NOTICE_DELAY_MS);
    loadStatements().then(
      (data) => live && setLoaded({ kind: "ready", data }),
      () => live && setLoaded({ kind: "failed" }),
    );
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [attempt]);

  const retry = () => {
    setLoaded({ kind: "loading" });
    setAttempt((n) => n + 1);
  };

  return (
    <Page title="Financials">
      <p className="lead">Yearly and quarterly statements for one fictional company.</p>

      <Section id="company" title="Company">
        <dl className="facts">
          {FACTS.map(({ name, value }) => (
            <div key={name}>
              <dt>{name}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
      </Section>

      <Section id="statements" title="Statements">
        {loaded.kind === "ready" && (
          <>
            <Statements data={loaded.data} />
            <DownloadButton />
          </>
        )}
        {loaded.kind === "loading" && feedback && slow && (
          <div className="loading" role="status" aria-busy="true">
            <span className="spinner" aria-hidden="true" /> Loading statements… This can take a few
            seconds.
          </div>
        )}
        {loaded.kind === "failed" && !feedback && (
          <p className="empty" role="alert">
            The statements could not be loaded. Reload the page to try again.
          </p>
        )}
        {loaded.kind === "failed" && feedback && (
          <div className="empty" role="alert">
            <p>The statements could not be loaded.</p>
            <button type="button" className="retry" onClick={retry}>
              Try again
            </button>
          </div>
        )}
      </Section>

      <p>
        New to these words? See the <Link to="/support">help guide and glossary</Link>.
      </p>
    </Page>
  );
}
