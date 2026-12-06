"""Before/after interaction measures for the four approved changes, read from the two evidence packs.

    python -m backend.demo_v2.outcomes

Hidden data (it reads both run reports to know which visit is which). Each measure is counted over
the same plan units in both runs (same scenario, device, persona and seed). Counts are reported with
their sample sizes; with four problem visits per scenario no rate or significance is claimed.
Writes demo/v2/final/before_after_measures.{json,md}.
"""

import json
import sys
from collections.abc import Callable
from typing import Any

from backend.demo_v2.compare import COMPARISON_DIR, _latest
from backend.demo_v2.plan import DEMO_DIR, load_plan

OUT = DEMO_DIR / "final"


def _events(pack: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    by: dict[str, list[dict[str, Any]]] = {}
    for e in pack["evidence"]:
        by.setdefault(e["session_id"], []).append(e)
    return {k: sorted(v, key=lambda e: e["seq"]) for k, v in by.items()}


def _of(events: list[dict[str, Any]], kind: str) -> list[dict[str, Any]]:
    return [e for e in events if e["type"] == kind]


MEASURES: list[tuple[str, str, str, Callable[[list[dict[str, Any]], dict[str, Any]], float]]] = [
    ("T4 notice (P5 problem visits)", "P5", "viewport_cover events over the main button",
     lambda ev, u: len([e for e in _of(ev, "viewport_cover") if e["properties"].get("target_id") == "home.cta.financials"])),
    ("T4 notice (P5 problem visits)", "P5", "clicks caught by the notice layer", lambda ev, u: len([e for e in _of(ev, "click") if e["element_id"] == "notice.banner"])),
    ("T4 notice (P5 problem visits)", "P5", "clicks that reached the main button", lambda ev, u: len([e for e in _of(ev, "click") if e["element_id"] == "home.cta.financials"])),
    ("T4 notice (P5 problem visits)", "P5", "visits that reached Financials", lambda ev, u: int(any(e["page_id"] == "financials" for e in ev))),
    ("T3 search (P4 problem visits)", "P4", "searches submitted", lambda ev, u: len(_of(ev, "search_submit"))),
    ("T3 search (P4 problem visits)", "P4", "searches with no result", lambda ev, u: len([e for e in _of(ev, "search_result") if e["properties"].get("result_count") == 0])),
    ("T3 search (P4 problem visits)", "P4", "searches with a result", lambda ev, u: len([e for e in _of(ev, "search_result") if (e["properties"].get("result_count") or 0) > 0])),
    ("T3 search (P4 problem visits)", "P4", "results opened", lambda ev, u: len(_of(ev, "result_open"))),
    ("T2 choices (P3 problem visits)", "P3", "state_loss events", lambda ev, u: len(_of(ev, "state_loss"))),
    ("T2 choices (P3 problem visits)", "P3", "statement or period changes", lambda ev, u: len(_of(ev, "filter_change")) + len(_of(ev, "tab_change"))),
    ("T1 loading (P1 problem visits)", "P1", "statements requests that succeeded (200)",
     lambda ev, u: len([e for e in _of(ev, "request_end") if e["properties"].get("route_id") == "financials.get" and e["properties"].get("status") == 200])),
    ("T1 loading (P1 problem visits)", "P1", "statements requests ended without success",
     lambda ev, u: len([e for e in _of(ev, "request_end") if e["properties"].get("route_id") == "financials.get" and e["properties"].get("status") != 200])),
    ("T1 loading (P1 problem visits)", "P1", "visits that saw the loading notice (runner)", lambda ev, u: int(bool(u["seen"].get("loading_feedback_seen")))),
    ("T1 loading (P1 problem visits)", "P1", "visits that gave up waiting (runner)", lambda ev, u: int("gave_up_waiting_ms" in u["seen"])),
]  # fmt: skip


def measures() -> dict[str, Any]:
    load_plan()
    (rb, pb), (ra, pa) = _latest("release-1.0"), _latest("release-1.1")
    if rb["plan_sha256"] != ra["plan_sha256"]:
        raise ValueError("the runs used different plans")
    eb, ea = _events(pb), _events(pa)
    ub, ua = {u["unit_id"]: u for u in rb["units"]}, {u["unit_id"]: u for u in ra["units"]}
    rows = []
    for group, scenario, name, fn in MEASURES:
        units = sorted(k for k, u in ub.items() if u["scenario"] == scenario and u["role"] == "problem")
        before = sum(fn(eb.get(ub[k]["session_id"], []), ub[k]) for k in units)
        after = sum(fn(ea.get(ua[k]["session_id"], []), ua[k]) for k in units)
        change = after - before
        relative = f"{change / before:+.0%}" if before else "n/a"
        rows.append({"group": group, "measure": name, "visits": len(units), "before": before, "after": after, "change": change, "relative": relative})
    goal = {}
    for role in ("problem", "normal", "lookalike", "baseline"):
        units = sorted(k for k, u in ub.items() if u["role"] == role)
        goal[role] = {"visits": len(units), "before": sum(bool(ub[k]["seen"].get("goal")) for k in units),
                      "after": sum(bool(ua[k]["seen"].get("goal")) for k in units),
                      "completed_before": sum(ub[k]["end_reason"] == "completed" for k in units),
                      "completed_after": sum(ua[k]["end_reason"] == "completed" for k in units)}  # fmt: skip
    per_scenario = {}
    for code in ("P1", "P2", "P3", "P4", "P5", "P6"):
        units = sorted(k for k, u in ub.items() if u["scenario"] == code and u["role"] == "problem")
        per_scenario[code] = {"visits": len(units), "goal_before": sum(bool(ub[k]["seen"].get("goal")) for k in units),
                              "goal_after": sum(bool(ua[k]["seen"].get("goal")) for k in units)}  # fmt: skip
    comparison = json.loads((COMPARISON_DIR / "comparison.json").read_text(encoding="utf-8"))
    return {"about": "Counts over the same plan units in both runs; synthetic visitors only; no significance claimed.",
            "before": {"run_id": rb["run_id"], "pack_sha256": pb["pack_sha256"], "events": len(pb["evidence"])},
            "after": {"run_id": ra["run_id"], "pack_sha256": pa["pack_sha256"], "events": len(pa["evidence"]), "improvements": ra["improvements"]},
            "rows": rows, "goal_by_role": goal, "goal_by_problem": per_scenario,
            "regressions": comparison["regressions"], "verdicts": [{k: r[k] for k in ("code", "rule", "improvement", "problem_before", "problem_after", "normal_before", "normal_after", "goal_before", "goal_after", "verdict")} for r in comparison["rows"]]}  # fmt: skip


def markdown(m: dict[str, Any]) -> str:
    out = ["# Before/after interaction measures (release 1.0 vs release 1.1)", "", m["about"], "",
           f"Before `{m['before']['run_id']}` ({m['before']['events']} events in the pack); after `{m['after']['run_id']}` "
           f"({m['after']['events']} events); changes on after review: {', '.join(m['after']['improvements'])}.", "",
           "| Change | Measure | Visits | Before | After | Change | Relative |", "|---|---|---|---|---|---|---|"]  # fmt: skip
    out += [f"| {r['group']} | {r['measure']} | {r['visits']} | {r['before']} | {r['after']} | {r['change']:+d} | {r['relative']} |" for r in m["rows"]]
    out += ["", "## Goal reached and visits completed, by role", "", "| Role | Visits | Goal before | Goal after | Completed before | Completed after |", "|---|---|---|---|---|---|"]
    out += [f"| {k} | {v['visits']} | {v['before']} | {v['after']} | {v['completed_before']} | {v['completed_after']} |" for k, v in m["goal_by_role"].items()]
    out += ["", "## Regressions", ""] + ([f"- {k}: new {', '.join(v)}" for k, v in m["regressions"].items()] or ["None."])
    return "\n".join(out) + "\n"


def main() -> int:
    m = measures()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "before_after_measures.json").write_bytes((json.dumps(m, indent=2) + "\n").encode())
    (OUT / "before_after_measures.md").write_bytes(markdown(m).encode())
    print(markdown(m))
    return 0


if __name__ == "__main__":
    sys.exit(main())
