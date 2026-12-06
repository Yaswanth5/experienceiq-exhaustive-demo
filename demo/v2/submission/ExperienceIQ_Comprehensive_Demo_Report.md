# ExperienceIQ: Comprehensive Negative-Interaction Demonstration

Submission report, demo V2. Generated 06 December 2026 from the result files in `demo/v2/`. Independent educational demonstration: a fictional website, invented company data and synthetic visitors only.

[[TOC]]

## A. Executive summary

ExperienceIQ shows, end to end, how interaction evidence from a website can be turned into reviewed, testable improvement proposals. Demo V2 plants six negative interactions in the fictional **Veridane Markets** site (company **Zorvalune Works**, ticker `ZVQ7`), runs matched synthetic visitors through it, builds an evidence pack, asks four specialist agents to detect issues, reconstruct journeys, form root-cause hypotheses and recommend changes, ranks the recommendations transparently, and leaves every decision to a person.

- 32 interactive elements and behaviours inventoried from the source code; 40 classes of negative interaction assessed (18 executed, 8 designed only, 7 untestable, 3 known gaps, 4 not applicable).
- Release 1.0 simulation: 70 of 70 synthetic visits completed (31 desktop, 39 mobile); run `RUN-YGXW4TC32GOAXT2MD7KPHTXWNS`.
- 6 of 6 planted problems reproduced their expected signal in at least 3 of 4 problem visits; 6 of 6 had no signal in any matched normal visit. Rule-level recall 1.0, precision 1.0.
- Four-agent analysis: complete, 5 issues, 17 stored agent calls.
- Human review: pending (no decision recorded yet).
- Release 1.1 and the before/after comparison: **pending human approval** (section L).

**Important limitations.** All visitors are scripted synthetic browsers; results hold for the modelled behaviour, not for real people. Samples are small (four pairs per problem) and no statistical significance is claimed. Agent outputs were written in Claude Code sessions and replayed; nothing calls a model at run time. Passing validation checks structure and references, not reasoning.

## B. Problem statement and objectives

Negative interactions (ignored clicks, slow content, failed searches, lost choices, covered controls, silent failures) cost visitors time and trust, yet they are hard to see in aggregate analytics. The objective of this demonstration is to show a complete, honest loop: plant known problems, observe them only through privacy-safe events, let agents analyse the evidence without access to the answer key, prioritise transparently, keep a human in control, and test approved changes with an equivalent rerun.

Deliberately excluded: real users or customer data, cloud hosting, authentication, production monitoring, live model calls at run time, statistical claims, and keyboard or assistive-technology telemetry.

## C. System architecture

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

| Part | What it does | Where |
|---|---|---|
| Site and tracker | React/Vite fictional site; tracker sends approved event codes only | `frontend/site/` |
| Event API | FastAPI on 127.0.0.1; validates every event, run tokens, SQLite | `backend/api`, `backend/tracking` |
| Evidence pack | Data quality, metrics, rules S01-S12, clusters (unchanged V1 code) | `backend/analysis` |
| Four agents | Stored outputs validated and replayed by the unchanged orchestrator | `backend/orchestration`, `backend/precomputed` |
| Simulation V2 | 70-visit plan, Playwright runner, stressors by route or automation-only switch | `backend/demo_v2/plan.py`, `runner.py` |
| Offline evaluator | Scores against the hidden plan; never an agent input | `backend/demo_v2/score.py` |
| Review dashboard | Ranking, evidence, hash-chained decision log | `backend/demo_v2/dashboard.py`, `review.py` |
| Before/after | Pairs each visit with itself across releases | `backend/demo_v2/compare.py` |

## D. Website inventory

Method: every page, component and tracker hook in `frontend/site/src` was read; each item names its source file, which a test checks. Pages: Home, Financials, Support, and a not-found page. 32 items.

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

## E. Negative-interaction taxonomy and scenarios

Status meanings: **executed** = implemented and run in the simulation; **designed** = defined but not implemented; **existing_gap** = a real gap in the site or its evidence; **untestable** = no observable evidence; **not_applicable** = the site has no such feature. Only executed classes count as covered.

| Category | Class | Status | Scenarios | Detection |
|---|---|---|---|---|
| Navigation | Ignored navigation click | designed | - | S02 |
| Navigation | Broken link or dead route | untestable | - | none |
| Navigation | Unexpected redirect | untestable | - | none |
| Navigation | Wrong destination, quick return | designed | - | S05 |
| Navigation | Back/forward and refresh problems | existing_gap | - | none |
| Navigation | Lost context after navigation | executed | P3 | S12 |
| Navigation | Pogo-sticking between pages | designed | - | S06 |
| Clicks and controls | Ignored click (control appears enabled but does nothing) | executed | P2 | S02 |
| Clicks and controls | Rage or repeated clicks | executed | P5 | S01 |
| Clicks and controls | Re-click on the current choice (normal look-alike) | executed | L2 | S02 (false-positive path) |
| Clicks and controls | Delayed response | designed | - | S08 (ui_response delay) |
| Clicks and controls | Duplicate actions (double download) | designed | - | none |
| Clicks and controls | Misleading success feedback | untestable | - | none |
| Search | No-result search for a valid company | executed | P4 | S04 |
| Search | Repeated unsuccessful searches | executed | P4 | S03 |
| Search | Exploratory repeated searches (look-alike) | executed | L3 | none expected |
| Search | Search delay | not_applicable | - | S08 (search_result latency) |
| Search | Irrelevant results | not_applicable | - | none |
| Data and content | Slow loading without feedback, abandonment | executed | P1 | S08 |
| Data and content | Failed request with error state | designed | - | S10 (repeated), S11 (help after) |
| Data and content | Stale or inconsistent figures | untestable | - | none |
| Data and content | Missing figures (empty state) | existing_gap | - | none |
| State and journey | Lost selections after navigation | executed | P3 | S12 |
| State and journey | State lost on reload | existing_gap | - | none |
| State and journey | Abandonment after a failure | executed | P1 | S08 + session_end(left) |
| State and journey | Deliberate exploration (look-alike) | executed | L1 | none expected |
| State and journey | Quick look then leave (look-alike) | executed | L4 | none expected |
| State and journey | Long calm reading (look-alike) | executed | L5 | none expected |
| Downloads | Silent failed download, repeated attempts | executed | P6 | S10 |
| Downloads | Repeated successful downloads (look-alike) | executed | L6 | none expected |
| Downloads | Delayed download | designed | - | S08 (request_end) |
| Forms and input | Validation failures, lost input, repeated submission | not_applicable | - | S07 (exists in the analysis code) |
| Mobile and responsive | Covered control / overlay catches taps | executed | P5 | S02, S01; viewport_cover as context |
| Mobile and responsive | Clipped content, horizontal overflow, small targets | untestable | - | none |
| Keyboard and accessibility | Focus visibility, focus order, keyboard traps | untestable | - | none |
| Keyboard and accessibility | Keyboard-only journeys | untestable | - | none |
| Keyboard and accessibility | Reduced-motion problems | not_applicable | - | none |
| Feedback and recovery | No response after an action | executed | P5, P6 | S02 / S10 |
| Feedback and recovery | Help sought after an error | designed | - | S11 |
| Feedback and recovery | Recovery by another route | executed | P5 | journey evidence |

### Planted problems and look-alikes

| ID | Problem | Page | Expected rules | Cause applied by the test | Release 1.0 defect |
|---|---|---|---|---|---|
| P1 | Slow statements, no loading feedback | financials | S08 | statements request delayed 6.5 s (network route) | nothing is shown while the statements load |
| P2 | First tab click ignored | financials | S02 | first-click switch (existing F03 test switch) | the first statement-tab click does nothing |
| P3 | Statement choices lost after visiting Support | financials | S12 | journey: choose statement and period, visit Support, come back | the Financials page starts again from its defaults |
| P4 | Search by company name finds nothing | home | S04, S03 | journey: visitor searches by company name | search matches the exact ticker only |
| P5 | Notice layer covers the main button on phones | home | S02, S01 | mobile notice switched on (automation-only switch) | a fixed notice layer catches taps meant for 'View financial statements' |
| P6 | CSV export fails silently | financials | S10 | export request answers 503 twice (network route) | a failed export shows nothing |

| ID | Look-alike (normal behaviour) | Expected |
|---|---|---|
| L1 | Deliberate cycling through every statement | no rule fires |
| L2 | Re-clicking the statement already shown | S02 fires (known false-positive path) |
| L3 | Explorer: repeated ticker searches, each result opened | no rule fires |
| L4 | Quick look at the Home figures, then leaves | no rule fires |
| L5 | Long, calm read of Support | no rule fires |
| L6 | Two successful downloads | no rule fires |

## F. Instrumentation and privacy

Events use schema 1.0 and the existing event models; demo V2 added only vocabulary words (four element IDs and the route `export.get`). New events sent by the site: `search_submit` (a fixed phrase code and the query length, never the words), `search_result`, `result_open`, `request_end` (route word, status, duration; status 0 when the visitor left first), `download_attempt`, `download_result`, `viewport_cover` and `state_loss`.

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

Privacy safeguards: no typed text, keystrokes, form values, messages or stack traces are recorded; a test checks that typed search words never appear in any request. Disability or assistive-technology use is never inferred. Every visitor is synthetic. Known false-positive paths: re-clicking the shown statement (look-alike L2) and clicking the table look like dead clicks to S02.

## G. Synthetic simulation methodology

Plan `demo-v1` (hash `0f16e9a126342340`) is fixed by one master seed. Each planted problem has four pairs: a problem visit and a matched normal visit with the same device, persona and seed; only the cause differs. P5 is mobile only. Look-alikes run once on desktop and once on mobile; ten baseline visits are split evenly. Visit order is shuffled.

| Group | Desktop | Mobile | Visits |
|---|---|---|---|
| P1, P2, P3, P4, P6 (4 pairs each) | 20 | 20 | 40 |
| P5 (4 pairs) | 0 | 8 | 8 |
| L1-L6 | 6 | 6 | 12 |
| Baseline | 5 | 5 | 10 |
| Total | 31 | 39 | 70 |

Visitors react only to what the page shows (a selected tab, a result link, a message, a loading notice, the address). Personas set patience and reading speed. Causes are applied by network routes (P1 delay, P6 failures), the existing first-click switch (P2), an automation-only site switch (P5), or the journey itself (P3, P4). Each run uses a new SQLite database; the runner verifies that every session was stored with no gaps or rejections. A 14-visit smoke subset (same units and seeds) was run first.

## H. Evidence and detection results

Evidence pack `f4c7706f454a39c9`: 70 sessions, 1171 events; quality 70 valid, 0 incomplete, 0 invalid.

| Problem | Rules | Problem visits with rule | Normal visits with rule | Reproduced | Goal reached (problem / normal) |
|---|---|---|---|---|---|
| P1 Slow statements, no loading feedback | S08 | S08: 4/4 | S08: 0 | yes | 0 / 4 |
| P2 First tab click ignored | S02 | S02: 4/4 | S02: 0 | yes | 4 / 4 |
| P3 Statement choices lost after visiting Support | S12 | S12: 4/4 | S12: 0 | yes | 4 / 4 |
| P4 Search by company name finds nothing | S04, S03 | S04: 4/4, S03: 4/4 | S04: 0, S03: 0 | yes | 4 / 4 |
| P5 Notice layer covers the main button on phones | S02, S01 | S02: 4/4, S01: 4/4 | S02: 0, S01: 0 | yes | 4 / 4 |
| P6 CSV export fails silently | S10 | S10: 4/4 | S10: 0 | yes | 4 / 4 |

<div class="figure"><svg xmlns="http://www.w3.org/2000/svg" width="640" height="206" role="img" aria-label="Share of visits with the expected rule (release 1.0)"><text x="0" y="14" font-size="13" font-weight="700">Share of visits with the expected rule (release 1.0)</text><rect x="360" y="24" width="10" height="10" fill="#234b3f"/><text x="375" y="33" font-size="11">problem visits</text><rect x="490" y="24" width="10" height="10" fill="#d08a3a"/><text x="505" y="33" font-size="11">matched normal visits</text><text x="0" y="58" font-size="11">P1</text><rect x="200" y="46" width="200" height="9" fill="#234b3f"/><rect x="200" y="56" width="1" height="9" fill="#d08a3a"/><text x="405" y="61" font-size="10">100% / 0%</text><text x="0" y="84" font-size="11">P2</text><rect x="200" y="72" width="200" height="9" fill="#234b3f"/><rect x="200" y="82" width="1" height="9" fill="#d08a3a"/><text x="405" y="87" font-size="10">100% / 0%</text><text x="0" y="110" font-size="11">P3</text><rect x="200" y="98" width="200" height="9" fill="#234b3f"/><rect x="200" y="108" width="1" height="9" fill="#d08a3a"/><text x="405" y="113" font-size="10">100% / 0%</text><text x="0" y="136" font-size="11">P4</text><rect x="200" y="124" width="200" height="9" fill="#234b3f"/><rect x="200" y="134" width="1" height="9" fill="#d08a3a"/><text x="405" y="139" font-size="10">100% / 0%</text><text x="0" y="162" font-size="11">P5</text><rect x="200" y="150" width="200" height="9" fill="#234b3f"/><rect x="200" y="160" width="1" height="9" fill="#d08a3a"/><text x="405" y="165" font-size="10">100% / 0%</text><text x="0" y="188" font-size="11">P6</text><rect x="200" y="176" width="200" height="9" fill="#234b3f"/><rect x="200" y="186" width="1" height="9" fill="#d08a3a"/><text x="405" y="191" font-size="10">100% / 0%</text></svg></div>

| Look-alike | Expected | Rules fired | As expected |
|---|---|---|---|
| L1 Deliberate cycling through every statement | no rule fires | none | yes |
| L2 Re-clicking the statement already shown | S02 fires (known false-positive path) | S02 | yes |
| L3 Explorer: repeated ticker searches, each result opened | no rule fires | S12 | no |
| L4 Quick look at the Home figures, then leaves | no rule fires | none | yes |
| L5 Long, calm read of Support | no rule fires | none | yes |
| L6 Two successful downloads | no rule fires | none | yes |

Look-alikes that did not behave as expected are reported as observed; their journeys were not changed afterwards. L3 fired S12. In L3 the explorer changed the statement, went back to Home with the browser Back button, searched again and reopened the result, and the choice was reset: the same lost-choices behaviour as P3, reached by another route, so S12 there points at a real defect rather than noise.

Baseline visits with any rule: 0 of 10.

### Clusters and contamination

| Cluster | Sessions | Rule hits by scenario:role | Mainly planted |
|---|---|---|---|
| CL-financials-unknown-S02 | 6 | L2:lookalike 2, P2:problem 4 | yes |
| CL-financials-unknown-S08 | 4 | P1:problem 4 | yes |
| CL-financials-unknown-S10 | 4 | P6:problem 8 | yes |
| CL-financials-unknown-S12 | 6 | L3:lookalike 2, P3:problem 4 | yes |
| CL-home-unknown-S01 | 4 | P5:problem 4 | yes |
| CL-home-unknown-S02 | 4 | P5:problem 8 | yes |
| CL-home-unknown-S03 | 4 | P4:problem 4 | yes |
| CL-home-unknown-S04 | 4 | P4:problem 12 | yes |

Clusters group hits by page and rule; the component is always `unknown` in the pack, so the P2 ignored first click and the L2 re-click share `CL-financials-unknown-S02`. Telling them apart needs the session timelines.

## I. Four-agent analysis

Agent 1 (detection) groups clusters into issues, dismisses others with a reason and lists harmless explanations. Agent 2 reconstructs journeys cited to events. Agent 3 forms one to four hypotheses per issue with supporting and opposing evidence, what would disprove each, and what is missing; a hypothesis is never marked verified. Agent 4 recommends changes with problem, change, dependency on a hypothesis, uncalibrated impact and effort, risks, a success measure and a test plan. Validators reject uncited claims and certainty wording; one correction is allowed.

Execution: 32 Claude Code sessions recorded in `demo/v2/agents/sessions.jsonl` (model claude-opus-5-5), each a fresh non-interactive session started in its bundle folder outside the repository, using the Claude Pro subscription login (`authMethod: claude.ai`, no API key). Their outputs were validated by the unchanged orchestrator, stored write-once and replayed.

### Every stored agent output, by store version

Each store version is a separate, write-once folder. Earlier versions are kept unchanged, including their rejected outputs. Version 1 used the plain operator prompt; version 2 added a line restating the instructions' rule against number words; version 3 also restated the journey rule on which claims may stand behind the shared pattern. The instructions, schemas and validator were the same in every version (their hashes are bound in each output).

| Store version | Accepted | Rejected | Bundle written, no session run |
|---|---|---|---|
| 1 | 0 | 2 | 0 |
| 2 | 1 | 7 | 2 |
| 3 | 1 | 3 | 4 |
| 4 | 16 | 1 | 0 |

| Version | Agent | Issue | Attempt | Verdict | Reason code | Validated (UTC) |
|---|---|---|---|---|---|---|
| 1 | detection | run | first | rejected | unsupported_number_format | 2026-12-06T09:39:46Z |
| 1 | detection | run | correction | rejected | unsupported_number_format | 2026-12-06T09:40:38Z |
| 2 | detection | run | first | accepted | - | 2026-12-06T09:42:39Z |
| 2 | journey | ISS-001 | first | rejected | invalid_output | 2026-12-06T09:44:37Z |
| 2 | journey | ISS-001 | correction | rejected | invalid_output | 2026-12-06T09:46:29Z |
| 2 | journey | ISS-002 | first | rejected | invalid_output | 2026-12-06T09:48:18Z |
| 2 | journey | ISS-002 | correction | rejected | invalid_output | 2026-12-06T09:50:17Z |
| 2 | journey | ISS-003 | first | rejected | invalid_output | 2026-12-06T09:52:07Z |
| 2 | journey | ISS-003 | correction | rejected | invalid_output | 2026-12-06T09:54:15Z |
| 2 | journey | ISS-004 | first | rejected | invalid_output | 2026-12-06T09:57:03Z |
| 2 | journey | ISS-005 | first | no session run | - | - |
| 2 | journey | ISS-004 | correction | no session run | - | - |
| 3 | detection | run | first | accepted | - | 2026-12-06T10:07:05Z |
| 3 | journey | ISS-001 | first | rejected | forbidden_content | 2026-12-06T10:09:08Z |
| 3 | journey | ISS-001 | correction | rejected | forbidden_content | 2026-12-06T10:10:52Z |
| 3 | journey | ISS-002 | first | rejected | invalid_output | 2026-12-06T10:13:02Z |
| 3 | journey | ISS-005 | first | no session run | - | - |
| 3 | journey | ISS-003 | first | no session run | - | - |
| 3 | journey | ISS-002 | correction | no session run | - | - |
| 3 | journey | ISS-004 | first | no session run | - | - |
| 4 | detection | run | first | accepted | - | 2026-12-06T15:26:16Z |
| 4 | journey | ISS-001 | first | accepted | - | 2026-12-06T15:27:22Z |
| 4 | root_cause | ISS-001 | first | accepted | - | 2026-12-06T15:28:21Z |
| 4 | recommendation | ISS-001 | first | rejected | unknown_identifier | 2026-12-06T15:29:24Z |
| 4 | recommendation | ISS-001 | correction | accepted | - | 2026-12-06T15:30:07Z |
| 4 | journey | ISS-002 | first | accepted | - | 2026-12-06T15:31:51Z |
| 4 | root_cause | ISS-002 | first | accepted | - | 2026-12-06T15:33:02Z |
| 4 | recommendation | ISS-002 | first | accepted | - | 2026-12-06T15:34:09Z |
| 4 | journey | ISS-003 | first | accepted | - | 2026-12-06T15:35:31Z |
| 4 | root_cause | ISS-003 | first | accepted | - | 2026-12-06T15:36:35Z |
| 4 | recommendation | ISS-003 | first | accepted | - | 2026-12-06T15:37:24Z |
| 4 | journey | ISS-004 | first | accepted | - | 2026-12-06T15:39:23Z |
| 4 | root_cause | ISS-004 | first | accepted | - | 2026-12-06T15:40:37Z |
| 4 | recommendation | ISS-004 | first | accepted | - | 2026-12-06T15:41:29Z |
| 4 | journey | ISS-005 | first | accepted | - | 2026-12-06T15:42:38Z |
| 4 | root_cause | ISS-005 | first | accepted | - | 2026-12-06T15:43:30Z |
| 4 | recommendation | ISS-005 | first | accepted | - | 2026-12-06T15:44:21Z |

Replayed workflow (the latest store version, which is complete): status `awaiting_review`, 5 issues, 1 dismissed cluster(s), 17 calls, 1 rejected attempts. Result hash `bb930cd9f4543d1e`.

### ISS-001: Repeated clicks on the home notice banner

Page `home`; clusters `CL-home-unknown-S01`, `CL-home-unknown-S02`; severity (code) medium. Why flagged: The same visits show repeated clicks on the notice banner element, flagged by both click rules.

Harmless explanations considered: Visitors may click the banner several times to dismiss or expand it as intended.

- Journey `JRN-001` (primary): goal 'Possibly to open a statement on the financials page; the later statement goal event suggests this, with moderate certainty.', outcome `goal_visible`, recovered: True. Visit starts on the home page -> notice.banner recorded covering the home financials call-to-action -> Repeated clicks on notice.banner at the same coordinates -> Click on nav.financials and navigation to the financials page -> Statement goal event, then the visit ends

- Journey `JRN-002` (primary): goal 'Possibly to open a statement on the financials page; the later statement goal event suggests this, with moderate certainty.', outcome `goal_visible`, recovered: True. Visit starts on the home page -> notice.banner recorded covering the home financials call-to-action -> Repeated clicks on notice.banner at the same coordinates -> Click on nav.financials and navigation to the financials page -> Statement goal event, then the visit ends

- Journey `JRN-003` (primary): goal 'Possibly to open a statement on the financials page; the later statement goal event suggests this, with moderate certainty.', outcome `goal_visible`, recovered: True. Visit starts on the home page -> notice.banner recorded covering the home financials call-to-action -> Repeated clicks on notice.banner at the same coordinates -> Click on nav.financials and navigation to the financials page -> Statement goal event, then the visit ends

- Journey `JRN-004` (primary): goal 'Possibly to open a statement on the financials page; the later statement goal event suggests this, with moderate certainty.', outcome `goal_visible`, recovered: True. Visit starts on the home page -> notice.banner recorded covering the home financials call-to-action -> Repeated clicks on notice.banner at the same coordinates -> Click on nav.financials and navigation to the financials page -> Statement goal event, then the visit ends

- Hypothesis `HYP-001` [supported, confidence medium, screen_obstruction]: The notice banner sits over the home financials call-to-action, so clicks aimed at that call-to-action land on the banner instead; visitors then reach the financials page through the top navigation link. Supporting evidence: 8; opposing: 0. Would disprove: Visits where the banner does not cover the call-to-action but the same repeated banner clicks still occur, or click positions that fall outside the covered call-to-action area.

- Hypothesis `HYP-002` [inconclusive, confidence low, control_response]: The banner may offer no visible reaction to a click, such as a dismiss or expand action that does not respond, which could lead visitors to click it again. Supporting evidence: 4; opposing: 0. Would disprove: Full timelines showing a ui_response or DOM change linked to each banner click, or banner markup showing it has no interactive control.

- Hypothesis `HYP-003` [inconclusive, confidence low, unknown]: The repeated banner clicks may be intended use, for example dismissing or expanding the notice, and not a sign of difficulty. Supporting evidence: 4; opposing: 4. Would disprove: Evidence that the banner has no dismiss or expand behaviour, or that the clicks never change the banner state.

### ISS-002: Series of searches from the home page

Page `home`; clusters `CL-home-unknown-S03`, `CL-home-unknown-S04`; severity (code) medium. Why flagged: The same visits submit a series of searches, each followed by a further flagged event.

Harmless explanations considered: Visitors may be looking up several different items on purpose.

- Journey `JRN-010` (primary): goal 'Possibly to find a company by search and open its financial statements; the events suggest this but do not state it.', outcome `goal_visible`, recovered: True. Visit starts on the home page -> Search submitted; no results returned -> Further searches with other queries; no results returned -> A shorter query returns a result -> Result opened; financials page loads -> Statement goal events appear on the default statement tab -> Visit ends

- Journey `JRN-011` (primary): goal 'Possibly to find a company by search and open its financial statements; the events suggest this but do not state it.', outcome `goal_visible`, recovered: True. Visit starts on the home page -> Search submitted; no results returned -> Further searches with other queries; no results returned -> A shorter query returns a result -> Result opened; financials page loads -> Statement goal event appears on the default statement tab -> Visit ends

- Journey `JRN-012` (primary): goal 'Possibly to find a company by search and open its financial statements; the events suggest this but do not state it.', outcome `goal_visible`, recovered: True. Visit starts on the home page -> Search submitted; no results returned -> Further searches with other queries; no results returned -> A shorter query returns a result -> Result opened; financials page loads -> Statement goal event appears on the default statement tab -> Visit ends

- Journey `JRN-013` (primary): goal 'Possibly to find a company by search and open its financial statements; the events suggest this but do not state it.', outcome `goal_visible`, recovered: True. Visit starts on the home page -> Search submitted; no results returned -> Further searches with other queries; no results returned -> A shorter query returns a result -> Result opened; financials page loads -> Statement goal events appear on the default statement tab -> Visit ends

- Journey `JRN-014` (contrast): goal 'Possibly to view financial statements across tabs and periods; intent is not stated in the events.', outcome `goal_visible`, recovered: None. Visit starts on the financials page -> Layout shift recorded, then statement goal events appear -> Switch to the balance sheet tab; goal events appear -> Quarterly period selected; period goal event appears -> Visit ends

- Journey `JRN-015` (contrast): goal 'Possibly to view several financial statements and a different period; intent is not stated in the events.', outcome `goal_visible`, recovered: None. Visit starts on the financials page -> Layout shift recorded, then statement goal events appear -> Switch to the balance sheet tab; goal events appear -> Switch to the cash flow tab; goal events appear -> Return to the default statement tab; goal event appears -> Quarterly period selected; period goal event appears -> Visit ends

- Journey `JRN-016` (contrast): goal 'Possibly to find a company by search and open its financial statements; the events suggest this but do not state it.', outcome `goal_visible`, recovered: None. Visit starts on the home page -> Search submitted; a result is returned -> Result opened; financials page loads -> Statement goal event appears on the default statement tab -> Visit ends

- Hypothesis `HYP-005` [supported, confidence medium, search_matching]: The home search may return no results for longer or differently worded queries that refer to an available company, so visitors retry until a shorter query returns it. Supporting evidence: 8; opposing: 0. Would disprove: Query text showing the empty-result queries named companies not in the catalog, or visits where those same queries return the opened company.

- Hypothesis `HYP-006` [weakened, confidence low, performance]: Slow search responses may lead visitors to resubmit searches. Supporting evidence: 0; opposing: 8. Would disprove: Already opposed: results and responses follow each search click with small recorded delays, and each new search uses a different query token.

- Hypothesis `HYP-007` [inconclusive, confidence low, unknown]: Visitors may be looking up several different items on purpose, with no difficulty involved. Supporting evidence: 3; opposing: 4. Would disprove: Query text showing the earlier queries all referred to the company opened at the end of the visit.

### ISS-003: Failed exports on the financials page

Page `financials`; clusters `CL-financials-unknown-S10`; severity (code) low. Why flagged: Export requests and download results fail repeatedly in the same visits.

- Journey `JRN-019` (primary): goal 'Download a CSV file from the financials page after viewing a statement.', outcome `goal_visible`, recovered: True. Visit starts on the financials page and the page loads -> Statement view and period view visible -> Download clicked; request fails and download result is a failure -> Download clicked again; request fails again -> Download clicked again; download result is a success -> Visit ends as completed

- Journey `JRN-020` (primary): goal 'Download a CSV file from the financials page after viewing a statement.', outcome `goal_visible`, recovered: True. Visit starts on the financials page and the page loads -> Statement view and period view visible -> Download clicked; request fails and download result is a failure -> Download clicked again; request fails again -> Download clicked again; download result is a success -> Visit ends as completed

- Journey `JRN-021` (primary): goal 'Download a CSV file from the financials page.', outcome `goal_visible`, recovered: True. Visit starts on the financials page and the page loads -> Download clicked; request fails and download result is a failure -> Statement view visible -> Download clicked again; request fails again -> Download clicked again; download result is a success -> Visit ends as completed

- Journey `JRN-022` (primary): goal 'Download a CSV file from the financials page.', outcome `goal_visible`, recovered: True. Visit starts on the financials page and the page loads -> Download clicked; request fails and download result is a failure -> Statement view visible -> Download clicked again; request fails again -> Download clicked again; download result is a success -> Visit ends as completed

- Journey `JRN-023` (contrast): goal 'View statements and change the period on the financials page.', outcome `goal_visible`, recovered: None. Statement view and period view visible -> Tab change to the balance sheet tab -> Period filter changed and period change visible

- Journey `JRN-024` (contrast): goal 'View several statements and change the period on the financials page.', outcome `goal_visible`, recovered: None. Statement view visible -> Tab changes across statement tabs -> Period change visible

- Journey `JRN-025` (contrast): goal 'Find a company via search and view its statement.', outcome `goal_visible`, recovered: None. Search submitted on the home page -> Search result opened and the financials page loads -> Statement view visible

- Hypothesis `HYP-009` [supported, confidence medium, task_failure]: The export route intermittently returns a server error, so download attempts fail until a later attempt in the same visit receives a success status. Supporting evidence: 10; opposing: 0. Would disprove: Server logs for the export route showing no error responses at those times, or failed download results that occur while the export request ends with a success status.

- Hypothesis `HYP-010` [hypothesis, confidence low, control_response]: After a failed export, the page may show no clear message, which could explain why visitors clicked the download button again in the same page load. Supporting evidence: 4; opposing: 0. Would disprove: Records of a visible error message or retry prompt shown after each failed download result.

- Hypothesis `HYP-011` [weakened, confidence low, performance]: Slow export requests may time out and be reported as failures. Supporting evidence: 1; opposing: 4. Would disprove: The failed export requests already show short durations and an error status rather than a timeout, which runs against this idea.

### ISS-004: Filter state lost on the financials page

Page `financials`; clusters `CL-financials-unknown-S12`; severity (code) low. Why flagged: Chosen filters are lost during several visits; the rule is marked as a direct symptom.

- Journey `JRN-028` (primary): goal 'View the balance sheet with a quarterly period filter on the financials page.', outcome `goal_visible`, recovered: True. Visit starts on financials -> Opens balance sheet tab and sets period filter -> Opens the help page -> Returns to financials -> Filter state loss logged -> Reopens balance sheet tab and sets period filter again -> Visit ends

- Journey `JRN-029` (primary): goal 'Review statements for a company found through home search.', outcome `goal_visible`, recovered: None. Visit starts on home -> Searches and opens a company result -> Switches to cash flow tab -> Goes back to home -> Searches again and reopens financials -> Filter state loss logged -> Opens balance sheet tab -> Visit ends

- Journey `JRN-030` (primary): goal 'View the balance sheet with a period filter on the financials page.', outcome `goal_visible`, recovered: True. Visit starts on financials -> Opens balance sheet tab and sets period filter -> Opens the help page -> Goes back toward financials; filter state loss logged -> Reopens balance sheet tab and sets period filter again -> Visit ends

- Journey `JRN-031` (primary): goal 'View the balance sheet with a period filter on the financials page.', outcome `goal_visible`, recovered: True. Visit starts on financials -> Opens balance sheet tab and sets period filter -> Opens the help page -> Returns to financials -> Filter state loss logged -> Reopens balance sheet tab and sets period filter again -> Visit ends

- Journey `JRN-032` (primary): goal 'View the balance sheet with a period filter on the financials page.', outcome `goal_visible`, recovered: True. Visit starts on financials -> Opens balance sheet tab and sets period filter -> Opens the help page -> Returns to financials -> Filter state loss logged -> Reopens balance sheet tab and sets period filter again -> Visit ends

- Journey `JRN-033` (primary): goal 'Review statements for a company found through home search.', outcome `unknown`, recovered: None. Visit starts on home -> Searches and opens a company result -> Switches to cash flow tab -> Goes back to home -> Searches again and reopens financials -> Filter state loss logged -> Opens balance sheet tab -> Visit ends

- Journey `JRN-034` (contrast): goal 'View the balance sheet with a period filter on the financials page.', outcome `goal_visible`, recovered: None. Visit starts on financials -> Opens balance sheet tab and sets period filter -> Visit ends

- Journey `JRN-035` (contrast): goal 'Look through statement tabs and set a period filter on the financials page.', outcome `goal_visible`, recovered: None. Visit starts on financials -> Moves through statement tabs -> Sets period filter -> Visit ends

- Journey `JRN-036` (contrast): goal 'Open financials for a company found through home search.', outcome `goal_visible`, recovered: None. Visit starts on home -> Searches and opens a company result -> Statement goal visible -> Visit ends

- Hypothesis `HYP-013` [supported, confidence medium, state_retention]: The financials page may not keep chosen filters when it is left and reopened through in-app navigation, so filters reset on return and the period filter has to be set again. Supporting evidence: 11; opposing: 0. Would disprove: Visits that leave financials and return through the same nav link or search result with filters still applied and no state_loss record.

- Hypothesis `HYP-014` [hypothesis, confidence low, unknown]: In the search-return visits, reopening financials from a search result may start a fresh company view where a filter reset is the intended behaviour, so the state_loss record there may not reflect a user-facing loss. Supporting evidence: 3; opposing: 1. Would disprove: Product rules stating that filters should persist when the same company is reopened from search, or evidence that a user-set filter was active before the reset in these visits.

- Hypothesis `HYP-015` [weakened, confidence low, control_response]: The financials nav link on the help page might not respond as expected and could load a default view instead of the earlier view. Supporting evidence: 1; opposing: 4. Would disprove: Nav link clicks that show a navigation response and a financials request record in every return, as the selected evidence already suggests, would leave this explanation with little support.

### ISS-005: Long wait then exit on the financials page

Page `financials`; clusters `CL-financials-unknown-S08`; severity (code) low. Why flagged: Several visits end with the person leaving after a long wait on the page.

Harmless explanations considered: Visitors may have finished reading and left on purpose.

- Journey `JRN-037` (primary): goal 'Possibly to view a financial statement, based on the financials link click; intent is not shown by the events.', outcome `not_observed`, recovered: False. Session starts and home page view -> Financials link clicked, financials page view and navigation response -> Financials data request ends without a success status -> Session ends with reason left

- Journey `JRN-038` (primary): goal 'Possibly to view a financial statement, based on the financials link click; intent is not shown by the events.', outcome `not_observed`, recovered: False. Session starts and home page view -> Financials link clicked, financials page view and navigation response -> Financials data request ends without a success status -> Session ends with reason left

- Journey `JRN-039` (primary): goal 'Possibly to view a financial statement, based on the financials link click; intent is not shown by the events.', outcome `not_observed`, recovered: False. Session starts and home page view -> Financials link clicked, financials page view and navigation response -> Financials data request ends without a success status -> Session ends with reason left

- Journey `JRN-040` (primary): goal 'Possibly to view a financial statement, based on the financials link click; intent is not shown by the events.', outcome `not_observed`, recovered: False. Session starts and home page view -> Financials link clicked, financials page view and navigation response -> Financials data request ends without a success status -> Session ends with reason left

- Journey `JRN-041` (contrast): goal 'Viewing financial statements and changing the period, as shown by the goal events.', outcome `goal_visible`, recovered: None. Session starts on financials, page view, data request ends with a success status -> Statement goal events appear on the first statement tab -> Balance sheet tab clicked, content response, goal events -> Quarterly period clicked, content response, period goal event -> Session ends with reason completed

- Journey `JRN-042` (contrast): goal 'Viewing several financial statements and changing the period, as shown by the goal events.', outcome `goal_visible`, recovered: None. Session starts on financials, page view, data request ends with a success status -> Statement goal event on the first statement tab -> Balance sheet tab clicked with goal event -> Cash flow tab clicked with goal event -> Return to the first statement tab, then quarterly period goal event -> Session ends with reason completed

- Journey `JRN-043` (contrast): goal 'Opening a company's financials via home search, as shown by the result open and goal event.', outcome `goal_visible`, recovered: None. Session starts on home with page view -> Search submitted and result returned -> Search result opened, data request ends with a success status, financials page view -> Statement goal event appears -> Session ends with reason completed

- Hypothesis `HYP-017` [hypothesis, confidence medium, performance]: The financials data request took a long time and ended without a success status, so the statement data may not have appeared before the visitor left. In the visits used for contrast the same request ended with a success status and goal events followed. Supporting evidence: 8; opposing: 0. Would disprove: Events showing statement content or a goal event on the financials page before the request ended in these visits, or server logs showing the request was served without delay.

- Hypothesis `HYP-018` [hypothesis, confidence low, unknown]: Visitors may have left on purpose, and the request may have been cut off by the page closing, which would record it as ending without a success status right at exit. Supporting evidence: 4; opposing: 0. Would disprove: Records showing the request failed or timed out on the server before the visitor left, or showing that no statement data ever reached the page.

Evaluation against the hidden plan: planted problems covered P1, P3, P4, P5, P6; missed P2; recall 0.833, precision 1.0; evidence IDs cited 475, not found in the pack 0.

P2 was missed: the detection agent dismissed `CL-financials-unknown-S02`, the cluster that mixes the four P2 visits with the two L2 re-click look-alike visits (the pack cannot separate components), giving this reason: "Each visit shows a lone click on an enabled statement tab with no repeated attempts; this looks like ordinary tab use." The miss is reported as it is; no output was changed.

## J. Recommendations

Ranking (code): score = reach x severity weight x evidence weight x impact / effort. Reach is the share of sessions in the issue's clusters; severity comes from code; evidence weight is 1.0 supported, 0.7 hypothesis, 0.4 inconclusive, 0 weakened. Impact and effort are the agent's uncalibrated judgement. **Evidence status**: every recommendation depends on a hypothesis, which is never verified; 'supported' means the cited evidence supports it, not that it is proven.

| # | Recommendation | Issue | Score | Reach | Severity | Evidence status | Impact / effort |
|---|---|---|---|---|---|---|---|
| 1 | Keep the notice banner clear of the home financials call-to-action | ISS-001 | 0.171 | 0.057 | medium | supported | 3/2 |
| 2 | Return close company results for longer or reworded home searches | ISS-002 | 0.152 | 0.057 | medium | supported | 4/3 |
| 3 | Keep chosen financials filters across in-app navigation | ISS-004 | 0.129 | 0.086 | low | supported | 3/2 |
| 4 | Record banner state changes before acting on intent | ISS-001 | 0.091 | 0.057 | medium | inconclusive | 2/1 |
| 5 | Investigate and stabilise the export route on the financials page | ISS-003 | 0.076 | 0.057 | low | supported | 4/3 |
| 6 | Define and signal filter behaviour when a company is reopened from search | ISS-004 | 0.060 | 0.086 | low | hypothesis | 2/2 |
| 7 | Show a clear wait state and a retry path for the financials data request | ISS-005 | 0.060 | 0.057 | low | hypothesis | 3/2 |
| 8 | Give the notice banner a clear, responsive dismiss control | ISS-001 | 0.046 | 0.057 | medium | inconclusive | 2/2 |
| 9 | Record query text before acting on the series of searches | ISS-002 | 0.046 | 0.057 | medium | inconclusive | 2/2 |
| 10 | Show a clear message and retry option after a failed export | ISS-003 | 0.040 | 0.057 | low | hypothesis | 2/2 |
| 11 | Record why the financials data request ends, to separate exit aborts from failures | ISS-005 | 0.040 | 0.057 | low | hypothesis | 2/2 |
| 12 | Show a clear searching state on the home search (low priority) | ISS-002 | 0.000 | 0.057 | medium | weakened | 1/2 |
| 13 | Add response logging for the financials nav link on the help page | ISS-004 | 0.000 | 0.086 | low | weakened | 1/1 |

### REC-001: Keep the notice banner clear of the home financials call-to-action

Issue ISS-001. **Problem:** In the primary visits the notice banner is recorded covering the home financials call-to-action, and clicks land on the banner before visitors switch to the top navigation link. **Change:** Move the notice banner so it no longer overlaps home.cta.financials, for example as an inline strip above the page content, and keep the call-to-action reachable while the banner is shown. **Depends on:** HYP-001 (supported). **Success measure:** Fewer home visits with repeated notice.banner clicks and more home visits that use home.cta.financials to reach the financials page, read from click and page transition records. **Test plan:** Release the new banner placement to part of the home traffic while the rest keeps the current placement, then set the click and transition records of both groups beside each other; also record banner and call-to-action bounds to check the overlap. **Risks:** The banner may draw less notice once moved, so important notices could be missed.; Click positions against the banner and call-to-action bounds are not yet available, so the overlap link is still an inference.. Status: proposed.

### REC-002: Give the notice banner a clear, responsive dismiss control

Issue ISS-001. **Problem:** Repeated banner clicks appear in the primary visits, and the selected evidence does not show whether the banner reacts to them. **Change:** After checking full timelines for ui_response records, add a visible dismiss control to the banner that gives immediate visual feedback when clicked. **Depends on:** HYP-002 (inconclusive). **Success measure:** More notice.banner clicks followed by a ui_response record and fewer repeated banner clicks per visit. **Test plan:** Review full timelines and banner markup first; if no response is found, release the dismiss control to part of the traffic and set its click response records beside those of the current banner. **Risks:** This hypothesis is inconclusive; the banner may already react to clicks, which would make the change of little use.; Visitors may dismiss a notice they need to read.. Status: proposed.

### REC-003: Record banner state changes before acting on intent

Issue ISS-001. **Problem:** The repeated banner clicks may be intended use, such as dismissing or expanding the notice, and the evidence holds no banner state events to tell these apart. **Change:** Add tracking events for banner dismissed and banner expanded states, so each banner click can be linked to a state change or to no change. **Depends on:** HYP-003 (inconclusive). **Success measure:** Banner state events present for each banner click in new home visits, so the share of clicks with no state change can be reported. **Test plan:** Ship the tracking events, collect a period of home visits, and review whether repeated banner clicks line up with state changes before choosing among the other changes. **Risks:** Extra tracking adds data volume and needs a privacy check.; The added events may still not separate intended use from difficulty.. Status: proposed.

### REC-006: Return close company results for longer or reworded home searches

Issue ISS-002. **Problem:** In primary visits, home searches return no results before a later search returns a result that is opened. Query text is not available, so the gap between queries and the company list is not shown directly. **Change:** Make the home search tolerate longer or reworded company queries, for example by also returning partial name and common name variant hits, and show suggested companies when a search would return nothing. **Depends on:** HYP-005 (supported). **Success measure:** A lower share of home searches with no results and fewer searches per visit before a result is opened, set beside the current version. **Test plan:** Before the test, review a sample of logged query text, collected with privacy care, to check the queries name available companies. Then run a split test on the home search and track the no-result rate, searches before a result is opened, and the result open rate. **Risks:** Looser search may return less relevant companies and add noise to results.; The hypothesis rests on events without query text; the empty results may concern companies not in the catalog.. Status: proposed.

### REC-007: Show a clear searching state on the home search (low priority)

Issue ISS-002. **Problem:** Slow search responses were proposed as a reason for repeated searches, but the recorded response follows the search click with a small delay, which weakens this idea. **Change:** Keep a visible searching indicator while a search is pending; give priority to other changes before this. **Depends on:** HYP-006 (weakened). **Success measure:** Repeated searches per visit fall while search response delay stays stable. **Test plan:** Record on-screen render timing after each search before building; run the change only if that timing shows long waits. **Risks:** Little expected effect, as the hypothesis is weakened.; Work spent here may delay changes with stronger support.. Status: proposed.

### REC-008: Record query text before acting on the series of searches

Issue ISS-002. **Problem:** It is unclear whether the series of searches reflects difficulty or deliberate lookups of several items, as query text is not recorded. **Change:** Log query text, or a privacy-safe form of it, together with the company opened, so analysts can see whether earlier queries refer to the opened company. **Depends on:** HYP-007 (inconclusive). **Success measure:** Analysts can classify earlier queries in flagged visits as referring to the opened company or to other items. **Test plan:** Enable logging for a limited period, review a sample of flagged visits, and update the related hypothesis statuses from what the logs show. **Risks:** Query logging can capture personal data and needs a privacy review.; Extra logging adds work without a direct change for visitors.. Status: proposed.

### REC-011: Investigate and stabilise the export route on the financials page

Issue ISS-003. **Problem:** Export requests ended with an error status and download results failed in these visits, until a later attempt in the same visit succeeded. **Change:** Review server logs for the export route at the times of the failed requests, fix the error path found there, and consider a limited automatic retry for error responses on this route. **Depends on:** HYP-009 (supported). **Success measure:** A higher download success rate and fewer failed export requests on the financials page after the change, set beside the period before it. **Test plan:** Fetch the download success rate and request failure rate for the financials page before release, ship the fix to a share of traffic, and track both rates for the visits with and without the change. A person reviews the results before wider rollout. **Risks:** Server logs may not hold the failing requests, leaving the source of the errors unclear.; An automatic retry could hide an ongoing server fault or add load to the route.; The evidence covers a small set of visits, so how often the route fails overall is not known.. Status: proposed.

### REC-012: Show a clear message and retry option after a failed export

Issue ISS-003. **Problem:** After a failed download result, visitors clicked the download button again in the same page load. Whether any message was shown is not recorded in the evidence. **Change:** After a failed export, show a short visible message stating the download did not complete, with a retry button placed near the download control. **Depends on:** HYP-010 (hypothesis). **Success measure:** Visible UI response events recorded after failed download results, and fewer repeated download clicks per visit that end without a successful download. **Test plan:** Check existing UI response records after failed downloads before building. If no such records appear, release the message to a share of traffic and track repeat clicks and download results for visits with and without it. **Risks:** The page may already show a message; the timelines hold selected events only.; A message does not fix failing requests and may add retries against an unstable route.. Status: proposed.

### REC-016: Keep chosen financials filters across in-app navigation

Issue ISS-004. **Problem:** After leaving financials for the help page and returning, a state_loss record is logged and the period filter is set again. **Change:** Store the active statement tab and period filter for the current company (for example in the URL or session storage) and restore them when financials is reopened through in-app navigation. **Depends on:** HYP-013 (supported). **Success measure:** Fewer state_loss records and fewer repeated period filter changes after a return to financials from the help page. **Test plan:** Release the change to part of the traffic and set the state_loss rate and repeated filter changes after a return beside the visits without the change; review full timelines for restored values. **Risks:** Restored filters may surprise people who expect a default view, especially for a different company.; The hypothesis rests on a small set of visits; full timelines of stored filter values are still missing.. Status: proposed.

### REC-017: Define and signal filter behaviour when a company is reopened from search

Issue ISS-004. **Problem:** In search-return visits a state_loss record is logged after reopening financials from search, but it is unclear whether a reset is intended there. **Change:** Agree a product rule for reopening the same company from search. If filters should persist, apply the filter restore change to this path; if not, show a short notice that filters were reset to the default. **Depends on:** HYP-014 (hypothesis). **Success measure:** A written rule exists for this path, and state_loss records on the search-return path match that rule. **Test plan:** Check for filter change records earlier in search-return visits, document the intended rule, then run a usability check on reopening a company from search with and without the notice. **Risks:** The state_loss record here may not reflect a user-facing loss, so the change may address no real problem.; A reset notice adds visual noise if few people rely on earlier filters.. Status: proposed.

### REC-018: Add response logging for the financials nav link on the help page

Issue ISS-004. **Problem:** It is not clear from the selected records alone whether the nav link on the help page loads the earlier view or a default view. **Change:** Log client errors and the loaded filter state when the financials nav link is used from the help page, to separate this path from filter storage. **Depends on:** HYP-015 (weakened). **Success measure:** Each return through the nav link has a navigation response, a financials request and a recorded filter state. **Test plan:** Enable the logging for a review period and inspect returns from the help page for missing responses or client errors. **Risks:** Extra logging may add noise with little gain, as current records already show a response on return.. Status: proposed.

### REC-021: Show a clear wait state and a retry path for the financials data request

Issue ISS-005. **Problem:** In the struggling visits the financials data request ended without a success status and the visitor left; in the visits used for contrast the request succeeded and goal events followed. What was on screen during the wait is not recorded. **Change:** Proposed: show a visible wait indicator while statement data is requested, and if the request ends without a success status show a short message with a retry action. Separately, review server timing for the financials data route. **Depends on:** HYP-017 (hypothesis). **Success measure:** A higher share of financials visits where the data request ends with a success status and a statement goal event follows, and a lower share that end with reason left after an unsuccessful request. **Test plan:** Release behind a flag to a portion of financials visits, set beside visits without the change. Record request duration, end status, retry clicks and goal events. A person reviews the results before any wider release. **Risks:** Server records for these visits are missing; the wait may not be the reason visitors left.; A wait indicator may add visual noise for visitors whose data arrives quickly.; If requests end only at page exit, a retry message would rarely be seen.. Status: proposed.

### REC-022: Record why the financials data request ends, to separate exit aborts from failures

Issue ISS-005. **Problem:** The struggling visits show the data request ending without a success status right before the session ended with reason left, but the events do not show whether the browser cut the request off at exit or it failed first. **Change:** Proposed: add event fields that record whether the request was aborted by page exit, timed out, or returned an error, plus scroll and click activity on the financials page during the wait. **Depends on:** HYP-018 (hypothesis). **Success measure:** Unsuccessful financials data requests can be grouped by end reason, so the share ending at exit can be told apart from server failures in later analysis. **Test plan:** Add the fields in a staging build, simulate exits, timeouts and errors to check each is recorded, then collect live data for a set period and have a person review the grouped end reasons against both hypotheses. **Risks:** Extra tracking adds data volume and needs a privacy review.; Abort signals sent at page exit may themselves be lost in some browsers.. Status: proposed.

## K. Human review

The dashboard (`python -m backend.demo_v2.dashboard`, http://127.0.0.1:8765) shows each ranked recommendation with its factors, evidence and timelines, and offers Approve (linked to one prepared change, or 'no prepared change'), Reject, or Needs more evidence, each with a required reason. Decisions are appended to `demo/v2/review/decisions.jsonl`; each line holds the hash of the line before it, the workflow result hash and the recommendation hash, so any edit, deletion or reordering is detected and refused. Only an approval for the current workflow result can switch a change on, and only in a release 1.1 run.

**Status: pending.** No decision has been recorded. Nothing has been approved.

## L. Release 1.0 and release 1.1 evaluation

Method: the release 1.1 run reuses the same plan file, units and seeds; each visit is compared with itself. A pair counts only if both runs completed it with valid data. Verdicts (fixed before the run): insufficient (fewer than 4 valid pairs), not reproduced (signal in fewer than half the problem visits before), worse, improved (signal at most half as often, normal visits not worse, cause applied again, goal-reached count not lower), otherwise persisted. Regressions: any rule newly firing in a normal, look-alike or baseline visit.

**Release 1.1: pending human approval.** No change has been approved yet, so no release 1.1 run and no before/after result exists.

## M. Coverage and completeness

| Measure | Count |
|---|---|
| Pages inventoried | 3 pages + not-found page |
| Interactions inventoried | 32 |
| Catalogue classes | 40 |
| Classes executed | 18 |
| Classes designed only | 8 |
| Classes untestable | 7 |
| Known evidence gaps | 3 |
| Not applicable | 4 |
| Scenarios implemented and executed | 12 (L1, L2, L3, L4, L5, L6, P1, P2, P3, P4, P5, P6) |
| Scenarios reproduced (>= 3 of 4) | 6 |
| Devices | desktop 1440x900 (mouse), mobile 390x844 (touch) |
| Input methods not simulated | keyboard, assistive technology |

## N. Limitations and future work

- Synthetic visitors follow scripts with seeded variation; their reactions (for example waiting longer when a loading notice is shown) are modelled assumptions.
- Four pairs per problem: no statistical significance is claimed.
- Clusters cannot separate components: the pack stores 'unknown', so different causes on the same page and rule share a cluster (P2 with L2).
- S08 cannot tell why a visit ended; aborted requests are recorded as status 0 and count as failed requests.
- Not observable: keyboard and focus problems, broken links (unknown addresses are not recorded), redirects, reload state loss, content clarity.
- Network conditions are simulated with browser routes on one computer; only Chromium is used.
- Agent outputs are precomputed in Claude Code sessions and replayed; validation checks structure and references, not reasoning.
- The V1 validator's restricted vocabulary (for example 'income' and 'matched') is not shown in the agent instructions and clashes with the demo site's own tab label 'Income statement'; truthful answers were rejected for naming it. Store version 4 states the list in the operator prompt; the validator itself was not changed. A correction is told only a reason code, which is why earlier corrections repeated the same mistake.
- The candidate changes were prepared in code before review and stay off until approved; they target problems planted by the authors.

Future work: component labels in the evidence (deferred G11), input-mode and navigation-type fields (deferred M5.1), keyboard journeys, more look-alikes per rule, and larger replicated plans.

## O. Reproduction and demonstration

Environment: Windows, Python 3.12 (`.venv`), Node.js 24, Playwright Chromium. Everything listens on 127.0.0.1.

```
.\scripts\demo.ps1 check        # tests and the frozen V1 demo
.\scripts\demo.ps1 dashboard    # http://127.0.0.1:8765
python -m backend.demo_v2.pipeline --label release-1.0 --release 1.0
python -m backend.demo_v2.agent_sessions --run RUN-ID --pack <pack>
python -m backend.demo_v2.pipeline --label release-1.1 --release 1.1 --from-decisions
python -m backend.demo_v2.compare
```

Artefacts: `demo/v2/inventory`, `catalogue`, `simulation`, `evidence`, `evaluation`, `precomputed_outputs`, `review`, `comparison`, `submission`.

## P. Conclusion

The demonstration shows that privacy-safe interaction events, deterministic rules and evidence-bound agents can surface planted negative interactions and separate most of them from normal look-alike behaviour, while keeping every decision with a person and testing changes with an equivalent rerun. It does not show how real visitors behave, that the agents' reasoning is correct beyond what validation and the hidden-key evaluation measure, or that the changes would help real customers. Recommended next steps: the human review of the ranked recommendations, the release 1.1 run of the approved changes, and the deferred instrumentation that would separate components and input modes.
