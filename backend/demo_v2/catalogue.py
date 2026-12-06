"""The website inventory and the negative-interaction catalogue for demo V2.

The inventory lists every interactive element and behaviour found in the site's source code, with
the file it comes from (a test checks that every file exists and every tracked element ID is listed).
The catalogue assesses each class of negative interaction against that inventory and says honestly
whether it is implemented and executed, designed only, untestable, or not applicable to this site.

    python -m backend.demo_v2.catalogue   # writes demo/v2/inventory/ and demo/v2/catalogue/
"""

import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from backend.demo_v2.plan import DEMO_DIR

SRC = "frontend/site/src"

# id, page, route, interaction, purpose, implementation (source), observable response,
# failure modes, event coverage, devices/inputs, testable, limitations
INVENTORY: list[dict[str, Any]] = [
    {"id": "INV-01", "page": "all", "route": "*", "interaction": "Skip to main content link",
     "purpose": "Keyboard users jump past the header", "source": f"{SRC}/components/Layout.tsx",
     "expected": "Focus moves to the main region", "response": "Focus moves; no visual change except focus ring",
     "failure_modes": ["focus not visible", "target not focusable"], "events": "none (untracked by design)",
     "devices": "desktop and mobile; keyboard", "testable": "static and browser accessibility tests only",
     "limitations": "No keyboard or focus telemetry exists."},
    {"id": "INV-02", "page": "all", "route": "*", "interaction": "Header link Home (nav.home)",
     "purpose": "Go to Home", "source": f"{SRC}/components/Header.tsx",
     "expected": "Home page shows", "response": "Address and heading change",
     "failure_modes": ["ignored navigation", "wrong destination", "link to the current page does nothing"],
     "events": "click, page_view, ui_response(navigation)", "devices": "desktop link; mobile inside Menu",
     "testable": "yes", "limitations": "A click on the link to the current page records a click with no response (S02 look-alike)."},
    {"id": "INV-03", "page": "all", "route": "*", "interaction": "Header link Financials (nav.financials)",
     "purpose": "Go to the statements", "source": f"{SRC}/components/Header.tsx", "expected": "Financials page shows",
     "response": "Address and heading change", "failure_modes": ["ignored navigation", "slow destination"],
     "events": "click, page_view, ui_response(navigation)", "devices": "desktop link; mobile inside Menu",
     "testable": "yes", "limitations": ""},
    {"id": "INV-04", "page": "all", "route": "*", "interaction": "Header link Support (nav.help)",
     "purpose": "Get help", "source": f"{SRC}/components/Header.tsx", "expected": "Support page shows",
     "response": "Address and heading change", "failure_modes": ["help sought after an error (escape)"],
     "events": "click, page_view, help_open, ui_response(navigation)", "devices": "desktop link; mobile inside Menu",
     "testable": "yes", "limitations": "help_open fires on any arrival at Support from another page."},
    {"id": "INV-05", "page": "all", "route": "*", "interaction": "Menu button (narrow screens only)",
     "purpose": "Open the page list on a phone", "source": f"{SRC}/components/Header.tsx",
     "expected": "The list opens; Escape closes it", "response": "aria-expanded changes; list shows",
     "failure_modes": ["menu does not open", "focus lost on close"], "events": "none (untracked)",
     "devices": "mobile only (below 48rem)", "testable": "browser tests only", "limitations": "Untracked: a dead Menu button would be invisible to the evidence."},
    {"id": "INV-06", "page": "all", "route": "*", "interaction": "Browser Back and Forward",
     "purpose": "Return to an earlier page", "source": f"{SRC}/tracker/index.ts (popstate)",
     "expected": "The earlier page shows", "response": "Address changes", "failure_modes": ["lost context", "lost choices"],
     "events": "page_view (no navigation-type field)", "devices": "all", "testable": "yes (journeys)",
     "limitations": "Events do not say whether a page view came from Back, a link or a reload (deferred G4)."},
    {"id": "INV-07", "page": "all", "route": "*", "interaction": "Reload", "purpose": "Refresh the page",
     "source": f"{SRC}/tracker/state.ts", "expected": "Same page shows; the session continues",
     "response": "Full page load", "failure_modes": ["choices lost on reload", "session numbering broken"],
     "events": "page_view with a new page_load_id", "devices": "all", "testable": "partly",
     "limitations": "state_loss is only measured within one page load, so reload losses are not observed."},
    {"id": "INV-08", "page": "not found", "route": "any unknown address", "interaction": "Page not found",
     "purpose": "Tell the visitor the address is wrong", "source": f"{SRC}/pages/NotFoundPage.tsx",
     "expected": "A message and a link to Home", "response": "Message shown", "failure_modes": ["dead end", "broken link"],
     "events": "none: unknown addresses are not recorded", "devices": "all", "testable": "browser tests only",
     "limitations": "Broken links are invisible to the evidence (no page ID exists for them)."},
    {"id": "INV-09", "page": "all", "route": "/ and trailing slash", "interaction": "Address normalisation",
     "purpose": "Send / to /home and /financials/ to /financials", "source": f"{SRC}/App.tsx",
     "expected": "The exact page shows", "response": "Address replaced", "failure_modes": ["unexpected redirect"],
     "events": "page_view of the target only", "devices": "all", "testable": "browser tests only",
     "limitations": "Redirects are not distinguishable in events."},
    {"id": "INV-10", "page": "home", "route": "/home", "interaction": "View financial statements button (home.cta.financials)",
     "purpose": "Main route to the statements", "source": f"{SRC}/pages/HomePage.tsx", "expected": "Financials page shows",
     "response": "Address and heading change", "failure_modes": ["covered by another element", "ignored tap"],
     "events": "click, page_view, ui_response(navigation) (tracked from demo V2)", "devices": "all",
     "testable": "yes (P5)", "limitations": ""},
    {"id": "INV-11", "page": "home", "route": "/home", "interaction": "Company search box",
     "purpose": "Type a company name or ticker", "source": f"{SRC}/components/CompanySearch.tsx",
     "expected": "Accepts text", "response": "Text appears", "failure_modes": ["typed text lost"],
     "events": "none by design: typed text is never recorded", "devices": "all; keyboard and touch keyboard",
     "testable": "yes", "limitations": "Only a fixed phrase code and the length of the query are sent."},
    {"id": "INV-12", "page": "home", "route": "/home", "interaction": "Search button (home.search.submit)",
     "purpose": "Run the search", "source": f"{SRC}/components/CompanySearch.tsx", "expected": "Results or a no-results message",
     "response": "Result list or 'No companies found'", "failure_modes": ["no results for a valid name", "repeated failed searches", "no feedback"],
     "events": "click, search_submit, search_result, ui_response(content_change)", "devices": "all",
     "testable": "yes (P4, L3)", "limitations": "Search runs on the page, so search delay cannot be planted without a request."},
    {"id": "INV-13", "page": "home", "route": "/home", "interaction": "Search result link (home.search.result)",
     "purpose": "Open the company", "source": f"{SRC}/components/CompanySearch.tsx", "expected": "Financials page shows",
     "response": "Address changes", "failure_modes": ["result opens the wrong page"],
     "events": "click, result_open, page_view, ui_response(navigation)", "devices": "all", "testable": "yes",
     "limitations": ""},
    {"id": "INV-14", "page": "home", "route": "/home", "interaction": "Featured company figures",
     "purpose": "Show three headline figures", "source": f"{SRC}/pages/HomePage.tsx", "expected": "Figures readable",
     "response": "none (static)", "failure_modes": ["stale or inconsistent figures"], "events": "scroll_sample only",
     "devices": "all", "testable": "unit tests (same view as Financials)", "limitations": "No event shows which figures were read."},
    {"id": "INV-15", "page": "home", "route": "/home", "interaction": "Help guide link in 'Need help?'",
     "purpose": "Open Support", "source": f"{SRC}/pages/HomePage.tsx", "expected": "Support page shows",
     "response": "Address changes", "failure_modes": ["ignored navigation"], "events": "page_view and help_open only (no click: untracked link)",
     "devices": "all", "testable": "yes", "limitations": "Untracked link (deferred G1a)."},
    {"id": "INV-16", "page": "home", "route": "/home", "interaction": "Notice layer (notice.banner, test stressor only)",
     "purpose": "Announce updated figures", "source": f"{SRC}/components/NoticeBanner.tsx",
     "expected": "Readable notice that does not block the page", "response": "Notice shows",
     "failure_modes": ["covers controls", "catches taps", "cannot be dismissed"],
     "events": "click on notice.banner, viewport_cover", "devices": "mobile (P5)", "testable": "yes (P5)",
     "limitations": "Shown only when the automation-only switch asks for it; ordinary visitors never see it."},
    {"id": "INV-17", "page": "financials", "route": "/financials", "interaction": "Statement tabs (fin.tab.*)",
     "purpose": "Choose income statement, balance sheet or cash flow", "source": f"{SRC}/components/Statements.tsx",
     "expected": "The chosen statement shows", "response": "Table and caption change",
     "failure_modes": ["ignored first click", "re-click on the shown tab does nothing", "arrow keys do not move"],
     "events": "click, tab_change, ui_response(content_change), goal_visible", "devices": "all; arrow keys, Home, End",
     "testable": "yes (P2, L1, L2)", "limitations": "Keyboard changes produce tab_change without a click; input mode is not recorded."},
    {"id": "INV-18", "page": "financials", "route": "/financials", "interaction": "Period buttons (fin.period.*)",
     "purpose": "Choose annual or quarterly", "source": f"{SRC}/components/Statements.tsx", "expected": "Columns change",
     "response": "Table changes", "failure_modes": ["choice lost after navigation"],
     "events": "click, filter_change, ui_response(content_change), goal_visible", "devices": "all",
     "testable": "yes (P3)", "limitations": ""},
    {"id": "INV-19", "page": "financials", "route": "/financials", "interaction": "Statement table (fin.table)",
     "purpose": "Read and compare figures; scrolls sideways on phones", "source": f"{SRC}/components/StatementTable.tsx",
     "expected": "Figures readable", "response": "none (clicks on it are not actions)", "failure_modes": ["clipped columns", "horizontal overflow"],
     "events": "click (no response expected), scroll_sample, goal_visible", "devices": "all; keyboard focusable",
     "testable": "yes", "limitations": "A click on the table looks like a dead click to S02 (look-alike)."},
    {"id": "INV-20", "page": "financials", "route": "/financials", "interaction": "Statements loading (financials.get)",
     "purpose": "Fetch the figures", "source": f"{SRC}/data/loadStatements.ts", "expected": "Figures appear promptly; feedback while waiting; an error if it fails",
     "response": "Statements appear, or an error message", "failure_modes": ["slow load without feedback", "failed load", "abandonment while loading"],
     "events": "request_end (status 0 if the visitor left first)", "devices": "all", "testable": "yes (P1)",
     "limitations": "Network conditions are simulated by browser routes, not a real network."},
    {"id": "INV-21", "page": "financials", "route": "/financials", "interaction": "Download statements CSV (fin.download)",
     "purpose": "Save the figures", "source": f"{SRC}/components/DownloadButton.tsx", "expected": "A file and a confirmation; a message on failure",
     "response": "'Download started' message", "failure_modes": ["silent failure", "repeated failed attempts", "duplicate downloads"],
     "events": "click, download_attempt, request_end(export.get), download_result", "devices": "all",
     "testable": "yes (P6, L6)", "limitations": "Release 1.0 shows nothing when the export fails."},
    {"id": "INV-22", "page": "financials", "route": "/financials", "interaction": "Help guide link below the statements",
     "purpose": "Open Support", "source": f"{SRC}/pages/FinancialsPage.tsx", "expected": "Support page shows",
     "response": "Address changes", "failure_modes": ["lost choices on return"], "events": "page_view, help_open (untracked link)",
     "devices": "all", "testable": "yes", "limitations": "Untracked link (deferred G1a)."},
    {"id": "INV-23", "page": "support", "route": "/support", "interaction": "On-page contents links (#anchors)",
     "purpose": "Jump to a section", "source": f"{SRC}/pages/SupportPage.tsx", "expected": "Section heading in view",
     "response": "Scroll position changes", "failure_modes": ["anchor goes nowhere"], "events": "scroll_sample only",
     "devices": "all", "testable": "browser tests only", "limitations": "Untracked."},
    {"id": "INV-24", "page": "support", "route": "/support", "interaction": "Link to the company's statements",
     "purpose": "Go from help to the figures", "source": f"{SRC}/pages/SupportPage.tsx", "expected": "Financials shows",
     "response": "Address changes", "failure_modes": ["ignored navigation"], "events": "page_view (untracked link)",
     "devices": "all", "testable": "yes", "limitations": "Untracked link (deferred G1a)."},
    {"id": "INV-25", "page": "support", "route": "/support", "interaction": "Common questions (details/summary)",
     "purpose": "Show an answer", "source": f"{SRC}/pages/SupportPage.tsx", "expected": "Answer expands",
     "response": "Answer shows", "failure_modes": ["answer does not expand"], "events": "none (untracked)",
     "devices": "all; keyboard", "testable": "browser tests only", "limitations": "Untracked."},
    {"id": "INV-26", "page": "support", "route": "/support", "interaction": "Glossary and contact text",
     "purpose": "Explain words", "source": f"{SRC}/pages/SupportPage.tsx", "expected": "Readable", "response": "none (static)",
     "failure_modes": ["unclear content"], "events": "scroll_sample", "devices": "all", "testable": "no behavioural test",
     "limitations": "Content clarity cannot be measured from interaction events alone."},
    {"id": "INV-27", "page": "all", "route": "*", "interaction": "Scrolling", "purpose": "Read the page",
     "source": f"{SRC}/tracker/tracker.ts", "expected": "Smooth reading", "response": "Page moves",
     "failure_modes": ["searching back and forth (thrashing)"], "events": "scroll_sample (at most 4 a second)",
     "devices": "all", "testable": "yes", "limitations": "Sampling can miss fast movements."},
    {"id": "INV-28", "page": "all", "route": "*", "interaction": "Layout shifts", "purpose": "Stable layout",
     "source": f"{SRC}/tracker/index.ts", "expected": "No unexpected movement", "response": "none",
     "failure_modes": ["content jumps when statements arrive"], "events": "layout_shift", "devices": "all",
     "testable": "observed only", "limitations": "No rule uses layout_shift; it is shown as context only."},
    {"id": "INV-29", "page": "all", "route": "*", "interaction": "Script errors", "purpose": "Site keeps working",
     "source": f"{SRC}/tracker/index.ts", "expected": "No errors", "response": "none", "failure_modes": ["broken component"],
     "events": "client_error(script_error)", "devices": "all", "testable": "not planted in this demo",
     "limitations": "Messages and stacks are never recorded (they could hold private text)."},
    {"id": "INV-30", "page": "all", "route": "*", "interaction": "Focus after moving to a new page",
     "purpose": "Keyboard and screen-reader users land on the heading", "source": f"{SRC}/components/Layout.tsx",
     "expected": "Focus on the new page's heading", "response": "Focus moves", "failure_modes": ["focus lost", "focus not visible"],
     "events": "none", "devices": "all; keyboard", "testable": "browser tests only", "limitations": "No focus telemetry."},
    {"id": "INV-31", "page": "financials", "route": "/financials", "interaction": "Reduced motion",
     "purpose": "No animation when the visitor asks for less motion", "source": f"{SRC}/styles.css",
     "expected": "The loading spinner (T1) does not spin", "response": "Static spinner", "failure_modes": ["animation ignores the setting"],
     "events": "none", "devices": "all", "testable": "CSS review only", "limitations": "The site has no other animation."},
    {"id": "INV-32", "page": "all", "route": "*", "interaction": "Narrow-screen layout (below 48rem)",
     "purpose": "Usable on phones", "source": f"{SRC}/styles.css", "expected": "No horizontal page overflow; touch targets 44 px",
     "response": "Layout changes", "failure_modes": ["clipped content", "small targets", "covered controls"],
     "events": "device and viewport on every event", "devices": "mobile", "testable": "browser tests and P5",
     "limitations": "Only one phone size (390 x 844) is simulated."},
]  # fmt: skip

# status: executed (implemented and run), designed (defined, not implemented), existing_gap (a real gap in
# the site or evidence), untestable (no observable evidence), not_applicable (the site has no such feature).
CATALOGUE: list[dict[str, Any]] = [
    # Navigation and discoverability
    {"category": "Navigation", "class": "Ignored navigation click", "inventory": ["INV-02", "INV-03", "INV-04"], "status": "designed",
     "detection": "S02", "note": "Same mechanism as P2/P5 (no response). Not planted separately to avoid duplicate scenarios."},
    {"category": "Navigation", "class": "Broken link or dead route", "inventory": ["INV-08"], "status": "untestable",
     "detection": "none", "note": "Unknown addresses record nothing (no page ID). Needs a 'not_found' page ID: schema change, deferred."},
    {"category": "Navigation", "class": "Unexpected redirect", "inventory": ["INV-09"], "status": "untestable", "detection": "none",
     "note": "Redirects cannot be told apart in events (deferred G4)."},
    {"category": "Navigation", "class": "Wrong destination, quick return", "inventory": ["INV-02"], "status": "designed",
     "detection": "S05", "note": "Was P8; excluded by decision to keep the demo smaller."},
    {"category": "Navigation", "class": "Back/forward and refresh problems", "inventory": ["INV-06", "INV-07"], "status": "existing_gap",
     "detection": "none", "note": "No navigation-type field; state_loss is per page load. Deferred G4."},
    {"category": "Navigation", "class": "Lost context after navigation", "inventory": ["INV-18", "INV-22"], "status": "executed",
     "scenarios": ["P3"], "detection": "S12", "note": "A real release 1.0 behaviour: choices reset after leaving Financials."},
    {"category": "Navigation", "class": "Pogo-sticking between pages", "inventory": ["INV-02", "INV-03"], "status": "designed",
     "detection": "S06", "note": "Not planted; normal journeys must not trigger it (checked)."},
    # Clicks and controls
    {"category": "Clicks and controls", "class": "Ignored click (control appears enabled but does nothing)", "inventory": ["INV-17"],
     "status": "executed", "scenarios": ["P2"], "detection": "S02", "note": "Existing F03 switch."},
    {"category": "Clicks and controls", "class": "Rage or repeated clicks", "inventory": ["INV-10", "INV-16"], "status": "executed",
     "scenarios": ["P5"], "detection": "S01", "note": "Three taps within 2 s on the covering layer."},
    {"category": "Clicks and controls", "class": "Re-click on the current choice (normal look-alike)", "inventory": ["INV-17"],
     "status": "executed", "scenarios": ["L2"], "detection": "S02 (false-positive path)", "note": "Shares a cluster with P2."},
    {"category": "Clicks and controls", "class": "Delayed response", "inventory": ["INV-17", "INV-18"], "status": "designed",
     "detection": "S08 (ui_response delay)", "note": "The site's responses are immediate; delaying React updates would be artificial."},
    {"category": "Clicks and controls", "class": "Duplicate actions (double download)", "inventory": ["INV-21"], "status": "designed",
     "detection": "none", "note": "The button ignores clicks while busy; no rule detects duplicates."},
    {"category": "Clicks and controls", "class": "Misleading success feedback", "inventory": ["INV-21"], "status": "untestable",
     "detection": "none", "note": "Events cannot show whether a message was true."},
    # Search
    {"category": "Search", "class": "No-result search for a valid company", "inventory": ["INV-12"], "status": "executed",
     "scenarios": ["P4"], "detection": "S04", "note": "Release 1.0 matches the exact ticker only."},
    {"category": "Search", "class": "Repeated unsuccessful searches", "inventory": ["INV-12"], "status": "executed",
     "scenarios": ["P4"], "detection": "S03", "note": "Three edited searches within 60 s, nothing opened."},
    {"category": "Search", "class": "Exploratory repeated searches (look-alike)", "inventory": ["INV-12", "INV-13"], "status": "executed",
     "scenarios": ["L3"], "detection": "none expected", "note": "A result is opened between searches."},
    {"category": "Search", "class": "Search delay", "inventory": ["INV-12"], "status": "not_applicable",
     "detection": "S08 (search_result latency)", "note": "Search runs on the page with one company; there is no request to slow."},
    {"category": "Search", "class": "Irrelevant results", "inventory": ["INV-12"], "status": "not_applicable",
     "detection": "none", "note": "One fictional company: a result is either it or nothing."},
    # Data and content
    {"category": "Data and content", "class": "Slow loading without feedback, abandonment", "inventory": ["INV-20"], "status": "executed",
     "scenarios": ["P1"], "detection": "S08", "note": "6.5 s delay on the statements request (browser route)."},
    {"category": "Data and content", "class": "Failed request with error state", "inventory": ["INV-20"], "status": "designed",
     "detection": "S10 (repeated), S11 (help after)", "note": "The error message exists; a failed-load scenario was not planted (was P7)."},
    {"category": "Data and content", "class": "Stale or inconsistent figures", "inventory": ["INV-14"], "status": "untestable",
     "detection": "none", "note": "Home and Financials read the same view; events cannot show inconsistency."},
    {"category": "Data and content", "class": "Missing figures (empty state)", "inventory": ["INV-19"], "status": "existing_gap",
     "detection": "none", "note": "'Not available' cells exist in the data; no event marks them."},
    # State and journey continuity
    {"category": "State and journey", "class": "Lost selections after navigation", "inventory": ["INV-17", "INV-18"], "status": "executed",
     "scenarios": ["P3"], "detection": "S12"},
    {"category": "State and journey", "class": "State lost on reload", "inventory": ["INV-07"], "status": "existing_gap",
     "detection": "none", "note": "Not observable: the tracker compares choices within one page load only."},
    {"category": "State and journey", "class": "Abandonment after a failure", "inventory": ["INV-20"], "status": "executed",
     "scenarios": ["P1"], "detection": "S08 + session_end(left)"},
    {"category": "State and journey", "class": "Deliberate exploration (look-alike)", "inventory": ["INV-17"], "status": "executed",
     "scenarios": ["L1"], "detection": "none expected"},
    {"category": "State and journey", "class": "Quick look then leave (look-alike)", "inventory": ["INV-14"], "status": "executed",
     "scenarios": ["L4"], "detection": "none expected"},
    {"category": "State and journey", "class": "Long calm reading (look-alike)", "inventory": ["INV-26"], "status": "executed",
     "scenarios": ["L5"], "detection": "none expected"},
    # Downloads
    {"category": "Downloads", "class": "Silent failed download, repeated attempts", "inventory": ["INV-21"], "status": "executed",
     "scenarios": ["P6"], "detection": "S10", "note": "Two 503 answers, then success."},
    {"category": "Downloads", "class": "Repeated successful downloads (look-alike)", "inventory": ["INV-21"], "status": "executed",
     "scenarios": ["L6"], "detection": "none expected"},
    {"category": "Downloads", "class": "Delayed download", "inventory": ["INV-21"], "status": "designed", "detection": "S08 (request_end)",
     "note": "Same mechanism as P1; not planted separately."},
    # Forms
    {"category": "Forms and input", "class": "Validation failures, lost input, repeated submission", "inventory": [], "status": "not_applicable",
     "detection": "S07 (exists in the analysis code)", "note": "The site has no forms other than search, which has no validation."},
    # Mobile
    {"category": "Mobile and responsive", "class": "Covered control / overlay catches taps", "inventory": ["INV-10", "INV-16"],
     "status": "executed", "scenarios": ["P5"], "detection": "S02, S01; viewport_cover as context"},
    {"category": "Mobile and responsive", "class": "Clipped content, horizontal overflow, small targets", "inventory": ["INV-32"],
     "status": "untestable", "detection": "none", "note": "Checked by static browser tests; no event records clipping."},
    # Keyboard and accessibility
    {"category": "Keyboard and accessibility", "class": "Focus visibility, focus order, keyboard traps", "inventory": ["INV-01", "INV-30"],
     "status": "untestable", "detection": "none", "note": "No keyboard or focus telemetry; axe audits run in the browser tests instead."},
    {"category": "Keyboard and accessibility", "class": "Keyboard-only journeys", "inventory": ["INV-17"], "status": "untestable",
     "detection": "none", "note": "The simulated visitors do not use the keyboard; input mode is not recorded (deferred G3)."},
    {"category": "Keyboard and accessibility", "class": "Reduced-motion problems", "inventory": ["INV-31"], "status": "not_applicable",
     "detection": "none", "note": "The only animation (T1 spinner) stops under reduced motion."},
    # Feedback and recovery
    {"category": "Feedback and recovery", "class": "No response after an action", "inventory": ["INV-21", "INV-16"], "status": "executed",
     "scenarios": ["P5", "P6"], "detection": "S02 / S10"},
    {"category": "Feedback and recovery", "class": "Help sought after an error", "inventory": ["INV-04"], "status": "designed",
     "detection": "S11", "note": "Was P7; excluded by decision. Planted visitors do not go to Support after failures."},
    {"category": "Feedback and recovery", "class": "Recovery by another route", "inventory": ["INV-05", "INV-03"], "status": "executed",
     "scenarios": ["P5"], "detection": "journey evidence", "note": "Visitors recover through the Menu."},
]  # fmt: skip


def write_all(folder: Path = DEMO_DIR) -> dict[str, Any]:
    (folder / "inventory").mkdir(parents=True, exist_ok=True)
    (folder / "catalogue").mkdir(parents=True, exist_ok=True)
    statuses = Counter(c["status"] for c in CATALOGUE)
    summary = {"inventory_items": len(INVENTORY), "pages": sorted({i["page"] for i in INVENTORY}),
               "catalogue_classes": len(CATALOGUE), "by_status": dict(statuses)}  # fmt: skip
    (folder / "inventory" / "inventory.json").write_bytes((json.dumps({"items": INVENTORY}, indent=2) + "\n").encode())
    (folder / "catalogue" / "catalogue.json").write_bytes((json.dumps({"summary": summary, "classes": CATALOGUE}, indent=2) + "\n").encode())
    lines = ["# Website inventory (source-derived)", "", f"{len(INVENTORY)} items. Every source file is checked by a test.", "",
             "| ID | Page | Interaction | Events | Testable | Limitations |", "|---|---|---|---|---|---|"]  # fmt: skip
    lines += [f"| {i['id']} | {i['page']} | {i['interaction']} (`{i['source']}`) | {i['events']} | {i['testable']} | {i['limitations']} |" for i in INVENTORY]
    (folder / "inventory" / "inventory.md").write_bytes(("\n".join(lines) + "\n").encode())
    lines = ["# Negative-interaction catalogue", "", f"{len(CATALOGUE)} classes: " +
             ", ".join(f"{n} {s}" for s, n in sorted(statuses.items())) + ".", "",
             "Status: executed = implemented and run in the simulation; designed = defined, not implemented; "
             "existing_gap = a real gap in the site or its evidence; untestable = no observable evidence; "
             "not_applicable = the site has no such feature.", "",
             "| Category | Class | Status | Scenarios | Detection | Inventory | Note |", "|---|---|---|---|---|---|---|"]  # fmt: skip
    lines += [f"| {c['category']} | {c['class']} | {c['status']} | {', '.join(c.get('scenarios', [])) or '—'} | {c['detection']} | "
              f"{', '.join(c['inventory']) or '—'} | {c.get('note', '')} |" for c in CATALOGUE]  # fmt: skip
    (folder / "catalogue" / "catalogue.md").write_bytes(("\n".join(lines) + "\n").encode())
    return summary


if __name__ == "__main__":
    print(json.dumps(write_all(), indent=2))
    sys.exit(0)
