"""Before/after comparison of two runs of the same plan (release 1.0 against release 1.1).

Hidden data (it reads both run reports). Visits are paired across the runs by plan unit, so each
problem visit is compared with itself: same scenario, device, persona and seed. A pair counts only
if both runs completed it and the pack rates its session valid.

A signal that stops firing is not enough to call a change an improvement. Each verdict also needs
the cause to have been applied again in the after run, the matched normal visits not to get worse,
and the goal-reached count of the problem visits not to fall. Thresholds are fixed before the run:

- not_reproduced: fewer than half the problem visits showed the signal before;
- insufficient: fewer than 4 valid pairs;
- improved: after <= half of before, normal visits not worse (one visit of slack), cause present,
  goal reached not lower;
- worse: more problem visits, or more normal visits, with the signal after;
- persisted: anything else (expected for problems with no approved change).

Everything holds only for the modelled synthetic visitors, never for real people.
"""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from backend.demo_v2.plan import DEMO_DIR, PROBLEMS, load_plan
from backend.demo_v2.score import hits_by_session

COMPARISON_DIR = DEMO_DIR / "comparison"
MIN_PAIRS = 4


def _rules(report: dict[str, Any], pack: dict[str, Any]) -> dict[str, set[str]]:
    hits = hits_by_session(pack)
    return {u["unit_id"]: {h["rule_id"] for h in hits.get(u["session_id"], []) if h["status"] == "hit"} for u in report["units"]}


def _valid(report: dict[str, Any], pack: dict[str, Any]) -> set[str]:
    quality = {s["session_id"]: s["quality"] for s in pack["quality"]["sessions"]}
    return {u["unit_id"] for u in report["units"] if u["status"] == "completed" and quality.get(u["session_id"]) == "valid"}


def cause_applied(code: str, unit: dict[str, Any]) -> bool:
    """Was the planted cause really applied in this problem visit? Read from what the runner saw."""
    seen = unit["seen"]
    if code == "P1":
        return seen.get("stressor_requests_held", 0) > 0
    if code == "P2":
        return "first_click_worked" in seen
    if code == "P3":
        return "choices_kept" in seen  # the visit went to Support and came back
    if code == "P4":
        return bool(seen.get("searches"))
    if code == "P5":
        return "taps_on_button" in seen
    if code == "P6":
        return seen.get("export_failures_served", 0) == 2
    return False


def compare(before: tuple[dict[str, Any], dict[str, Any]], after: tuple[dict[str, Any], dict[str, Any]]) -> dict[str, Any]:
    (rb, pb), (ra, pa) = before, after
    if rb["plan_sha256"] != ra["plan_sha256"]:
        raise ValueError("the two runs used different plans")
    if rb["release"] != "1.0" or ra["release"] != "1.1":
        raise ValueError("compare release 1.0 (before) with release 1.1 (after)")
    rules_b, rules_a = _rules(rb, pb), _rules(ra, pa)
    valid = _valid(rb, pb) & _valid(ra, pa)
    units_a = {u["unit_id"]: u for u in ra["units"]}
    units_b = {u["unit_id"]: u for u in rb["units"]}
    rows = []
    for code, about in PROBLEMS.items():
        improvement = about["improvement"]
        active = improvement in ra["improvements"]
        pairs = sorted({u["pair_id"] for u in rb["units"] if u["scenario"] == code and u["pair_id"]})
        good = [p for p in pairs if f"{p}-problem" in valid and f"{p}-normal" in valid]
        for rule in about["rules"]:
            fb = sum(rule in rules_b[f"{p}-problem"] for p in good)
            fa = sum(rule in rules_a[f"{p}-problem"] for p in good)
            cb = sum(rule in rules_b[f"{p}-normal"] for p in good)
            ca = sum(rule in rules_a[f"{p}-normal"] for p in good)
            gb = sum(bool(units_b[f"{p}-problem"]["seen"].get("goal")) for p in good)
            ga = sum(bool(units_a[f"{p}-problem"]["seen"].get("goal")) for p in good)
            applied = all(cause_applied(code, units_a[f"{p}-problem"]) for p in good)
            n = len(good)
            if n < MIN_PAIRS:
                verdict, why = "insufficient", f"only {n} valid pairs (need {MIN_PAIRS})"
            elif fb < n / 2:
                verdict, why = "not_reproduced", f"the signal showed in only {fb} of {n} problem visits before"
            elif fa > fb or ca > cb + 1:
                verdict, why = "worse", "more visits show the signal after the change"
            elif fa * 2 <= fb and ca <= cb + 1 and applied and ga >= gb:
                verdict, why = "improved", "signal at most half as often, normal visits not worse, cause applied, goal not lower"
            else:
                reasons = []
                if fa * 2 > fb:
                    reasons.append("the signal fell by less than half")
                if not applied:
                    reasons.append("the cause was not applied in every after visit")
                if ga < gb:
                    reasons.append("fewer problem visits reached the goal")
                verdict, why = "persisted", "; ".join(reasons) or "no change switched on"
            rows.append({"problem": f"{code} {about['name']}", "code": code, "improvement": improvement if active else None,
                         "rule": rule, "pairs": n, "problem_before": f"{fb}/{n}", "problem_after": f"{fa}/{n}",
                         "normal_before": f"{cb}/{n}", "normal_after": f"{ca}/{n}", "goal_before": f"{gb}/{n}",
                         "goal_after": f"{ga}/{n}", "cause_applied_after": applied, "verdict": verdict, "why": why})  # fmt: skip
    regressions = {}
    for unit in ra["units"]:
        if unit["role"] == "problem" or unit["unit_id"] not in valid:
            continue
        new = sorted(rules_a[unit["unit_id"]] - rules_b[unit["unit_id"]])
        if new:
            regressions[unit["unit_id"]] = new
    quality = {name: {k: p["quality"][k] for k in ("valid", "incomplete", "invalid", "no_events")} for name, p in (("before", pb), ("after", pa))}
    return {
        "about": "Before/after comparison. Hidden data: never given to agents.",
        "note": "Same plan, units and seeds in both runs. Results hold only for the modelled synthetic visitors, not real people.",
        "before": {"run_id": rb["run_id"], "label": rb["label"], "pack_sha256": pb["pack_sha256"]},
        "after": {"run_id": ra["run_id"], "label": ra["label"], "pack_sha256": pa["pack_sha256"], "improvements": ra["improvements"]},
        "plan_sha256": rb["plan_sha256"],
        "valid_units_in_both": len(valid),
        "rows": rows,
        "regressions": regressions,
        "data_quality": quality,
        "end_reasons": {name: {k: sum(u["end_reason"] == k for u in r["units"]) for k in ("completed", "left")}
                        for name, r in (("before", rb), ("after", ra))},  # fmt: skip
    }


def markdown(result: dict[str, Any]) -> str:
    lines = [f"# Before / after: {result['before']['label']} vs {result['after']['label']}", "",
             result["note"], "", f"Changes switched on after review: {', '.join(result['after']['improvements']) or 'none'}.", "",
             "| Problem | Change | Rule | Problem visits with rule (before -> after) | Normal visits with rule | Goal reached (problem) | Pairs | Verdict | Why |",
             "|---|---|---|---|---|---|---|---|---|"]  # fmt: skip
    for r in result["rows"]:
        lines.append(f"| {r['problem']} | {r['improvement'] or 'none'} | {r['rule']} | {r['problem_before']} -> {r['problem_after']} | "
                     f"{r['normal_before']} -> {r['normal_after']} | {r['goal_before']} -> {r['goal_after']} | {r['pairs']} | "
                     f"**{r['verdict']}** | {r['why']} |")  # fmt: skip
    lines += ["", "## Regressions (normal, look-alike and baseline visits)", ""]
    lines += [f"- {k}: new {', '.join(v)}" for k, v in result["regressions"].items()] or ["None: no rule fired after the change where it had not fired before."]
    q = result["data_quality"]
    lines += ["", f"Data quality before {q['before']}, after {q['after']}. End reasons {result['end_reasons']}."]
    return "\n".join(lines) + "\n"


def _latest(label: str) -> tuple[dict[str, Any], dict[str, Any]]:
    reports = sorted((DEMO_DIR / "simulation" / "runs").glob(f"{label}-RUN-*.json"))
    if not reports:
        raise FileNotFoundError(f"no run report for {label}")
    report = json.loads(reports[-1].read_text(encoding="utf-8"))
    packs = sorted((DEMO_DIR / "evidence").glob(f"{report['run_id']}-*.json"))
    if not packs:
        raise FileNotFoundError(f"no pack for {report['run_id']}")
    return report, json.loads(packs[-1].read_text(encoding="utf-8"))


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m backend.demo_v2.compare")
    parser.add_argument("--before", default="release-1.0")
    parser.add_argument("--after", default="release-1.1")
    parser.add_argument("--name", default="comparison", help="output file name (without extension)")
    options = parser.parse_args(arguments)
    load_plan()
    result = compare(_latest(options.before), _latest(options.after))
    COMPARISON_DIR.mkdir(parents=True, exist_ok=True)
    (COMPARISON_DIR / f"{options.name}.json").write_bytes((json.dumps(result, indent=2) + "\n").encode())
    (COMPARISON_DIR / f"{options.name}.md").write_bytes(markdown(result).encode())
    print(markdown(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
