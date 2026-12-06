"""The local review dashboard: python -m backend.demo_v2.dashboard, then open http://127.0.0.1:8765

Standard library only. It listens on 127.0.0.1 and accepts a decision only from its own page
(Host and Origin are checked). It reads the files under demo/v2/ on every request and writes
only one thing: a new line at the end of the decision log, when the presenter decides.

Every panel says where its data comes from: the site's source code, the synthetic simulation,
genuine agent output (stored and replayed), a human decision, or the hidden-answer-key evaluation.
Nothing here is a fixture; panels without data say so.
"""

import argparse
import html
import json
import sys
from collections.abc import Callable, Sequence
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from backend.demo_v2 import review
from backend.demo_v2.plan import DEMO_DIR, LOOKALIKES, PLAN_FILE, PROBLEMS

HOST = "127.0.0.1"
PORT = 8765
STORE_DIR = DEMO_DIR / "precomputed_outputs"

e = html.escape

BADGES = {
    "source": ("Source-derived", "b-source"),
    "synthetic": ("Synthetic simulation", "b-synth"),
    "agent": ("Genuine agent output (stored, validated, replayed)", "b-agent"),
    "human": ("Human decision", "b-human"),
    "evaluation": ("Evaluation against the hidden answer key", "b-eval"),
    "hidden": ("Hidden test data: presenter only, never given to agents", "b-hidden"),
    "missing": ("Not available yet", "b-missing"),
    "code": ("Computed by code", "b-code"),
}


def badge(kind: str) -> str:
    label, css = BADGES[kind]
    return f'<span class="badge {css}">{e(label)}</span>'


# --- Data on disk ---


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def runs() -> dict[str, dict[str, Any]]:
    """The newest run report per label."""
    found: dict[str, dict[str, Any]] = {}
    for path in sorted((DEMO_DIR / "simulation" / "runs").glob("*.json")):
        report = _json(path)
        if report and "smoke" not in str(report.get("label", "")):
            found[report["label"]] = report
    return found


def pack_for(run_id: str | None) -> dict[str, Any] | None:
    if not run_id:
        return None
    paths = sorted((DEMO_DIR / "evidence").glob(f"{run_id}-*.json"))
    return _json(paths[-1]) if paths else None


def workflow() -> tuple[dict[str, Any] | None, str | None]:
    if not review.WORKFLOW.exists():
        return None, None
    data = review.WORKFLOW.read_bytes()
    return json.loads(data), review.sha256_bytes(data)


def score_for(label: str) -> dict[str, Any] | None:
    return _json(DEMO_DIR / "evaluation" / f"{label}-score.json")


def decisions() -> tuple[list[dict[str, Any]], str | None]:
    try:
        return review.read_log(), None
    except review.LogError as error:
        return [], str(error)


# --- Page frame ---

NAV = [("/", "Overview"), ("/inventory", "Inventory"), ("/coverage", "Coverage"), ("/simulation", "Simulation"),
       ("/evidence", "Evidence"), ("/issues", "Issues"), ("/recommendations", "Recommendations"),
       ("/roadmap", "Roadmap"), ("/review", "Review log"), ("/improvements", "Improvements"),
       ("/comparison", "Before / after"), ("/evaluation", "Evaluation")]  # fmt: skip

CSS = """
:root{--ink:#1d2a26;--muted:#5b625e;--paper:#fbf9f4;--card:#fff;--line:#d9d3c4;--pine:#234b3f;--accent:#b4510d}
*{box-sizing:border-box}body{margin:0;font:15px/1.5 system-ui,sans-serif;color:var(--ink);background:var(--paper)}
header{background:var(--pine);color:#fff;padding:.8rem 1.5rem;display:flex;justify-content:space-between;align-items:center;gap:1rem;flex-wrap:wrap}
header strong{font-size:1.15rem}header span{opacity:.85;font-size:.85rem}
nav{background:#fff;border-bottom:1px solid var(--line);padding:0 1rem;display:flex;flex-wrap:wrap}
nav a{padding:.6rem .7rem;color:var(--pine);text-decoration:none;font-weight:600;font-size:.9rem;border-bottom:3px solid transparent}
nav a.on{border-bottom-color:var(--accent)}main{padding:1.2rem 1.5rem 3rem;max-width:1280px}
h1{font-size:1.5rem;margin:.2rem 0 .8rem}h2{font-size:1.15rem;margin:1.6rem 0 .5rem}h3{font-size:1rem;margin:1rem 0 .3rem}
.card{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:1rem 1.2rem;margin:.8rem 0}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:.8rem}
.stat{background:#fff;border:1px solid var(--line);border-radius:8px;padding:.8rem 1rem}.stat b{display:block;font-size:1.6rem;color:var(--pine)}
table{border-collapse:collapse;width:100%;background:#fff;font-size:.88rem;margin:.5rem 0}
th,td{border:1px solid var(--line);padding:.35rem .5rem;text-align:left;vertical-align:top}th{background:#f1ede3}
.badge{display:inline-block;font-size:.72rem;font-weight:700;border-radius:999px;padding:.1rem .55rem;margin:0 .3rem .2rem 0;border:1px solid}
.b-source{background:#e8f0ff;color:#1d3f8a;border-color:#9db4e6}.b-synth{background:#eef7ee;color:#235b23;border-color:#a7cfa7}
.b-agent{background:#f4ecff;color:#55248f;border-color:#c5a8ea}.b-human{background:#fff3e0;color:#8a4a00;border-color:#e8bf86}
.b-eval{background:#ffecec;color:#8f1d1d;border-color:#e5a3a3}.b-hidden{background:#222;color:#fff;border-color:#222}
.b-missing{background:#f0f0f0;color:#555;border-color:#ccc}.b-code{background:#eef6f6;color:#1e5555;border-color:#9fc9c9}
.ok{color:#1d6b2f;font-weight:700}.bad{color:#a32020;font-weight:700}.muted{color:var(--muted)}
.steps{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:.5rem}
.step{border:1px solid var(--line);border-radius:8px;padding:.5rem .7rem;background:#fff}.step small{display:block;color:var(--muted)}
.step.done{border-left:5px solid #2f8a46}.step.wait{border-left:5px solid #d69a2d}.step.no{border-left:5px solid #b9b9b9}
form.decide{display:flex;flex-wrap:wrap;gap:.4rem;align-items:center;margin-top:.6rem}
form.decide select,form.decide input{font:inherit;padding:.3rem}form.decide button{font:inherit;font-weight:700;padding:.35rem .9rem;border-radius:6px;border:1px solid var(--pine);background:var(--pine);color:#fff;cursor:pointer}
code{font-size:.85em}.kv{display:grid;grid-template-columns:max-content 1fr;gap:.2rem 1rem}
"""


def frame(path: str, title: str, body: str) -> str:
    links = "".join(f'<a href="{href}" class="{"on" if href == path else ""}">{e(name)}</a>' for href, name in NAV)
    return (f"<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            f"<title>{e(title)} | ExperienceIQ demo V2</title><style>{CSS}</style>"
            f"<header><strong>ExperienceIQ: negative-interaction review (demo V2)</strong>"
            f"<span>Fictional site, synthetic visitors only. Local review dashboard on {HOST}.</span></header>"
            f"<nav>{links}</nav><main><h1>{e(title)}</h1>{body}</main></html>")  # fmt: skip


def table(headers: Sequence[str], rows: Sequence[Sequence[Any]], raw: bool = False) -> str:
    head = "".join(f"<th>{e(h)}</th>" for h in headers)
    cell = (lambda v: str(v)) if raw else (lambda v: e(str(v)))
    body = "".join("<tr>" + "".join(f"<td>{cell(v)}</td>" for v in row) + "</tr>" for row in rows)
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def empty(text: str) -> str:
    return f'<div class="card">{badge("missing")} {e(text)}</div>'


# --- Pages ---


def page_overview() -> str:
    all_runs = runs()
    before, after = all_runs.get("release-1.0"), all_runs.get("release-1.1")
    flow, flow_sha = workflow()
    log, log_error = decisions()
    comparison = _json(DEMO_DIR / "comparison" / "comparison.json")
    stored = len(list(STORE_DIR.rglob("outputs/*.json"))) if STORE_DIR.exists() else 0
    steps = [
        ("Discover and inventory", "done", "32 interactions from source"),
        ("Scenario catalogue", "done", "40 classes assessed"),
        ("Simulate release 1.0", "done" if before else "no", f"{before['sessions_completed']}/{before['sessions_total']} visits" if before else "not run"),
        ("Evidence pack", "done" if before and pack_for(before["run_id"]) else "no", "rule-based signals"),
        ("Four agents", "done" if flow else ("wait" if stored else "no"), f"{stored} stored outputs" if stored else "waiting for sessions"),
        ("Prioritise", "done" if flow else "no", "code-computed score"),
        ("Human review", "done" if log else ("wait" if flow else "no"), f"{len(log)} decisions" if log else "no decisions yet"),
        ("Improve (release 1.1)", "done" if after else "no", ", ".join(after["improvements"]) if after else "not run"),
        ("Rerun and compare", "done" if comparison else "no", "verdicts" if comparison else "not run"),
    ]  # fmt: skip
    cards = "".join(f'<div class="step {s}"><b>{e(n)}</b><small>{e(d)}</small></div>' for n, s, d in steps)
    stats = ""
    if before:
        stats = (f'<div class="grid"><div class="stat"><b>{before["sessions_total"]}</b>synthetic visits (release 1.0)</div>'
                 f'<div class="stat"><b>{len(PROBLEMS)}</b>planted problems</div><div class="stat"><b>{len(LOOKALIKES)}</b>look-alike behaviours</div>'
                 f'<div class="stat"><b>{before["devices"].get("mobile", 0)}</b>mobile visits</div></div>')  # fmt: skip
    legend = " ".join(badge(k) for k in BADGES)
    warn = f'<div class="card bad">Decision log refused: {e(log_error)}</div>' if log_error else ""
    return (f"{warn}<h2>Lifecycle</h2><div class=steps>{cards}</div>{stats}<h2>Where data comes from</h2><div class=card>{legend}</div>"
            "<div class=card><b>Read this first.</b> Every visitor is a synthetic Playwright browser on a fictional site. "
            "Before/after results hold for the modelled behaviour only, not for real people. Agent outputs were written in "
            "Claude Code sessions, stored, then validated and replayed by the orchestrator; nothing calls a model at run time. "
            f"Every recommendation stays proposed until a person decides here.{' Workflow result ' + e(flow_sha[:12]) + '.' if flow_sha else ''}</div>")  # fmt: skip


def page_inventory() -> str:
    data = _json(DEMO_DIR / "inventory" / "inventory.json")
    if not data:
        return empty("Run python -m backend.demo_v2.catalogue.")
    rows = [(i["id"], i["page"], i["interaction"], i["expected"], ", ".join(i["failure_modes"]), i["events"], i["devices"],
             i["testable"], f"<code>{e(i['source'])}</code>") for i in data["items"]]  # fmt: skip
    rows = [tuple(e(str(v)) for v in r[:-1]) + (r[-1],) for r in rows]
    return (badge("source") + f"<p>{len(rows)} interactive elements and behaviours, each traced to a source file.</p>"
            + table(["ID", "Page", "Interaction", "Expected", "Failure modes", "Events", "Devices / input", "Testable", "Source"], rows, raw=True))


def page_coverage() -> str:
    data = _json(DEMO_DIR / "catalogue" / "catalogue.json")
    if not data:
        return empty("Run python -m backend.demo_v2.catalogue.")
    by = data["summary"]["by_status"]
    stats = "".join(f'<div class="stat"><b>{n}</b>{e(s.replace("_", " "))}</div>' for s, n in sorted(by.items()))
    rows = [(c["category"], c["class"], c["status"], ", ".join(c.get("scenarios", [])) or "—", c["detection"], c.get("note", ""))
            for c in data["classes"]]  # fmt: skip
    return (badge("source") + badge("synthetic") + f"<p>{data['summary']['catalogue_classes']} classes of negative interaction, assessed "
            "against the inventory. Only 'executed' classes were implemented and run; the others are reported, not counted.</p>"
            f'<div class="grid">{stats}</div>' + table(["Category", "Class", "Status", "Scenarios", "Detection", "Note"], rows))  # fmt: skip


def _run_table(report: dict[str, Any]) -> str:
    rows = []
    for code in [*PROBLEMS, *LOOKALIKES, "B"]:
        units = [u for u in report["units"] if u["scenario"] == code]
        done = sum(u["status"] == "completed" for u in units)
        goals = sum(bool(u["seen"].get("goal")) for u in units if u["role"] == "problem")
        left = sum(u["end_reason"] == "left" for u in units)
        name = PROBLEMS.get(code, LOOKALIKES.get(code, {"name": "Baseline visits"}))["name"]
        rows.append((code, name, len(units), done, left, goals if code in PROBLEMS else "—"))
    return table(["Scenario", "Name", "Visits", "Completed", "Left early", "Goal reached (problem visits)"], rows)


def page_simulation() -> str:
    plan = _json(PLAN_FILE)
    body = badge("hidden") + "<p>The test plan below is hidden data. The agents saw only the evidence pack.</p>"
    if plan:
        rows = [(k, v["name"], v["page"], ", ".join(v["rules"]), v["stressor"], v["defect"],
                 review.IMPROVEMENTS.get(v["improvement"] or "", {}).get("code", "none")) for k, v in plan["problems"].items()]  # fmt: skip
        body += "<h2>Planted problems (P) and look-alikes (L)</h2>" + table(
            ["ID", "Problem", "Page", "Expected rules", "Cause applied by the test", "Release 1.0 defect", "Candidate fix"], rows)
        body += table(["ID", "Look-alike", "Expected"], [(k, v["name"], v["expect"]) for k, v in plan["lookalikes"].items()])
        body += f"<p class=muted>Plan {e(plan['plan_version'])}, {len(plan['units'])} visits, plan hash {e(plan['plan_sha256'][:16])}.</p>"
    for label, report in runs().items():
        status = '<span class="ok">all checks passed</span>' if report["ok"] else '<span class="bad">has failures</span>'
        body += (f"<h2>{e(label)}: {e(report['run_id'])}</h2>{badge('synthetic')}<p>Release {e(report['release'])}, improvements: "
                 f"{e(', '.join(report['improvements']) or 'none')}. {report['sessions_completed']} of {report['sessions_total']} visits completed; "
                 f"database check: {status}.</p>{_run_table(report)}")  # fmt: skip
    return body


def page_evidence() -> str:
    report = runs().get("release-1.0")
    pack = pack_for(report["run_id"]) if report else None
    if not pack:
        return empty("No release 1.0 evidence pack yet.")
    q = pack["quality"]
    view = next(v for v in pack["views"] if v["view"] == "all_observed")
    rows = [(f'<code>{e(c["cluster_id"])}</code>', c["session_count"], c["hit_count"], c["not_assessable_count"],
             e(", ".join(f"{k} ({n})" for k, n in c["element_ids"].items()) or "—"),
             e(", ".join(f"{k} {n}" for k, n in c["sessions_by_severity"].items())),
             " ".join(f'<a href="/session/{e(s)}">{e(s[4:10])}</a>' for s in sorted({h["session_id"] for h in c["hits"]})[:8]))
            for c in view["clusters"]]  # fmt: skip
    metrics = [(m["metric_id"], m["definition"], m["count"] if m["value"] is None else m["value"], "yes" if m["lower_bound"] else "")
               for m in view["metrics"]]  # fmt: skip
    return (badge("synthetic") + badge("code") + f"<p>Run {e(pack['run']['run_id'])}: {pack['run']['stored_sessions']} sessions, "
            f"{pack['run']['events']} events; quality {q['valid']} valid, {q['incomplete']} incomplete, {q['invalid']} invalid. "
            f"Pack {e(pack['pack_sha256'][:16])}. Clusters group rule hits by page and rule (component is always 'unknown').</p>"
            "<h2>Signal clusters (all observed sessions)</h2>"
            + table(["Cluster", "Sessions", "Hits", "Not assessable", "Elements clicked", "Severity", "Sessions (open timeline)"], rows, raw=True)
            + "<h2>Metrics</h2>" + table(["Metric", "Definition", "Value", "Lower bound"], metrics))  # fmt: skip


def page_session(session_id: str) -> str:
    for report in runs().values():
        pack = pack_for(report["run_id"])
        if not pack:
            continue
        events = [ev for ev in pack["evidence"] if ev["session_id"] == session_id]
        if events:
            rows = [(ev["seq"], f'{ev["mono_ms"] / 1000:.1f} s', ev["type"], ev["page_id"], ev["element_id"] or "",
                     json.dumps(ev["properties"])) for ev in sorted(events, key=lambda x: x["seq"])]  # fmt: skip
            return (badge("synthetic") + f"<p>Run {e(report['run_id'])} ({e(report['label'])}). Events in the pack for this session.</p>"
                    + table(["Seq", "Time", "Event", "Page", "Element", "Properties"], rows))  # fmt: skip
    return empty("No events for this session in any V2 pack.")


def _issue_cards(flow: dict[str, Any]) -> str:
    out = []
    for result in flow["issues"]:
        issue = result["issue"]
        journeys = "".join(
            f'<li><b>{e(j["journey"]["inferred_goal"])}</b> ({e(j["journey"]["sample"])}, outcome {e(j["journey"]["visible_outcome"])}, '
            f'recovered: {e(str(j["journey"]["recovered"]))}) - <a href="/session/{e(j["journey"]["session_id"])}">timeline</a><br>'
            + " &rarr; ".join(e(s["label"]) for s in j["journey"]["steps"]) + "</li>" for j in result["journeys"])  # fmt: skip
        hyps = "".join(
            f'<li><b>{e(h["hypothesis_id"])}</b> [{e(h["hypothesis"]["status"])}, confidence {e(h["hypothesis"]["confidence"])}, '
            f'{e(h["hypothesis"]["cause_category"])}]: {e(h["hypothesis"]["statement"])}<br><span class=muted>Supporting '
            f'{len(h["hypothesis"]["supporting_evidence"])}, opposing {len(h["hypothesis"]["opposing_evidence"])}. Would disprove: '
            f'{e(h["hypothesis"]["would_disprove"])}. Missing: {e("; ".join(h["hypothesis"]["missing_evidence"]) or "none")}</span></li>'
            for h in result["hypotheses"])  # fmt: skip
        recs = "".join(f'<li><b>{e(r["recommendation"]["title"])}</b>: {e(r["recommendation"]["change"])}</li>' for r in result["recommendations"])
        harmless = "".join(f"<li>{e(x)}</li>" for x in issue["harmless_explanations"]) or "<li>none listed</li>"
        gaps = "; ".join(e(g.get("reason", str(g)) if isinstance(g, dict) else str(g)) for g in result.get("gaps", [])) or "none"
        out.append(f'<div class="card" id="{e(issue["issue_id"])}"><h2>{e(issue["issue_id"])}: {e(issue["title"])}</h2>{badge("agent")}'
                   f'<div class=kv><span>Page</span><span>{e(issue["page_id"])}</span><span>Clusters</span><span>{e(", ".join(issue["cluster_ids"]))}</span>'
                   f'<span>Severity (code)</span><span>{e(issue["severity"])} ({e(issue["severity_status"])})</span><span>Status</span><span>{e(result["status"])}</span>'
                   f'<span>Why flagged</span><span>{e(issue["why_flagged"])}</span><span>Gaps</span><span>{gaps}</span></div>'
                   f"<h3>Harmless explanations considered</h3><ul>{harmless}</ul><h3>Journeys (agent 2)</h3><ul>{journeys or '<li>none</li>'}</ul>"
                   f"<h3>Root-cause hypotheses (agent 3)</h3><ul>{hyps or '<li>none</li>'}</ul><h3>Recommendations (agent 4)</h3><ul>{recs or '<li>none</li>'}</ul></div>")  # fmt: skip
    return "".join(out)


AGENTS_MISSING = ("No genuine agent output has been stored and replayed for the release 1.0 pack yet. "
                  "See demo/v2/agents/README.md for the exact sessions still to run. No fixture is shown in its place.")  # fmt: skip


def page_issues() -> str:
    flow, sha = workflow()
    if not flow:
        return empty(AGENTS_MISSING)
    dismissed = table(["Cluster", "Reason"], [(d["cluster_id"], d["reason"]) for d in flow["dismissed"]]) if flow["dismissed"] else "<p>None.</p>"
    return (f"<p>Workflow status <b>{e(flow['status'])}</b>, {len(flow['issues'])} issues, {len(flow['calls'])} agent calls "
            f"({sum(1 for f in flow['failures'])} rejected then corrected or failed). Result hash {e(sha[:16] if sha else '')}.</p>"
            + _issue_cards(flow) + f"<h2>Clusters dismissed by the detection agent</h2>{badge('agent')}{dismissed}")  # fmt: skip


def _ranked() -> tuple[list[review.Ranked], dict[str, Any] | None, str | None]:
    flow, sha = workflow()
    report = runs().get("release-1.0")
    pack = pack_for(report["run_id"]) if report else None
    if not flow or not pack:
        return [], flow, sha
    return review.rank(flow, pack), flow, sha


def _recommendation(flow: dict[str, Any], rec_id: str) -> dict[str, Any] | None:
    for result in flow["issues"]:
        for proposed in result["recommendations"]:
            if proposed["recommendation_id"] == rec_id:
                return proposed["recommendation"]
    return None


# A display hint only: which prepared change addresses the same kind of cause as the hypothesis a
# recommendation depends on (the agent's own cause category). Nothing is preselected or approved.
CAUSE_TO_CHANGE = {("screen_obstruction", "home"): "notice_in_flow", ("search_matching", "home"): "name_search",
                   ("state_retention", "financials"): "keep_selection", ("performance", "financials"): "loading_feedback"}  # fmt: skip


def _hypothesis(flow: dict[str, Any], hyp_id: str) -> dict[str, Any] | None:
    for result in flow["issues"]:
        for h in result["hypotheses"]:
            if h["hypothesis_id"] == hyp_id:
                return h["hypothesis"]
    return None


def _evidence_list(ids: list[str], events: dict[str, dict[str, Any]], limit: int = 12) -> str:
    if not ids:
        return '<span class=muted>none cited</span>'
    items = []
    for evidence_id in ids[:limit]:
        ev = events.get(evidence_id)
        session = evidence_id.split(":")[1] if evidence_id.count(":") == 2 else ""
        what = f'{e(ev["type"])} on {e(ev["page_id"])}{" / " + e(ev["element_id"]) if ev.get("element_id") else ""}' if ev else "not in the pack"
        items.append(f'<li><a href="/session/{e(session)}"><code>{e(evidence_id)}</code></a> {what}</li>')
    more = f"<li class=muted>and {len(ids) - limit} more</li>" if len(ids) > limit else ""
    return f"<ul>{''.join(items)}{more}</ul>"


def page_recommendations() -> str:
    ranked, flow, sha = _ranked()
    if not flow:
        return empty(AGENTS_MISSING)
    latest = review.latest_decisions(decisions()[0])
    pack = pack_for(flow.get("run_id"))
    events = {f'EV:{ev["session_id"]}:{ev["seq"]:06d}': ev for ev in (pack or {}).get("evidence", [])}
    options = '<option value="" selected>Prepared change (choose one to approve)</option>'
    options += "".join(f'<option value="{k}">{e(v["code"])}: {e(v["title"])}</option>' for k, v in review.IMPROVEMENTS.items())
    options += f'<option value="{review.NOT_IN_DEMO}">Approve, but no prepared change in this demo</option>'
    cards = []
    for n, r in enumerate(ranked, start=1):
        rec = _recommendation(flow, r.recommendation_id) or {}
        decided = latest.get(r.recommendation_id)
        state = (f'{badge("human")} <b>{e(decided["decision"])}</b>{" &rarr; " + e(decided["improvement"]) if decided["improvement"] else ""} '
                 f'<span class=muted>({e(decided["at"])}; "{e(decided["note"])}")</span>') if decided else '<span class=muted>Not reviewed yet: proposed only.</span>'  # fmt: skip
        risks = "".join(f"<li>{e(x)}</li>" for x in rec.get("risks", []))
        hyp = _hypothesis(flow, rec.get("depends_on_hypothesis", "")) or {}
        page = next((x["issue"]["page_id"] for x in flow["issues"] if x["issue"]["issue_id"] == r.issue_id), "")
        hint = CAUSE_TO_CHANGE.get((hyp.get("cause_category", ""), page))
        hint_text = (f'{e(review.IMPROVEMENTS[hint]["code"])}: {e(review.IMPROVEMENTS[hint]["title"])} '
                     '<span class=muted>(display hint from the hypothesis cause category and page; not preselected; your choice)</span>'
                     if hint else '<span class=muted>No prepared change addresses this cause on this page; approve with "no prepared change" if you agree.</span>')  # fmt: skip
        missing = "".join(f"<li>{e(x)}</li>" for x in hyp.get("missing_evidence", []))
        hyp_html = (f'<h3>Hypothesis {e(rec.get("depends_on_hypothesis", ""))} {badge("agent")}</h3><div class=kv>'
                    f'<span>Statement</span><span>{e(hyp.get("statement", ""))}</span>'
                    f'<span>Status</span><span><b>{e(hyp.get("status", ""))}</b> <span class=muted>(never verified; supported means the cited evidence supports it)</span></span>'
                    f'<span>Confidence</span><span><b>{e(hyp.get("confidence", ""))}</b></span>'
                    f'<span>Cause category</span><span>{e(hyp.get("cause_category", ""))}</span>'
                    f'<span>Supporting evidence</span><span>{_evidence_list(hyp.get("supporting_evidence", []), events)}</span>'
                    f'<span>Opposing evidence</span><span>{_evidence_list(hyp.get("opposing_evidence", []), events)}</span>'
                    f'<span>Would disprove it</span><span>{e(hyp.get("would_disprove", ""))}</span>'
                    f'<span>Missing evidence</span><span><ul>{missing}</ul></span></div>'
                    f'<p><b>Prepared change for this cause:</b> {hint_text}</p>')  # fmt: skip
        cards.append(
            f'<div class="card" id="{e(r.recommendation_id)}"><h2>#{n} {e(r.title)}</h2>{badge("agent")}{badge("code")}'
            f'<div class=kv><span>Issue</span><span><a href="/issues#{e(r.issue_id)}">{e(r.issue_id)}</a></span>'
            f'<span>Problem</span><span>{e(rec.get("problem", ""))}</span><span>Change</span><span>{e(rec.get("change", ""))}</span>'
            f'<span>Depends on</span><span>{e(rec.get("depends_on_hypothesis", ""))} ({e(r.evidence)})</span>'
            f'<span>Success measure</span><span>{e(rec.get("success_measure", ""))}</span><span>Test plan</span><span>{e(rec.get("test_plan", ""))}</span>'
            f'<span>Priority score</span><span><b>{r.score:.3f}</b> = reach {r.reach} ({r.sessions} sessions) x severity {e(r.severity)} '
            f'x evidence {e(r.evidence)} x impact {r.impact} / effort {r.effort} <span class=muted>(impact and effort: uncalibrated agent judgement)</span></span></div>'
            f"<h3>Risks</h3><ul>{risks}</ul>{hyp_html}<p>{state}</p>"
            f'<form class="decide" method="post" action="/decide"><input type="hidden" name="workflow_sha256" value="{e(sha or "")}">'
            f'<input type="hidden" name="recommendation_id" value="{e(r.recommendation_id)}">'
            f'<select name="decision" aria-label="Decision"><option value="approve">Approve</option><option value="reject">Reject</option>'
            f'<option value="needs_evidence">Needs more evidence</option></select>'
            f'<select name="improvement" aria-label="Change to switch on if approved">{options}</select>'
            f'<input name="note" maxlength="500" placeholder="Reason (required)" required aria-label="Reason">'
            f"<button>Record decision</button></form></div>")  # fmt: skip
    return (f"<p>Ranked by a transparent, code-computed score. Approving links the recommendation to one prepared change; only "
            f"approved changes are switched on in the release 1.1 run.</p>{''.join(cards)}")  # fmt: skip


def page_roadmap() -> str:
    ranked, flow, _ = _ranked()
    if not flow:
        return empty(AGENTS_MISSING)
    top = ranked[0].score if ranked else 1
    tiers: dict[str, list[review.Ranked]] = {"Critical": [], "High": [], "Medium": [], "Lower": []}
    for r in ranked:
        share = r.score / top if top else 0
        tier = "Critical" if share >= 0.75 and r.severity == "high" else "High" if share >= 0.5 else "Medium" if share >= 0.2 else "Lower"
        tiers[tier].append(r)
    out = badge("agent") + badge("code") + "<p>Tiers come from each recommendation's share of the top score (critical also needs high severity).</p>"
    for tier, items in tiers.items():
        out += f"<h2>{tier}</h2>" + (table(["Recommendation", "Issue", "Score", "Reach", "Severity", "Evidence", "Impact / effort"],
                                           [(r.title, r.issue_id, f"{r.score:.3f}", r.reach, r.severity, r.evidence, f"{r.impact} / {r.effort}") for r in items])
                                     if items else "<p class=muted>None.</p>")  # fmt: skip
    gaps = [(res["issue"]["issue_id"], g.get("reason", str(g)) if isinstance(g, dict) else str(g)) for res in flow["issues"] for g in res.get("gaps", [])]
    out += "<h2>Evidence gaps and further investigation</h2>" + (table(["Issue", "Gap"], gaps) if gaps else "<p class=muted>None reported.</p>")
    return out


def page_review() -> str:
    log, error = decisions()
    if error:
        return f'<div class="card bad">The decision log failed its integrity check: {e(error)}. No decision from it is used.</div>'
    if not log:
        return empty("No decisions recorded yet.")
    rows = [(x["seq"], x["at"], x["recommendation_id"], x["decision"], x["improvement"] or "", x["note"], x["line_sha256"][:12],
             x["workflow_sha256"][:12]) for x in log]  # fmt: skip
    return (badge("human") + f"<p>{len(log)} decisions; hash chain intact. Append-only: the newest decision for a recommendation counts.</p>"
            + table(["#", "When (UTC)", "Recommendation", "Decision", "Change", "Reason", "Line hash", "Workflow"], rows))  # fmt: skip


def page_improvements() -> str:
    approved = set(review.approved_improvements())
    after = runs().get("release-1.1")
    rows = [(v["code"], v["title"], v["change"], "approved" if k in approved else "not approved",
             "on" if after and k in after["improvements"] else "off") for k, v in review.IMPROVEMENTS.items()]  # fmt: skip
    return (badge("human") + "<p>Candidate changes prepared in the site code (behind the automation-only switch). Each stays off "
            "unless a person approves a recommendation and links it. Ordinary visitors always get release 1.0 until then.</p>"
            + table(["Code", "Change", "What it does", "Review", "In the release 1.1 run"], rows))  # fmt: skip


def page_comparison() -> str:
    data = _json(DEMO_DIR / "comparison" / "comparison.json")
    if not data:
        return empty("No before/after comparison yet: it needs approved changes and a release 1.1 run.")
    rows = [(r["problem"], r["improvement"] or "none", r["rule"], f'{r["problem_before"]} -> {r["problem_after"]}',
             f'{r["normal_before"]} -> {r["normal_after"]}', f'{r["goal_before"]} -> {r["goal_after"]}', r["pairs"], r["verdict"], r["why"])
            for r in data["rows"]]  # fmt: skip
    regressions = table(["Visit", "Rules new in release 1.1"], [(k, ", ".join(v)) for k, v in data["regressions"].items()]) if data["regressions"] else "<p>None.</p>"
    return (badge("synthetic") + badge("evaluation") + f"<p>{e(data['note'])}</p>"
            + table(["Problem", "Change", "Rule", "Problem visits with rule", "Normal visits with rule", "Goal reached (problem visits)",
                     "Valid pairs", "Verdict", "Why"], rows) + "<h2>Regressions</h2>" + regressions)  # fmt: skip


def page_evaluation() -> str:
    out = badge("evaluation") + badge("hidden") + "<p>Scored offline against the hidden plan after the agent outputs were stored.</p>"
    found = False
    for label in ("release-1.0", "release-1.1"):
        path = DEMO_DIR / "evaluation" / f"{label}-score.md"
        if path.exists():
            found = True
            out += f"<div class=card><pre style='white-space:pre-wrap'>{e(path.read_text(encoding='utf-8'))}</pre></div>"
    limits = DEMO_DIR / "submission" / "limitations.md"
    if limits.exists():
        out += f"<h2>Limitations</h2><div class=card><pre style='white-space:pre-wrap'>{e(limits.read_text(encoding='utf-8'))}</pre></div>"
    return out if found else out + empty("No evaluation yet.")


PAGES: dict[str, tuple[str, Callable[[], str]]] = {
    "/": ("Overview", page_overview), "/inventory": ("Website inventory", page_inventory),
    "/coverage": ("Negative-interaction coverage", page_coverage), "/simulation": ("Simulation", page_simulation),
    "/evidence": ("Evidence", page_evidence), "/issues": ("Issues, journeys and root causes", page_issues),
    "/recommendations": ("Recommendations and review", page_recommendations), "/roadmap": ("Priority roadmap", page_roadmap),
    "/review": ("Review log", page_review), "/improvements": ("Approved improvements", page_improvements),
    "/comparison": ("Before / after", page_comparison), "/evaluation": ("Evaluation and limitations", page_evaluation),
}  # fmt: skip


class Handler(BaseHTTPRequestHandler):
    server_version = "ExperienceIQ"
    sys_version = ""

    def _send(self, status: int, body: str, location: str | None = None) -> None:
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'")
        self.send_header("X-Content-Type-Options", "nosniff")
        if location:
            self.send_header("Location", location)
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_args: Any) -> None:  # no request log: notes could hold text
        return

    def _local(self) -> bool:
        own = f"{HOST}:{self.server.server_address[1]}"  # type: ignore[attr-defined]
        origin = self.headers.get("Origin")
        return self.headers.get("Host") == own and origin in (None, f"http://{own}")

    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path.startswith("/session/"):
            self._send(200, frame(path, "Session timeline", page_session(path.removeprefix("/session/"))))
        elif path in PAGES:
            title, render = PAGES[path]
            self._send(200, frame(path, title, render()))
        else:
            self._send(404, frame(path, "Not found", empty("No such page.")))

    def do_POST(self) -> None:  # noqa: N802
        if urlparse(self.path).path != "/decide" or not self._local():
            self._send(403, frame("", "Refused", empty("Decisions are accepted only from this dashboard's own page.")))
            return
        size = int(self.headers.get("Content-Length", "0"))
        form = {k: v[0] for k, v in parse_qs(self.rfile.read(min(size, 10_000)).decode()).items()}
        flow, sha = workflow()
        rec_id = form.get("recommendation_id", "")
        rec = _recommendation(flow, rec_id) if flow else None
        try:
            if not flow or form.get("workflow_sha256") != sha or rec is None:
                raise review.LogError("the recommendation changed since this page was shown; reload and try again")
            if not form.get("note", "").strip():
                raise review.LogError("a reason is required")
            decision = form.get("decision", "")
            improvement = form.get("improvement") if decision == "approve" else None
            review.append_decision(workflow_sha256=sha, recommendation_id=rec_id, recommendation=rec, decision=decision,
                                   improvement=improvement, note=form.get("note", ""))  # fmt: skip
        except review.LogError as error:
            self._send(400, frame("", "Decision not recorded", empty(str(error))))
            return
        self._send(303, "", location=f"/recommendations#{rec_id}")


def serve(port: int = PORT) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((HOST, port), Handler)


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m backend.demo_v2.dashboard")
    parser.add_argument("--port", type=int, default=PORT)
    options = parser.parse_args(arguments)
    server = serve(options.port)
    print(f"ExperienceIQ review dashboard: http://{HOST}:{options.port}/  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
