# Negative-interaction coverage audit (demo V2)

Coverage audit of demo V2. Synthetic visitors only; no claim of exhaustive real-world coverage.

Plan `demo-v1` (sha256 `0f16e9a126342340`): 70 visits; roles {'problem': 24, 'normal': 24, 'baseline': 10, 'lookalike': 12}; devices {'mobile': 39, 'desktop': 31}. 32 interactive items inventoried from the source.

## Coverage matrix summary

| Category | Classes |
|---|---|
| 1. Implemented and tested (executed in the 70-visit simulation) | 18 |
| 2. Implemented in the site but not exercised by the simulation | 2 |
| 3. Planned (designed) but not implemented as a scenario | 6 |
| 4. Not supported: the site has no such feature | 4 |
| 5. Not observable from the available events | 10 |

Total: 40 classes. Only category 1 counts as covered.

## 1. Implemented and tested (executed in the 70-visit simulation)

| Area | Class | Site items exercised (inventory) | Detection rule | Note |
|---|---|---|---|---|
| Navigation | Lost context after navigation | INV-18, INV-22 | S12 | A real release 1.0 behaviour: choices reset after leaving Financials. |
| Clicks and controls | Ignored click (control appears enabled but does nothing) | INV-17 | S02 | Existing F03 switch. |
| Clicks and controls | Rage or repeated clicks | INV-10, INV-16 | S01 | Three taps within 2 s on the covering layer. |
| Clicks and controls | Re-click on the current choice (normal look-alike) | INV-17 | S02 (false-positive path) | Shares a cluster with P2. |
| Search | No-result search for a valid company | INV-12 | S04 | Release 1.0 matches the exact ticker only. |
| Search | Repeated unsuccessful searches | INV-12 | S03 | Three edited searches within 60 s, nothing opened. |
| Search | Exploratory repeated searches (look-alike) | INV-12, INV-13 | none expected | A result is opened between searches. |
| Data and content | Slow loading without feedback, abandonment | INV-20 | S08 | 6.5 s delay on the statements request (browser route). |
| State and journey | Lost selections after navigation | INV-17, INV-18 | S12 |  |
| State and journey | Abandonment after a failure | INV-20 | S08 + session_end(left) |  |
| State and journey | Deliberate exploration (look-alike) | INV-17 | none expected |  |
| State and journey | Quick look then leave (look-alike) | INV-14 | none expected |  |
| State and journey | Long calm reading (look-alike) | INV-26 | none expected |  |
| Downloads | Silent failed download, repeated attempts | INV-21 | S10 | Two 503 answers, then success. |
| Downloads | Repeated successful downloads (look-alike) | INV-21 | none expected |  |
| Mobile and responsive | Covered control / overlay catches taps | INV-10, INV-16 | S02, S01; viewport_cover as context |  |
| Feedback and recovery | No response after an action | INV-21, INV-16 | S02 / S10 |  |
| Feedback and recovery | Recovery by another route | INV-05, INV-03 | journey evidence | Visitors recover through the Menu. |

## 2. Implemented in the site but not exercised by the simulation

| Area | Class | Site items exercised (inventory) | Detection rule | Note |
|---|---|---|---|---|
| Clicks and controls | Duplicate actions (double download) | INV-21 | none | The download button ignores clicks while busy; no simulated visit double-clicks it and no rule detects duplicates. |
| Data and content | Failed request with error state | INV-20 | S10 (repeated), S11 (help after) | The error state exists (release 1.0 message; release 1.1 retry) and is covered by browser tests, but no simulated visit receives a failed statements request. |

## 3. Planned (designed) but not implemented as a scenario

| Area | Class | Site items exercised (inventory) | Detection rule | Note |
|---|---|---|---|---|
| Navigation | Ignored navigation click | INV-02, INV-03, INV-04 | S02 | Same mechanism as P2/P5 (no response). Not planted separately to avoid duplicate scenarios. |
| Navigation | Wrong destination, quick return | INV-02 | S05 | Was P8; excluded by decision to keep the demo smaller. |
| Navigation | Pogo-sticking between pages | INV-02, INV-03 | S06 | Not planted; normal journeys must not trigger it (checked). |
| Clicks and controls | Delayed response | INV-17, INV-18 | S08 (ui_response delay) | The site's responses are immediate; delaying React updates would be artificial. |
| Downloads | Delayed download | INV-21 | S08 (request_end) | Same mechanism as P1; not planted separately. |
| Feedback and recovery | Help sought after an error | INV-04 | S11 | Was P7; excluded by decision. Planted visitors do not go to Support after failures. |

## 4. Not supported: the site has no such feature

| Area | Class | Site items exercised (inventory) | Detection rule | Note |
|---|---|---|---|---|
| Search | Search delay | INV-12 | S08 (search_result latency) | Search runs on the page with one company; there is no request to slow. |
| Search | Irrelevant results | INV-12 | none | One fictional company: a result is either it or nothing. |
| Forms and input | Validation failures, lost input, repeated submission | - | S07 (exists in the analysis code) | The site has no forms other than search, which has no validation. |
| Keyboard and accessibility | Reduced-motion problems | INV-31 | none | The only animation (T1 spinner) stops under reduced motion. |

## 5. Not observable from the available events

| Area | Class | Site items exercised (inventory) | Detection rule | Note |
|---|---|---|---|---|
| Navigation | Broken link or dead route | INV-08 | none | Unknown addresses record nothing (no page ID). Needs a 'not_found' page ID: schema change, deferred. |
| Navigation | Unexpected redirect | INV-09 | none | Redirects cannot be told apart in events (deferred G4). |
| Navigation | Back/forward and refresh problems | INV-06, INV-07 | none | No navigation-type field; state_loss is per page load. Deferred G4. |
| Clicks and controls | Misleading success feedback | INV-21 | none | Events cannot show whether a message was true. |
| Data and content | Stale or inconsistent figures | INV-14 | none | Home and Financials read the same view; events cannot show inconsistency. |
| Data and content | Missing figures (empty state) | INV-19 | none | 'Not available' cells exist in the data; no event marks them. |
| State and journey | State lost on reload | INV-07 | none | Not observable: the tracker compares choices within one page load only. |
| Mobile and responsive | Clipped content, horizontal overflow, small targets | INV-32 | none | Checked by static browser tests; no event records clipping. |
| Keyboard and accessibility | Focus visibility, focus order, keyboard traps | INV-01, INV-30 | none | No keyboard or focus telemetry; axe audits run in the browser tests instead. |
| Keyboard and accessibility | Keyboard-only journeys | INV-17 | none | The simulated visitors do not use the keyboard; input mode is not recorded (deferred G3). |

## Planted problems and their intended signals

| ID | Problem | Page | Expected rules | Cause applied by the test | Prepared change |
|---|---|---|---|---|---|
| P1 | Slow statements, no loading feedback | financials | S08 | statements request delayed 6.5 s (network route) | loading_feedback |
| P2 | First tab click ignored | financials | S02 | first-click switch (existing F03 test switch) | None |
| P3 | Statement choices lost after visiting Support | financials | S12 | journey: choose statement and period, visit Support, come back | keep_selection |
| P4 | Search by company name finds nothing | home | S04, S03 | journey: visitor searches by company name | name_search |
| P5 | Notice layer covers the main button on phones | home | S02, S01 | mobile notice switched on (automation-only switch) | notice_in_flow |
| P6 | CSV export fails silently | financials | S10 | export request answers 503 twice (network route) | None |

## Look-alike (harmless) behaviours and false-positive protections

| ID | Behaviour | Expected |
|---|---|---|
| L1 | Deliberate cycling through every statement | no rule fires |
| L2 | Re-clicking the statement already shown | S02 fires (known false-positive path) |
| L3 | Explorer: repeated ticker searches, each result opened | no rule fires |
| L4 | Quick look at the Home figures, then leaves | no rule fires |
| L5 | Long, calm read of Support | no rule fires |
| L6 | Two successful downloads | no rule fires |

Protections: each problem visit has a matched normal visit (same device, persona and seed); ten baseline visits; look-alikes that resemble each problem; rule thresholds fixed before the runs; the evaluator never feeds the agents.

## Browser, viewport, accessibility and environment coverage

| Area | What was covered | Status |
|---|---|---|
| Browsers | Chromium only (Playwright). Firefox and WebKit not run. | Not tested |
| Viewports | Desktop 1440x900 with mouse; mobile 390x844 with touch (is_mobile, has_touch). No tablet size. | Partly |
| Keyboard | Synthetic visitors never use the keyboard; browser tests check focus order, tab keys and the T4 dismiss by keyboard. | Browser tests only |
| Accessibility | axe audits and role and name checks run in the browser tests; disability or assistive-technology use is never simulated or inferred. | Browser tests only |
| Reduced motion | The only animation (the T1 spinner) stops under prefers-reduced-motion; checked statically, not simulated. | Static check |
| Network | Delays and failures are applied with browser routes on one computer (6.5 s statements delay; two export 503s). No real network variation. | Simulated |

## Untested combinations

- Two or more planted problems in the same visit (each visit carries at most one cause).
- A failed statements request in the simulation (only browser tests cover it).
- Keyboard-only and screen-reader journeys.
- Tablet viewports, landscape phones, and browsers other than Chromium.
- Slow or failing search (the search runs on the page; there is no request to slow).
- Visitors returning in a new session (every visit is a single session).
- More than one company (the catalogue has one fictional company, so T2's company switch is unit-tested only).

## Interaction types not represented by the site or the event schema

- Forms with validation, logins, payments, checkout or file upload: the site has none.
- Typed text, keystrokes and form values: never recorded by design (privacy).
- Unknown addresses (broken links), redirects and back/forward or reload navigation: no event or field records them.
- Whether content is clear, figures are correct, or a message is true: not observable from interaction events.
- Pointer coordinates and element bounds: not recorded, so a covered control is known only from viewport_cover.

## Limits of synthetic visitors

- Scripted journeys with seeded variation; reactions (for example waiting three times longer when a loading notice is visible) are modelled assumptions, not observed human behaviour.
- Four pairs per problem: enough to show a signal, not to estimate a rate or claim significance.
- The authors planted the problems and prepared the changes, so the before/after comparison tests the method, not independent product work.

## The missed P2 problem and lessons learned

P2 (the first click on a statement tab is ignored) fired its rule, S02, in all four problem visits and in no matched normal visit. The four-agent analysis still missed it: the evidence pack groups hits by page and rule with the component recorded as `unknown`, so `CL-financials-unknown-S02` mixed the four P2 visits with the two L2 visits (re-clicking the statement already shown, a harmless look-alike). The detection agent read the cluster as ordinary tab use and dismissed it.

Lessons: (1) clusters need a component or element dimension so different causes on the same rule are not merged (deferred G11); (2) an ignored click should carry whether the clicked control was already selected, which separates P2 from L2 directly; (3) the evaluation should report missed problems per cluster, as it now does; (4) a look-alike that shares a rule with a planted problem tests the agents, not only the rules, and should be kept.
