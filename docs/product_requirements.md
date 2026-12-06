# 1. Product Requirements

> **All data is simulated.** ExperienceIQ is an independent educational project. It uses only simulated visitors and invented companies, and it is not connected with, sponsored by or endorsed by any company, exchange or organisation. It is modelled on a generic public financial-information website. We never automate, scrape, or copy any real website. Our test website is original. Its companies and prices are invented.

## 1.1 The problem

Analytics tools show **where** visitors leave. They rarely show **why**. People then guess, and guesses get repeated as facts.

ExperienceIQ finds struggling visits, rebuilds each journey, proposes causes with evidence, and suggests fixes. A person decides what happens next.

## 1.2 What this project can and cannot show

| It can show | It cannot show |
|---|---|
| Whether it finds problems we planted in our test site | How often real visitors to any website have these problems |
| Whether it avoids blaming harmless behaviour | Any revenue gain |
| That each claim links to stored evidence | That a fix tested here will work on a real website |
| That nothing is accepted without a person | That our simulated visitors match real people |

## 1.3 Users

| User | Needs to know | Main screen |
|---|---|---|
| Product owner | Which problems matter most? | Overview, Recommendations |
| UX researcher | What happened in this visit? | Journey Explorer |
| Analyst | Can I trust this number? | Issues, Evidence |
| Approver | Should I accept this? | Approval Queue |
| Project assessor | Does it work, and is it honest? | Evaluation, Audit |

## 1.4 Objectives and targets

These are targets, **not results**.

| ID | Objective | Measure | Target |
|---|---|---|---|
| O1 | Enough data | Valid sessions in the main run | 500 |
| O2 | Enough variety | Personas / families / scenarios | 12 / 16 / 112 |
| O3 | Find planted problems | Planted problems found (recall) | At least 8 of 10 |
| O4 | Avoid false alarms | Reported issues that match a planted problem (precision) | At least 75% |
| O5 | Ignore harmless look-alikes | Decoy sessions flagged medium or high | At most 15% |
| O6 | Find the right cause | Correct cause in the top 2, for found problems | At least 70% |
| O7 | Back up claims | Accepted claims with valid evidence links | 100% |
| O8 | Stay honest | Causes marked `verified` without passing every check | 0 |
| O9 | Keep people in charge | Approvals made by software | 0 |
| O10 | Be repeatable | Same seed gives the same planned actions | 100% |
| O11 | Control cost | Model cost per full analysis | At most US$20 |

There are only 10 planted problems, so one miss moves O3 by 10 points. Always show counts, such as "8 of 10", beside percentages.

## 1.5 Functional requirements

**M** = must have. **S** = should have.

| ID | Requirement | Priority |
|---|---|---|
| FR-01 | Serve a fictional financial website with 16 journey families | M |
| FR-02 | Turn each of 10 friction conditions on or off by configuration | M |
| FR-03 | Run seeded sessions with Playwright on desktop and mobile | M |
| FR-04 | Block every browser request outside the local test site and API | M |
| FR-05 | Capture events with our own tracker | M |
| FR-06 | Check events, remove duplicates, and put them in order | M |
| FR-07 | Calculate metrics and detect warning signs with ordinary code | M |
| FR-08 | Run exactly four AI agents through one orchestrator | M |
| FR-09 | Show each session as an ordered timeline | M |
| FR-10 | Store causes as hypotheses, with evidence for and against | M |
| FR-11 | Check every agent citation against stored evidence | M |
| FR-12 | Allow `verified` only after a controlled comparison and human confirmation | M |
| FR-13 | Rank recommendations with a visible formula | M |
| FR-14 | Keep every human decision in a history that cannot be edited | M |
| FR-15 | Label simulated data on every screen, API reply, and export | M |
| FR-16 | Score findings against a separate answer key | M |
| FR-17 | Replay a recorded analysis without calling a model | M |
| FR-18 | Export a Markdown or JSON report | S |
| FR-19 | Cancel and resume a run | S |

## 1.6 Quality requirements

| ID | Area | Requirement |
|---|---|---|
| NFR-01 | Speed | 95% of API reads finish within 500 ms with 500 sessions stored |
| NFR-02 | Speed | 500 sessions run within 60 minutes on the demo laptop; confirm in Milestone 3 |
| NFR-03 | Reliability | One failed session or agent call does not lose the run |
| NFR-04 | Data quality | At least 99% of sent events are stored, with no duplicates |
| NFR-05 | Security | Services listen only on `127.0.0.1`; agents have no file, shell, or web tools |
| NFR-06 | Privacy | No real personal data; typed passwords are never captured |
| NFR-07 | Accessibility | Dashboard aims for WCAG 2.2 AA and never uses colour alone |
| NFR-08 | Audit | Any claim can be traced to its run, prompt, model, and evidence |
| NFR-09 | Platform | Windows 10, Python 3.12, Node 24 |

## 1.7 Out of scope

- Testing, scraping, or copying any real website
- Real visitors or real market data
- Agents that write code, run QA, or deploy
- Changing any live website
- Trading or investment advice
- Public hosting

## 1.8 Assumptions

1. This is a demo on one laptop.
2. Live runs need a Claude API credential. Replay does not.
3. Invented data is acceptable if clearly labelled.
4. The public name is ExperienceIQ. No real company's name is used.

## 1.9 Done means

All **M** requirements pass. Every O1–O11 result is published, including misses. The demo works in replay mode without internet.
