"""Builds the submission report from the actual result files: Markdown source, then PDF.

    python -m backend.demo_v2.report

Every number in the report is read from a file under demo/v2/ when the report is built. Parts that
do not exist yet (agent outputs, human decisions, release 1.1) are reported as pending, never
filled in. The PDF is printed by the Chromium that Playwright already installed; no new package.
"""

import html
import json
import re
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

OUT = DEMO_DIR / "submission"
NAME = "ExperienceIQ_Comprehensive_Demo_Report"


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def agent_stores(run_id: str | None) -> list[dict[str, Any]]:
    """Every stored output in every store version for this run: role, issue, attempt and verdict."""
    rows: list[dict[str, Any]] = []
    if not run_id:
        return rows
    for folder in sorted((DEMO_DIR / "precomputed_outputs" / run_id).glob("*-v*")):
        version = folder.name.rsplit("-v", 1)[1]
        for status_file in sorted((folder / "status").glob("*.json")):
            status = json.loads(status_file.read_text(encoding="utf-8"))
            pending = _json(folder / "pending" / status_file.name) or {}
            image = pending.get("preimage", {})
            issue = (image.get("task") or {}).get("issue", {}).get("issue_id", "run") if isinstance(image.get("task"), dict) else "run"
            rows.append({"version": version, "role": image.get("role", "?"), "issue": issue,
                         "attempt": "correction" if image.get("correction_codes") else "first",
                         "status": status["status"], "code": status.get("code") or "", "at": status.get("validated_at", "")})  # fmt: skip
        stored = {f.stem for f in (folder / "outputs").glob("*.json")}
        for pending_file in sorted((folder / "pending").glob("*.json")):
            if pending_file.stem not in stored:
                image = json.loads(pending_file.read_text(encoding="utf-8")).get("preimage", {})
                issue = (image.get("task") or {}).get("issue", {}).get("issue_id", "run") if isinstance(image.get("task"), dict) else "run"
                rows.append({"version": version, "role": image.get("role", "?"), "issue": issue,
                             "attempt": "correction" if image.get("correction_codes") else "first",
                             "status": "no session run", "code": "", "at": ""})  # fmt: skip
    return sorted(rows, key=lambda r: (r["version"], r["at"] or "~"))


def _table(headers: list[str], rows: list[list[Any]]) -> str:
    clean = lambda v: str(v).replace("|", "/").replace("\n", " ")  # noqa: E731
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join(clean(v) for v in row) + " |" for row in rows]
    return "\n".join(lines)


def _bar_chart(title: str, items: list[tuple[str, float, float]], left: str, right: str) -> str:
    """A small inline SVG: two bars per item (values 0..1). Embedded as raw HTML in the Markdown."""
    height = 26 * len(items) + 50
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="640" height="{height}" role="img" aria-label="{html.escape(title)}">',
             f'<text x="0" y="14" font-size="13" font-weight="700">{html.escape(title)}</text>',
             f'<rect x="360" y="24" width="10" height="10" fill="#234b3f"/><text x="375" y="33" font-size="11">{html.escape(left)}</text>',
             f'<rect x="490" y="24" width="10" height="10" fill="#d08a3a"/><text x="505" y="33" font-size="11">{html.escape(right)}</text>']  # fmt: skip
    for i, (label, a, b) in enumerate(items):
        y = 46 + i * 26
        parts.append(f'<text x="0" y="{y + 12}" font-size="11">{html.escape(label)}</text>')
        parts.append(f'<rect x="200" y="{y}" width="{max(1, a * 200):.0f}" height="9" fill="#234b3f"/>')
        parts.append(f'<rect x="200" y="{y + 10}" width="{max(1, b * 200):.0f}" height="9" fill="#d08a3a"/>')
        parts.append(f'<text x="{205 + max(a, b) * 200:.0f}" y="{y + 15}" font-size="10">{a:.0%} / {b:.0%}</text>')
    parts.append("</svg>")
    return '<div class="figure">' + "".join(parts) + "</div>"


ARCHITECTURE = """<div class="figure"><svg xmlns="http://www.w3.org/2000/svg" width="660" height="250" role="img" aria-label="Architecture">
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
</svg></div>"""


def build_markdown() -> str:
    plan, units = load_plan()
    all_runs = runs()
    before, after = all_runs.get("release-1.0"), all_runs.get("release-1.1")
    pack = pack_for(before["run_id"]) if before else None
    score = score_for("release-1.0")
    flow, flow_sha = workflow()
    log, log_error = [], None
    try:
        log = review.read_log()
    except review.LogError as error:
        log_error = str(error)
    comparison = _json(DEMO_DIR / "comparison" / "comparison.json")
    dryrun = _json(DEMO_DIR / "comparison" / "comparison_dryrun.json")
    sessions_log = DEMO_DIR / "agents" / "sessions.jsonl"
    agent_sessions = [json.loads(x) for x in sessions_log.read_text(encoding="utf-8").splitlines()] if sessions_log.exists() else []
    today = datetime.now(UTC).strftime("%d %B %Y")
    status = Counter(c["status"] for c in CATALOGUE)
    md: list[str] = []
    add = md.append

    add("# ExperienceIQ: Comprehensive Negative-Interaction Demonstration")
    add(f"Submission report, demo V2. Generated {today} from the result files in `demo/v2/`. "
        "Independent educational demonstration: a fictional website, invented company data and synthetic visitors only.")
    add("[[TOC]]")

    # A
    add("## A. Executive summary")
    add("ExperienceIQ shows, end to end, how interaction evidence from a website can be turned into reviewed, testable "
        "improvement proposals. Demo V2 plants six negative interactions in the fictional **Veridane Markets** site "
        "(company **Zorvalune Works**, ticker `ZVQ7`), runs matched synthetic visitors through it, builds an evidence pack, "
        "asks four specialist agents to detect issues, reconstruct journeys, form root-cause hypotheses and recommend changes, "
        "ranks the recommendations transparently, and leaves every decision to a person.")
    outcomes = [f"{len(INVENTORY)} interactive elements and behaviours inventoried from the source code; "
                f"{len(CATALOGUE)} classes of negative interaction assessed ({status['executed']} executed, "
                f"{status['designed']} designed only, {status['untestable']} untestable, {status['existing_gap']} known gaps, "
                f"{status['not_applicable']} not applicable)."]  # fmt: skip
    if before:
        outcomes.append(f"Release 1.0 simulation: {before['sessions_completed']} of {before['sessions_total']} synthetic visits completed "
                        f"({before['devices'].get('desktop', 0)} desktop, {before['devices'].get('mobile', 0)} mobile); run `{before['run_id']}`.")
    if score:
        sim = score["simulation"]["problems"]
        rep = sum(p["reproduced"] for p in sim.values())
        clean = sum(p["clean_controls"] for p in sim.values())
        outcomes.append(f"{rep} of {len(sim)} planted problems reproduced their expected signal in at least 3 of 4 problem visits; "
                        f"{clean} of {len(sim)} had no signal in any matched normal visit. Rule-level recall "
                        f"{score['rule_level_detection']['recall']}, precision {score['rule_level_detection']['precision']}.")
    outcomes.append(f"Four-agent analysis: {'complete, ' + str(len(flow['issues'])) + ' issues, ' + str(len(flow['calls'])) + ' stored agent calls' if flow else 'not complete at the time of this report (see section I)'}.")
    outcomes.append(f"Human review: {len(log)} decisions recorded." if log else "Human review: pending (no decision recorded yet).")
    outcomes.append("Release 1.1 and the before/after comparison: " + ("complete (section L)." if comparison else "**pending human approval** (section L)."))
    add("\n".join(f"- {o}" for o in outcomes))
    add("**Important limitations.** All visitors are scripted synthetic browsers; results hold for the modelled behaviour, not for "
        "real people. Samples are small (four pairs per problem) and no statistical significance is claimed. Agent outputs were "
        "written in Claude Code sessions and replayed; nothing calls a model at run time. Passing validation checks structure and "
        "references, not reasoning.")

    # B
    add("## B. Problem statement and objectives")
    add("Negative interactions (ignored clicks, slow content, failed searches, lost choices, covered controls, silent failures) "
        "cost visitors time and trust, yet they are hard to see in aggregate analytics. The objective of this demonstration is to "
        "show a complete, honest loop: plant known problems, observe them only through privacy-safe events, let agents analyse the "
        "evidence without access to the answer key, prioritise transparently, keep a human in control, and test approved changes "
        "with an equivalent rerun.")
    add("Deliberately excluded: real users or customer data, cloud hosting, authentication, production monitoring, live model calls "
        "at run time, statistical claims, and keyboard or assistive-technology telemetry.")

    # C
    add("## C. System architecture")
    add(ARCHITECTURE)
    add(_table(["Part", "What it does", "Where"], [
        ["Site and tracker", "React/Vite fictional site; tracker sends approved event codes only", "`frontend/site/`"],
        ["Event API", "FastAPI on 127.0.0.1; validates every event, run tokens, SQLite", "`backend/api`, `backend/tracking`"],
        ["Evidence pack", "Data quality, metrics, rules S01-S12, clusters (unchanged V1 code)", "`backend/analysis`"],
        ["Four agents", "Stored outputs validated and replayed by the unchanged orchestrator", "`backend/orchestration`, `backend/precomputed`"],
        ["Simulation V2", "70-visit plan, Playwright runner, stressors by route or automation-only switch", "`backend/demo_v2/plan.py`, `runner.py`"],
        ["Offline evaluator", "Scores against the hidden plan; never an agent input", "`backend/demo_v2/score.py`"],
        ["Review dashboard", "Ranking, evidence, hash-chained decision log", "`backend/demo_v2/dashboard.py`, `review.py`"],
        ["Before/after", "Pairs each visit with itself across releases", "`backend/demo_v2/compare.py`"],
    ]))  # fmt: skip

    # D
    add("## D. Website inventory")
    add(f"Method: every page, component and tracker hook in `frontend/site/src` was read; each item names its source file, which a "
        f"test checks. Pages: Home, Financials, Support, and a not-found page. {len(INVENTORY)} items.")
    add(_table(["ID", "Page", "Interaction", "Events", "Testable"], [[i["id"], i["page"], i["interaction"], i["events"], i["testable"]] for i in INVENTORY]))

    # E
    add("## E. Negative-interaction taxonomy and scenarios")
    add("Status meanings: **executed** = implemented and run in the simulation; **designed** = defined but not implemented; "
        "**existing_gap** = a real gap in the site or its evidence; **untestable** = no observable evidence; **not_applicable** = the "
        "site has no such feature. Only executed classes count as covered.")
    add(_table(["Category", "Class", "Status", "Scenarios", "Detection"], [[c["category"], c["class"], c["status"], ", ".join(c.get("scenarios", [])) or "-", c["detection"]] for c in CATALOGUE]))
    add("### Planted problems and look-alikes")
    add(_table(["ID", "Problem", "Page", "Expected rules", "Cause applied by the test", "Release 1.0 defect"],
               [[k, v["name"], v["page"], ", ".join(v["rules"]), v["stressor"], v["defect"]] for k, v in PROBLEMS.items()]))  # fmt: skip
    add(_table(["ID", "Look-alike (normal behaviour)", "Expected"], [[k, v["name"], v["expect"]] for k, v in LOOKALIKES.items()]))

    # F
    add("## F. Instrumentation and privacy")
    add("Events use schema 1.0 and the existing event models; demo V2 added only vocabulary words (four element IDs and the route "
        "`export.get`). New events sent by the site: `search_submit` (a fixed phrase code and the query length, never the words), "
        "`search_result`, `result_open`, `request_end` (route word, status, duration; status 0 when the visitor left first), "
        "`download_attempt`, `download_result`, `viewport_cover` and `state_loss`.")
    if pack:
        add(_table(["Rule", "Name", "Implementation"], [[r["rule_id"], r["name"], r["implementation"]] for r in pack["rules"]]))
    add("Privacy safeguards: no typed text, keystrokes, form values, messages or stack traces are recorded; a test checks that typed "
        "search words never appear in any request. Disability or assistive-technology use is never inferred. Every visitor is synthetic. "
        "Known false-positive paths: re-clicking the shown statement (look-alike L2) and clicking the table look like dead clicks to S02.")

    # G
    add("## G. Synthetic simulation methodology")
    add(f"Plan `{plan['plan_version']}` (hash `{plan['plan_sha256'][:16]}`) is fixed by one master seed. Each planted problem has four "
        "pairs: a problem visit and a matched normal visit with the same device, persona and seed; only the cause differs. P5 is mobile only. "
        "Look-alikes run once on desktop and once on mobile; ten baseline visits are split evenly. Visit order is shuffled.")
    add(_table(["Group", "Desktop", "Mobile", "Visits"], [["P1, P2, P3, P4, P6 (4 pairs each)", 20, 20, 40], ["P5 (4 pairs)", 0, 8, 8],
                                                         ["L1-L6", 6, 6, 12], ["Baseline", 5, 5, 10], ["Total", 31, 39, 70]]))  # fmt: skip
    add("Visitors react only to what the page shows (a selected tab, a result link, a message, a loading notice, the address). Personas "
        "set patience and reading speed. Causes are applied by network routes (P1 delay, P6 failures), the existing first-click switch (P2), "
        "an automation-only site switch (P5), or the journey itself (P3, P4). Each run uses a new SQLite database; the runner verifies "
        "that every session was stored with no gaps or rejections. A 14-visit smoke subset (same units and seeds) was run first.")

    # H
    add("## H. Evidence and detection results")
    if score and pack:
        q = pack["quality"]
        add(f"Evidence pack `{pack['pack_sha256'][:16]}`: {pack['run']['stored_sessions']} sessions, {pack['run']['events']} events; quality "
            f"{q['valid']} valid, {q['incomplete']} incomplete, {q['invalid']} invalid.")
        rows = []
        for code, p in score["simulation"]["problems"].items():
            rows.append([f"{code} {p['name']}", ", ".join(p["expected_rules"]),
                         ", ".join(f"{r}: {n}/{p['problem_sessions']}" for r, n in p["problem_sessions_with_rule"].items()),
                         ", ".join(f"{r}: {n}" for r, n in p["normal_sessions_with_rule"].items()),
                         "yes" if p["reproduced"] else "no", f"{p['goal_reached']['problem']} / {p['goal_reached']['normal']}"])  # fmt: skip
        add(_table(["Problem", "Rules", "Problem visits with rule", "Normal visits with rule", "Reproduced", "Goal reached (problem / normal)"], rows))
        add(_bar_chart("Share of visits with the expected rule (release 1.0)",
                       [(code, p["problem_sessions_with_rule"][p["expected_rules"][0]] / max(1, p["problem_sessions"]),
                         p["normal_sessions_with_rule"][p["expected_rules"][0]] / max(1, p["problem_sessions"]))
                        for code, p in score["simulation"]["problems"].items()], "problem visits", "matched normal visits"))  # fmt: skip
        add(_table(["Look-alike", "Expected", "Rules fired", "As expected"], [[f"{k} {v['name']}", v["expected"], ", ".join(v["rules_fired"]) or "none", "yes" if v["as_expected"] else "no"] for k, v in score["simulation"]["lookalikes"].items()]))
        missed = [k for k, v in score["simulation"]["lookalikes"].items() if not v["as_expected"]]
        if missed:
            add("Look-alikes that did not behave as expected are reported as observed; their journeys were not changed afterwards. "
                + " ".join(f"{k} fired {', '.join(score['simulation']['lookalikes'][k]['rules_fired'])}." for k in missed)
                + (" In L3 the explorer changed the statement, went back to Home with the browser Back button, searched again and reopened the result, and the choice was reset: the "
                   "same lost-choices behaviour as P3, reached by another route, so S12 there points at a real defect rather than noise." if "L3" in missed else ""))
        fired = {k: v for k, v in score["simulation"]["baseline_rules_fired"].items() if v}
        add(f"Baseline visits with any rule: {len(fired)} of {len(score['simulation']['baseline_rules_fired'])}.")
        add("### Clusters and contamination")
        add(_table(["Cluster", "Sessions", "Rule hits by scenario:role", "Mainly planted"], [[c["cluster_id"], c["session_count"], ", ".join(f"{k} {n}" for k, n in sorted(c["members"].items())), "yes" if c["mainly_planted"] else "no"] for c in score["clusters"]]))
        add("Clusters group hits by page and rule; the component is always `unknown` in the pack, so the P2 ignored first click and the L2 "
            "re-click share `CL-financials-unknown-S02`. Telling them apart needs the session timelines.")
    else:
        add("Release 1.0 results are not available yet.")

    # I
    add("## I. Four-agent analysis")
    add("Agent 1 (detection) groups clusters into issues, dismisses others with a reason and lists harmless explanations. Agent 2 "
        "reconstructs journeys cited to events. Agent 3 forms one to four hypotheses per issue with supporting and opposing evidence, what "
        "would disprove each, and what is missing; a hypothesis is never marked verified. Agent 4 recommends changes with problem, change, "
        "dependency on a hypothesis, uncalibrated impact and effort, risks, a success measure and a test plan. Validators reject uncited "
        "claims and certainty wording; one correction is allowed.")
    models = sorted({m for s in agent_sessions for m in s.get("models", [])})
    add(f"Execution: {len(agent_sessions)} Claude Code sessions recorded in `demo/v2/agents/sessions.jsonl` (model {', '.join(models) or 'n/a'}), "
        "each a fresh non-interactive session started in its bundle folder outside the repository, using the Claude Pro subscription login "
        "(`authMethod: claude.ai`, no API key)." + (" Their outputs were validated by the unchanged orchestrator, stored write-once and replayed." if agent_sessions else ""))
    stores = agent_stores(before["run_id"] if before else None)
    if stores:
        add("### Every stored agent output, by store version")
        add("Each store version is a separate, write-once folder. Earlier versions are kept unchanged, including their rejected "
            "outputs. Version 1 used the plain operator prompt; version 2 added a line restating the instructions' rule against "
            "number words; version 3 also restated the journey rule on which claims may stand behind the shared pattern. The "
            "instructions, schemas and validator were the same in every version (their hashes are bound in each output).")
        counts = Counter((r["version"], r["status"]) for r in stores)
        add(_table(["Store version", "Accepted", "Rejected", "Bundle written, no session run"],
                   [[v, counts[(v, "accepted")], counts[(v, "rejected")], counts[(v, "no session run")]] for v in sorted({r["version"] for r in stores})]))  # fmt: skip
        add(_table(["Version", "Agent", "Issue", "Attempt", "Verdict", "Reason code", "Validated (UTC)"],
                   [[r["version"], r["role"], r["issue"], r["attempt"], r["status"], r["code"] or "-", r["at"] or "-"] for r in stores]))  # fmt: skip
    if flow:
        add(f"Replayed workflow (the latest store version, which is complete): status `{flow['status']}`, {len(flow['issues'])} issues, "
            f"{len(flow['dismissed'])} dismissed cluster(s), "
            f"{len(flow['calls'])} calls, {len(flow['failures'])} rejected attempts. Result hash `{(flow_sha or '')[:16]}`.")
        for result in flow["issues"]:
            issue = result["issue"]
            add(f"### {issue['issue_id']}: {issue['title']}")
            add(f"Page `{issue['page_id']}`; clusters {', '.join('`' + c + '`' for c in issue['cluster_ids'])}; severity (code) {issue['severity']}. "
                f"Why flagged: {issue['why_flagged']}")
            if issue["harmless_explanations"]:
                add("Harmless explanations considered: " + "; ".join(issue["harmless_explanations"]))
            for j in result["journeys"]:
                jj = j["journey"]
                add(f"- Journey `{j['journey_id']}` ({jj['sample']}): goal '{jj['inferred_goal']}', outcome `{jj['visible_outcome']}`, recovered: {jj['recovered']}. "
                    + " -> ".join(s["label"] for s in jj["steps"]))
            for h in result["hypotheses"]:
                hh = h["hypothesis"]
                add(f"- Hypothesis `{h['hypothesis_id']}` [{hh['status']}, confidence {hh['confidence']}, {hh['cause_category']}]: {hh['statement']} "
                    f"Supporting evidence: {len(hh['supporting_evidence'])}; opposing: {len(hh['opposing_evidence'])}. Would disprove: {hh['would_disprove']}")
        if score and score["agent_level"].get("status") == "scored":
            a = score["agent_level"]
            add(f"Evaluation against the hidden plan: planted problems covered {', '.join(a['planted_covered']) or 'none'}; missed "
                f"{', '.join(a['planted_missed']) or 'none'}; recall {a['recall']}, precision {a['precision']}; evidence IDs cited {a['evidence_ids_cited']}, "
                f"not found in the pack {a['evidence_ids_not_in_pack']}.")
            if "P2" in a["planted_missed"]:
                why = next((d["reason"] for d in flow["dismissed"] if d["cluster_id"] == "CL-financials-unknown-S02"), "")
                add("P2 was missed: the detection agent dismissed `CL-financials-unknown-S02`, the cluster that mixes the four P2 "
                    "visits with the two L2 re-click look-alike visits (the pack cannot separate components), giving this reason: "
                    f"\"{why}\" The miss is reported as it is; no output was changed.")
    else:
        add("**Status: not complete.** No replayed workflow result exists yet, so no agent finding is reported here. No fixture or "
            "placeholder output is used in its place. The remaining sessions can be run with the commands in `demo/v2/agents/README.md`.")

    # J
    add("## J. Recommendations")
    if flow and pack:
        ranked = review.rank(flow, pack)
        add("Ranking (code): score = reach x severity weight x evidence weight x impact / effort. Reach is the share of sessions in the issue's "
            "clusters; severity comes from code; evidence weight is 1.0 supported, 0.7 hypothesis, 0.4 inconclusive, 0 weakened. Impact and "
            "effort are the agent's uncalibrated judgement. **Evidence status**: every recommendation depends on a hypothesis, which is never "
            "verified; 'supported' means the cited evidence supports it, not that it is proven.")
        add(_table(["#", "Recommendation", "Issue", "Score", "Reach", "Severity", "Evidence status", "Impact / effort"],
                   [[n, r.title, r.issue_id, f"{r.score:.3f}", r.reach, r.severity, r.evidence, f"{r.impact}/{r.effort}"] for n, r in enumerate(ranked, 1)]))  # fmt: skip
        for result in flow["issues"]:
            for p in result["recommendations"]:
                rec = p["recommendation"]
                add(f"### {p['recommendation_id']}: {rec['title']}")
                add(f"Issue {result['issue']['issue_id']}. **Problem:** {rec['problem']} **Change:** {rec['change']} **Depends on:** "
                    f"{rec['depends_on_hypothesis']} ({rec['hypothesis_status']}). **Success measure:** {rec['success_measure']} "
                    f"**Test plan:** {rec['test_plan']} **Risks:** {'; '.join(rec['risks'])}. Status: proposed.")
    else:
        add("Pending: recommendations come only from the four-agent analysis (section I).")

    # K
    add("## K. Human review")
    add("The dashboard (`python -m backend.demo_v2.dashboard`, http://127.0.0.1:8765) shows each ranked recommendation with its factors, "
        "evidence and timelines, and offers Approve (linked to one prepared change, or 'no prepared change'), Reject, or Needs more evidence, "
        "each with a required reason. Decisions are appended to `demo/v2/review/decisions.jsonl`; each line holds the hash of the line "
        "before it, the workflow result hash and the recommendation hash, so any edit, deletion or reordering is detected and refused. "
        "Only an approval for the current workflow result can switch a change on, and only in a release 1.1 run.")
    if log_error:
        add(f"**The decision log failed its integrity check:** {log_error}")
    elif log:
        add(_table(["#", "When (UTC)", "Recommendation", "Decision", "Change", "Reason"], [[x["seq"], x["at"], x["recommendation_id"], x["decision"], x["improvement"] or "", x["note"]] for x in log]))
    else:
        add("**Status: pending.** No decision has been recorded. Nothing has been approved.")

    # L
    add("## L. Release 1.0 and release 1.1 evaluation")
    add("Method: the release 1.1 run reuses the same plan file, units and seeds; each visit is compared with itself. A pair counts only if "
        "both runs completed it with valid data. Verdicts (fixed before the run): insufficient (fewer than 4 valid pairs), not reproduced "
        "(signal in fewer than half the problem visits before), worse, improved (signal at most half as often, normal visits not worse, cause "
        "applied again, goal-reached count not lower), otherwise persisted. Regressions: any rule newly firing in a normal, look-alike or "
        "baseline visit.")
    if comparison:
        add(_table(["Problem", "Change", "Rule", "Problem visits", "Normal visits", "Goal reached", "Verdict", "Why"],
                   [[r["problem"], r["improvement"] or "none", r["rule"], f"{r['problem_before']} -> {r['problem_after']}", f"{r['normal_before']} -> {r['normal_after']}",
                     f"{r['goal_before']} -> {r['goal_after']}", r["verdict"], r["why"]] for r in comparison["rows"]]))  # fmt: skip
        add("Regressions: " + (", ".join(f"{k} ({', '.join(v)})" for k, v in comparison["regressions"].items()) or "none") + ".")
    else:
        add("**Release 1.1: pending human approval.** No change has been approved yet, so no release 1.1 run and no before/after result exists.")
    if dryrun:
        add("### Engineering dry run (not a human-approved release)")
        add("To check that the comparison method and the prepared changes work, all four prepared changes were switched on together in a "
            "separate run labelled `dryrun-all-changes`. This is a technical check, not a release, and not a result of human review.")
        add(_table(["Problem", "Rule", "Problem visits", "Normal visits", "Goal reached", "Verdict"],
                   [[r["problem"], r["rule"], f"{r['problem_before']} -> {r['problem_after']}", f"{r['normal_before']} -> {r['normal_after']}",
                     f"{r['goal_before']} -> {r['goal_after']}", r["verdict"]] for r in dryrun["rows"]]))  # fmt: skip
        add("Regressions in the dry run: " + (", ".join(f"{k} ({', '.join(v)})" for k, v in dryrun["regressions"].items()) or "none") + ".")

    # M
    add("## M. Coverage and completeness")
    executed = sorted({s for c in CATALOGUE if c["status"] == "executed" for s in c.get("scenarios", [])})
    add(_table(["Measure", "Count"], [
        ["Pages inventoried", "3 pages + not-found page"], ["Interactions inventoried", len(INVENTORY)],
        ["Catalogue classes", len(CATALOGUE)], ["Classes executed", status["executed"]], ["Classes designed only", status["designed"]],
        ["Classes untestable", status["untestable"]], ["Known evidence gaps", status["existing_gap"]], ["Not applicable", status["not_applicable"]],
        ["Scenarios implemented and executed", f"{len(executed)} ({', '.join(executed)})"],
        ["Scenarios reproduced (>= 3 of 4)", sum(p["reproduced"] for p in score["simulation"]["problems"].values()) if score else "pending"],
        ["Devices", "desktop 1440x900 (mouse), mobile 390x844 (touch)"], ["Input methods not simulated", "keyboard, assistive technology"],
    ]))  # fmt: skip

    # N
    add("## N. Limitations and future work")
    limits = [
        "Synthetic visitors follow scripts with seeded variation; their reactions (for example waiting longer when a loading notice is shown) are modelled assumptions.",
        "Four pairs per problem: no statistical significance is claimed.",
        "Clusters cannot separate components: the pack stores 'unknown', so different causes on the same page and rule share a cluster (P2 with L2).",
        "S08 cannot tell why a visit ended; aborted requests are recorded as status 0 and count as failed requests.",
        "Not observable: keyboard and focus problems, broken links (unknown addresses are not recorded), redirects, reload state loss, content clarity.",
        "Network conditions are simulated with browser routes on one computer; only Chromium is used.",
        "Agent outputs are precomputed in Claude Code sessions and replayed; validation checks structure and references, not reasoning.",
        "The V1 validator's restricted vocabulary (for example 'income' and 'matched') is not shown in the agent instructions and "
        "clashes with the demo site's own tab label 'Income statement'; truthful answers were rejected for naming it. Store "
        "version 4 states the list in the operator prompt; the validator itself was not changed. A correction is told only a "
        "reason code, which is why earlier corrections repeated the same mistake.",
        "The candidate changes were prepared in code before review and stay off until approved; they target problems planted by the authors.",
    ]
    add("\n".join(f"- {x}" for x in limits))
    add("Future work: component labels in the evidence (deferred G11), input-mode and navigation-type fields (deferred M5.1), keyboard "
        "journeys, more look-alikes per rule, and larger replicated plans.")

    # O
    add("## O. Reproduction and demonstration")
    add("Environment: Windows, Python 3.12 (`.venv`), Node.js 24, Playwright Chromium. Everything listens on 127.0.0.1.")
    add("```\n.\\scripts\\demo.ps1 check        # tests and the frozen V1 demo\n.\\scripts\\demo.ps1 dashboard    # http://127.0.0.1:8765\n"
        "python -m backend.demo_v2.pipeline --label release-1.0 --release 1.0\npython -m backend.demo_v2.agent_sessions --run RUN-ID --pack <pack>\n"
        "python -m backend.demo_v2.pipeline --label release-1.1 --release 1.1 --from-decisions\npython -m backend.demo_v2.compare\n```")
    add("Artefacts: `demo/v2/inventory`, `catalogue`, `simulation`, `evidence`, `evaluation`, `precomputed_outputs`, `review`, `comparison`, `submission`.")

    # P
    add("## P. Conclusion")
    add("The demonstration shows that privacy-safe interaction events, deterministic rules and evidence-bound agents can surface planted "
        "negative interactions and separate most of them from normal look-alike behaviour, while keeping every decision with a person and "
        "testing changes with an equivalent rerun. It does not show how real visitors behave, that the agents' reasoning is correct beyond "
        "what validation and the hidden-key evaluation measure, or that the changes would help real customers. Recommended next steps: the "
        "human review of the ranked recommendations, the release 1.1 run of the approved changes, and the deferred instrumentation that "
        "would separate components and input modes.")
    return "\n\n".join(md) + "\n"


# --- Markdown to HTML (the small subset this report uses) ---


def _inline(text: str) -> str:
    text = html.escape(text, quote=False)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    return re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)


def to_html(markdown: str) -> str:
    out, toc = [], []
    for block in markdown.split("\n\n"):
        b = block.strip("\n")
        if not b:
            continue
        if b.startswith("<div") or b.startswith("<svg"):
            out.append(b)
        elif b == "[[TOC]]":
            out.append("<!--TOC-->")
        elif b.startswith("```"):
            out.append("<pre>" + html.escape(b.strip("`").strip("\n")) + "</pre>")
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
            items = re.split(r"\n- ", b[2:])
            out.append("<ul>" + "".join(f"<li>{_inline(i)}</li>" for i in items) + "</ul>")
        else:
            out.append(f"<p>{_inline(b)}</p>")
    toc_html = '<nav class="toc"><h2>Contents</h2><ol>' + "".join(f'<li><a href="#{a}">{_inline(t)}</a></li>' for a, t in toc) + "</ol></nav>"
    body = "\n".join(out).replace("<!--TOC-->", toc_html)
    style = """@page{size:A4;margin:18mm 16mm 20mm}body{font:10.5pt/1.45 'Segoe UI',system-ui,sans-serif;color:#1d2a26}
h1{font-size:22pt;color:#234b3f;margin:0 0 6pt}h2{font-size:14pt;color:#234b3f;border-bottom:2px solid #d9d3c4;padding-bottom:3pt;margin-top:18pt;break-after:avoid}
h3{font-size:11.5pt;margin:12pt 0 4pt;break-after:avoid}table{border-collapse:collapse;width:100%;margin:6pt 0 10pt;font-size:8.6pt;break-inside:auto}
th,td{border:1px solid #cfc8b8;padding:3pt 4pt;text-align:left;vertical-align:top;word-break:break-word}th{background:#f1ede3}tr{break-inside:avoid}
code{font-family:Consolas,monospace;font-size:8.6pt;background:#f4f1ea;padding:0 2pt;word-break:break-all}pre{background:#f4f1ea;padding:6pt;font-size:8.6pt;white-space:pre-wrap}
.toc{break-after:page}.toc ol{columns:2;font-size:10.5pt}.toc a{color:#1d2a26;text-decoration:none}.figure{margin:8pt 0;break-inside:avoid}
.cover{border-left:6px solid #234b3f;padding-left:10pt;margin-bottom:14pt}"""
    return f"<!doctype html><html lang=en><meta charset=utf-8><title>ExperienceIQ report</title><style>{style}</style><body>{body}</body></html>"


def render_pdf(page_html: str, pdf: Path) -> int:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.set_content(page_html, wait_until="load")
        footer = ('<div style="font-size:8px;width:100%;text-align:center;color:#666">ExperienceIQ demo V2 - fictional data, synthetic '
                  'visitors - page <span class="pageNumber"></span> of <span class="totalPages"></span></div>')  # fmt: skip
        page.pdf(path=str(pdf), format="A4", print_background=True, display_header_footer=True,
                 header_template="<div></div>", footer_template=footer,
                 margin={"top": "16mm", "bottom": "18mm", "left": "14mm", "right": "14mm"})  # fmt: skip
        browser.close()
    data = pdf.read_bytes()
    return len(re.findall(rb"/Type\s*/Page[^s]", data))


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    markdown = build_markdown()
    (OUT / f"{NAME}.md").write_bytes(markdown.encode())
    page_html = to_html(markdown)
    (OUT / f"{NAME}.html").write_bytes(page_html.encode())
    pages = render_pdf(page_html, OUT / f"{NAME}.pdf")
    print(f"Wrote {OUT / NAME}.md, .html and .pdf ({pages} pages)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
