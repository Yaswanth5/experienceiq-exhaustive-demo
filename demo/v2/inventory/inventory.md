# Website inventory (source-derived)

32 items. Every source file is checked by a test.

| ID | Page | Interaction | Events | Testable | Limitations |
|---|---|---|---|---|---|
| INV-01 | all | Skip to main content link (`frontend/site/src/components/Layout.tsx`) | none (untracked by design) | static and browser accessibility tests only | No keyboard or focus telemetry exists. |
| INV-02 | all | Header link Home (nav.home) (`frontend/site/src/components/Header.tsx`) | click, page_view, ui_response(navigation) | yes | A click on the link to the current page records a click with no response (S02 look-alike). |
| INV-03 | all | Header link Financials (nav.financials) (`frontend/site/src/components/Header.tsx`) | click, page_view, ui_response(navigation) | yes |  |
| INV-04 | all | Header link Support (nav.help) (`frontend/site/src/components/Header.tsx`) | click, page_view, help_open, ui_response(navigation) | yes | help_open fires on any arrival at Support from another page. |
| INV-05 | all | Menu button (narrow screens only) (`frontend/site/src/components/Header.tsx`) | none (untracked) | browser tests only | Untracked: a dead Menu button would be invisible to the evidence. |
| INV-06 | all | Browser Back and Forward (`frontend/site/src/tracker/index.ts (popstate)`) | page_view (no navigation-type field) | yes (journeys) | Events do not say whether a page view came from Back, a link or a reload (deferred G4). |
| INV-07 | all | Reload (`frontend/site/src/tracker/state.ts`) | page_view with a new page_load_id | partly | state_loss is only measured within one page load, so reload losses are not observed. |
| INV-08 | not found | Page not found (`frontend/site/src/pages/NotFoundPage.tsx`) | none: unknown addresses are not recorded | browser tests only | Broken links are invisible to the evidence (no page ID exists for them). |
| INV-09 | all | Address normalisation (`frontend/site/src/App.tsx`) | page_view of the target only | browser tests only | Redirects are not distinguishable in events. |
| INV-10 | home | View financial statements button (home.cta.financials) (`frontend/site/src/pages/HomePage.tsx`) | click, page_view, ui_response(navigation) (tracked from demo V2) | yes (P5) |  |
| INV-11 | home | Company search box (`frontend/site/src/components/CompanySearch.tsx`) | none by design: typed text is never recorded | yes | Only a fixed phrase code and the length of the query are sent. |
| INV-12 | home | Search button (home.search.submit) (`frontend/site/src/components/CompanySearch.tsx`) | click, search_submit, search_result, ui_response(content_change) | yes (P4, L3) | Search runs on the page, so search delay cannot be planted without a request. |
| INV-13 | home | Search result link (home.search.result) (`frontend/site/src/components/CompanySearch.tsx`) | click, result_open, page_view, ui_response(navigation) | yes |  |
| INV-14 | home | Featured company figures (`frontend/site/src/pages/HomePage.tsx`) | scroll_sample only | unit tests (same view as Financials) | No event shows which figures were read. |
| INV-15 | home | Help guide link in 'Need help?' (`frontend/site/src/pages/HomePage.tsx`) | page_view and help_open only (no click: untracked link) | yes | Untracked link (deferred G1a). |
| INV-16 | home | Notice layer (notice.banner, test stressor only) (`frontend/site/src/components/NoticeBanner.tsx`) | click on notice.banner, viewport_cover | yes (P5) | Shown only when the automation-only switch asks for it; ordinary visitors never see it. |
| INV-17 | financials | Statement tabs (fin.tab.*) (`frontend/site/src/components/Statements.tsx`) | click, tab_change, ui_response(content_change), goal_visible | yes (P2, L1, L2) | Keyboard changes produce tab_change without a click; input mode is not recorded. |
| INV-18 | financials | Period buttons (fin.period.*) (`frontend/site/src/components/Statements.tsx`) | click, filter_change, ui_response(content_change), goal_visible | yes (P3) |  |
| INV-19 | financials | Statement table (fin.table) (`frontend/site/src/components/StatementTable.tsx`) | click (no response expected), scroll_sample, goal_visible | yes | A click on the table looks like a dead click to S02 (look-alike). |
| INV-20 | financials | Statements loading (financials.get) (`frontend/site/src/data/loadStatements.ts`) | request_end (status 0 if the visitor left first) | yes (P1) | Network conditions are simulated by browser routes, not a real network. |
| INV-21 | financials | Download statements CSV (fin.download) (`frontend/site/src/components/DownloadButton.tsx`) | click, download_attempt, request_end(export.get), download_result | yes (P6, L6) | Release 1.0 shows nothing when the export fails. |
| INV-22 | financials | Help guide link below the statements (`frontend/site/src/pages/FinancialsPage.tsx`) | page_view, help_open (untracked link) | yes | Untracked link (deferred G1a). |
| INV-23 | support | On-page contents links (#anchors) (`frontend/site/src/pages/SupportPage.tsx`) | scroll_sample only | browser tests only | Untracked. |
| INV-24 | support | Link to the company's statements (`frontend/site/src/pages/SupportPage.tsx`) | page_view (untracked link) | yes | Untracked link (deferred G1a). |
| INV-25 | support | Common questions (details/summary) (`frontend/site/src/pages/SupportPage.tsx`) | none (untracked) | browser tests only | Untracked. |
| INV-26 | support | Glossary and contact text (`frontend/site/src/pages/SupportPage.tsx`) | scroll_sample | no behavioural test | Content clarity cannot be measured from interaction events alone. |
| INV-27 | all | Scrolling (`frontend/site/src/tracker/tracker.ts`) | scroll_sample (at most 4 a second) | yes | Sampling can miss fast movements. |
| INV-28 | all | Layout shifts (`frontend/site/src/tracker/index.ts`) | layout_shift | observed only | No rule uses layout_shift; it is shown as context only. |
| INV-29 | all | Script errors (`frontend/site/src/tracker/index.ts`) | client_error(script_error) | not planted in this demo | Messages and stacks are never recorded (they could hold private text). |
| INV-30 | all | Focus after moving to a new page (`frontend/site/src/components/Layout.tsx`) | none | browser tests only | No focus telemetry. |
| INV-31 | financials | Reduced motion (`frontend/site/src/styles.css`) | none | CSS review only | The site has no other animation. |
| INV-32 | all | Narrow-screen layout (below 48rem) (`frontend/site/src/styles.css`) | device and viewport on every event | browser tests and P5 | Only one phone size (390 x 844) is simulated. |
