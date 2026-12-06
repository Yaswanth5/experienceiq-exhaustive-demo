# ExperienceIQ: Exhaustive Final Submission Report

<div class="cover"><p><strong>From negative interactions to reviewed, tested improvements.</strong> Demo V2 on the fictional Veridane Markets website.</p><p>Generated 2026-12-06 17:28 UTC from the result files in <code>demo/v2/</code>; source revision <code>cba7fb2</code> (branch demo-v2). Fictional site, invented company data, synthetic visitors only. Educational demonstration, not a production deployment.</p><p><strong>Independent educational demonstration. Not affiliated with or endorsed by Nasdaq.</strong></p></div>

[[TOC]]

## 1. Executive summary

**Purpose.** ExperienceIQ demonstrates a complete, auditable loop for finding the moments where a website lets its visitors down and turning that evidence into improvements a person approves before anything changes.

**Problem addressed.** Negative interactions (ignored clicks, slow content without feedback, searches that find nothing, choices that disappear, covered controls, silent failures) cost visitors time and trust, yet rarely stand out in ordinary analytics.

**Solution.** A privacy-safe tracker on a fictional site, a validated event API, a deterministic evidence pack with twelve rules, four evidence-bound agents (detection, journeys, root causes, recommendations) whose outputs are validated and replayed, a transparent ranking, a hash-chained human decision log, and a controlled release that switches on only approved changes and is compared visit by visit with the baseline.

**Actual outcomes.**

- Release 1.0 baseline: 70 of 70 synthetic visits completed with valid data.
- All 6 of 6 planted problems fired their expected rule in all four problem visits; no matched normal visit fired it.
- Four-agent analysis: 5 issues and 13 recommendations. Against the hidden answer key: 5 of 6 planted problems found (P1, P3, P4, P5, P6), **P2 missed**, precision 1.0.
- Human review: 13 of 13 recommendations decided (4 approved, 7 need more evidence, 2 rejected); hash chain verified. Approved changes: T2, T1, T3, T4.
- Release 1.1 (70 of 70 visits completed, same plan and seeds): 6 improved, 2 persisted (problem-rule rows); regressions: none.

**Key limitations.** Synthetic, scripted visitors; four problem visits per planted problem, so no rates or statistical significance are claimed; the authors planted the problems and prepared the changes; agent outputs were written in Claude Code sessions and are replayed; validation checks structure and references, not the soundness of reasoning; P2 was missed.

**Final status.** Release 1.0, the agent analysis, the human review and release 1.1 are complete and measured. Nothing is deployed; everything runs on 127.0.0.1.

## 2. Project background

**ExperienceIQ** is a concept for evidence-first experience analysis: record what visitors do with a small, fixed vocabulary of events, apply deterministic rules, let specialist agents explain the evidence they are given (and nothing else), and keep every change behind a human decision and a controlled rerun.

**Veridane Markets** is a fictional investor-information website built for this demonstration. It has three pages (Home, Financials, Support) and one invented company, **Zorvalune Works** (ticker `ZVQ7`), with invented statements. Six negative interactions were planted on purpose so that the analysis could be scored against a hidden answer key.

**Educational purpose.** The project shows a method and its controls. It makes no claim about any real website, company, customer or visitor.

**Disclaimer.** Independent educational demonstration. Not affiliated with or endorsed by Nasdaq. Veridane Markets and Zorvalune Works are fictional; any resemblance to real organisations is unintended. All data is invented; all visitors are synthetic.

## 3. Architecture

Overall flow, as implemented in the code:

<div class="figure"><svg xmlns="http://www.w3.org/2000/svg" width="660" height="250" role="img" aria-label="Architecture">
<style>.b{fill:#fff;stroke:#234b3f;stroke-width:1.5}.t{font-size:11px}.h{fill:#fff3e0;stroke:#b4510d}.a{stroke:#555;stroke-width:1.2;marker-end:url(#m)}</style>
<defs><marker id="m" markerWidth="8" markerHeight="8" refX="7" refY="3" orient="auto"><path d="M0,0 L7,3 L0,6 z" fill="#555"/></marker></defs>
<rect class="b" x="5" y="20" width="120" height="44" rx="6"/><text class="t" x="15" y="38">Synthetic visitors</text><text class="t" x="15" y="54">Playwright, seeded plan</text>
<rect class="b" x="160" y="20" width="120" height="44" rx="6"/><text class="t" x="170" y="38">Veridane Markets</text><text class="t" x="170" y="54">React site + tracker</text>
<rect class="b" x="315" y="20" width="120" height="44" rx="6"/><text class="t" x="325" y="38">Event API</text><text class="t" x="325" y="54">FastAPI, checks, SQLite</text>
<rect class="b" x="470" y="20" width="180" height="44" rx="6"/><text class="t" x="480" y="38">Evidence pack</text><text class="t" x="480" y="54">quality, metrics, S01-S12, clusters</text>
<rect class="b" x="470" y="100" width="180" height="58" rx="6"/><text class="t" x="480" y="118">Four agents (stored outputs)</text><text class="t" x="480" y="134">detect, journey, root cause,</text><text class="t" x="480" y="148">recommend; validated, replayed</text>
<rect class="b" x="260" y="100" width="170" height="58" rx="6"/><text class="t" x="270" y="118">Review dashboard</text><text class="t" x="270" y="134">ranking, evidence, decisions</text><text class="t" x="270" y="148">hash-chained log (127.0.0.1)</text>
<rect class="h" x="40" y="100" width="180" height="58" rx="6"/><text class="t" x="50" y="118">Human reviewer</text><text class="t" x="50" y="134">approve / reject /</text><text class="t" x="50" y="148">needs more evidence</text>
<rect class="b" x="40" y="190" width="180" height="44" rx="6"/><text class="t" x="50" y="208">Release 1.1</text><text class="t" x="50" y="224">approved changes only</text>
<rect class="b" x="260" y="190" width="170" height="44" rx="6"/><text class="t" x="270" y="208">Same plan, same seeds</text><text class="t" x="270" y="224">rerun</text>
<rect class="h" x="470" y="190" width="180" height="44" rx="6"/><text class="t" x="480" y="208">Offline evaluation</text><text class="t" x="480" y="224">hidden answer key; compare</text>
<line class="a" x1="125" y1="42" x2="158" y2="42"/><line class="a" x1="280" y1="42" x2="313" y2="42"/><line class="a" x1="435" y1="42" x2="468" y2="42"/>
<line class="a" x1="560" y1="64" x2="560" y2="98"/><line class="a" x1="470" y1="129" x2="432" y2="129"/><line class="a" x1="260" y1="129" x2="222" y2="129"/>
<line class="a" x1="130" y1="158" x2="130" y2="188"/><line class="a" x1="220" y1="212" x2="258" y2="212"/><line class="a" x1="430" y1="212" x2="468" y2="212"/>
</svg></div>

| Part | What it does | Where in the code |
|---|---|---|
| Frontend site | React and Vite; three pages, the statements table, search, export, notice | `frontend/site/src/` |
| Tracker | Sends approved event codes only; batches events; a run token per visit | `frontend/site/src/tracker/` |
| Event API | FastAPI on 127.0.0.1; validates every event against schema 1.0; SQLite per run | `backend/api/`, `backend/tracking/` |
| Evidence pipeline | Data quality, views, metrics, rules S01-S12, clusters, evidence IDs (unchanged V1 code) | `backend/analysis/` |
| Simulation | Seeded 70-visit plan; Playwright visitors; causes by route or automation-only switch | `backend/demo_v2/plan.py`, `runner.py`, `pipeline.py` |
| Agents and orchestration | Bundles, write-once stores, validation, replay; four roles | `backend/orchestration/`, `backend/precomputed/` |
| Human approval | Ranking, dashboard, hash-chained decision log, approved-change gate | `backend/demo_v2/review.py`, `dashboard.py` |
| Controlled release | Release 1.1 run with approved changes only; visit-by-visit comparison | `pipeline.py --from-decisions`, `compare.py` |
| Offline evaluation | Scores agents against the hidden plan; never an agent input | `backend/demo_v2/score.py` |

Evidence pipeline:

<div class="figure"><svg xmlns="http://www.w3.org/2000/svg" width="660" height="150" role="img" aria-label="Evidence pipeline">
<style>.b{fill:#fff;stroke:#234b3f;stroke-width:1.5}.t{font-size:10.5px}.a{stroke:#555;stroke-width:1.2;marker-end:url(#n)}</style>
<defs><marker id="n" markerWidth="8" markerHeight="8" refX="7" refY="3" orient="auto"><path d="M0,0 L7,3 L0,6 z" fill="#555"/></marker></defs>
<rect class="b" x="2" y="20" width="118" height="54" rx="6"/><text class="t" x="10" y="38">Tracker (browser)</text><text class="t" x="10" y="52">approved codes only,</text><text class="t" x="10" y="66">batched, run token</text>
<rect class="b" x="138" y="20" width="118" height="54" rx="6"/><text class="t" x="146" y="38">Event API</text><text class="t" x="146" y="52">schema 1.0 checks,</text><text class="t" x="146" y="66">rejects unknown words</text>
<rect class="b" x="274" y="20" width="118" height="54" rx="6"/><text class="t" x="282" y="38">SQLite (per run)</text><text class="t" x="282" y="52">read-only for the</text><text class="t" x="282" y="66">analysis</text>
<rect class="b" x="410" y="20" width="118" height="54" rx="6"/><text class="t" x="418" y="38">Quality + views</text><text class="t" x="418" y="52">gaps, duplicates,</text><text class="t" x="418" y="66">valid / incomplete</text>
<rect class="b" x="546" y="20" width="112" height="54" rx="6"/><text class="t" x="554" y="38">Evidence pack</text><text class="t" x="554" y="52">EV: IDs, rules,</text><text class="t" x="554" y="66">clusters, sha256</text>
<line class="a" x1="120" y1="47" x2="136" y2="47"/><line class="a" x1="256" y1="47" x2="272" y2="47"/><line class="a" x1="392" y1="47" x2="408" y2="47"/><line class="a" x1="528" y1="47" x2="544" y2="47"/>
<rect class="b" x="138" y="86" width="390" height="40" rx="6"/><text class="t" x="148" y="104">Agents cite EV: IDs; the validator checks each ID exists in the pack, each claim is cited,</text><text class="t" x="148" y="118">and restricted wording is absent. Invalid output: rejected, one correction, then the task fails visibly.</text>
<line class="a" x1="602" y1="74" x2="602" y2="94"/><line class="a" x1="602" y1="94" x2="530" y2="94"/>
</svg></div>

Human approval and controlled release:

<div class="figure"><svg xmlns="http://www.w3.org/2000/svg" width="660" height="110" role="img" aria-label="Controlled release">
<style>.b{fill:#fff;stroke:#234b3f;stroke-width:1.5}.h{fill:#fff3e0;stroke:#b4510d;stroke-width:1.5}.t{font-size:10.5px}.a{stroke:#555;stroke-width:1.2;marker-end:url(#r)}</style>
<defs><marker id="r" markerWidth="8" markerHeight="8" refX="7" refY="3" orient="auto"><path d="M0,0 L7,3 L0,6 z" fill="#555"/></marker></defs>
<rect class="b" x="2" y="20" width="120" height="58" rx="6"/><text class="t" x="10" y="38">13 recommendations</text><text class="t" x="10" y="52">ranked, each tied</text><text class="t" x="10" y="66">to a hypothesis</text>
<rect class="h" x="140" y="20" width="120" height="58" rx="6"/><text class="t" x="148" y="38">Human decision</text><text class="t" x="148" y="52">reason required;</text><text class="t" x="148" y="66">approval names a change</text>
<rect class="b" x="278" y="20" width="120" height="58" rx="6"/><text class="t" x="286" y="38">Hash-chained log</text><text class="t" x="286" y="52">bound to workflow and</text><text class="t" x="286" y="66">recommendation hashes</text>
<rect class="b" x="416" y="20" width="110" height="58" rx="6"/><text class="t" x="424" y="38">approved_</text><text class="t" x="424" y="52">improvements()</text><text class="t" x="424" y="66">T1-T4 only</text>
<rect class="b" x="544" y="20" width="114" height="58" rx="6"/><text class="t" x="552" y="38">Release 1.1 run</text><text class="t" x="552" y="52">same plan and seeds,</text><text class="t" x="552" y="66">new database</text>
<line class="a" x1="122" y1="49" x2="138" y2="49"/><line class="a" x1="260" y1="49" x2="276" y2="49"/><line class="a" x1="398" y1="49" x2="414" y2="49"/><line class="a" x1="526" y1="49" x2="542" y2="49"/>
</svg></div>

**Agent roles.** Detection groups rule clusters into issues and dismisses others with a reason; Journey reconstructs struggling and contrast visits step by step; Root cause forms one to four hypotheses per issue with supporting and opposing evidence; Recommendation proposes changes tied to one hypothesis, with uncalibrated impact and effort, risks, a success measure and a test plan.

## 4. Demonstration website

**Home** offers a company search (name or ticker), headline figures and the main button 'View financial statements'. **Financials** loads the statements from the server and shows a statement tab list (income statement, balance sheet, cash flow), a period choice (yearly or quarterly), the table and a CSV export. **Support** holds a help guide and glossary. A primary navigation links the three pages; on phones it sits behind a Menu button.

<div class="figure pair"><div class="shot"><img src="../final/screenshots/site_10_home.png" alt="Release 1.0 home page, desktop."><div class="caption">Figure: Release 1.0 home page, desktop.</div></div><div class="shot"><img src="../final/screenshots/site_10_search_name.png" alt="Release 1.0: a search by company name finds nothing (planted problem P4)."><div class="caption">Figure: Release 1.0: a search by company name finds nothing (planted problem P4).</div></div></div>

<div class="figure pair"><div class="shot"><img src="../final/screenshots/site_10_financials.png" alt="Release 1.0 financials page with the statements loaded."><div class="caption">Figure: Release 1.0 financials page with the statements loaded.</div></div><div class="shot"><img src="../final/screenshots/site_10_support.png" alt="Release 1.0 support page (help guide and glossary)."><div class="caption">Figure: Release 1.0 support page (help guide and glossary).</div></div></div>

Main visitor journeys: search for the company and open it; go straight to Financials; change statement and period; export the CSV; visit Support and return. Interactive items inventoried from the source code: 32.

| ID | Page | Interaction | Events | Testable |
|---|---|---|---|---|
| INV-01 | all | Skip to main content link | none (untracked by design) | static and browser accessibility tests only |
| INV-02 | all | Header link Home (nav.home) | click, page_view, ui_response(navigation) | yes |
| INV-03 | all | Header link Financials (nav.financials) | click, page_view, ui_response(navigation) | yes |
| INV-04 | all | Header link Support (nav.help) | click, page_view, help_open, ui_response(navigation) | yes |
| INV-05 | all | Menu button (narrow screens only) | none (untracked) | browser tests only |
| INV-06 | all | Browser Back and Forward | page_view (no navigation-type field) | yes (journeys) |
| INV-07 | all | Reload | page_view with a new page_load_id | partly |
| INV-08 | not found | Page not found | none: unknown addresses are not recorded | browser tests only |
| INV-09 | all | Address normalisation | page_view of the target only | browser tests only |
| INV-10 | home | View financial statements button (home.cta.financials) | click, page_view, ui_response(navigation) (tracked from demo V2) | yes (P5) |
| INV-11 | home | Company search box | none by design: typed text is never recorded | yes |
| INV-12 | home | Search button (home.search.submit) | click, search_submit, search_result, ui_response(content_change) | yes (P4, L3) |
| INV-13 | home | Search result link (home.search.result) | click, result_open, page_view, ui_response(navigation) | yes |
| INV-14 | home | Featured company figures | scroll_sample only | unit tests (same view as Financials) |
| INV-15 | home | Help guide link in 'Need help?' | page_view and help_open only (no click: untracked link) | yes |
| INV-16 | home | Notice layer (notice.banner, test stressor only) | click on notice.banner, viewport_cover | yes (P5) |
| INV-17 | financials | Statement tabs (fin.tab.*) | click, tab_change, ui_response(content_change), goal_visible | yes (P2, L1, L2) |
| INV-18 | financials | Period buttons (fin.period.*) | click, filter_change, ui_response(content_change), goal_visible | yes (P3) |
| INV-19 | financials | Statement table (fin.table) | click (no response expected), scroll_sample, goal_visible | yes |
| INV-20 | financials | Statements loading (financials.get) | request_end (status 0 if the visitor left first) | yes (P1) |
| INV-21 | financials | Download statements CSV (fin.download) | click, download_attempt, request_end(export.get), download_result | yes (P6, L6) |
| INV-22 | financials | Help guide link below the statements | page_view, help_open (untracked link) | yes |
| INV-23 | support | On-page contents links (#anchors) | scroll_sample only | browser tests only |
| INV-24 | support | Link to the company's statements | page_view (untracked link) | yes |
| INV-25 | support | Common questions (details/summary) | none (untracked) | browser tests only |
| INV-26 | support | Glossary and contact text | scroll_sample | no behavioural test |
| INV-27 | all | Scrolling | scroll_sample (at most 4 a second) | yes |
| INV-28 | all | Layout shifts | layout_shift | observed only |
| INV-29 | all | Script errors | client_error(script_error) | not planted in this demo |
| INV-30 | all | Focus after moving to a new page | none | browser tests only |
| INV-31 | financials | Reduced motion | none | CSS review only |
| INV-32 | all | Narrow-screen layout (below 48rem) | device and viewport on every event | browser tests and P5 |

## 5. Simulation design

Plan `demo-v1` (sha256 `0f16e9a126342340`) is fixed by one master seed and is never shown to the agents. Each planted problem has four pairs: a problem visit and a matched normal visit with the same device, persona and seed; only the cause differs. Six look-alike behaviours (harmless but similar) and ten baseline visits check that normal behaviour is not flagged. Visit order is shuffled. A 14-visit smoke subset of the same units ran first.

| Group | Desktop | Mobile | Visits |
|---|---|---|---|
| P1, P2, P3, P4, P6 (4 pairs each) | 20 | 20 | 40 |
| P5 (4 pairs, phones only) | 0 | 8 | 8 |
| L1-L6 (once per device) | 6 | 6 | 12 |
| Baseline | 5 | 5 | 10 |
| Total | 31 | 39 | 70 |

Roles in the plan: baseline 10, lookalike 12, normal 24, problem 24. Personas set patience and reading speed; visitors react only to what the page shows (a selected tab, a result link, a message, a loading notice, the address).

| ID | Planted problem | Page | Expected rules | Cause applied by the test | Release 1.0 defect | Prepared change |
|---|---|---|---|---|---|---|
| P1 | Slow statements, no loading feedback | financials | S08 | statements request delayed 6.5 s (network route) | nothing is shown while the statements load | T1 |
| P2 | First tab click ignored | financials | S02 | first-click switch (existing F03 test switch) | the first statement-tab click does nothing | none |
| P3 | Statement choices lost after visiting Support | financials | S12 | journey: choose statement and period, visit Support, come back | the Financials page starts again from its defaults | T2 |
| P4 | Search by company name finds nothing | home | S04, S03 | journey: visitor searches by company name | search matches the exact ticker only | T3 |
| P5 | Notice layer covers the main button on phones | home | S02, S01 | mobile notice switched on (automation-only switch) | a fixed notice layer catches taps meant for 'View financial statements' | T4 |
| P6 | CSV export fails silently | financials | S10 | export request answers 503 twice (network route) | a failed export shows nothing | none |

| ID | Look-alike (normal behaviour) | Expected |
|---|---|---|
| L1 | Deliberate cycling through every statement | no rule fires |
| L2 | Re-clicking the statement already shown | S02 fires (known false-positive path) |
| L3 | Explorer: repeated ticker searches, each result opened | no rule fires |
| L4 | Quick look at the Home figures, then leaves | no rule fires |
| L5 | Long, calm read of Support | no rule fires |
| L6 | Two successful downloads | no rule fires |

**Browser automation.** Playwright drives headless Chromium: desktop 1440x900 with a mouse, phones 390x844 with touch. Delays and failures are applied with browser routes; the notice is switched on by an automation-only site switch that ordinary visitors never receive. Each run uses a new SQLite database; the runner checks that every session was stored with no gaps.

**Coverage matrix** (full detail in section 6 and the appendix):

| Coverage category | Classes |
|---|---|
| planned | 6 |
| not observable | 10 |
| implemented tested | 18 |
| implemented not tested | 2 |
| not supported | 4 |

## 6. Negative-interaction analysis

Observed events are what the tracker recorded; interpretations are what rules or agents concluded from them. The table keeps them apart.

| Category | Observed events (facts) | Interpretation (rules and agents) | Planted / look-alike |
|---|---|---|---|
| Screen obstruction | `viewport_cover` (cover id, target id, ratio); clicks on `notice.banner` | S02 dead click, S01 repeated clicks; ISS-001 | P5 |
| Repeated clicks | several `click` events on one element within 2 s | S01 rage clicks | P5 |
| Search retries, no result | `search_submit` (phrase code, length), `search_result` (count) | S04 empty search, S03 repeated searches | P4; L3 look-alike |
| Task failure | `goal_visible` absent; `session_end` reason | not a rule by itself; journeys | P1, P5 |
| Download / export failure | `download_attempt`, `download_result` failure, `request_end` 503 | S10 failed download | P6; L6 look-alike |
| State loss | `state_loss` (kind, counts before and after) | S12 lost choices | P3; L3 (observed) |
| Navigation problems | `click` on nav with `ui_response` navigation | S02 when no response | none planted (designed only) |
| Loading uncertainty | `request_end` status and duration (status 0 when the visitor left first) | S08 request ended without success | P1 |
| Abandonment | `session_end` with reason left; `page_hidden` | context for S08; journeys | P1 |
| Ignored click | `click` without `ui_response` | S02 | P2; L2 look-alike |
| Harmless look-alikes | the same events in normal patterns | should not fire, except L2 (known S02 path) | L1-L6 |

### Coverage matrix

| Area | Class | Coverage | Detection rule | Note |
|---|---|---|---|---|
| Navigation | Lost context after navigation | 1. Implemented and tested | S12 | A real release 1.0 behaviour: choices reset after leaving Financials. |
| Clicks and controls | Ignored click (control appears enabled but does nothing) | 1. Implemented and tested | S02 | Existing F03 switch. |
| Clicks and controls | Rage or repeated clicks | 1. Implemented and tested | S01 | Three taps within 2 s on the covering layer. |
| Clicks and controls | Re-click on the current choice (normal look-alike) | 1. Implemented and tested | S02 (false-positive path) | Shares a cluster with P2. |
| Search | No-result search for a valid company | 1. Implemented and tested | S04 | Release 1.0 matches the exact ticker only. |
| Search | Repeated unsuccessful searches | 1. Implemented and tested | S03 | Three edited searches within 60 s, nothing opened. |
| Search | Exploratory repeated searches (look-alike) | 1. Implemented and tested | none expected | A result is opened between searches. |
| Data and content | Slow loading without feedback, abandonment | 1. Implemented and tested | S08 | 6.5 s delay on the statements request (browser route). |
| State and journey | Lost selections after navigation | 1. Implemented and tested | S12 |  |
| State and journey | Abandonment after a failure | 1. Implemented and tested | S08 + session_end(left) |  |
| State and journey | Deliberate exploration (look-alike) | 1. Implemented and tested | none expected |  |
| State and journey | Quick look then leave (look-alike) | 1. Implemented and tested | none expected |  |
| State and journey | Long calm reading (look-alike) | 1. Implemented and tested | none expected |  |
| Downloads | Silent failed download, repeated attempts | 1. Implemented and tested | S10 | Two 503 answers, then success. |
| Downloads | Repeated successful downloads (look-alike) | 1. Implemented and tested | none expected |  |
| Mobile and responsive | Covered control / overlay catches taps | 1. Implemented and tested | S02, S01; viewport_cover as context |  |
| Feedback and recovery | No response after an action | 1. Implemented and tested | S02 / S10 |  |
| Feedback and recovery | Recovery by another route | 1. Implemented and tested | journey evidence | Visitors recover through the Menu. |
| Clicks and controls | Duplicate actions (double download) | 2. Implemented, not tested in the simulation | none | The download button ignores clicks while busy; no simulated visit double-clicks it and no rule detects duplicates. |
| Data and content | Failed request with error state | 2. Implemented, not tested in the simulation | S10 (repeated), S11 (help after) | The error state exists (release 1.0 message; release 1.1 retry) and is covered by browser tests, but no simulated visit receives a failed statements request. |
| Navigation | Ignored navigation click | 3. Planned, not implemented | S02 | Same mechanism as P2/P5 (no response). Not planted separately to avoid duplicate scenarios. |
| Navigation | Wrong destination, quick return | 3. Planned, not implemented | S05 | Was P8; excluded by decision to keep the demo smaller. |
| Navigation | Pogo-sticking between pages | 3. Planned, not implemented | S06 | Not planted; normal journeys must not trigger it (checked). |
| Clicks and controls | Delayed response | 3. Planned, not implemented | S08 (ui_response delay) | The site's responses are immediate; delaying React updates would be artificial. |
| Downloads | Delayed download | 3. Planned, not implemented | S08 (request_end) | Same mechanism as P1; not planted separately. |
| Feedback and recovery | Help sought after an error | 3. Planned, not implemented | S11 | Was P7; excluded by decision. Planted visitors do not go to Support after failures. |
| Search | Search delay | 4. Not supported by the site | S08 (search_result latency) | Search runs on the page with one company; there is no request to slow. |
| Search | Irrelevant results | 4. Not supported by the site | none | One fictional company: a result is either it or nothing. |
| Forms and input | Validation failures, lost input, repeated submission | 4. Not supported by the site | S07 (exists in the analysis code) | The site has no forms other than search, which has no validation. |
| Keyboard and accessibility | Reduced-motion problems | 4. Not supported by the site | none | The only animation (T1 spinner) stops under reduced motion. |
| Navigation | Broken link or dead route | 5. Not observable | none | Unknown addresses record nothing (no page ID). Needs a 'not_found' page ID: schema change, deferred. |
| Navigation | Unexpected redirect | 5. Not observable | none | Redirects cannot be told apart in events (deferred G4). |
| Navigation | Back/forward and refresh problems | 5. Not observable | none | No navigation-type field; state_loss is per page load. Deferred G4. |
| Clicks and controls | Misleading success feedback | 5. Not observable | none | Events cannot show whether a message was true. |
| Data and content | Stale or inconsistent figures | 5. Not observable | none | Home and Financials read the same view; events cannot show inconsistency. |
| Data and content | Missing figures (empty state) | 5. Not observable | none | 'Not available' cells exist in the data; no event marks them. |
| State and journey | State lost on reload | 5. Not observable | none | Not observable: the tracker compares choices within one page load only. |
| Mobile and responsive | Clipped content, horizontal overflow, small targets | 5. Not observable | none | Checked by static browser tests; no event records clipping. |
| Keyboard and accessibility | Focus visibility, focus order, keyboard traps | 5. Not observable | none | No keyboard or focus telemetry; axe audits run in the browser tests instead. |
| Keyboard and accessibility | Keyboard-only journeys | 5. Not observable | none | The simulated visitors do not use the keyboard; input mode is not recorded (deferred G3). |

No claim of exhaustive real-world coverage is made: 18 of 40 classes were executed in the simulation, and only those count as covered.

### Untested combinations and unsupported interaction types

- Two or more planted problems in one visit; a failed statements request inside the simulation (browser tests only).
- Keyboard-only and screen-reader journeys; tablet and landscape sizes; browsers other than Chromium.
- Returning visitors in a new session; more than one company (T2's company switch is unit-tested only).
- Forms with validation, logins, payments and uploads do not exist on the site.
- Typed text, pointer coordinates, element bounds, redirects, broken links and reload navigation are not recorded.

## 7. Tracking and privacy

Event schema `1.0`, source `veridane_tracker`: 21 event types, 3 pages and 14 element IDs, all fixed in `contract.json`; the API rejects any other word. Event types: `session_start`, `session_end`, `page_view`, `page_hidden`, `click`, `ui_response`, `scroll_sample`, `filter_change`, `tab_change`, `client_error`, `layout_shift`, `goal_visible`, `help_open`, `search_submit`, `search_result`, `result_open`, `request_end`, `download_attempt`, `download_result`, `viewport_cover`, `state_loss`.

| Control | How it is enforced |
|---|---|
| Collection boundary | Only listed pages, elements and property values are accepted; free text is never a property |
| Data minimisation | Search sends a fixed phrase code (or 'unlisted') and the query length, never the words; a test checks no typed word leaves the page |
| Not captured | Keystrokes, form values, typed text, pointer coordinates, IP-based identity, messages, stack traces, assistive-technology use |
| Tokens | Each visit gets a run token from the API; events without a valid token are refused; tokens are not identities |
| Batch collection | Events are sent in small batches with sequence numbers; gaps and duplicates are measured, not hidden |
| Browser restrictions | The API listens on 127.0.0.1 and accepts the local site origin only; the dashboard refuses foreign origins on POST |
| Privacy and security | Synthetic visitors only; no real person's data; disability is never inferred; nothing leaves the computer |

## 8. Evidence pipeline

Release 1.0 pack `f4c7706f454a39c9` (schema 1.0): 70 sessions, 1171 stored events, 1106 evidence items. Quality: 70 valid, 0 incomplete, 0 invalid, 0 without events; dropped 0, duplicates 0, rejected {}.

**Construction.** The analysis opens the run database read-only, rates each session's completeness (sequence gaps, missing session_end, time-outs), builds quality-aware views (`all_observed` is the agents' view), computes metrics, applies rules S01-S12, groups hits into clusters by page and rule, and writes the pack with its own sha256. **Evidence IDs** have the form `EV:<session>:<sequence>` and point at exactly one stored event. **Missing evidence** is stated, not inferred: a missing sequence number is a data-quality problem, and a session without `session_end` has an unknown outcome.

| Rule | Name | Implementation |
|---|---|---|
| S01 | Rage click | 3+ clicks on the same non-empty element_id on the same page, last minus first <= 2000 ms, and no content_change or navigation ui_response linked by cause_event_id to any of them. |
| S02 | Dead click | A click with no linked ui_response whose delay_ms <= 1500, and no request_end whose start (mono_ms minus duration_ms) is between the click and 1500 ms after it. |
| S03 | Repeated search | 3+ search_submit events in total, last minus first <= 60000 ms, each after the first differing from the previous one in query_token or query_length, and no result_open between the first and last. |
| S04 | Zero results | Each search_result with result_count 0. |
| S05 | Quick return | Consecutive page views A, B, A where the last comes from B, at most 8000 ms after B's view, with fewer than 2 interactions recorded on B. |
| S06 | Path loop | Consecutive page views alternating between two pages for 3 complete round trips (A, B, A, B, A, B, A), the six moves within 180000 ms. |
| S07 | Form error loop | 2+ field_error events with the same form_id and field_id in one session, any error_code. |
| S08 | Long-wait exit | A recorded session_end at most 10000 ms after an event reporting a wait over 4000 ms (page_view load_ms, ui_response delay_ms, search_result latency_ms, request_end duration_ms). |
| S09 | Scroll thrash | Within one page load, consecutive scroll_samples moving the same way form a segment. A direction change counts when the segments on both sides move over 300 px. 4+ counted changes, first to fourth within 5000 ms. |
| S10 | Repeated failed action | 2+ failures of the same action in one session: form_submit failure (same form_id), download_result failure (same page), or request_end failure (same route_id). |
| S11 | Help escape | help_open at most 15000 ms after an error (client_error, field_error, failed form_submit, failed download_result, failed request_end) or an S02 hit. |
| S12 | Lost work | A state_loss event with after_count lower than before_count. |

Pack limitations as written into the pack itself: Simulated sessions only. Every value describes stored events of this run, nothing else. A missing sequence number is a data-quality problem, not evidence that a visitor gave up. A session without a recorded session_end has an unknown outcome, not a failed one. session_end reason 'left' records how a visit ended, not why the visitor left. goal_visible means something was visible on screen, not that it was understood or that the visitor's task succeeded. Signals and clusters describe observed patterns. They are symptoms, not causes.

**Integrity and validation controls.** Agent outputs bind the pack hash, the instructions and the schema hashes; the validator refuses evidence IDs not in the pack, uncited claims, certainty wording and restricted vocabulary; stores are write-once and `python -m backend.precomputed verify` re-hashes every stored file. The V1 frozen demo is checked byte for byte by the integrity tests.

## 9. Agent workflow

Four stages run in order for each issue: **1. Detection** (clusters to issues, dismissals with reasons, harmless explanations); **2. Journey analysis** (struggling and contrast visits, step by step, each step cited); **3. Root-cause analysis** (hypotheses with status supported, hypothesis, inconclusive or weakened; never verified); **4. Recommendations** (a change tied to one hypothesis, uncalibrated impact and effort, risks, success measure, test plan).

**Evidence access.** Each task is a bundle folder outside the repository holding the instructions, the schema and the evidence the task needs; Bash and web access are denied. **Reference validation.** Every cited ID must exist in the pack; journey claims must cite the primary visit. **Invalid outputs** are rejected with a reason code, one correction is allowed, and every rejected attempt stays in the store. **Human approval gate.** No recommendation does anything until a person decides (section 13).

Execution: 32 logged Claude Code sessions (model claude-opus-5-5) on the Claude Pro subscription login (`authMethod: claude.ai`); no API key and no separately billed API call. Each session's `notional_cost_usd_not_billed` is Claude Code's estimate, not a charge.

| Store version | Operator prompt adds | Accepted | Rejected | Not run |
|---|---|---|---|---|
| 1 | nothing | 0 | 2 | 0 |
| 2 | number rule | 1 | 7 | 2 |
| 3 | + claim rule | 1 | 3 | 4 |
| 4 | + style rules, correction note | 16 | 1 | 0 |

Versions 1-3 are kept unchanged with their rejections (number words, a journey claim rule, restricted words such as the site's own tab label 'Income'). Version 4 is complete and is the replayed result. Instructions, schemas and validators were identical in every version.

## 10. Release 1.0 baseline

Run `RUN-YGXW4TC32GOAXT2MD7KPHTXWNS`: 70 of 70 visits completed (31 desktop, 39 mobile); finished 2026-12-06T09:37:47+00:00.

| Problem | Rules | Problem visits with rule | Normal visits with rule | Goal reached (problem / normal) |
|---|---|---|---|---|
| P1 Slow statements, no loading feedback | S08 | S08: 4/4 | S08: 0 | 0 / 4 |
| P2 First tab click ignored | S02 | S02: 4/4 | S02: 0 | 4 / 4 |
| P3 Statement choices lost after visiting Support | S12 | S12: 4/4 | S12: 0 | 4 / 4 |
| P4 Search by company name finds nothing | S04, S03 | S04: 4/4, S03: 4/4 | S04: 0, S03: 0 | 4 / 4 |
| P5 Notice layer covers the main button on phones | S02, S01 | S02: 4/4, S01: 4/4 | S02: 0, S01: 0 | 4 / 4 |
| P6 CSV export fails silently | S10 | S10: 4/4 | S10: 0 | 4 / 4 |

<div class="figure"><svg xmlns="http://www.w3.org/2000/svg" width="640" height="206" role="img" aria-label="Release 1.0: share of visits with the expected rule"><text x="0" y="14" font-size="13" font-weight="700">Release 1.0: share of visits with the expected rule</text><rect x="360" y="24" width="10" height="10" fill="#234b3f"/><text x="375" y="33" font-size="11">problem visits</text><rect x="490" y="24" width="10" height="10" fill="#d08a3a"/><text x="505" y="33" font-size="11">matched normal visits</text><text x="0" y="58" font-size="11">P1</text><rect x="200" y="46" width="200" height="9" fill="#234b3f"/><rect x="200" y="56" width="1" height="9" fill="#d08a3a"/><text x="405" y="61" font-size="10">100% / 0%</text><text x="0" y="84" font-size="11">P2</text><rect x="200" y="72" width="200" height="9" fill="#234b3f"/><rect x="200" y="82" width="1" height="9" fill="#d08a3a"/><text x="405" y="87" font-size="10">100% / 0%</text><text x="0" y="110" font-size="11">P3</text><rect x="200" y="98" width="200" height="9" fill="#234b3f"/><rect x="200" y="108" width="1" height="9" fill="#d08a3a"/><text x="405" y="113" font-size="10">100% / 0%</text><text x="0" y="136" font-size="11">P4</text><rect x="200" y="124" width="200" height="9" fill="#234b3f"/><rect x="200" y="134" width="1" height="9" fill="#d08a3a"/><text x="405" y="139" font-size="10">100% / 0%</text><text x="0" y="162" font-size="11">P5</text><rect x="200" y="150" width="200" height="9" fill="#234b3f"/><rect x="200" y="160" width="1" height="9" fill="#d08a3a"/><text x="405" y="165" font-size="10">100% / 0%</text><text x="0" y="188" font-size="11">P6</text><rect x="200" y="176" width="200" height="9" fill="#234b3f"/><rect x="200" y="186" width="1" height="9" fill="#d08a3a"/><text x="405" y="191" font-size="10">100% / 0%</text></svg></div>

| Look-alike | Expected | Rules fired | As expected |
|---|---|---|---|
| L1 Deliberate cycling through every statement | no rule fires | none | yes |
| L2 Re-clicking the statement already shown | S02 fires (known false-positive path) | S02 | yes |
| L3 Explorer: repeated ticker searches, each result opened | no rule fires | S12 | no |
| L4 Quick look at the Home figures, then leaves | no rule fires | none | yes |
| L5 Long, calm read of Support | no rule fires | none | yes |
| L6 Two successful downloads | no rule fires | none | yes |

L3 fired S12 unexpectedly: the explorer used the browser Back button and reopened the company, and the choices reset (the same release 1.0 behaviour as P3, reached by another route). The journey was not changed afterwards.

**Detection result (agents vs hidden key).** 5 of 6 planted problems were detected (P1, P3, P4, P5, P6), each with its signal in all four problem visits; **P2 was missed**. Precision 1.0; 475 evidence IDs cited, 0 not in the pack.

**Why P2 was missed.** The pack clusters hits by page and rule; the component is recorded as `unknown`, so `CL-financials-unknown-S02` mixed the four P2 visits (ignored first tab click) with the two L2 visits (re-clicking the tab already shown, harmless). The detection agent dismissed the cluster with the reason: "Each visit shows a lone click on an enabled statement tab with no repeated attempts; this looks like ordinary tab use." The output was not changed.

**Implications.** Clusters need an element or component dimension; an ignored click should record whether the clicked control was already selected; and look-alikes that share a rule with a planted problem are valuable tests of the agents.

## 11. Findings and hypotheses

Every statement below is an agent hypothesis checked only for structure and citations. None is a verified fact.

### ISS-001: Repeated clicks on the home notice banner

Page `home`; clusters `CL-home-unknown-S01`, `CL-home-unknown-S02`; severity (by code) medium. Why flagged: The same visits show repeated clicks on the notice banner element, flagged by both click rules. Harmless explanations considered: Visitors may click the banner several times to dismiss or expand it as intended.

| Hypothesis | Statement | Status | Confidence | Supporting / opposing | Missing evidence | Would disprove |
|---|---|---|---|---|---|---|
| HYP-001 | The notice banner sits over the home financials call-to-action, so clicks aimed at that call-to-action land on the banner instead; visitors then reach the financials page through the top navigation link. | supported | medium | 8 / 0 | Bounding boxes of the banner and of home.cta.financials to place the click position against both.; Visits without the cover event, set beside these visits, to see whether the repeated banner clicks disappear. | Visits where the banner does not cover the call-to-action but the same repeated banner clicks still occur, or click positions that fall outside the covered call-to-action area. |
| HYP-002 | The banner may offer no visible reaction to a click, such as a dismiss or expand action that does not respond, which could lead visitors to click it again. | inconclusive | low | 4 / 0 | Full session timelines rather than selected evidence, to check for ui_response records after the banner clicks.; Whether the banner exposes a dismiss or expand control at the clicked position. | Full timelines showing a ui_response or DOM change linked to each banner click, or banner markup showing it has no interactive control. |
| HYP-003 | The repeated banner clicks may be intended use, for example dismissing or expanding the notice, and not a sign of difficulty. | inconclusive | low | 4 / 4 | Banner state events, such as dismissed or expanded, after each click. | Evidence that the banner has no dismiss or expand behaviour, or that the clicks never change the banner state. |

### ISS-002: Series of searches from the home page

Page `home`; clusters `CL-home-unknown-S03`, `CL-home-unknown-S04`; severity (by code) medium. Why flagged: The same visits submit a series of searches, each followed by a further flagged event. Harmless explanations considered: Visitors may be looking up several different items on purpose.

| Hypothesis | Statement | Status | Confidence | Supporting / opposing | Missing evidence | Would disprove |
|---|---|---|---|---|---|---|
| HYP-005 | The home search may return no results for longer or differently worded queries that refer to an available company, so visitors retry until a shorter query returns it. | supported | medium | 8 / 0 | The query text behind each token is not available.; The list of companies the search can return is not available. | Query text showing the empty-result queries named companies not in the catalog, or visits where those same queries return the opened company. |
| HYP-006 | Slow search responses may lead visitors to resubmit searches. | weakened | low | 0 / 8 | Timing of what was rendered on screen after each search is not recorded. | Already opposed: results and responses follow each search click with small recorded delays, and each new search uses a different query token. |
| HYP-007 | Visitors may be looking up several different items on purpose, with no difficulty involved. | inconclusive | low | 3 / 4 | Query text and any stated intent are not available. | Query text showing the earlier queries all referred to the company opened at the end of the visit. |

### ISS-003: Failed exports on the financials page

Page `financials`; clusters `CL-financials-unknown-S10`; severity (by code) low. Why flagged: Export requests and download results fail repeatedly in the same visits.

| Hypothesis | Statement | Status | Confidence | Supporting / opposing | Missing evidence | Would disprove |
|---|---|---|---|---|---|---|
| HYP-009 | The export route intermittently returns a server error, so download attempts fail until a later attempt in the same visit receives a success status. | supported | medium | 10 / 0 | Server-side logs or error details for the export route at the time of the failed requests.; Export request outcomes from other visits on the financials page, to see how often the route fails. | Server logs for the export route showing no error responses at those times, or failed download results that occur while the export request ends with a success status. |
| HYP-010 | After a failed export, the page may show no clear message, which could explain why visitors clicked the download button again in the same page load. | hypothesis | low | 4 / 0 | UI response or message events after the failed download results; the timelines hold selected evidence only, so their absence here says nothing. | Records of a visible error message or retry prompt shown after each failed download result. |
| HYP-011 | Slow export requests may time out and be reported as failures. | weakened | low | 1 / 4 | Client-side timeout settings and any timeout events for the export route. | The failed export requests already show short durations and an error status rather than a timeout, which runs against this idea. |

### ISS-004: Filter state lost on the financials page

Page `financials`; clusters `CL-financials-unknown-S12`; severity (by code) low. Why flagged: Chosen filters are lost during several visits; the rule is marked as a direct symptom.

| Hypothesis | Statement | Status | Confidence | Supporting / opposing | Missing evidence | Would disprove |
|---|---|---|---|---|---|---|
| HYP-013 | The financials page may not keep chosen filters when it is left and reopened through in-app navigation, so filters reset on return and the period filter has to be set again. | supported | medium | 11 / 0 | Full session timelines showing whether URL or stored filter values exist before and after the return.; Visits that leave and return to financials without a state_loss record. | Visits that leave financials and return through the same nav link or search result with filters still applied and no state_loss record. |
| HYP-014 | In the search-return visits, reopening financials from a search result may start a fresh company view where a filter reset is the intended behaviour, so the state_loss record there may not reflect a user-facing loss. | hypothesis | low | 3 / 1 | Filter change records earlier in the search-return visits.; The intended filter behaviour when a company is reopened from search. | Product rules stating that filters should persist when the same company is reopened from search, or evidence that a user-set filter was active before the reset in these visits. |
| HYP-015 | The financials nav link on the help page might not respond as expected and could load a default view instead of the earlier view. | weakened | low | 1 / 4 | Client error records around the return to financials. | Nav link clicks that show a navigation response and a financials request record in every return, as the selected evidence already suggests, would leave this explanation with little support. |

### ISS-005: Long wait then exit on the financials page

Page `financials`; clusters `CL-financials-unknown-S08`; severity (by code) low. Why flagged: Several visits end with the person leaving after a long wait on the page. Harmless explanations considered: Visitors may have finished reading and left on purpose.

| Hypothesis | Statement | Status | Confidence | Supporting / opposing | Missing evidence | Would disprove |
|---|---|---|---|---|---|---|
| HYP-017 | The financials data request took a long time and ended without a success status, so the statement data may not have appeared before the visitor left. In the visits used for contrast the same request ended with a success status and goal events followed. | hypothesis | medium | 8 / 0 | Whether a loading state, error message or statement content was on screen during the wait.; Server-side timing and error records for the financials data route in these visits.; The full session histories, since only selected events are stored here. | Events showing statement content or a goal event on the financials page before the request ended in these visits, or server logs showing the request was served without delay. |
| HYP-018 | Visitors may have left on purpose, and the request may have been cut off by the page closing, which would record it as ending without a success status right at exit. | hypothesis | low | 4 / 0 | Whether the request was aborted by the browser on exit or ended for another reason.; Any scroll, click or reading activity on the financials page during the wait. | Records showing the request failed or timed out on the server before the visitor left, or showing that no statement data ever reached the page. |

Limitations: hypotheses rest on event sequences only; no screen recordings, request timings beyond `duration_ms`, or server logs were available to the agents.

## 12. All 13 recommendations

Priority score = reach x severity weight x evidence weight x impact / effort. Reach is the share of the view's sessions in the issue's clusters; severity weight high 3, medium 2, low 1; evidence weight supported 1.0, hypothesis 0.7, inconclusive 0.4, weakened 0. **Impact and effort (1-5) are uncalibrated agent judgements, not measured business outcomes.**

| # | ID | Recommendation | Issue | Score | Calculation | Evidence status | Decision |
|---|---|---|---|---|---|---|---|
| 1 | REC-001 | Keep the notice banner clear of the home financials call-to-action | ISS-001 | 0.171 | 0.057 x 2 x 1 x 3/2 | supported | approve |
| 2 | REC-006 | Return close company results for longer or reworded home searches | ISS-002 | 0.152 | 0.057 x 2 x 1 x 4/3 | supported | approve |
| 3 | REC-016 | Keep chosen financials filters across in-app navigation | ISS-004 | 0.129 | 0.086 x 1 x 1 x 3/2 | supported | approve |
| 4 | REC-003 | Record banner state changes before acting on intent | ISS-001 | 0.091 | 0.057 x 2 x 0.4 x 2/1 | inconclusive | needs_evidence |
| 5 | REC-011 | Investigate and stabilise the export route on the financials page | ISS-003 | 0.076 | 0.057 x 1 x 1 x 4/3 | supported | needs_evidence |
| 6 | REC-017 | Define and signal filter behaviour when a company is reopened from search | ISS-004 | 0.060 | 0.086 x 1 x 0.7 x 2/2 | hypothesis | needs_evidence |
| 7 | REC-021 | Show a clear wait state and a retry path for the financials data request | ISS-005 | 0.060 | 0.057 x 1 x 0.7 x 3/2 | hypothesis | approve |
| 8 | REC-002 | Give the notice banner a clear, responsive dismiss control | ISS-001 | 0.046 | 0.057 x 2 x 0.4 x 2/2 | inconclusive | needs_evidence |
| 9 | REC-008 | Record query text before acting on the series of searches | ISS-002 | 0.046 | 0.057 x 2 x 0.4 x 2/2 | inconclusive | needs_evidence |
| 10 | REC-012 | Show a clear message and retry option after a failed export | ISS-003 | 0.040 | 0.057 x 1 x 0.7 x 2/2 | hypothesis | needs_evidence |
| 11 | REC-022 | Record why the financials data request ends, to separate exit aborts from failures | ISS-005 | 0.040 | 0.057 x 1 x 0.7 x 2/2 | hypothesis | needs_evidence |
| 12 | REC-007 | Show a clear searching state on the home search (low priority) | ISS-002 | 0.000 | 0.057 x 2 x 0 x 1/2 | weakened | reject |
| 13 | REC-018 | Add response logging for the financials nav link on the help page | ISS-004 | 0.000 | 0.086 x 1 x 0 x 1/1 | weakened | reject |

<div class="figure"><svg xmlns="http://www.w3.org/2000/svg" width="660" height="388" role="img" aria-label="Priority score by recommendation (x1000)"><text x="0" y="14" font-size="13" font-weight="700">Priority score by recommendation (x1000)</text><rect x="400" y="24" width="10" height="10" fill="#234b3f"/><text x="415" y="33" font-size="11">score</text><text x="535" y="33" font-size="11"></text><text x="0" y="58" font-size="10.5">REC-001 (supported)</text><rect x="300" y="46" width="280" height="9" fill="#234b3f"/><rect x="300" y="56" width="1" height="9" fill="#d08a3a"/><text x="585" y="61" font-size="10">171 / 0</text><text x="0" y="84" font-size="10.5">REC-006 (supported)</text><rect x="300" y="72" width="249" height="9" fill="#234b3f"/><rect x="300" y="82" width="1" height="9" fill="#d08a3a"/><text x="554" y="87" font-size="10">152 / 0</text><text x="0" y="110" font-size="10.5">REC-016 (supported)</text><rect x="300" y="98" width="211" height="9" fill="#234b3f"/><rect x="300" y="108" width="1" height="9" fill="#d08a3a"/><text x="516" y="113" font-size="10">129 / 0</text><text x="0" y="136" font-size="10.5">REC-003 (inconclusive)</text><rect x="300" y="124" width="149" height="9" fill="#234b3f"/><rect x="300" y="134" width="1" height="9" fill="#d08a3a"/><text x="454" y="139" font-size="10">91 / 0</text><text x="0" y="162" font-size="10.5">REC-011 (supported)</text><rect x="300" y="150" width="124" height="9" fill="#234b3f"/><rect x="300" y="160" width="1" height="9" fill="#d08a3a"/><text x="429" y="165" font-size="10">76 / 0</text><text x="0" y="188" font-size="10.5">REC-017 (hypothesis)</text><rect x="300" y="176" width="98" height="9" fill="#234b3f"/><rect x="300" y="186" width="1" height="9" fill="#d08a3a"/><text x="403" y="191" font-size="10">60 / 0</text><text x="0" y="214" font-size="10.5">REC-021 (hypothesis)</text><rect x="300" y="202" width="98" height="9" fill="#234b3f"/><rect x="300" y="212" width="1" height="9" fill="#d08a3a"/><text x="403" y="217" font-size="10">60 / 0</text><text x="0" y="240" font-size="10.5">REC-002 (inconclusive)</text><rect x="300" y="228" width="75" height="9" fill="#234b3f"/><rect x="300" y="238" width="1" height="9" fill="#d08a3a"/><text x="380" y="243" font-size="10">46 / 0</text><text x="0" y="266" font-size="10.5">REC-008 (inconclusive)</text><rect x="300" y="254" width="75" height="9" fill="#234b3f"/><rect x="300" y="264" width="1" height="9" fill="#d08a3a"/><text x="380" y="269" font-size="10">46 / 0</text><text x="0" y="292" font-size="10.5">REC-012 (hypothesis)</text><rect x="300" y="280" width="65" height="9" fill="#234b3f"/><rect x="300" y="290" width="1" height="9" fill="#d08a3a"/><text x="370" y="295" font-size="10">40 / 0</text><text x="0" y="318" font-size="10.5">REC-022 (hypothesis)</text><rect x="300" y="306" width="65" height="9" fill="#234b3f"/><rect x="300" y="316" width="1" height="9" fill="#d08a3a"/><text x="370" y="321" font-size="10">40 / 0</text><text x="0" y="344" font-size="10.5">REC-007 (weakened)</text><rect x="300" y="332" width="1" height="9" fill="#234b3f"/><rect x="300" y="342" width="1" height="9" fill="#d08a3a"/><text x="305" y="347" font-size="10">0 / 0</text><text x="0" y="370" font-size="10.5">REC-018 (weakened)</text><rect x="300" y="358" width="1" height="9" fill="#234b3f"/><rect x="300" y="368" width="1" height="9" fill="#d08a3a"/><text x="305" y="373" font-size="10">0 / 0</text></svg></div>

### 1. REC-001: Keep the notice banner clear of the home financials call-to-action

| Field | Value |
|---|---|
| Issue and hypothesis | ISS-001 (Repeated clicks on the home notice banner); depends on HYP-001: The notice banner sits over the home financials call-to-action, so clicks aimed at that call-to-action land on the banner instead; visitors then reach the financials page through the top navigation link. |
| Priority | 0.1714 = reach 0.057 (4 sessions) x severity medium x evidence supported x impact 3 / effort 2 |
| Evidence | 8 supporting, 0 opposing evidence IDs; confidence medium |
| Problem | In the primary visits the notice banner is recorded covering the home financials call-to-action, and clicks land on the banner before visitors switch to the top navigation link. |
| Proposed change | Move the notice banner so it no longer overlaps home.cta.financials, for example as an inline strip above the page content, and keep the call-to-action reachable while the banner is shown. |
| Risks | The banner may draw less notice once moved, so important notices could be missed.; Click positions against the banner and call-to-action bounds are not yet available, so the overlap link is still an inference. |
| Missing evidence | Bounding boxes of the banner and of home.cta.financials to place the click position against both.; Visits without the cover event, set beside these visits, to see whether the repeated banner clicks disappear. |
| Success measure | Fewer home visits with repeated notice.banner clicks and more home visits that use home.cta.financials to reach the financials page, read from click and page transition records. |
| Test plan | Release the new banner placement to part of the home traffic while the rest keeps the current placement, then set the click and transition records of both groups beside each other; also record banner and call-to-action bounds to check the overlap. |
| Human decision | **approve** (prepared change T4): Viewport-cover and banner-click events appear across the primary visits. Moving the notice into the page flow (T4) is a reasonable controlled change, but the banner and call-to-action bounds and the click coordinates are still missing. Validate with overlap measurements and click and transition records. |

### 2. REC-006: Return close company results for longer or reworded home searches

| Field | Value |
|---|---|
| Issue and hypothesis | ISS-002 (Series of searches from the home page); depends on HYP-005: The home search may return no results for longer or differently worded queries that refer to an available company, so visitors retry until a shorter query returns it. |
| Priority | 0.1524 = reach 0.057 (4 sessions) x severity medium x evidence supported x impact 4 / effort 3 |
| Evidence | 8 supporting, 0 opposing evidence IDs; confidence medium |
| Problem | In primary visits, home searches return no results before a later search returns a result that is opened. Query text is not available, so the gap between queries and the company list is not shown directly. |
| Proposed change | Make the home search tolerate longer or reworded company queries, for example by also returning partial name and common name variant hits, and show suggested companies when a search would return nothing. |
| Risks | Looser search may return less relevant companies and add noise to results.; The hypothesis rests on events without query text; the empty results may concern companies not in the catalog. |
| Missing evidence | The query text behind each token is not available.; The list of companies the search can return is not available. |
| Success measure | A lower share of home searches with no results and fewer searches per visit before a result is opened, set beside the current version. |
| Test plan | Before the test, review a sample of logged query text, collected with privacy care, to check the queries name available companies. Then run a split test on the home search and track the no-result rate, searches before a result is opened, and the result open rate. |
| Human decision | **approve** (prepared change T3): Repeated searches followed by a result and an opened result support investigating search matching (T3). Query text and catalogue matching are missing, so test the matching change and the relevance of results rather than assuming every empty result was a defect. |

### 3. REC-016: Keep chosen financials filters across in-app navigation

| Field | Value |
|---|---|
| Issue and hypothesis | ISS-004 (Filter state lost on the financials page); depends on HYP-013: The financials page may not keep chosen filters when it is left and reopened through in-app navigation, so filters reset on return and the period filter has to be set again. |
| Priority | 0.1286 = reach 0.086 (6 sessions) x severity low x evidence supported x impact 3 / effort 2 |
| Evidence | 11 supporting, 0 opposing evidence IDs; confidence medium |
| Problem | After leaving financials for the help page and returning, a state_loss record is logged and the period filter is set again. |
| Proposed change | Store the active statement tab and period filter for the current company (for example in the URL or session storage) and restore them when financials is reopened through in-app navigation. |
| Risks | Restored filters may surprise people who expect a default view, especially for a different company.; The hypothesis rests on a small set of visits; full timelines of stored filter values are still missing. |
| Missing evidence | Full session timelines showing whether URL or stored filter values exist before and after the return.; Visits that leave and return to financials without a state_loss record. |
| Success measure | Fewer state_loss records and fewer repeated period filter changes after a return to financials from the help page. |
| Test plan | Release the change to part of the traffic and set the state_loss rate and repeated filter changes after a return beside the visits without the change; review full timelines for restored values. |
| Human decision | **approve** (prepared change T2): Several visits show statement-choice changes followed by state_loss and further choice changes. Keeping the choices (T2) is a reasonable change. Validate restoration across in-app navigation, company changes and fresh visits. |

### 4. REC-003: Record banner state changes before acting on intent

| Field | Value |
|---|---|
| Issue and hypothesis | ISS-001 (Repeated clicks on the home notice banner); depends on HYP-003: The repeated banner clicks may be intended use, for example dismissing or expanding the notice, and not a sign of difficulty. |
| Priority | 0.0914 = reach 0.057 (4 sessions) x severity medium x evidence inconclusive x impact 2 / effort 1 |
| Evidence | 4 supporting, 4 opposing evidence IDs; confidence low |
| Problem | The repeated banner clicks may be intended use, such as dismissing or expanding the notice, and the evidence holds no banner state events to tell these apart. |
| Proposed change | Add tracking events for banner dismissed and banner expanded states, so each banner click can be linked to a state change or to no change. |
| Risks | Extra tracking adds data volume and needs a privacy check.; The added events may still not separate intended use from difficulty. |
| Missing evidence | Banner state events, such as dismissed or expanded, after each click. |
| Success measure | Banner state events present for each banner click in new home visits, so the share of clicks with no state change can be reported. |
| Test plan | Ship the tracking events, collect a period of home visits, and review whether repeated banner clicks line up with state changes before choosing among the other changes. |
| Human decision | **needs_evidence** (prepared change none): Banner state transitions are not recorded; first determine whether the repeated clicks are intended behaviour. |

### 5. REC-011: Investigate and stabilise the export route on the financials page

| Field | Value |
|---|---|
| Issue and hypothesis | ISS-003 (Failed exports on the financials page); depends on HYP-009: The export route intermittently returns a server error, so download attempts fail until a later attempt in the same visit receives a success status. |
| Priority | 0.0762 = reach 0.057 (4 sessions) x severity low x evidence supported x impact 4 / effort 3 |
| Evidence | 10 supporting, 0 opposing evidence IDs; confidence medium |
| Problem | Export requests ended with an error status and download results failed in these visits, until a later attempt in the same visit succeeded. |
| Proposed change | Review server logs for the export route at the times of the failed requests, fix the error path found there, and consider a limited automatic retry for error responses on this route. |
| Risks | Server logs may not hold the failing requests, leaving the source of the errors unclear.; An automatic retry could hide an ongoing server fault or add load to the route.; The evidence covers a small set of visits, so how often the route fails overall is not known. |
| Missing evidence | Server-side logs or error details for the export route at the time of the failed requests.; Export request outcomes from other visits on the financials page, to see how often the route fails. |
| Success measure | A higher download success rate and fewer failed export requests on the financials page after the change, set beside the period before it. |
| Test plan | Fetch the download success rate and request failure rate for the financials page before release, ship the fix to a share of traffic, and track both rates for the visits with and without the change. A person reviews the results before wider rollout. |
| Human decision | **needs_evidence** (prepared change none): Server-side export logs and error details are missing. This is an investigation and instrumentation item, not a prepared change. |

### 6. REC-017: Define and signal filter behaviour when a company is reopened from search

| Field | Value |
|---|---|
| Issue and hypothesis | ISS-004 (Filter state lost on the financials page); depends on HYP-014: In the search-return visits, reopening financials from a search result may start a fresh company view where a filter reset is the intended behaviour, so the state_loss record there may not reflect a user-facing loss. |
| Priority | 0.0600 = reach 0.086 (6 sessions) x severity low x evidence hypothesis x impact 2 / effort 2 |
| Evidence | 3 supporting, 1 opposing evidence IDs; confidence low |
| Problem | In search-return visits a state_loss record is logged after reopening financials from search, but it is unclear whether a reset is intended there. |
| Proposed change | Agree a product rule for reopening the same company from search. If filters should persist, apply the filter restore change to this path; if not, show a short notice that filters were reset to the default. |
| Risks | The state_loss record here may not reflect a user-facing loss, so the change may address no real problem.; A reset notice adds visual noise if few people rely on earlier filters. |
| Missing evidence | Filter change records earlier in the search-return visits.; The intended filter behaviour when a company is reopened from search. |
| Success measure | A written rule exists for this path, and state_loss records on the search-return path match that rule. |
| Test plan | Check for filter change records earlier in search-return visits, document the intended rule, then run a usability check on reopening a company from search with and without the notice. |
| Human decision | **needs_evidence** (prepared change none): The intended statement-choice behaviour after reopening the company from search is not defined yet. |

### 7. REC-021: Show a clear wait state and a retry path for the financials data request

| Field | Value |
|---|---|
| Issue and hypothesis | ISS-005 (Long wait then exit on the financials page); depends on HYP-017: The financials data request took a long time and ended without a success status, so the statement data may not have appeared before the visitor left. In the visits used for contrast the same request ended with a success status and goal events followed. |
| Priority | 0.0600 = reach 0.057 (4 sessions) x severity low x evidence hypothesis x impact 3 / effort 2 |
| Evidence | 8 supporting, 0 opposing evidence IDs; confidence medium |
| Problem | In the struggling visits the financials data request ended without a success status and the visitor left; in the visits used for contrast the request succeeded and goal events followed. What was on screen during the wait is not recorded. |
| Proposed change | Proposed: show a visible wait indicator while statement data is requested, and if the request ends without a success status show a short message with a retry action. Separately, review server timing for the financials data route. |
| Risks | Server records for these visits are missing; the wait may not be the reason visitors left.; A wait indicator may add visual noise for visitors whose data arrives quickly.; If requests end only at page exit, a retry message would rarely be seen. |
| Missing evidence | Whether a loading state, error message or statement content was on screen during the wait.; Server-side timing and error records for the financials data route in these visits.; The full session histories, since only selected events are stored here. |
| Success measure | A higher share of financials visits where the data request ends with a success status and a statement goal event follows, and a lower share that end with reason left after an unsuccessful request. |
| Test plan | Release behind a flag to a portion of financials visits, set beside visits without the change. Record request duration, end status, retry clicks and goal events. A person reviews the results before any wider release. |
| Human decision | **approve** (prepared change T1): The statements request ends without success in the struggling visits, while contrast visits show success and later goal events. Loading feedback (T1) is reasonable to test, but request duration and the actual screen state remain unknown. |

### 8. REC-002: Give the notice banner a clear, responsive dismiss control

| Field | Value |
|---|---|
| Issue and hypothesis | ISS-001 (Repeated clicks on the home notice banner); depends on HYP-002: The banner may offer no visible reaction to a click, such as a dismiss or expand action that does not respond, which could lead visitors to click it again. |
| Priority | 0.0457 = reach 0.057 (4 sessions) x severity medium x evidence inconclusive x impact 2 / effort 2 |
| Evidence | 4 supporting, 0 opposing evidence IDs; confidence low |
| Problem | Repeated banner clicks appear in the primary visits, and the selected evidence does not show whether the banner reacts to them. |
| Proposed change | After checking full timelines for ui_response records, add a visible dismiss control to the banner that gives immediate visual feedback when clicked. |
| Risks | This hypothesis is inconclusive; the banner may already react to clicks, which would make the change of little use.; Visitors may dismiss a notice they need to read. |
| Missing evidence | Full session timelines rather than selected evidence, to check for ui_response records after the banner clicks.; Whether the banner exposes a dismiss or expand control at the clicked position. |
| Success measure | More notice.banner clicks followed by a ui_response record and fewer repeated banner clicks per visit. |
| Test plan | Review full timelines and banner markup first; if no response is found, release the dismiss control to part of the traffic and set its click response records beside those of the current banner. |
| Human decision | **needs_evidence** (prepared change none): The existing banner response and dismiss behaviour need to be inspected first. |

### 9. REC-008: Record query text before acting on the series of searches

| Field | Value |
|---|---|
| Issue and hypothesis | ISS-002 (Series of searches from the home page); depends on HYP-007: Visitors may be looking up several different items on purpose, with no difficulty involved. |
| Priority | 0.0457 = reach 0.057 (4 sessions) x severity medium x evidence inconclusive x impact 2 / effort 2 |
| Evidence | 3 supporting, 4 opposing evidence IDs; confidence low |
| Problem | It is unclear whether the series of searches reflects difficulty or deliberate lookups of several items, as query text is not recorded. |
| Proposed change | Log query text, or a privacy-safe form of it, together with the company opened, so analysts can see whether earlier queries refer to the opened company. |
| Risks | Query logging can capture personal data and needs a privacy review.; Extra logging adds work without a direct change for visitors. |
| Missing evidence | Query text and any stated intent are not available. |
| Success measure | Analysts can classify earlier queries in flagged visits as referring to the opened company or to other items. |
| Test plan | Enable logging for a limited period, review a sample of flagged visits, and update the related hypothesis statuses from what the logs show. |
| Human decision | **needs_evidence** (prepared change none): Query text is not available; any query logging would first need a privacy review. |

### 10. REC-012: Show a clear message and retry option after a failed export

| Field | Value |
|---|---|
| Issue and hypothesis | ISS-003 (Failed exports on the financials page); depends on HYP-010: After a failed export, the page may show no clear message, which could explain why visitors clicked the download button again in the same page load. |
| Priority | 0.0400 = reach 0.057 (4 sessions) x severity low x evidence hypothesis x impact 2 / effort 2 |
| Evidence | 4 supporting, 0 opposing evidence IDs; confidence low |
| Problem | After a failed download result, visitors clicked the download button again in the same page load. Whether any message was shown is not recorded in the evidence. |
| Proposed change | After a failed export, show a short visible message stating the download did not complete, with a retry button placed near the download control. |
| Risks | The page may already show a message; the timelines hold selected events only.; A message does not fix failing requests and may add retries against an unstable route. |
| Missing evidence | UI response or message events after the failed download results; the timelines hold selected evidence only, so their absence here says nothing. |
| Success measure | Visible UI response events recorded after failed download results, and fewer repeated download clicks per visit that end without a successful download. |
| Test plan | Check existing UI response records after failed downloads before building. If no such records appear, release the message to a share of traffic and track repeat clicks and download results for visits with and without it. |
| Human decision | **needs_evidence** (prepared change none): The existing export error feedback must be inspected before adding another message. |

### 11. REC-022: Record why the financials data request ends, to separate exit aborts from failures

| Field | Value |
|---|---|
| Issue and hypothesis | ISS-005 (Long wait then exit on the financials page); depends on HYP-018: Visitors may have left on purpose, and the request may have been cut off by the page closing, which would record it as ending without a success status right at exit. |
| Priority | 0.0400 = reach 0.057 (4 sessions) x severity low x evidence hypothesis x impact 2 / effort 2 |
| Evidence | 4 supporting, 0 opposing evidence IDs; confidence low |
| Problem | The struggling visits show the data request ending without a success status right before the session ended with reason left, but the events do not show whether the browser cut the request off at exit or it failed first. |
| Proposed change | Proposed: add event fields that record whether the request was aborted by page exit, timed out, or returned an error, plus scroll and click activity on the financials page during the wait. |
| Risks | Extra tracking adds data volume and needs a privacy review.; Abort signals sent at page exit may themselves be lost in some browsers. |
| Missing evidence | Whether the request was aborted by the browser on exit or ended for another reason.; Any scroll, click or reading activity on the financials page during the wait. |
| Success measure | Unsuccessful financials data requests can be grouped by end reason, so the share ending at exit can be told apart from server failures in later analysis. |
| Test plan | Add the fields in a staging build, simulate exits, timeouts and errors to check each is recorded, then collect live data for a set period and have a person review the grouped end reasons against both hypotheses. |
| Human decision | **needs_evidence** (prepared change none): Request aborts need to be distinguished from server failures and intentional exits. |

### 12. REC-007: Show a clear searching state on the home search (low priority)

| Field | Value |
|---|---|
| Issue and hypothesis | ISS-002 (Series of searches from the home page); depends on HYP-006: Slow search responses may lead visitors to resubmit searches. |
| Priority | 0.0000 = reach 0.057 (4 sessions) x severity medium x evidence weakened x impact 1 / effort 2 |
| Evidence | 0 supporting, 8 opposing evidence IDs; confidence low |
| Problem | Slow search responses were proposed as a reason for repeated searches, but the recorded response follows the search click with a small delay, which weakens this idea. |
| Proposed change | Keep a visible searching indicator while a search is pending; give priority to other changes before this. |
| Risks | Little expected effect, as the hypothesis is weakened.; Work spent here may delay changes with stronger support. |
| Missing evidence | Timing of what was rendered on screen after each search is not recorded. |
| Success measure | Repeated searches per visit fall while search response delay stays stable. |
| Test plan | Record on-screen render timing after each search before building; run the change only if that timing shows long waits. |
| Human decision | **reject** (prepared change none): The slow-search hypothesis is weakened by the existing search-result and UI-response events, which show small recorded delays. |

### 13. REC-018: Add response logging for the financials nav link on the help page

| Field | Value |
|---|---|
| Issue and hypothesis | ISS-004 (Filter state lost on the financials page); depends on HYP-015: The financials nav link on the help page might not respond as expected and could load a default view instead of the earlier view. |
| Priority | 0.0000 = reach 0.086 (6 sessions) x severity low x evidence weakened x impact 1 / effort 1 |
| Evidence | 1 supporting, 4 opposing evidence IDs; confidence low |
| Problem | It is not clear from the selected records alone whether the nav link on the help page loads the earlier view or a default view. |
| Proposed change | Log client errors and the loaded filter state when the financials nav link is used from the help page, to separate this path from filter storage. |
| Risks | Extra logging may add noise with little gain, as current records already show a response on return. |
| Missing evidence | Client error records around the return to financials. |
| Success measure | Each return through the nav link has a navigation response, a financials request and a recorded filter state. |
| Test plan | Enable the logging for a review period and inspect returns from the help page for missing responses or client errors. |
| Human decision | **reject** (prepared change none): Existing navigation-response and statements-request evidence weakens the hypothesis that the help-page navigation link fails to respond. |

## 13. Human review and decision audit

The project owner made the 13 decisions and, by written instruction, had them recorded programmatically through `review.append_decision`, the same validated path the dashboard uses (script `demo/v2/review/record_decisions_2026-12-06.py`). The JSONL file was never edited directly.

| Seq | Time (UTC) | Recommendation | Decision | Prepared change | Reason |
|---|---|---|---|---|---|
| 1 | 2026-12-06T16:49:51+00:00 | REC-001 | approve | T4 | Viewport-cover and banner-click events appear across the primary visits. Moving the notice into the page flow (T4) is a reasonable controlled change, but the banner and call-to-action bounds and the click coordinates are still missing. Validate with overlap measurements and click and transition records. |
| 2 | 2026-12-06T16:49:51+00:00 | REC-006 | approve | T3 | Repeated searches followed by a result and an opened result support investigating search matching (T3). Query text and catalogue matching are missing, so test the matching change and the relevance of results rather than assuming every empty result was a defect. |
| 3 | 2026-12-06T16:49:51+00:00 | REC-016 | approve | T2 | Several visits show statement-choice changes followed by state_loss and further choice changes. Keeping the choices (T2) is a reasonable change. Validate restoration across in-app navigation, company changes and fresh visits. |
| 4 | 2026-12-06T16:49:51+00:00 | REC-021 | approve | T1 | The statements request ends without success in the struggling visits, while contrast visits show success and later goal events. Loading feedback (T1) is reasonable to test, but request duration and the actual screen state remain unknown. |
| 5 | 2026-12-06T16:49:51+00:00 | REC-003 | needs_evidence | - | Banner state transitions are not recorded; first determine whether the repeated clicks are intended behaviour. |
| 6 | 2026-12-06T16:49:51+00:00 | REC-011 | needs_evidence | - | Server-side export logs and error details are missing. This is an investigation and instrumentation item, not a prepared change. |
| 7 | 2026-12-06T16:49:52+00:00 | REC-017 | needs_evidence | - | The intended statement-choice behaviour after reopening the company from search is not defined yet. |
| 8 | 2026-12-06T16:49:52+00:00 | REC-002 | needs_evidence | - | The existing banner response and dismiss behaviour need to be inspected first. |
| 9 | 2026-12-06T16:49:52+00:00 | REC-008 | needs_evidence | - | Query text is not available; any query logging would first need a privacy review. |
| 10 | 2026-12-06T16:49:52+00:00 | REC-012 | needs_evidence | - | The existing export error feedback must be inspected before adding another message. |
| 11 | 2026-12-06T16:49:52+00:00 | REC-022 | needs_evidence | - | Request aborts need to be distinguished from server failures and intentional exits. |
| 12 | 2026-12-06T16:49:52+00:00 | REC-007 | reject | - | The slow-search hypothesis is weakened by the existing search-result and UI-response events, which show small recorded delays. |
| 13 | 2026-12-06T16:49:52+00:00 | REC-018 | reject | - | Existing navigation-response and statements-request evidence weakens the hypothesis that the help-page navigation link fails to respond. |

**Hash-chain verification.** `review.read_log()` re-verified all 13 lines when this report was built: each line's sha256 matches its content, each line holds the previous line's hash, every entry is bound to the current workflow result (`bb930cd9f4543d1e`) and to its recommendation's hash. Any edit, deletion or reordering would stop the report build.

**Approval boundary.** `approved_improvements()` returns only changes named by an approval for the current workflow: T2 (keep_selection), T1 (loading_feedback), T3 (name_search), T4 (notice_in_flow). Rejected and needs-more-evidence decisions cannot name a change, so they activate nothing. REC-011 (export investigation) is an instrumentation item with no prepared change.

**Why some were deferred or rejected.** Seven recommendations need evidence the events do not hold (banner state transitions, server export logs, intended behaviour after reopening, query text under a privacy review, existing error feedback, the difference between aborts and failures). REC-007 and REC-018 were rejected because existing events weaken their hypotheses.

## 14. Release 1.1 implementation

Each change lives in the site behind its approved switch, read from the automation-only demo switch, which accepts improvements only for release 1.1. Release 1.0 behaviour is unchanged (tested).

### T1: Loading feedback and retry (REC-021)

`FinancialsPage.tsx`: while the statements load, a `role=status`, `aria-busy` notice ('Loading statements... This can take a few seconds.') appears only after 300 ms, so a fast load never flashes it. A failed load shows an alert and a **Try again** button that repeats the request; release 1.0 keeps its 'Reload the page' message. The spinner stops under reduced motion. Tests: notice shown while held, no flash on a fast load, 503 then retry then 200, release 1.0 unchanged.

<div class="figure pair"><div class="shot"><img src="../final/screenshots/site_11_t1_loading.png" alt="Release 1.1, T1: a loading notice appears when the statements take longer than 300 ms (request held by a browser route)."><div class="caption">Figure: Release 1.1, T1: a loading notice appears when the statements take longer than 300 ms (request held by a browser route).</div></div><div class="shot"><img src="../final/screenshots/site_11_t1_retry.png" alt="Release 1.1, T1: after a failed load (a 503 served by a browser route) the page offers Try again."><div class="caption">Figure: Release 1.1, T1: after a failed load (a 503 served by a browser route) the page offers Try again.</div></div></div>

### T2: Keep statement choices (REC-016)

`Statements.tsx`: the chosen statement and period are kept in page memory per company ticker, so returning to Financials within the visit restores them; another company would start from its defaults; a fresh page load (a new visit) starts from the defaults, so no stale choices survive. Tests: kept after Support, no `state_loss`, defaults after reload.

<div class="figure shot"><img src="../final/screenshots/site_11_t2_kept_choices.png" alt="Release 1.1, T2: after a visit to Support, Balance sheet and Quarterly are still chosen."><div class="caption">Figure: Release 1.1, T2: after a visit to Support, Balance sheet and Quarterly are still chosen.</div></div>

### T3: Company search matching (REC-006)

`phrases.ts`: the exact ticker always matches; with T3 the name, the name with 'Ltd' or 'Limited', a trailing full stop or comma, and the start of the name or ticker (3 or more letters) also match. Words from the middle of the name, unrelated names and queries shorter than 3 letters do not. With one fictional company, precision and recall are checked by unit tests over 10 should-match and 13 should-not-match queries. The tracker still sends only phrase codes.

<div class="figure pair"><div class="shot"><img src="../final/screenshots/site_10_search_name.png" alt="Release 1.0: a search by company name finds nothing (planted problem P4)."><div class="caption">Figure: Release 1.0: a search by company name finds nothing (planted problem P4).</div></div><div class="shot"><img src="../final/screenshots/site_11_t3_search_name.png" alt="Release 1.1, T3: the same kind of name search now finds the company."><div class="caption">Figure: Release 1.1, T3: the same kind of name search now finds the company.</div></div></div>

<div class="figure shot"><img src="../final/screenshots/site_11_t3_no_match.png" alt="Release 1.1, T3: a word from the middle of the name still finds nothing (no broad matching)."><div class="caption">Figure: Release 1.1, T3: a word from the middle of the name still finds nothing (no broad matching).</div></div>

### T4: Notice in the page flow (REC-001)

`NoticeBanner.tsx`: the notice is a normal block in the page flow (`role=note`) with a **Dismiss** button whose accessible name is 'Dismiss the figures notice'; no fixed layer remains, so nothing covers the main button. Tests: on a phone the main button is reached at its centre with no `viewport_cover`; on desktop the notice is dismissed by keyboard.

<div class="figure pair"><div class="shot"><img src="../final/screenshots/site_10_mobile_notice.png" alt="Release 1.0 on a phone with the planted notice (P5): its clear layer lies over the main button."><div class="caption">Figure: Release 1.0 on a phone with the planted notice (P5): its clear layer lies over the main button.</div></div><div class="shot"><img src="../final/screenshots/site_11_t4_notice_in_flow.png" alt="Release 1.1, T4: the notice sits in the page flow with a Dismiss button; the main button is free."><div class="caption">Figure: Release 1.1, T4: the notice sits in the page flow with a Dismiss button; the main button is free.</div></div></div>

## 15. Before/after results

Before: `RUN-YGXW4TC32GOAXT2MD7KPHTXWNS`; after: `RUN-5FOFQBPFX4UVD3PUW6F4DG6EA2`; same plan `0f16e9a126342340`, units and seeds. Valid in both runs: 70 of 70 visits. Changes on after review: T2, T1, T3, T4. Verdict thresholds were fixed before the run.

| Problem | Change | Rule | Problem visits with rule | Normal visits with rule | Goal reached | Pairs | Verdict | Why |
|---|---|---|---|---|---|---|---|---|
| P1 Slow statements, no loading feedback | T1 | S08 | 4/4 -> 0/4 | 0/4 -> 0/4 | 0/4 -> 4/4 | 4 | **improved** | signal at most half as often, normal visits not worse, cause applied, goal not lower |
| P2 First tab click ignored | none | S02 | 4/4 -> 4/4 | 0/4 -> 0/4 | 4/4 -> 4/4 | 4 | **persisted** | the signal fell by less than half |
| P3 Statement choices lost after visiting Support | T2 | S12 | 4/4 -> 0/4 | 0/4 -> 0/4 | 4/4 -> 4/4 | 4 | **improved** | signal at most half as often, normal visits not worse, cause applied, goal not lower |
| P4 Search by company name finds nothing | T3 | S04 | 4/4 -> 0/4 | 0/4 -> 0/4 | 4/4 -> 4/4 | 4 | **improved** | signal at most half as often, normal visits not worse, cause applied, goal not lower |
| P4 Search by company name finds nothing | T3 | S03 | 4/4 -> 0/4 | 0/4 -> 0/4 | 4/4 -> 4/4 | 4 | **improved** | signal at most half as often, normal visits not worse, cause applied, goal not lower |
| P5 Notice layer covers the main button on phones | T4 | S02 | 4/4 -> 0/4 | 0/4 -> 0/4 | 4/4 -> 4/4 | 4 | **improved** | signal at most half as often, normal visits not worse, cause applied, goal not lower |
| P5 Notice layer covers the main button on phones | T4 | S01 | 4/4 -> 0/4 | 0/4 -> 0/4 | 4/4 -> 4/4 | 4 | **improved** | signal at most half as often, normal visits not worse, cause applied, goal not lower |
| P6 CSV export fails silently | none | S10 | 4/4 -> 4/4 | 0/4 -> 0/4 | 4/4 -> 4/4 | 4 | **persisted** | the signal fell by less than half |

<div class="figure"><svg xmlns="http://www.w3.org/2000/svg" width="640" height="258" role="img" aria-label="Problem visits with the expected rule: release 1.0 vs 1.1"><text x="0" y="14" font-size="13" font-weight="700">Problem visits with the expected rule: release 1.0 vs 1.1</text><rect x="360" y="24" width="10" height="10" fill="#234b3f"/><text x="375" y="33" font-size="11">release 1.0</text><rect x="490" y="24" width="10" height="10" fill="#d08a3a"/><text x="505" y="33" font-size="11">release 1.1</text><text x="0" y="58" font-size="11">P1 S08</text><rect x="200" y="46" width="200" height="9" fill="#234b3f"/><rect x="200" y="56" width="1" height="9" fill="#d08a3a"/><text x="405" y="61" font-size="10">100% / 0%</text><text x="0" y="84" font-size="11">P2 S02</text><rect x="200" y="72" width="200" height="9" fill="#234b3f"/><rect x="200" y="82" width="200" height="9" fill="#d08a3a"/><text x="405" y="87" font-size="10">100% / 100%</text><text x="0" y="110" font-size="11">P3 S12</text><rect x="200" y="98" width="200" height="9" fill="#234b3f"/><rect x="200" y="108" width="1" height="9" fill="#d08a3a"/><text x="405" y="113" font-size="10">100% / 0%</text><text x="0" y="136" font-size="11">P4 S04</text><rect x="200" y="124" width="200" height="9" fill="#234b3f"/><rect x="200" y="134" width="1" height="9" fill="#d08a3a"/><text x="405" y="139" font-size="10">100% / 0%</text><text x="0" y="162" font-size="11">P4 S03</text><rect x="200" y="150" width="200" height="9" fill="#234b3f"/><rect x="200" y="160" width="1" height="9" fill="#d08a3a"/><text x="405" y="165" font-size="10">100% / 0%</text><text x="0" y="188" font-size="11">P5 S02</text><rect x="200" y="176" width="200" height="9" fill="#234b3f"/><rect x="200" y="186" width="1" height="9" fill="#d08a3a"/><text x="405" y="191" font-size="10">100% / 0%</text><text x="0" y="214" font-size="11">P5 S01</text><rect x="200" y="202" width="200" height="9" fill="#234b3f"/><rect x="200" y="212" width="1" height="9" fill="#d08a3a"/><text x="405" y="217" font-size="10">100% / 0%</text><text x="0" y="240" font-size="11">P6 S10</text><rect x="200" y="228" width="200" height="9" fill="#234b3f"/><rect x="200" y="238" width="200" height="9" fill="#d08a3a"/><text x="405" y="243" font-size="10">100% / 100%</text></svg></div>

Interaction measures over the same problem visits (counts, with sample sizes):

| Change | Measure | Visits | Release 1.0 | Release 1.1 | Change | Relative |
|---|---|---|---|---|---|---|
| T4 notice (P5 problem visits) | viewport_cover events over the main button | 4 | 4 | 0 | -4 | -100% |
| T4 notice (P5 problem visits) | clicks caught by the notice layer | 4 | 12 | 0 | -12 | -100% |
| T4 notice (P5 problem visits) | clicks that reached the main button | 4 | 0 | 4 | +4 | n/a |
| T4 notice (P5 problem visits) | visits that reached Financials | 4 | 4 | 4 | +0 | +0% |
| T3 search (P4 problem visits) | searches submitted | 4 | 16 | 4 | -12 | -75% |
| T3 search (P4 problem visits) | searches with no result | 4 | 12 | 0 | -12 | -100% |
| T3 search (P4 problem visits) | searches with a result | 4 | 4 | 4 | +0 | +0% |
| T3 search (P4 problem visits) | results opened | 4 | 4 | 4 | +0 | +0% |
| T2 choices (P3 problem visits) | state_loss events | 4 | 4 | 0 | -4 | -100% |
| T2 choices (P3 problem visits) | statement or period changes | 4 | 16 | 8 | -8 | -50% |
| T1 loading (P1 problem visits) | statements requests that succeeded (200) | 4 | 0 | 4 | +4 | n/a |
| T1 loading (P1 problem visits) | statements requests ended without success | 4 | 4 | 0 | -4 | -100% |
| T1 loading (P1 problem visits) | visits that saw the loading notice (runner) | 4 | 0 | 4 | +4 | n/a |
| T1 loading (P1 problem visits) | visits that gave up waiting (runner) | 4 | 4 | 0 | -4 | -100% |

<div class="figure"><svg xmlns="http://www.w3.org/2000/svg" width="660" height="154" role="img" aria-label="T4 notice (P5 problem visits)"><text x="0" y="14" font-size="13" font-weight="700">T4 notice (P5 problem visits)</text><rect x="400" y="24" width="10" height="10" fill="#234b3f"/><text x="415" y="33" font-size="11">release 1.0</text><rect x="520" y="24" width="10" height="10" fill="#d08a3a"/><text x="535" y="33" font-size="11">release 1.1</text><text x="0" y="58" font-size="10.5">viewport_cover events over the main button</text><rect x="300" y="46" width="93" height="9" fill="#234b3f"/><rect x="300" y="56" width="1" height="9" fill="#d08a3a"/><text x="398" y="61" font-size="10">4 / 0</text><text x="0" y="84" font-size="10.5">clicks caught by the notice layer</text><rect x="300" y="72" width="280" height="9" fill="#234b3f"/><rect x="300" y="82" width="1" height="9" fill="#d08a3a"/><text x="585" y="87" font-size="10">12 / 0</text><text x="0" y="110" font-size="10.5">clicks that reached the main button</text><rect x="300" y="98" width="1" height="9" fill="#234b3f"/><rect x="300" y="108" width="93" height="9" fill="#d08a3a"/><text x="398" y="113" font-size="10">0 / 4</text><text x="0" y="136" font-size="10.5">visits that reached Financials</text><rect x="300" y="124" width="93" height="9" fill="#234b3f"/><rect x="300" y="134" width="93" height="9" fill="#d08a3a"/><text x="398" y="139" font-size="10">4 / 4</text></svg></div>

<div class="figure"><svg xmlns="http://www.w3.org/2000/svg" width="660" height="154" role="img" aria-label="T3 search (P4 problem visits)"><text x="0" y="14" font-size="13" font-weight="700">T3 search (P4 problem visits)</text><rect x="400" y="24" width="10" height="10" fill="#234b3f"/><text x="415" y="33" font-size="11">release 1.0</text><rect x="520" y="24" width="10" height="10" fill="#d08a3a"/><text x="535" y="33" font-size="11">release 1.1</text><text x="0" y="58" font-size="10.5">searches submitted</text><rect x="300" y="46" width="280" height="9" fill="#234b3f"/><rect x="300" y="56" width="70" height="9" fill="#d08a3a"/><text x="585" y="61" font-size="10">16 / 4</text><text x="0" y="84" font-size="10.5">searches with no result</text><rect x="300" y="72" width="210" height="9" fill="#234b3f"/><rect x="300" y="82" width="1" height="9" fill="#d08a3a"/><text x="515" y="87" font-size="10">12 / 0</text><text x="0" y="110" font-size="10.5">searches with a result</text><rect x="300" y="98" width="70" height="9" fill="#234b3f"/><rect x="300" y="108" width="70" height="9" fill="#d08a3a"/><text x="375" y="113" font-size="10">4 / 4</text><text x="0" y="136" font-size="10.5">results opened</text><rect x="300" y="124" width="70" height="9" fill="#234b3f"/><rect x="300" y="134" width="70" height="9" fill="#d08a3a"/><text x="375" y="139" font-size="10">4 / 4</text></svg></div>

<div class="figure"><svg xmlns="http://www.w3.org/2000/svg" width="660" height="102" role="img" aria-label="T2 choices (P3 problem visits)"><text x="0" y="14" font-size="13" font-weight="700">T2 choices (P3 problem visits)</text><rect x="400" y="24" width="10" height="10" fill="#234b3f"/><text x="415" y="33" font-size="11">release 1.0</text><rect x="520" y="24" width="10" height="10" fill="#d08a3a"/><text x="535" y="33" font-size="11">release 1.1</text><text x="0" y="58" font-size="10.5">state_loss events</text><rect x="300" y="46" width="70" height="9" fill="#234b3f"/><rect x="300" y="56" width="1" height="9" fill="#d08a3a"/><text x="375" y="61" font-size="10">4 / 0</text><text x="0" y="84" font-size="10.5">statement or period changes</text><rect x="300" y="72" width="280" height="9" fill="#234b3f"/><rect x="300" y="82" width="140" height="9" fill="#d08a3a"/><text x="585" y="87" font-size="10">16 / 8</text></svg></div>

<div class="figure"><svg xmlns="http://www.w3.org/2000/svg" width="660" height="154" role="img" aria-label="T1 loading (P1 problem visits)"><text x="0" y="14" font-size="13" font-weight="700">T1 loading (P1 problem visits)</text><rect x="400" y="24" width="10" height="10" fill="#234b3f"/><text x="415" y="33" font-size="11">release 1.0</text><rect x="520" y="24" width="10" height="10" fill="#d08a3a"/><text x="535" y="33" font-size="11">release 1.1</text><text x="0" y="58" font-size="10.5">statements requests that succeeded (200)</text><rect x="300" y="46" width="1" height="9" fill="#234b3f"/><rect x="300" y="56" width="280" height="9" fill="#d08a3a"/><text x="585" y="61" font-size="10">0 / 4</text><text x="0" y="84" font-size="10.5">statements requests ended without success</text><rect x="300" y="72" width="280" height="9" fill="#234b3f"/><rect x="300" y="82" width="1" height="9" fill="#d08a3a"/><text x="585" y="87" font-size="10">4 / 0</text><text x="0" y="110" font-size="10.5">visits that saw the loading notice (runner)</text><rect x="300" y="98" width="1" height="9" fill="#234b3f"/><rect x="300" y="108" width="280" height="9" fill="#d08a3a"/><text x="585" y="113" font-size="10">0 / 4</text><text x="0" y="136" font-size="10.5">visits that gave up waiting (runner)</text><rect x="300" y="124" width="280" height="9" fill="#234b3f"/><rect x="300" y="134" width="1" height="9" fill="#d08a3a"/><text x="585" y="139" font-size="10">4 / 0</text></svg></div>

| Role | Visits | Goal reached 1.0 | Goal reached 1.1 | Completed 1.0 | Completed 1.1 |
|---|---|---|---|---|---|
| problem | 24 | 20 | 24 | 20 | 24 |
| normal | 24 | 24 | 24 | 24 | 24 |
| lookalike | 12 | 0 | 0 | 8 | 8 |
| baseline | 10 | 0 | 0 | 10 | 10 |

| Planted problem | Problem visits | Goal reached 1.0 | Goal reached 1.1 |
|---|---|---|---|
| P1 | 4 | 0 | 4 |
| P2 | 4 | 4 | 4 |
| P3 | 4 | 4 | 4 |
| P4 | 4 | 4 | 4 |
| P5 | 4 | 4 | 4 |
| P6 | 4 | 4 | 4 |

**Regressions** (a rule newly firing in a normal, look-alike or baseline visit): none.

Data quality: before {'valid': 70, 'incomplete': 0, 'invalid': 0, 'no_events': 0}; after {'valid': 70, 'incomplete': 0, 'invalid': 0, 'no_events': 0}. End reasons: {'before': {'completed': 62, 'left': 8}, 'after': {'completed': 66, 'left': 4}}.

**Limitations and confidence.** Four problem visits per planted problem: these counts show whether the modelled signal went away under identical conditions, not how often real visitors would benefit; no significance is claimed. P2 and P6 had no approved change and are expected to persist. An 'improved' verdict means the planted signal stopped for these synthetic visitors; it does not prove the agents' hypothesis, because the authors planted the cause and wrote the change.

## 16. Quality assurance

Executed 2026-12-06 22:50-23:00 IST on revision `cba7fb2` (Windows, Python 3.12, Node 24, Chromium). Every count below is copied from the tool's own summary line.

| Suite | Command | Result |
|---|---|---|
| Python (pytest -W error, full suite incl. Chromium browser tests) | `python -m pytest -W error` | 1981 passed, 1 failed, 0 skipped. The failure, test_ten_visits_behave_the_same, is a pre-existing intermittent race (request_end recorded before page_view on a fast load); it also failed 1 of 6 runs with the site source from before the T1-T4 changes, and passed 2 of 3 isolated reruns. Not fixed, not hidden. |
| Frontend unit tests (vitest) | `npx vitest run` | 258 passed (7 files) |
| Type check | `npx tsc --noEmit` | exit 0 |
| Production build | `npm run build` | built; 304.5 kB JS, 6.0 kB CSS |
| Release 1.1 browser tests (T1-T4) | `pytest tests/test_site_demo_v2.py` | 16 passed (5 new for T1, T2, T4) |
| Agent store integrity | `python -m backend.precomputed verify (v1-v4)` | all four store versions intact |
| Preserved historical artefacts | `sha256sum -c preserved_artifacts_sha256.txt` | 152 of 152 unchanged |
| Decision log | `review.read_log() + independent chain recomputation` | 13 entries, chain intact, T1-T4 only |

Decision-log checks: chain re-verified at report build (section 13). Release validation: the release 1.1 runner verified every visit was stored with no gaps or rejections; `compare` refuses runs from different plans. Store integrity: `python -m backend.precomputed verify` reports the v4 store intact; the 152 historical artefacts hashed before this work (`demo/v2/final/preserved_artifacts_sha256.txt`) were re-checked unchanged.

## 17. Security and privacy

| Area | Position |
|---|---|
| Local-only | Site, API and dashboard bind to 127.0.0.1; nothing is deployed or published |
| Credentials | No API key is used or stored; agent sessions refuse to start if an API key variable is present; `.env` files are ignored |
| Event collection | Fixed vocabulary; no typed text; synthetic visitors only |
| Evidence access | Agents read bundles containing only the pack excerpt for their task; Bash and web access denied; the hidden plan and answer key never enter a bundle (isolation tests) |
| Repository review | Before archiving, the publication copy excludes databases, raw sessions, hidden data, virtual environments, caches and local paths, and is scanned for secrets |
| Non-production | An educational demonstration; not hardened, not load-tested, not for real visitors' data |

## 18. Limitations and future work

- Unresolved hypotheses: four remain at 'hypothesis', three 'inconclusive', two 'weakened'; seven recommendations wait for evidence.
- Missing instrumentation: component or element in clusters (G11); whether a clicked control was already selected; banner state; server-side export errors; navigation type (reload, back).
- Untested scenarios: failed statements request in the simulation; keyboard-only and assistive-technology journeys; multi-problem visits; other browsers and tablet sizes.
- Synthetic data: scripted visitors with modelled reactions; small samples; problems planted and changes prepared by the same authors.
- Not implemented: export error feedback (P6), the first-click fix for P2 (missed by the agents and never recommended), query logging (needs a privacy review).
- Agents: precomputed sessions, replayed; the V1 validator's restricted vocabulary clashed with the site's own 'Income statement' label; corrections receive only a reason code.

## 19. Conclusion

**What the demonstration shows.** Privacy-safe events and deterministic rules surfaced every planted problem in its problem visits and in no matched normal visit; evidence-bound agents explained five of the six from the evidence alone, citing only real evidence IDs; a person decided every recommendation with a recorded reason; and only the four approved changes were switched on in a release that was measured visit by visit against the baseline under identical conditions.

**What it does not show.** How real visitors behave; that the agents' reasoning is sound beyond validation and the hidden-key score; that any change would help real customers or a business; or statistical significance.

**Value of the workflow.** The evidence -> human approval -> controlled release chain keeps every step inspectable: each claim points at an event, each change at a decision, each decision at a hash, and each result at a rerun with the same seeds.

## 20. Appendix

### A. Scenario inventory

| Unit | Scenario | Role | Device | Persona |
|---|---|---|---|---|
| B-01 | B | baseline | desktop | P05 |
| B-02 | B | baseline | desktop | P01 |
| B-03 | B | baseline | desktop | P02 |
| B-04 | B | baseline | desktop | P05 |
| B-05 | B | baseline | desktop | P01 |
| B-06 | B | baseline | mobile | P02 |
| B-07 | B | baseline | mobile | P05 |
| B-08 | B | baseline | mobile | P10 |
| B-09 | B | baseline | mobile | P01 |
| B-10 | B | baseline | mobile | P02 |
| L1-desktop | L1 | lookalike | desktop | P05 |
| L1-mobile | L1 | lookalike | mobile | P10 |
| L2-desktop | L2 | lookalike | desktop | P01 |
| L2-mobile | L2 | lookalike | mobile | P01 |
| L3-desktop | L3 | lookalike | desktop | P02 |
| L3-mobile | L3 | lookalike | mobile | P02 |
| L4-desktop | L4 | lookalike | desktop | P05 |
| L4-mobile | L4 | lookalike | mobile | P05 |
| L5-desktop | L5 | lookalike | desktop | P01 |
| L5-mobile | L5 | lookalike | mobile | P10 |
| L6-desktop | L6 | lookalike | desktop | P02 |
| L6-mobile | L6 | lookalike | mobile | P01 |
| P1-pair1-normal | P1 | normal | desktop | P02 |
| P1-pair1-problem | P1 | problem | desktop | P02 |
| P1-pair2-normal | P1 | normal | desktop | P05 |
| P1-pair2-problem | P1 | problem | desktop | P05 |
| P1-pair3-normal | P1 | normal | mobile | P02 |
| P1-pair3-problem | P1 | problem | mobile | P02 |
| P1-pair4-normal | P1 | normal | mobile | P05 |
| P1-pair4-problem | P1 | problem | mobile | P05 |
| P2-pair1-normal | P2 | normal | desktop | P01 |
| P2-pair1-problem | P2 | problem | desktop | P01 |
| P2-pair2-normal | P2 | normal | desktop | P02 |
| P2-pair2-problem | P2 | problem | desktop | P02 |
| P2-pair3-normal | P2 | normal | mobile | P10 |
| P2-pair3-problem | P2 | problem | mobile | P10 |
| P2-pair4-normal | P2 | normal | mobile | P01 |
| P2-pair4-problem | P2 | problem | mobile | P01 |
| P3-pair1-normal | P3 | normal | desktop | P05 |
| P3-pair1-problem | P3 | problem | desktop | P05 |
| P3-pair2-normal | P3 | normal | desktop | P01 |
| P3-pair2-problem | P3 | problem | desktop | P01 |
| P3-pair3-normal | P3 | normal | mobile | P02 |
| P3-pair3-problem | P3 | problem | mobile | P02 |
| P3-pair4-normal | P3 | normal | mobile | P05 |
| P3-pair4-problem | P3 | problem | mobile | P05 |
| P4-pair1-normal | P4 | normal | desktop | P02 |
| P4-pair1-problem | P4 | problem | desktop | P02 |
| P4-pair2-normal | P4 | normal | desktop | P05 |
| P4-pair2-problem | P4 | problem | desktop | P05 |
| P4-pair3-normal | P4 | normal | mobile | P10 |
| P4-pair3-problem | P4 | problem | mobile | P10 |
| P4-pair4-normal | P4 | normal | mobile | P01 |
| P4-pair4-problem | P4 | problem | mobile | P01 |
| P5-pair1-normal | P5 | normal | mobile | P02 |
| P5-pair1-problem | P5 | problem | mobile | P02 |
| P5-pair2-normal | P5 | normal | mobile | P05 |
| P5-pair2-problem | P5 | problem | mobile | P05 |
| P5-pair3-normal | P5 | normal | mobile | P10 |
| P5-pair3-problem | P5 | problem | mobile | P10 |
| P5-pair4-normal | P5 | normal | mobile | P01 |
| P5-pair4-problem | P5 | problem | mobile | P01 |
| P6-pair1-normal | P6 | normal | desktop | P01 |
| P6-pair1-problem | P6 | problem | desktop | P01 |
| P6-pair2-normal | P6 | normal | desktop | P02 |
| P6-pair2-problem | P6 | problem | desktop | P02 |
| P6-pair3-normal | P6 | normal | mobile | P02 |
| P6-pair3-problem | P6 | problem | mobile | P02 |
| P6-pair4-normal | P6 | normal | mobile | P05 |
| P6-pair4-problem | P6 | problem | mobile | P05 |

### B. Event taxonomy

| Event type | Properties (allowed values) |
|---|---|
| session_start | see contract.json |
| session_end | see contract.json |
| page_view | see contract.json |
| page_hidden | see contract.json |
| click | see contract.json |
| ui_response | see contract.json |
| scroll_sample | see contract.json |
| filter_change | see contract.json |
| tab_change | see contract.json |
| client_error | see contract.json |
| layout_shift | see contract.json |
| goal_visible | see contract.json |
| help_open | see contract.json |
| search_submit | see contract.json |
| search_result | see contract.json |
| result_open | see contract.json |
| request_end | see contract.json |
| download_attempt | see contract.json |
| download_result | see contract.json |
| viewport_cover | see contract.json |
| state_loss | see contract.json |

### C. Recommendation matrix

| ID | Issue | Hypothesis status | Impact | Effort | Score | Decision | Change |
|---|---|---|---|---|---|---|---|
| REC-001 | ISS-001 | supported | 3 | 2 | 0.171 | approve | T4 |
| REC-006 | ISS-002 | supported | 4 | 3 | 0.152 | approve | T3 |
| REC-016 | ISS-004 | supported | 3 | 2 | 0.129 | approve | T2 |
| REC-003 | ISS-001 | inconclusive | 2 | 1 | 0.091 | needs_evidence | - |
| REC-011 | ISS-003 | supported | 4 | 3 | 0.076 | needs_evidence | - |
| REC-017 | ISS-004 | hypothesis | 2 | 2 | 0.060 | needs_evidence | - |
| REC-021 | ISS-005 | hypothesis | 3 | 2 | 0.060 | approve | T1 |
| REC-002 | ISS-001 | inconclusive | 2 | 2 | 0.046 | needs_evidence | - |
| REC-008 | ISS-002 | inconclusive | 2 | 2 | 0.046 | needs_evidence | - |
| REC-012 | ISS-003 | hypothesis | 2 | 2 | 0.040 | needs_evidence | - |
| REC-022 | ISS-005 | hypothesis | 2 | 2 | 0.040 | needs_evidence | - |
| REC-007 | ISS-002 | weakened | 1 | 2 | 0.000 | reject | - |
| REC-018 | ISS-004 | weakened | 1 | 1 | 0.000 | reject | - |

### D. Test inventory

| File | Covers |
|---|---|
| `tests/test_demo_v2.py` | dashboard, decisions, ranking, comparison, report, agent-session prompts and diagnosis |
| `tests/test_site_demo_v2.py` | release 1.0 planted behaviours and the T1-T4 changes in real Chromium |
| `tests/test_catalogue.py` | inventory and catalogue against the site source |
| `tests/test_site_*.py` | navigation, tracker, accessibility (axe), responsive layout |
| `tests/test_demo_integrity.py` | the frozen V1 demo, byte for byte |
| `tests/test_plan_isolation.py` | hidden data never reaches agent-facing code |
| `frontend/site/tests/*.test.ts` | tracker, phrases and T3 matching, CSV export, demo switch |

### E. Glossary

| Term | Meaning |
|---|---|
| Planted problem | A negative interaction deliberately built into release 1.0 or caused by the test (P1-P6) |
| Look-alike | Harmless behaviour that resembles a problem (L1-L6) |
| Matched pair | A problem visit and a normal visit with the same device, persona and seed |
| Evidence pack | The hashed analysis output: quality, views, metrics, rule hits, clusters and evidence items |
| Evidence ID | `EV:<session>:<sequence>`, one stored event |
| Cluster | Rule hits grouped by page and rule |
| Hypothesis status | supported, hypothesis, inconclusive or weakened; never verified |
| Prepared change | One of T1-T4, implemented but off until approved |
| Store version | A write-once folder of agent outputs |

### F. Relevant files

| Path | Contents |
|---|---|
| `demo/v2/simulation/runs/` | run reports for release 1.0 and 1.1 |
| `demo/v2/evidence/` | evidence packs |
| `demo/v2/precomputed_outputs/` | agent stores v1-v4 |
| `demo/v2/review/` | workflow result, decision log, recording script |
| `demo/v2/comparison/` | before/after verdicts |
| `demo/v2/final/` | decision audit, coverage audit, measures, tests, screenshots |
| `demo/v2/submission/` | reports, videos, scripts, summaries |
| `demo/v2/EXECUTION_LOG.md` | execution history |

### G. Execution history

| Commit | Date | Summary |
|---|---|---|
| cba7fb2 | 2026-12-06 | feat(demo): run release 1.1 with the approved changes and measure it (final P2-P3) |
| 505d64d | 2026-12-06 | feat(site): refine the four approved release 1.1 changes and test them (final P2) |
| 0ca31d3 | 2026-12-06 | feat(demo): record the 13 human review decisions and their audit (final P1) |
| 5e8f806 | 2026-12-06 | feat(demo): add the narrated submission video (D7) |
| fb1050e | 2026-12-06 | feat(demo): show each recommendation's hypothesis, confidence and evidence for review (D5) |
| 08bf38b | 2026-12-06 | docs(demo): add the execution summary and the final gate results |
| 20e63b2 | 2026-12-06 | feat(demo): record the dashboard video and rebuild the report with the agent results (D7) |
| 17cd3fb | 2026-12-06 | feat(demo): complete the four-agent analysis in store version 4 and replay it (D4) |
| b36e098 | 2026-12-06 | feat(demo): add the store version 4 operator prompt and local correction diagnosis (D4) |
| c1bf6db | 2026-12-06 | docs(demo): record the diagnosis of the store version 3 rejections |
| 232e0c4 | 2026-12-06 | feat(demo): keep agent store version 3 up to the usage limit; list every stored output in the report (D4) |
| 4ca71ff | 2026-12-06 | feat(demo): stop the agent loop before a session when memory is short |
| c34aac3 | 2026-12-06 | feat(demo): keep agent store version 2 and prepare version 3 (D4) |
| 88ff1d6 | 2026-12-06 | feat(demo): keep the failed agent store version 1 and start version 2 (D4) |
| d1dded0 | 2026-12-06 | fix(demo): label cluster columns as rule hits and report look-alikes that fired |
| d97b49a | 2026-12-06 | fix(demo): let agent sessions write their answer file without a prompt |
| e8a665d | 2026-12-06 | feat(demo): run release 1.0 (70 visits), score it, and add the report, video and demo tooling (D3) |
| 2115804 | 2026-12-06 | feat(demo): add the V2 plan, runner, pipeline, scorer, review log, comparison and dashboard (D2) |
| a0b59df | 2026-12-06 | feat(site): add search, statement loading, CSV export and the demo V2 switch (D1) |
| f48aa20 | 2026-12-06 | test(demo): guard the frozen V1 demo before V2 work (D0) |
