import { Link } from "react-router";

import { Page } from "../components/Page";
import { Section } from "../components/Section";
import { COMPANY } from "../data/financials";

const CONTENTS = [
  { id: "getting-started", title: "Getting started" },
  { id: "questions", title: "Common questions" },
  { id: "glossary", title: "Glossary" },
  { id: "contact", title: "Contact" },
];

const QUESTIONS = [
  {
    question: "Is any of this real?",
    answer: "No. The company and all of its figures are invented for a demonstration.",
  },
  {
    question: "Can I buy or sell here?",
    answer: "No. There are no accounts, orders, or payments, and nothing here is advice.",
  },
  {
    question: "What is a demo credit?",
    answer: "An invented currency. It has no value and cannot be exchanged.",
  },
  {
    question: "What does a dash mean?",
    answer: "The figure is not available. A dash is never used for zero.",
  },
];

const TERMS = [
  { term: "Revenue", meaning: "Money a company earns from its sales." },
  { term: "Gross profit", meaning: "Revenue minus the cost of what was sold." },
  { term: "Net income", meaning: "What remains after all costs." },
  { term: "Assets", meaning: "Things a company owns." },
  { term: "Liabilities", meaning: "Amounts a company owes." },
  { term: "Equity", meaning: "Assets minus liabilities: the owners' share." },
  { term: "Depreciation", meaning: "The cost of equipment, spread over the years it is used." },
];

export function SupportPage() {
  return (
    <Page title="Support">
      <p className="lead">Help with reading this fictional site.</p>

      <nav aria-label="On this page" className="contents">
        <ul>
          {CONTENTS.map(({ id, title }) => (
            <li key={id}>
              <a href={`#${id}`}>{title}</a>
            </li>
          ))}
        </ul>
      </nav>

      <Section id="getting-started" title="Getting started">
        <ol>
          <li>
            Open <Link to="/financials">the statements of {COMPANY.name}</Link>, a fictional company.
          </li>
          <li>Choose a statement, then choose annual or quarterly.</li>
          <li>Use the glossary below for any new words.</li>
        </ol>
      </Section>

      <Section id="questions" title="Common questions">
        {QUESTIONS.map(({ question, answer }) => (
          <details key={question}>
            <summary>{question}</summary>
            <p>{answer}</p>
          </details>
        ))}
      </Section>

      <Section id="glossary" title="Glossary">
        <dl className="definitions">
          {TERMS.map(({ term, meaning }) => (
            <div key={term}>
              <dt>{term}</dt>
              <dd>{meaning}</dd>
            </div>
          ))}
        </dl>
      </Section>

      <Section id="contact" title="Contact">
        <p>
          This is a demonstration with no support team. Please do not send personal or account
          details to anyone because of this site.
        </p>
      </Section>
    </Page>
  );
}
