import { Link } from "react-router";

import { stressed } from "../behavior/demo";
import { CompanySearch } from "../components/CompanySearch";
import { NoticeBanner } from "../components/NoticeBanner";
import { Page } from "../components/Page";
import { Placeholder } from "../components/Placeholder";
import { RidgeArt } from "../components/RidgeArt";
import { Section } from "../components/Section";
import { SyntheticLabel } from "../components/SyntheticLabel";
import {
  COMPANY,
  FINANCIALS,
  formatAmount,
  type StatementId,
  viewStatement,
} from "../data/financials";

const HIGHLIGHTS: { statement: StatementId; line: string; label: string }[] = [
  { statement: "income_statement", line: "revenue", label: "Revenue" },
  { statement: "income_statement", line: "netIncome", label: "Net income" },
  { statement: "balance_sheet", line: "cash", label: "Cash" },
];

/** Read from the same view as the Financials page, so the two cannot disagree. */
function highlight(statement: StatementId, line: string) {
  const view = viewStatement(FINANCIALS, statement, "annual");
  return {
    when: view?.columns[0]?.label ?? "",
    amount: view?.rows.find(({ id }) => id === line)?.amounts[0] ?? null,
  };
}

const STATEMENTS = [
  { name: "Income statement", about: "What a company earned and spent over a period." },
  { name: "Balance sheet", about: "What a company owns and owes on one day." },
  { name: "Cash flow", about: "How money moved in and out over a period." },
];

export function HomePage() {
  return (
    <Page title="Home">
      <div className="hero">
        <div>
          <p className="lead">Explore an invented market, one company at a time.</p>
          <p>Every company and figure on this site is made up.</p>
          <p>
            <Link className="button-link" to="/financials" data-track-id="home.cta.financials">
              View financial statements
            </Link>
          </p>
        </div>
        <RidgeArt />
      </div>
      {stressed("mobile_notice") && <NoticeBanner target="home.cta.financials" />}

      <Section id="find" title="Find a company">
        <CompanySearch />
      </Section>

      <Section id="featured" title="Featured company">
        <p>
          <strong>
            {COMPANY.name} ({COMPANY.ticker})
          </strong>
          . {COMPANY.business}.
        </p>
        <SyntheticLabel />
        <ul className="cards">
          {HIGHLIGHTS.map(({ statement, line, label }) => {
            const { when, amount } = highlight(statement, line);
            return (
              <li key={label} className="card">
                <h3>{label}</h3>
                <p className="card-value">
                  {amount === null ? <Placeholder /> : formatAmount(amount)}
                </p>
                <p>{when}</p>
              </li>
            );
          })}
        </ul>
        <p>{COMPANY.unit}.</p>
      </Section>

      <Section id="three-statements" title="Three statements, three questions">
        <dl className="definitions">
          {STATEMENTS.map(({ name, about }) => (
            <div key={name}>
              <dt>{name}</dt>
              <dd>{about}</dd>
            </div>
          ))}
        </dl>
      </Section>

      <Section id="need-help" title="Need help?">
        <p>
          Read the <Link to="/support">help guide and glossary</Link>.
        </p>
      </Section>
    </Page>
  );
}
