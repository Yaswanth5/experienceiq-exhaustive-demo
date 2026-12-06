# Negative-interaction catalogue

40 classes: 8 designed, 18 executed, 3 existing_gap, 4 not_applicable, 7 untestable.

Status: executed = implemented and run in the simulation; designed = defined, not implemented; existing_gap = a real gap in the site or its evidence; untestable = no observable evidence; not_applicable = the site has no such feature.

| Category | Class | Status | Scenarios | Detection | Inventory | Note |
|---|---|---|---|---|---|---|
| Navigation | Ignored navigation click | designed | — | S02 | INV-02, INV-03, INV-04 | Same mechanism as P2/P5 (no response). Not planted separately to avoid duplicate scenarios. |
| Navigation | Broken link or dead route | untestable | — | none | INV-08 | Unknown addresses record nothing (no page ID). Needs a 'not_found' page ID: schema change, deferred. |
| Navigation | Unexpected redirect | untestable | — | none | INV-09 | Redirects cannot be told apart in events (deferred G4). |
| Navigation | Wrong destination, quick return | designed | — | S05 | INV-02 | Was P8; excluded by decision to keep the demo smaller. |
| Navigation | Back/forward and refresh problems | existing_gap | — | none | INV-06, INV-07 | No navigation-type field; state_loss is per page load. Deferred G4. |
| Navigation | Lost context after navigation | executed | P3 | S12 | INV-18, INV-22 | A real release 1.0 behaviour: choices reset after leaving Financials. |
| Navigation | Pogo-sticking between pages | designed | — | S06 | INV-02, INV-03 | Not planted; normal journeys must not trigger it (checked). |
| Clicks and controls | Ignored click (control appears enabled but does nothing) | executed | P2 | S02 | INV-17 | Existing F03 switch. |
| Clicks and controls | Rage or repeated clicks | executed | P5 | S01 | INV-10, INV-16 | Three taps within 2 s on the covering layer. |
| Clicks and controls | Re-click on the current choice (normal look-alike) | executed | L2 | S02 (false-positive path) | INV-17 | Shares a cluster with P2. |
| Clicks and controls | Delayed response | designed | — | S08 (ui_response delay) | INV-17, INV-18 | The site's responses are immediate; delaying React updates would be artificial. |
| Clicks and controls | Duplicate actions (double download) | designed | — | none | INV-21 | The button ignores clicks while busy; no rule detects duplicates. |
| Clicks and controls | Misleading success feedback | untestable | — | none | INV-21 | Events cannot show whether a message was true. |
| Search | No-result search for a valid company | executed | P4 | S04 | INV-12 | Release 1.0 matches the exact ticker only. |
| Search | Repeated unsuccessful searches | executed | P4 | S03 | INV-12 | Three edited searches within 60 s, nothing opened. |
| Search | Exploratory repeated searches (look-alike) | executed | L3 | none expected | INV-12, INV-13 | A result is opened between searches. |
| Search | Search delay | not_applicable | — | S08 (search_result latency) | INV-12 | Search runs on the page with one company; there is no request to slow. |
| Search | Irrelevant results | not_applicable | — | none | INV-12 | One fictional company: a result is either it or nothing. |
| Data and content | Slow loading without feedback, abandonment | executed | P1 | S08 | INV-20 | 6.5 s delay on the statements request (browser route). |
| Data and content | Failed request with error state | designed | — | S10 (repeated), S11 (help after) | INV-20 | The error message exists; a failed-load scenario was not planted (was P7). |
| Data and content | Stale or inconsistent figures | untestable | — | none | INV-14 | Home and Financials read the same view; events cannot show inconsistency. |
| Data and content | Missing figures (empty state) | existing_gap | — | none | INV-19 | 'Not available' cells exist in the data; no event marks them. |
| State and journey | Lost selections after navigation | executed | P3 | S12 | INV-17, INV-18 |  |
| State and journey | State lost on reload | existing_gap | — | none | INV-07 | Not observable: the tracker compares choices within one page load only. |
| State and journey | Abandonment after a failure | executed | P1 | S08 + session_end(left) | INV-20 |  |
| State and journey | Deliberate exploration (look-alike) | executed | L1 | none expected | INV-17 |  |
| State and journey | Quick look then leave (look-alike) | executed | L4 | none expected | INV-14 |  |
| State and journey | Long calm reading (look-alike) | executed | L5 | none expected | INV-26 |  |
| Downloads | Silent failed download, repeated attempts | executed | P6 | S10 | INV-21 | Two 503 answers, then success. |
| Downloads | Repeated successful downloads (look-alike) | executed | L6 | none expected | INV-21 |  |
| Downloads | Delayed download | designed | — | S08 (request_end) | INV-21 | Same mechanism as P1; not planted separately. |
| Forms and input | Validation failures, lost input, repeated submission | not_applicable | — | S07 (exists in the analysis code) | — | The site has no forms other than search, which has no validation. |
| Mobile and responsive | Covered control / overlay catches taps | executed | P5 | S02, S01; viewport_cover as context | INV-10, INV-16 |  |
| Mobile and responsive | Clipped content, horizontal overflow, small targets | untestable | — | none | INV-32 | Checked by static browser tests; no event records clipping. |
| Keyboard and accessibility | Focus visibility, focus order, keyboard traps | untestable | — | none | INV-01, INV-30 | No keyboard or focus telemetry; axe audits run in the browser tests instead. |
| Keyboard and accessibility | Keyboard-only journeys | untestable | — | none | INV-17 | The simulated visitors do not use the keyboard; input mode is not recorded (deferred G3). |
| Keyboard and accessibility | Reduced-motion problems | not_applicable | — | none | INV-31 | The only animation (T1 spinner) stops under reduced motion. |
| Feedback and recovery | No response after an action | executed | P5, P6 | S02 / S10 | INV-21, INV-16 |  |
| Feedback and recovery | Help sought after an error | designed | — | S11 | INV-04 | Was P7; excluded by decision. Planted visitors do not go to Support after failures. |
| Feedback and recovery | Recovery by another route | executed | P5 | journey evidence | INV-05, INV-03 | Visitors recover through the Menu. |
