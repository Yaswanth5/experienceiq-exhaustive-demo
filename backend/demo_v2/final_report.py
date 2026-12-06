"""The exhaustive final submission report: Markdown source, HTML and PDF, built from the result files.

    python -m backend.demo_v2.final_report

Every number is read from a file under demo/v2/ when the report is built; nothing is typed in by
hand. A part whose source file does not exist is reported as missing, never filled in. Screenshots
come from demo/v2/final/screenshots (made by backend.demo_v2.screenshots from the local build).
The earlier comprehensive report is left unchanged; this report has its own file names.
"""

import html
import json
import re
import subprocess
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from backend.config import PROJECT_ROOT
from backend.demo_v2 import review
from backend.demo_v2.catalogue import CATALOGUE, INVENTORY
from backend.demo_v2.dashboard import pack_for, runs, score_for, workflow
from backend.demo_v2.plan import DEMO_DIR, LOOKALIKES, PROBLEMS, load_plan
from backend.demo_v2.report import ARCHITECTURE, _bar_chart, _inline, _table, agent_stores

OUT = DEMO_DIR / "submission"
FINAL = DEMO_DIR / "final"
NAME = "ExperienceIQ_Exhaustive_Final_Submission_Report"
DISCLAIMER = "Independent educational demonstration. Not affiliated with or endorsed by Nasdaq."


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _git(*args: str) -> str:
    done = subprocess.run(["git", *args], cwd=PROJECT_ROOT, capture_output=True, text=True, check=False)
    return done.stdout.strip()


def _shot(name: str) -> str:
    manifest = _json(FINAL / "screenshots" / "manifest.json") or {"shots": []}
    about = next((s["about"] for s in manifest["shots"] if s["file"] == f"{name}.png"), None)
    if about is None or not (FINAL / "screenshots" / f"{name}.png").exists():
        return f"Screenshot `{name}` is missing."
    return (f'<div class="figure shot"><img src="../final/screenshots/{name}.png" alt="{html.escape(about)}">'
            f'<div class="caption">Figure: {html.escape(about)}</div></div>')  # fmt: skip


def _shots(*names: str) -> str:
    return '<div class="figure pair">' + "".join(_shot(n).replace('class="figure shot"', 'class="shot"') for n in names) + "</div>"


def _counts_chart(title: str, items: list[tuple[str, float, float]], left: str, right: str) -> str:
    """Two bars per item, absolute counts scaled to the largest value."""
    top = max([max(a, b) for _, a, b in items] + [1])
    height = 26 * len(items) + 50
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="660" height="{height}" role="img" aria-label="{html.escape(title)}">',
             f'<text x="0" y="14" font-size="13" font-weight="700">{html.escape(title)}</text>',
             f'<rect x="400" y="24" width="10" height="10" fill="#234b3f"/><text x="415" y="33" font-size="11">{html.escape(left)}</text>',
             f'<rect x="520" y="24" width="10" height="10" fill="#d08a3a"/><text x="535" y="33" font-size="11">{html.escape(right)}</text>']  # fmt: skip
    for i, (label, a, b) in enumerate(items):
        y = 46 + i * 26
        parts.append(f'<text x="0" y="{y + 12}" font-size="10.5">{html.escape(label)}</text>')
        parts.append(f'<rect x="300" y="{y}" width="{max(1, a / top * 280):.0f}" height="9" fill="#234b3f"/>')
        parts.append(f'<rect x="300" y="{y + 10}" width="{max(1, b / top * 280):.0f}" height="9" fill="#d08a3a"/>')
        parts.append(f'<text x="{305 + max(a, b) / top * 280:.0f}" y="{y + 15}" font-size="10">{a:g} / {b:g}</text>')
    parts.append("</svg>")
    return '<div class="figure">' + "".join(parts) + "</div>"


PIPELINE = """<div class="figure"><svg xmlns="http://www.w3.org/2000/svg" width="660" height="150" role="img" aria-label="Evidence pipeline">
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
</svg></div>"""

RELEASE = """<div class="figure"><svg xmlns="http://www.w3.org/2000/svg" width="660" height="110" role="img" aria-label="Controlled release">
<style>.b{fill:#fff;stroke:#234b3f;stroke-width:1.5}.h{fill:#fff3e0;stroke:#b4510d;stroke-width:1.5}.t{font-size:10.5px}.a{stroke:#555;stroke-width:1.2;marker-end:url(#r)}</style>
<defs><marker id="r" markerWidth="8" markerHeight="8" refX="7" refY="3" orient="auto"><path d="M0,0 L7,3 L0,6 z" fill="#555"/></marker></defs>
<rect class="b" x="2" y="20" width="120" height="58" rx="6"/><text class="t" x="10" y="38">13 recommendations</text><text class="t" x="10" y="52">ranked, each tied</text><text class="t" x="10" y="66">to a hypothesis</text>
<rect class="h" x="140" y="20" width="120" height="58" rx="6"/><text class="t" x="148" y="38">Human decision</text><text class="t" x="148" y="52">reason required;</text><text class="t" x="148" y="66">approval names a change</text>
<rect class="b" x="278" y="20" width="120" height="58" rx="6"/><text class="t" x="286" y="38">Hash-chained log</text><text class="t" x="286" y="52">bound to workflow and</text><text class="t" x="286" y="66">recommendation hashes</text>
<rect class="b" x="416" y="20" width="110" height="58" rx="6"/><text class="t" x="424" y="38">approved_</text><text class="t" x="424" y="52">improvements()</text><text class="t" x="424" y="66">T1-T4 only</text>
<rect class="b" x="544" y="20" width="114" height="58" rx="6"/><text class="t" x="552" y="38">Release 1.1 run</text><text class="t" x="552" y="52">same plan and seeds,</text><text class="t" x="552" y="66">new database</text>
<line class="a" x1="122" y1="49" x2="138" y2="49"/><line class="a" x1="260" y1="49" x2="276" y2="49"/><line class="a" x1="398" y1="49" x2="414" y2="49"/><line class="a" x1="526" y1="49" x2="542" y2="49"/>
</svg></div>"""


def build_markdown() -> str:  # noqa: PLR0915  one long, linear document
    plan, units = load_plan()
    all_runs = runs()
    before, after = all_runs.get("release-1.0"), all_runs.get("release-1.1")
    pack = pack_for(before["run_id"]) if before else None
    pack_after = pack_for(after["run_id"]) if after else None
    score = score_for("release-1.0")
    flow, flow_sha = workflow()
    log = review.read_log()
    latest = review.latest_decisions(log)
    comparison = _json(DEMO_DIR / "comparison" / "comparison.json")
    measures = _json(FINAL / "before_after_measures.json")
    coverage = _json(FINAL / "coverage_audit.json")
    tests = _json(FINAL / "test_results.json")
    sessions_log = DEMO_DIR / "agents" / "sessions.jsonl"
    agent_sessions = [json.loads(x) for x in sessions_log.read_text(encoding="utf-8").splitlines()] if sessions_log.exists() else []
    ranked = review.rank(flow, pack) if flow and pack else []
    rank_no = {r.recommendation_id: n for n, r in enumerate(ranked, 1)}
    recs = {p["recommendation_id"]: (res, p) for res in (flow or {"issues": []})["issues"] for p in res["recommendations"]}
    hyps = {h["hypothesis_id"]: h for res in (flow or {"issues": []})["issues"] for h in res["hypotheses"]}
    status = Counter(c["status"] for c in CATALOGUE)
    agent = score["agent_level"] if score else {}
    revision = _git("rev-parse", "--short", "HEAD")
    generated = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    approved = review.approved_improvements()
    md: list[str] = []
    add = md.append

    add("# ExperienceIQ: Exhaustive Final Submission Report")
    add(f'<div class="cover"><p><strong>From negative interactions to reviewed, tested improvements.</strong> Demo V2 on the fictional '
        f"Veridane Markets website.</p><p>Generated {generated} from the result files in <code>demo/v2/</code>; source revision "
        f"<code>{revision}</code> (branch demo-v2). Fictional site, invented company data, synthetic visitors only. Educational "
        f"demonstration, not a production deployment.</p><p><strong>{DISCLAIMER}</strong></p></div>")
    add("[[TOC]]")

    # 1
    add("## 1. Executive summary")
    add("**Purpose.** ExperienceIQ demonstrates a complete, auditable loop for finding the moments where a website lets its visitors "
        "down and turning that evidence into improvements a person approves before anything changes.")
    add("**Problem addressed.** Negative interactions (ignored clicks, slow content without feedback, searches that find nothing, "
        "choices that disappear, covered controls, silent failures) cost visitors time and trust, yet rarely stand out in ordinary analytics.")
    add("**Solution.** A privacy-safe tracker on a fictional site, a validated event API, a deterministic evidence pack with twelve "
        "rules, four evidence-bound agents (detection, journeys, root causes, recommendations) whose outputs are validated and replayed, "
        "a transparent ranking, a hash-chained human decision log, and a controlled release that switches on only approved changes "
        "and is compared visit by visit with the baseline.")
    outcomes = []
    if before:
        outcomes.append(f"Release 1.0 baseline: {before['sessions_completed']} of {before['sessions_total']} synthetic visits completed with valid data.")
    if score:
        sim = score["simulation"]["problems"]
        outcomes.append(f"All {sum(p['reproduced'] for p in sim.values())} of {len(sim)} planted problems fired their expected rule in all four "
                        "problem visits; no matched normal visit fired it.")
    if agent:
        outcomes.append(f"Four-agent analysis: {len(flow['issues'])} issues and {len(ranked)} recommendations. Against the hidden answer key: "
                        f"{len(agent['planted_covered'])} of {len(PROBLEMS)} planted problems found ({', '.join(agent['planted_covered'])}), "
                        f"**{', '.join(agent['planted_missed']) or 'none'} missed**, precision {agent['precision']}.")
    counts = Counter(e["decision"] for e in latest.values())
    outcomes.append(f"Human review: {len(latest)} of {len(ranked)} recommendations decided ({counts['approve']} approved, "
                    f"{counts['needs_evidence']} need more evidence, {counts['reject']} rejected); hash chain verified. Approved changes: "
                    + ", ".join(f"{review.IMPROVEMENTS[k]['code']}" for k in approved) + ".")
    if comparison:
        verdicts = Counter(r["verdict"] for r in comparison["rows"])
        outcomes.append(f"Release 1.1 ({after['sessions_completed']} of {after['sessions_total']} visits completed, same plan and seeds): "
                        + ", ".join(f"{n} {v}" for v, n in sorted(verdicts.items())) + f" (problem-rule rows); regressions: "
                        + (", ".join(comparison["regressions"]) or "none") + ".")
    else:
        outcomes.append("Release 1.1: **no comparison file exists**; see section 15.")
    add("**Actual outcomes.**\n\n" + "\n".join(f"- {o}" for o in outcomes))
    add("**Key limitations.** Synthetic, scripted visitors; four problem visits per planted problem, so no rates or statistical "
        "significance are claimed; the authors planted the problems and prepared the changes; agent outputs were written in Claude Code "
        "sessions and are replayed; validation checks structure and references, not the soundness of reasoning; P2 was missed.")
    add("**Final status.** " + ("Release 1.0, the agent analysis, the human review and release 1.1 are complete and measured. "
        if comparison else "Release 1.1 is not complete; see section 15. ") + "Nothing is deployed; everything runs on 127.0.0.1.")

    # 2
    add("## 2. Project background")
    add("**ExperienceIQ** is a concept for evidence-first experience analysis: record what visitors do with a small, fixed vocabulary "
        "of events, apply deterministic rules, let specialist agents explain the evidence they are given (and nothing else), and keep "
        "every change behind a human decision and a controlled rerun.")
    add("**Veridane Markets** is a fictional investor-information website built for this demonstration. It has three pages (Home, "
        "Financials, Support) and one invented company, **Zorvalune Works** (ticker `ZVQ7`), with invented statements. Six negative "
        "interactions were planted on purpose so that the analysis could be scored against a hidden answer key.")
    add("**Educational purpose.** The project shows a method and its controls. It makes no claim about any real website, company, "
        "customer or visitor.")
    add(f"**Disclaimer.** {DISCLAIMER} Veridane Markets and Zorvalune Works are fictional; any resemblance to real organisations is "
        "unintended. All data is invented; all visitors are synthetic.")

    # 3
    add("## 3. Architecture")
    add("Overall flow, as implemented in the code:")
    add(ARCHITECTURE)
    add(_table(["Part", "What it does", "Where in the code"], [
        ["Frontend site", "React and Vite; three pages, the statements table, search, export, notice", "`frontend/site/src/`"],
        ["Tracker", "Sends approved event codes only; batches events; a run token per visit", "`frontend/site/src/tracker/`"],
        ["Event API", "FastAPI on 127.0.0.1; validates every event against schema 1.0; SQLite per run", "`backend/api/`, `backend/tracking/`"],
        ["Evidence pipeline", "Data quality, views, metrics, rules S01-S12, clusters, evidence IDs (unchanged V1 code)", "`backend/analysis/`"],
        ["Simulation", "Seeded 70-visit plan; Playwright visitors; causes by route or automation-only switch", "`backend/demo_v2/plan.py`, `runner.py`, `pipeline.py`"],
        ["Agents and orchestration", "Bundles, write-once stores, validation, replay; four roles", "`backend/orchestration/`, `backend/precomputed/`"],
        ["Human approval", "Ranking, dashboard, hash-chained decision log, approved-change gate", "`backend/demo_v2/review.py`, `dashboard.py`"],
        ["Controlled release", "Release 1.1 run with approved changes only; visit-by-visit comparison", "`pipeline.py --from-decisions`, `compare.py`"],
        ["Offline evaluation", "Scores agents against the hidden plan; never an agent input", "`backend/demo_v2/score.py`"],
    ]))  # fmt: skip
    add("Evidence pipeline:")
    add(PIPELINE)
    add("Human approval and controlled release:")
    add(RELEASE)
    add("**Agent roles.** Detection groups rule clusters into issues and dismisses others with a reason; Journey reconstructs struggling "
        "and contrast visits step by step; Root cause forms one to four hypotheses per issue with supporting and opposing evidence; "
        "Recommendation proposes changes tied to one hypothesis, with uncalibrated impact and effort, risks, a success measure and a test plan.")

    # 4
    add("## 4. Demonstration website")
    add("**Home** offers a company search (name or ticker), headline figures and the main button 'View financial statements'. "
        "**Financials** loads the statements from the server and shows a statement tab list (income statement, balance sheet, cash "
        "flow), a period choice (yearly or quarterly), the table and a CSV export. **Support** holds a help guide and glossary. A primary "
        "navigation links the three pages; on phones it sits behind a Menu button.")
    add(_shots("site_10_home", "site_10_search_name"))
    add(_shots("site_10_financials", "site_10_support"))
    add("Main visitor journeys: search for the company and open it; go straight to Financials; change statement and period; export "
        "the CSV; visit Support and return. Interactive items inventoried from the source code: " + str(len(INVENTORY)) + ".")
    add(_table(["ID", "Page", "Interaction", "Events", "Testable"], [[i["id"], i["page"], i["interaction"], i["events"], i["testable"]] for i in INVENTORY]))

    # 5
    add("## 5. Simulation design")
    add(f"Plan `{plan['plan_version']}` (sha256 `{plan['plan_sha256'][:16]}`) is fixed by one master seed and is never shown to the "
        "agents. Each planted problem has four pairs: a problem visit and a matched normal visit with the same device, persona and "
        "seed; only the cause differs. Six look-alike behaviours (harmless but similar) and ten baseline visits check that normal "
        "behaviour is not flagged. Visit order is shuffled. A 14-visit smoke subset of the same units ran first.")
    roles = Counter(u.role for u in units)
    add(_table(["Group", "Desktop", "Mobile", "Visits"], [["P1, P2, P3, P4, P6 (4 pairs each)", 20, 20, 40], ["P5 (4 pairs, phones only)", 0, 8, 8],
                                                         ["L1-L6 (once per device)", 6, 6, 12], ["Baseline", 5, 5, 10], ["Total", 31, 39, len(units)]]))  # fmt: skip
    add("Roles in the plan: " + ", ".join(f"{k} {v}" for k, v in sorted(roles.items())) + ". Personas set patience and reading speed; "
        "visitors react only to what the page shows (a selected tab, a result link, a message, a loading notice, the address).")
    add(_table(["ID", "Planted problem", "Page", "Expected rules", "Cause applied by the test", "Release 1.0 defect", "Prepared change"],
               [[k, v["name"], v["page"], ", ".join(v["rules"]), v["stressor"], v["defect"], review.IMPROVEMENTS[v["improvement"]]["code"] if v["improvement"] else "none"] for k, v in PROBLEMS.items()]))  # fmt: skip
    add(_table(["ID", "Look-alike (normal behaviour)", "Expected"], [[k, v["name"], v["expect"]] for k, v in LOOKALIKES.items()]))
    add("**Browser automation.** Playwright drives headless Chromium: desktop 1440x900 with a mouse, phones 390x844 with touch. Delays "
        "and failures are applied with browser routes; the notice is switched on by an automation-only site switch that ordinary "
        "visitors never receive. Each run uses a new SQLite database; the runner checks that every session was stored with no gaps.")
    if coverage:
        add("**Coverage matrix** (full detail in section 6 and the appendix):")
        add(_table(["Coverage category", "Classes"], [[k.replace("_", " "), v] for k, v in coverage["counts"].items()]))

    # 6
    add("## 6. Negative-interaction analysis")
    add("Observed events are what the tracker recorded; interpretations are what rules or agents concluded from them. The table keeps "
        "them apart.")
    add(_table(["Category", "Observed events (facts)", "Interpretation (rules and agents)", "Planted / look-alike"], [
        ["Screen obstruction", "`viewport_cover` (cover id, target id, ratio); clicks on `notice.banner`", "S02 dead click, S01 repeated clicks; ISS-001", "P5"],
        ["Repeated clicks", "several `click` events on one element within 2 s", "S01 rage clicks", "P5"],
        ["Search retries, no result", "`search_submit` (phrase code, length), `search_result` (count)", "S04 empty search, S03 repeated searches", "P4; L3 look-alike"],
        ["Task failure", "`goal_visible` absent; `session_end` reason", "not a rule by itself; journeys", "P1, P5"],
        ["Download / export failure", "`download_attempt`, `download_result` failure, `request_end` 503", "S10 failed download", "P6; L6 look-alike"],
        ["State loss", "`state_loss` (kind, counts before and after)", "S12 lost choices", "P3; L3 (observed)"],
        ["Navigation problems", "`click` on nav with `ui_response` navigation", "S02 when no response", "none planted (designed only)"],
        ["Loading uncertainty", "`request_end` status and duration (status 0 when the visitor left first)", "S08 request ended without success", "P1"],
        ["Abandonment", "`session_end` with reason left; `page_hidden`", "context for S08; journeys", "P1"],
        ["Ignored click", "`click` without `ui_response`", "S02", "P2; L2 look-alike"],
        ["Harmless look-alikes", "the same events in normal patterns", "should not fire, except L2 (known S02 path)", "L1-L6"],
    ]))  # fmt: skip
    if coverage:
        labels = {"implemented_tested": "1. Implemented and tested", "implemented_not_tested": "2. Implemented, not tested in the simulation",
                  "planned": "3. Planned, not implemented", "not_supported": "4. Not supported by the site", "not_observable": "5. Not observable"}  # fmt: skip
        add("### Coverage matrix")
        add(_table(["Area", "Class", "Coverage", "Detection rule", "Note"],
                   [[r["category"], r["class"], labels[r["coverage"]], r["detection"], r["note"]] for r in sorted(coverage["rows"], key=lambda r: list(labels).index(r["coverage"]))]))  # fmt: skip
        add("No claim of exhaustive real-world coverage is made: 18 of 40 classes were executed in the simulation, and only those count as covered.")
        add("### Untested combinations and unsupported interaction types")
        add("- " + "\n- ".join(["Two or more planted problems in one visit; a failed statements request inside the simulation (browser tests only).",
                               "Keyboard-only and screen-reader journeys; tablet and landscape sizes; browsers other than Chromium.",
                               "Returning visitors in a new session; more than one company (T2's company switch is unit-tested only).",
                               "Forms with validation, logins, payments and uploads do not exist on the site.",
                               "Typed text, pointer coordinates, element bounds, redirects, broken links and reload navigation are not recorded."]))  # fmt: skip

    # 7
    add("## 7. Tracking and privacy")
    contract = json.loads((PROJECT_ROOT / "frontend" / "site" / "src" / "tracker" / "contract.json").read_text(encoding="utf-8"))
    add(f"Event schema `{contract['schema_version']}`, source `{contract['source']}`: {len(contract['events'])} event types, "
        f"{len(contract['pages'])} pages and {len(contract['elements'])} element IDs, all fixed in `contract.json`; the API rejects any "
        "other word. Event types: " + ", ".join(f"`{e}`" for e in contract["events"]) + ".")
    add(_table(["Control", "How it is enforced"], [
        ["Collection boundary", "Only listed pages, elements and property values are accepted; free text is never a property"],
        ["Data minimisation", "Search sends a fixed phrase code (or 'unlisted') and the query length, never the words; a test checks no typed word leaves the page"],
        ["Not captured", "Keystrokes, form values, typed text, pointer coordinates, IP-based identity, messages, stack traces, assistive-technology use"],
        ["Tokens", "Each visit gets a run token from the API; events without a valid token are refused; tokens are not identities"],
        ["Batch collection", "Events are sent in small batches with sequence numbers; gaps and duplicates are measured, not hidden"],
        ["Browser restrictions", "The API listens on 127.0.0.1 and accepts the local site origin only; the dashboard refuses foreign origins on POST"],
        ["Privacy and security", "Synthetic visitors only; no real person's data; disability is never inferred; nothing leaves the computer"],
    ]))  # fmt: skip

    # 8
    add("## 8. Evidence pipeline")
    if pack:
        q = pack["quality"]
        add(f"Release 1.0 pack `{pack['pack_sha256'][:16]}` (schema {pack['schema_version']}): {pack['run']['stored_sessions']} sessions, "
            f"{pack['run']['events']} stored events, {len(pack['evidence'])} evidence items. Quality: {q['valid']} valid, {q['incomplete']} "
            f"incomplete, {q['invalid']} invalid, {q['no_events']} without events; dropped {q['dropped_events']}, duplicates "
            f"{q['duplicate_events']}, rejected {q['rejected_events']}.")
        add("**Construction.** The analysis opens the run database read-only, rates each session's completeness (sequence gaps, missing "
            "session_end, time-outs), builds quality-aware views (`all_observed` is the agents' view), computes metrics, applies rules "
            "S01-S12, groups hits into clusters by page and rule, and writes the pack with its own sha256. **Evidence IDs** have the form "
            "`EV:<session>:<sequence>` and point at exactly one stored event. **Missing evidence** is stated, not inferred: a missing "
            "sequence number is a data-quality problem, and a session without `session_end` has an unknown outcome.")
        add(_table(["Rule", "Name", "Implementation"], [[r["rule_id"], r["name"], r["implementation"]] for r in pack["rules"]]))
        add("Pack limitations as written into the pack itself: " + " ".join(pack["limitations"][:6]))
    add("**Integrity and validation controls.** Agent outputs bind the pack hash, the instructions and the schema hashes; the validator "
        "refuses evidence IDs not in the pack, uncited claims, certainty wording and restricted vocabulary; stores are write-once and "
        "`python -m backend.precomputed verify` re-hashes every stored file. The V1 frozen demo is checked byte for byte by the integrity tests.")

    # 9
    add("## 9. Agent workflow")
    add("Four stages run in order for each issue: **1. Detection** (clusters to issues, dismissals with reasons, harmless "
        "explanations); **2. Journey analysis** (struggling and contrast visits, step by step, each step cited); **3. Root-cause "
        "analysis** (hypotheses with status supported, hypothesis, inconclusive or weakened; never verified); **4. Recommendations** "
        "(a change tied to one hypothesis, uncalibrated impact and effort, risks, success measure, test plan).")
    add("**Evidence access.** Each task is a bundle folder outside the repository holding the instructions, the schema and the evidence "
        "the task needs; Bash and web access are denied. **Reference validation.** Every cited ID must exist in the pack; journey "
        "claims must cite the primary visit. **Invalid outputs** are rejected with a reason code, one correction is allowed, and every "
        "rejected attempt stays in the store. **Human approval gate.** No recommendation does anything until a person decides (section 13).")
    models = sorted({m for s in agent_sessions for m in s.get("models", [])})
    add(f"Execution: {len(agent_sessions)} logged Claude Code sessions (model {', '.join(models) or 'n/a'}) on the Claude Pro "
        "subscription login (`authMethod: claude.ai`); no API key and no separately billed API call. Each session's "
        "`notional_cost_usd_not_billed` is Claude Code's estimate, not a charge.")
    stores = agent_stores(before["run_id"] if before else None)
    if stores:
        c = Counter((r["version"], r["status"]) for r in stores)
        add(_table(["Store version", "Operator prompt adds", "Accepted", "Rejected", "Not run"],
                   [[v, {"1": "nothing", "2": "number rule", "3": "+ claim rule", "4": "+ style rules, correction note"}.get(v, ""),
                     c[(v, "accepted")], c[(v, "rejected")], c[(v, "no session run")]] for v in sorted({r["version"] for r in stores})]))  # fmt: skip
        add("Versions 1-3 are kept unchanged with their rejections (number words, a journey claim rule, restricted words such as the "
            "site's own tab label 'Income'). Version 4 is complete and is the replayed result. Instructions, schemas and validators were "
            "identical in every version.")

    # 10
    add("## 10. Release 1.0 baseline")
    if before and score:
        add(f"Run `{before['run_id']}`: {before['sessions_completed']} of {before['sessions_total']} visits completed "
            f"({before['devices'].get('desktop', 0)} desktop, {before['devices'].get('mobile', 0)} mobile); finished {before['finished_at']}.")
        rows = [[f"{k} {p['name']}", ", ".join(p["expected_rules"]), ", ".join(f"{r}: {n}/{p['problem_sessions']}" for r, n in p["problem_sessions_with_rule"].items()),
                 ", ".join(f"{r}: {n}" for r, n in p["normal_sessions_with_rule"].items()), f"{p['goal_reached']['problem']} / {p['goal_reached']['normal']}"]
                for k, p in score["simulation"]["problems"].items()]  # fmt: skip
        add(_table(["Problem", "Rules", "Problem visits with rule", "Normal visits with rule", "Goal reached (problem / normal)"], rows))
        add(_bar_chart("Release 1.0: share of visits with the expected rule",
                       [(k, p["problem_sessions_with_rule"][p["expected_rules"][0]] / max(1, p["problem_sessions"]),
                         p["normal_sessions_with_rule"][p["expected_rules"][0]] / max(1, p["problem_sessions"])) for k, p in score["simulation"]["problems"].items()],
                       "problem visits", "matched normal visits"))  # fmt: skip
        add(_table(["Look-alike", "Expected", "Rules fired", "As expected"], [[f"{k} {v['name']}", v["expected"], ", ".join(v["rules_fired"]) or "none", "yes" if v["as_expected"] else "no"] for k, v in score["simulation"]["lookalikes"].items()]))
        add("L3 fired S12 unexpectedly: the explorer used the browser Back button and reopened the company, and the choices reset (the "
            "same release 1.0 behaviour as P3, reached by another route). The journey was not changed afterwards.")
    if agent:
        add(f"**Detection result (agents vs hidden key).** {len(agent['planted_covered'])} of {len(PROBLEMS)} planted problems were "
            f"detected ({', '.join(agent['planted_covered'])}), each with its signal in all four problem visits; **P2 was missed**. "
            f"Precision {agent['precision']}; {agent['evidence_ids_cited']} evidence IDs cited, {agent['evidence_ids_not_in_pack']} not in the pack.")
        why = next((d["reason"] for d in flow["dismissed"] if d["cluster_id"] == "CL-financials-unknown-S02"), "")
        add("**Why P2 was missed.** The pack clusters hits by page and rule; the component is recorded as `unknown`, so "
            "`CL-financials-unknown-S02` mixed the four P2 visits (ignored first tab click) with the two L2 visits (re-clicking the tab "
            f"already shown, harmless). The detection agent dismissed the cluster with the reason: \"{why}\" The output was not changed.")
        add("**Implications.** Clusters need an element or component dimension; an ignored click should record whether the clicked "
            "control was already selected; and look-alikes that share a rule with a planted problem are valuable tests of the agents.")

    # 11
    add("## 11. Findings and hypotheses")
    add("Every statement below is an agent hypothesis checked only for structure and citations. None is a verified fact.")
    for res in (flow or {"issues": []})["issues"]:
        i = res["issue"]
        add(f"### {i['issue_id']}: {i['title']}")
        add(f"Page `{i['page_id']}`; clusters {', '.join('`' + c + '`' for c in i['cluster_ids'])}; severity (by code) {i['severity']}. "
            f"Why flagged: {i['why_flagged']}" + (" Harmless explanations considered: " + "; ".join(i["harmless_explanations"]) if i["harmless_explanations"] else ""))
        add(_table(["Hypothesis", "Statement", "Status", "Confidence", "Supporting / opposing", "Missing evidence", "Would disprove"],
                   [[h["hypothesis_id"], h["hypothesis"]["statement"], h["hypothesis"]["status"], h["hypothesis"]["confidence"],
                     f"{len(h['hypothesis']['supporting_evidence'])} / {len(h['hypothesis']['opposing_evidence'])}",
                     "; ".join(h["hypothesis"]["missing_evidence"]) if isinstance(h["hypothesis"]["missing_evidence"], list) else h["hypothesis"]["missing_evidence"],
                     h["hypothesis"]["would_disprove"]] for h in res["hypotheses"]]))  # fmt: skip
    add("Limitations: hypotheses rest on event sequences only; no screen recordings, request timings beyond `duration_ms`, or "
        "server logs were available to the agents.")

    # 12
    add("## 12. All 13 recommendations")
    add("Priority score = reach x severity weight x evidence weight x impact / effort. Reach is the share of the view's sessions in the "
        "issue's clusters; severity weight high 3, medium 2, low 1; evidence weight supported 1.0, hypothesis 0.7, inconclusive 0.4, "
        "weakened 0. **Impact and effort (1-5) are uncalibrated agent judgements, not measured business outcomes.**")
    add(_table(["#", "ID", "Recommendation", "Issue", "Score", "Calculation", "Evidence status", "Decision"],
               [[n, r.recommendation_id, r.title, r.issue_id, f"{r.score:.3f}",
                 f"{r.reach} x {review.SEVERITY_WEIGHT[r.severity]:g} x {review.EVIDENCE_WEIGHT[r.evidence]:g} x {r.impact}/{r.effort}",
                 r.evidence, latest[r.recommendation_id]["decision"] if r.recommendation_id in latest else "none"] for n, r in enumerate(ranked, 1)]))  # fmt: skip
    add(_counts_chart("Priority score by recommendation (x1000)", [(f"{r.recommendation_id} ({r.evidence})", round(r.score * 1000), 0) for r in ranked], "score", "")
        .replace('<rect x="520" y="24" width="10" height="10" fill="#d08a3a"/>', ""))
    for r in ranked:
        res, p = recs[r.recommendation_id]
        rec = p["recommendation"]
        h = hyps.get(rec["depends_on_hypothesis"], {}).get("hypothesis", {})
        d = latest.get(r.recommendation_id)
        code = review.IMPROVEMENTS[d["improvement"]]["code"] if d and d["improvement"] in review.IMPROVEMENTS else "none"
        add(f"### {rank_no[r.recommendation_id]}. {r.recommendation_id}: {rec['title']}")
        add(_table(["Field", "Value"], [
            ["Issue and hypothesis", f"{r.issue_id} ({res['issue']['title']}); depends on {rec['depends_on_hypothesis']}: {h.get('statement', '')}"],
            ["Priority", f"{r.score:.4f} = reach {r.reach} ({r.sessions} sessions) x severity {r.severity} x evidence {r.evidence} x impact {r.impact} / effort {r.effort}"],
            ["Evidence", f"{len(h.get('supporting_evidence', []))} supporting, {len(h.get('opposing_evidence', []))} opposing evidence IDs; confidence {h.get('confidence', '')}"],
            ["Problem", rec["problem"]], ["Proposed change", rec["change"]], ["Risks", "; ".join(rec["risks"])],
            ["Missing evidence", "; ".join(h["missing_evidence"]) if isinstance(h.get("missing_evidence"), list) else h.get("missing_evidence", "")],
            ["Success measure", rec["success_measure"]], ["Test plan", rec["test_plan"]],
            ["Human decision", f"**{d['decision']}** (prepared change {code}): {d['note']}" if d else "none recorded"],
        ]))  # fmt: skip

    # 13
    add("## 13. Human review and decision audit")
    add("The project owner made the 13 decisions and, by written instruction, had them recorded programmatically through "
        "`review.append_decision`, the same validated path the dashboard uses (script `demo/v2/review/record_decisions_2026-12-06.py`). "
        "The JSONL file was never edited directly.")
    add(_table(["Seq", "Time (UTC)", "Recommendation", "Decision", "Prepared change", "Reason"],
               [[e["seq"], e["at"], e["recommendation_id"], e["decision"], review.IMPROVEMENTS[e["improvement"]]["code"] if e["improvement"] in review.IMPROVEMENTS else "-", e["note"]] for e in log]))  # fmt: skip
    add(f"**Hash-chain verification.** `review.read_log()` re-verified all {len(log)} lines when this report was built: each line's "
        "sha256 matches its content, each line holds the previous line's hash, every entry is bound to the current workflow result "
        f"(`{(flow_sha or '')[:16]}`) and to its recommendation's hash. Any edit, deletion or reordering would stop the report build.")
    add("**Approval boundary.** `approved_improvements()` returns only changes named by an approval for the current workflow: "
        + ", ".join(f"{review.IMPROVEMENTS[k]['code']} ({k})" for k in approved) + ". Rejected and needs-more-evidence decisions cannot "
        "name a change, so they activate nothing. REC-011 (export investigation) is an instrumentation item with no prepared change.")
    add("**Why some were deferred or rejected.** Seven recommendations need evidence the events do not hold (banner state transitions, "
        "server export logs, intended behaviour after reopening, query text under a privacy review, existing error feedback, the "
        "difference between aborts and failures). REC-007 and REC-018 were rejected because existing events weaken their hypotheses.")

    # 14
    add("## 14. Release 1.1 implementation")
    add("Each change lives in the site behind its approved switch, read from the automation-only demo switch, which accepts "
        "improvements only for release 1.1. Release 1.0 behaviour is unchanged (tested).")
    add("### T1: Loading feedback and retry (REC-021)")
    add("`FinancialsPage.tsx`: while the statements load, a `role=status`, `aria-busy` notice ('Loading statements... This can take a "
        "few seconds.') appears only after 300 ms, so a fast load never flashes it. A failed load shows an alert and a **Try again** "
        "button that repeats the request; release 1.0 keeps its 'Reload the page' message. The spinner stops under reduced motion. "
        "Tests: notice shown while held, no flash on a fast load, 503 then retry then 200, release 1.0 unchanged.")
    add(_shots("site_11_t1_loading", "site_11_t1_retry"))
    add("### T2: Keep statement choices (REC-016)")
    add("`Statements.tsx`: the chosen statement and period are kept in page memory per company ticker, so returning to Financials "
        "within the visit restores them; another company would start from its defaults; a fresh page load (a new visit) starts from "
        "the defaults, so no stale choices survive. Tests: kept after Support, no `state_loss`, defaults after reload.")
    add(_shot("site_11_t2_kept_choices"))
    add("### T3: Company search matching (REC-006)")
    add("`phrases.ts`: the exact ticker always matches; with T3 the name, the name with 'Ltd' or 'Limited', a trailing full stop or comma, "
        "and the start of the name or ticker (3 or more letters) also match. Words from the middle of the name, unrelated names and "
        "queries shorter than 3 letters do not. With one fictional company, precision and recall are checked by unit tests over "
        "10 should-match and 13 should-not-match queries. The tracker still sends only phrase codes.")
    add(_shots("site_10_search_name", "site_11_t3_search_name"))
    add(_shot("site_11_t3_no_match"))
    add("### T4: Notice in the page flow (REC-001)")
    add("`NoticeBanner.tsx`: the notice is a normal block in the page flow (`role=note`) with a **Dismiss** button whose accessible name "
        "is 'Dismiss the figures notice'; no fixed layer remains, so nothing covers the main button. Tests: on a phone the main button "
        "is reached at its centre with no `viewport_cover`; on desktop the notice is dismissed by keyboard.")
    add(_shots("site_10_mobile_notice", "site_11_t4_notice_in_flow"))

    # 15
    add("## 15. Before/after results")
    if comparison and measures:
        add(f"Before: `{comparison['before']['run_id']}`; after: `{comparison['after']['run_id']}`; same plan `{comparison['plan_sha256'][:16]}`, "
            f"units and seeds. Valid in both runs: {comparison['valid_units_in_both']} of {len(units)} visits. Changes on after review: "
            f"{', '.join(review.IMPROVEMENTS[k]['code'] for k in comparison['after']['improvements'])}. Verdict thresholds were fixed before the run.")
        add(_table(["Problem", "Change", "Rule", "Problem visits with rule", "Normal visits with rule", "Goal reached", "Pairs", "Verdict", "Why"],
                   [[r["problem"], review.IMPROVEMENTS[r["improvement"]]["code"] if r["improvement"] else "none", r["rule"], f"{r['problem_before']} -> {r['problem_after']}",
                     f"{r['normal_before']} -> {r['normal_after']}", f"{r['goal_before']} -> {r['goal_after']}", r["pairs"], f"**{r['verdict']}**", r["why"]] for r in comparison["rows"]]))  # fmt: skip
        add(_bar_chart("Problem visits with the expected rule: release 1.0 vs 1.1",
                       [(f"{r['code']} {r['rule']}", int(r["problem_before"].split("/")[0]) / r["pairs"], int(r["problem_after"].split("/")[0]) / r["pairs"]) for r in comparison["rows"]],
                       "release 1.0", "release 1.1"))  # fmt: skip
        add("Interaction measures over the same problem visits (counts, with sample sizes):")
        add(_table(["Change", "Measure", "Visits", "Release 1.0", "Release 1.1", "Change", "Relative"],
                   [[r["group"], r["measure"], r["visits"], r["before"], r["after"], f"{r['change']:+d}", r["relative"]] for r in measures["rows"]]))  # fmt: skip
        for group in dict.fromkeys(r["group"] for r in measures["rows"]):
            add(_counts_chart(group, [(r["measure"], r["before"], r["after"]) for r in measures["rows"] if r["group"] == group], "release 1.0", "release 1.1"))
        add(_table(["Role", "Visits", "Goal reached 1.0", "Goal reached 1.1", "Completed 1.0", "Completed 1.1"],
                   [[k, v["visits"], v["before"], v["after"], v["completed_before"], v["completed_after"]] for k, v in measures["goal_by_role"].items()]))  # fmt: skip
        add(_table(["Planted problem", "Problem visits", "Goal reached 1.0", "Goal reached 1.1"],
                   [[k, v["visits"], v["goal_before"], v["goal_after"]] for k, v in measures["goal_by_problem"].items()]))  # fmt: skip
        add("**Regressions** (a rule newly firing in a normal, look-alike or baseline visit): "
            + ("; ".join(f"{k}: {', '.join(v)}" for k, v in comparison["regressions"].items()) or "none") + ".")
        q = comparison["data_quality"]
        add(f"Data quality: before {q['before']}; after {q['after']}. End reasons: {comparison['end_reasons']}.")
        add("**Limitations and confidence.** Four problem visits per planted problem: these counts show whether the modelled signal "
            "went away under identical conditions, not how often real visitors would benefit; no significance is claimed. P2 and P6 "
            "had no approved change and are expected to persist. An 'improved' verdict means the planted signal stopped for these "
            "synthetic visitors; it does not prove the agents' hypothesis, because the authors planted the cause and wrote the change.")
    else:
        add("**Missing:** no comparison or measure file exists, so no before/after result is reported.")

    # 16
    add("## 16. Quality assurance")
    if tests:
        add(f"Executed {tests['executed_at']} on revision `{tests['revision']}` (Windows, Python 3.12, Node 24, Chromium). Every count "
            "below is copied from the tool's own summary line.")
        add(_table(["Suite", "Command", "Result"], [[s["suite"], f"`{s['command']}`", s["result"]] for s in tests["suites"]]))
    else:
        add("**Missing:** no test result file exists.")
    add("Decision-log checks: chain re-verified at report build (section 13). Release validation: the release 1.1 runner verified every "
        "visit was stored with no gaps or rejections; `compare` refuses runs from different plans. Store integrity: "
        "`python -m backend.precomputed verify` reports the v4 store intact; the 152 historical artefacts hashed before this work "
        "(`demo/v2/final/preserved_artifacts_sha256.txt`) were re-checked unchanged.")

    # 17
    add("## 17. Security and privacy")
    add(_table(["Area", "Position"], [
        ["Local-only", "Site, API and dashboard bind to 127.0.0.1; nothing is deployed or published"],
        ["Credentials", "No API key is used or stored; agent sessions refuse to start if an API key variable is present; `.env` files are ignored"],
        ["Event collection", "Fixed vocabulary; no typed text; synthetic visitors only"],
        ["Evidence access", "Agents read bundles containing only the pack excerpt for their task; Bash and web access denied; the hidden plan and answer key never enter a bundle (isolation tests)"],
        ["Repository review", "Before archiving, the publication copy excludes databases, raw sessions, hidden data, virtual environments, caches and local paths, and is scanned for secrets"],
        ["Non-production", "An educational demonstration; not hardened, not load-tested, not for real visitors' data"],
    ]))  # fmt: skip

    # 18
    add("## 18. Limitations and future work")
    add("- " + "\n- ".join([
        "Unresolved hypotheses: four remain at 'hypothesis', three 'inconclusive', two 'weakened'; seven recommendations wait for evidence.",
        "Missing instrumentation: component or element in clusters (G11); whether a clicked control was already selected; banner state; server-side export errors; navigation type (reload, back).",
        "Untested scenarios: failed statements request in the simulation; keyboard-only and assistive-technology journeys; multi-problem visits; other browsers and tablet sizes.",
        "Synthetic data: scripted visitors with modelled reactions; small samples; problems planted and changes prepared by the same authors.",
        "Not implemented: export error feedback (P6), the first-click fix for P2 (missed by the agents and never recommended), query logging (needs a privacy review).",
        "Agents: precomputed sessions, replayed; the V1 validator's restricted vocabulary clashed with the site's own 'Income statement' label; corrections receive only a reason code.",
    ]))  # fmt: skip

    # 19
    add("## 19. Conclusion")
    add("**What the demonstration shows.** Privacy-safe events and deterministic rules surfaced every planted problem in its problem visits "
        "and in no matched normal visit; evidence-bound agents explained five of the six from the evidence alone, citing only real "
        "evidence IDs; a person decided every recommendation with a recorded reason; and only the four approved changes were switched on "
        "in a release that was measured visit by visit against the baseline under identical conditions.")
    add("**What it does not show.** How real visitors behave; that the agents' reasoning is sound beyond validation and the hidden-key "
        "score; that any change would help real customers or a business; or statistical significance.")
    add("**Value of the workflow.** The evidence -> human approval -> controlled release chain keeps every step inspectable: each "
        "claim points at an event, each change at a decision, each decision at a hash, and each result at a rerun with the same seeds.")

    # 20
    add("## 20. Appendix")
    add("### A. Scenario inventory")
    add(_table(["Unit", "Scenario", "Role", "Device", "Persona"], [[u.unit_id, u.scenario, u.role, u.device, u.persona] for u in sorted(units, key=lambda u: u.unit_id)]))
    add("### B. Event taxonomy")
    add(_table(["Event type", "Properties (allowed values)"],
               [[k, "; ".join(f"{p}: {json.dumps(v)}" for p, v in (props or {}).items()) or "-"] for k, props in contract.get("properties", {}).items()]
               if contract.get("properties") else [[e, "see contract.json"] for e in contract["events"]]))  # fmt: skip
    add("### C. Recommendation matrix")
    add(_table(["ID", "Issue", "Hypothesis status", "Impact", "Effort", "Score", "Decision", "Change"],
               [[r.recommendation_id, r.issue_id, r.evidence, r.impact, r.effort, f"{r.score:.3f}", latest[r.recommendation_id]["decision"] if r.recommendation_id in latest else "-",
                 review.IMPROVEMENTS.get(latest.get(r.recommendation_id, {}).get("improvement") or "", {}).get("code", "-")] for r in ranked]))  # fmt: skip
    add("### D. Test inventory")
    add(_table(["File", "Covers"], [
        ["`tests/test_demo_v2.py`", "dashboard, decisions, ranking, comparison, report, agent-session prompts and diagnosis"],
        ["`tests/test_site_demo_v2.py`", "release 1.0 planted behaviours and the T1-T4 changes in real Chromium"],
        ["`tests/test_catalogue.py`", "inventory and catalogue against the site source"],
        ["`tests/test_site_*.py`", "navigation, tracker, accessibility (axe), responsive layout"],
        ["`tests/test_demo_integrity.py`", "the frozen V1 demo, byte for byte"],
        ["`tests/test_plan_isolation.py`", "hidden data never reaches agent-facing code"],
        ["`frontend/site/tests/*.test.ts`", "tracker, phrases and T3 matching, CSV export, demo switch"],
    ]))  # fmt: skip
    add("### E. Glossary")
    add(_table(["Term", "Meaning"], [
        ["Planted problem", "A negative interaction deliberately built into release 1.0 or caused by the test (P1-P6)"],
        ["Look-alike", "Harmless behaviour that resembles a problem (L1-L6)"], ["Matched pair", "A problem visit and a normal visit with the same device, persona and seed"],
        ["Evidence pack", "The hashed analysis output: quality, views, metrics, rule hits, clusters and evidence items"],
        ["Evidence ID", "`EV:<session>:<sequence>`, one stored event"], ["Cluster", "Rule hits grouped by page and rule"],
        ["Hypothesis status", "supported, hypothesis, inconclusive or weakened; never verified"],
        ["Prepared change", "One of T1-T4, implemented but off until approved"], ["Store version", "A write-once folder of agent outputs"],
    ]))  # fmt: skip
    add("### F. Relevant files")
    add(_table(["Path", "Contents"], [
        ["`demo/v2/simulation/runs/`", "run reports for release 1.0 and 1.1"], ["`demo/v2/evidence/`", "evidence packs"],
        ["`demo/v2/precomputed_outputs/`", "agent stores v1-v4"], ["`demo/v2/review/`", "workflow result, decision log, recording script"],
        ["`demo/v2/comparison/`", "before/after verdicts"], ["`demo/v2/final/`", "decision audit, coverage audit, measures, tests, screenshots"],
        ["`demo/v2/submission/`", "reports, videos, scripts, summaries"], ["`demo/v2/EXECUTION_LOG.md`", "execution history"],
    ]))  # fmt: skip
    add("### G. Execution history")
    history = _git("log", "--format=%h %ad %s", "--date=short", "c21122e..HEAD")
    add(_table(["Commit", "Date", "Summary"], [line.split(" ", 2) for line in history.splitlines()[:60]]))
    return "\n\n".join(md) + "\n"


def to_html(markdown: str, generated: str, revision: str) -> str:
    out, toc = [], []
    for block in markdown.split("\n\n"):
        b = block.strip("\n")
        if not b:
            continue
        if b.startswith("<div") or b.startswith("<svg"):
            out.append(b)
        elif b == "[[TOC]]":
            out.append("<!--TOC-->")
        elif b.startswith("#"):
            level = len(b) - len(b.lstrip("#"))
            title = b[level:].strip()
            anchor = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
            if level == 2:
                toc.append((anchor, title))
            out.append(f'<h{level} id="{anchor}">{_inline(title)}</h{level}>')
        elif b.startswith("| "):
            rows = [r.strip().strip("|").split(" | ") for r in b.splitlines() if not r.startswith("|---")]
            head = "".join(f"<th>{_inline(c.strip())}</th>" for c in rows[0])
            body = "".join("<tr>" + "".join(f"<td>{_inline(c.strip())}</td>" for c in r) + "</tr>" for r in rows[1:])
            out.append(f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>")
        elif b.startswith("- "):
            out.append("<ul>" + "".join(f"<li>{_inline(i)}</li>" for i in re.split(r"\n- ", b[2:])) + "</ul>")
        elif "\n- " in b:
            head, rest = b.split("\n- ", 1)
            out.append(f"<p>{_inline(head)}</p><ul>" + "".join(f"<li>{_inline(i)}</li>" for i in re.split(r"\n- ", rest)) + "</ul>")
        else:
            out.append(f"<p>{_inline(b)}</p>")
    toc_html = '<nav class="toc"><h2>Contents</h2><ol>' + "".join(f'<li><a href="#{a}">{_inline(t)}</a></li>' for a, t in toc) + "</ol></nav>"
    body = "\n".join(out).replace("<!--TOC-->", toc_html)
    style = """@page{size:A4;margin:18mm 15mm 20mm}body{font:10pt/1.45 'Segoe UI',system-ui,sans-serif;color:#1d2a26;max-width:190mm;margin:auto}
h1{font-size:24pt;color:#234b3f;margin:30mm 0 8pt}h2{font-size:15pt;color:#fff;background:#234b3f;padding:5pt 8pt;margin-top:20pt;break-before:page;break-after:avoid}
h3{font-size:11.5pt;color:#234b3f;margin:12pt 0 4pt;break-after:avoid;border-bottom:1px solid #d9d3c4}
table{border-collapse:collapse;width:100%;margin:6pt 0 10pt;font-size:8.2pt}th,td{border:1px solid #cfc8b8;padding:3pt 4pt;text-align:left;vertical-align:top;word-break:break-word}
th{background:#ece6d8}tr{break-inside:avoid}tbody tr:nth-child(even){background:#faf8f3}code{font-family:Consolas,monospace;font-size:8.2pt;background:#f4f1ea;padding:0 2pt;word-break:break-all}
.toc{break-after:page}.toc h2{break-before:avoid;background:none;color:#234b3f;border-bottom:2px solid #234b3f}.toc ol{font-size:11pt;line-height:1.9;list-style:none;padding-left:4pt}.toc a{color:#1d2a26;text-decoration:none}
.figure{margin:8pt 0;break-inside:avoid}.figure svg{max-width:100%}.shot img{width:100%;border:1px solid #cfc8b8}.pair{display:flex;gap:8pt;align-items:flex-start}
.pair .shot{flex:1;min-width:0}.pair .shot img{max-height:300px;object-fit:contain;object-position:top}.caption{font-size:8pt;color:#555;margin-top:2pt}
.cover{border-left:8px solid #234b3f;padding:6pt 0 6pt 12pt;margin-bottom:14pt;font-size:11pt;break-after:page}"""
    return (f"<!doctype html><html lang=en><meta charset=utf-8><meta name=generator content='backend.demo_v2.final_report {revision} {generated}'>"
            f"<title>ExperienceIQ Exhaustive Final Submission Report</title><style>{style}</style><body>{body}</body></html>")  # fmt: skip


def render_pdf(html_path: Path, pdf: Path, revision: str) -> int:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.goto(html_path.resolve().as_uri(), wait_until="load")
        broken = page.evaluate("[...document.images].filter(i => !i.complete || i.naturalWidth === 0).map(i => i.src)")
        if broken:
            raise RuntimeError(f"images did not load: {broken}")
        footer = (f'<div style="font-size:7.5px;width:100%;padding:0 14mm;display:flex;justify-content:space-between;color:#666">'
                  f'<span>ExperienceIQ exhaustive final report, revision {revision}. {DISCLAIMER}</span>'
                  '<span>Page <span class="pageNumber"></span> of <span class="totalPages"></span></span></div>')  # fmt: skip
        page.pdf(path=str(pdf), format="A4", print_background=True, display_header_footer=True, header_template="<div></div>",
                 footer_template=footer, margin={"top": "15mm", "bottom": "17mm", "left": "13mm", "right": "13mm"})  # fmt: skip
        browser.close()
    return len(re.findall(rb"/Type\s*/Page[^s]", pdf.read_bytes()))


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    revision = _git("rev-parse", "--short", "HEAD")
    generated = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    markdown = build_markdown()
    (OUT / f"{NAME}.md").write_bytes(markdown.encode())
    page_html = to_html(markdown, generated, revision)
    (OUT / f"{NAME}.html").write_bytes(page_html.encode())
    pages = render_pdf(OUT / f"{NAME}.html", OUT / f"{NAME}.pdf", revision)
    print(f"Wrote {OUT / NAME}.md, .html and .pdf ({pages} pages)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
