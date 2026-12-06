"""The negative-interaction coverage audit: a five-way matrix built from the catalogue and the plan.

    python -m backend.demo_v2.coverage_audit

Hidden-side (it reads the plan's problem and look-alike definitions). Writes
demo/v2/final/coverage_audit.{md,json}. Every class keeps the catalogue's own status; the five
categories below only regroup them, with two explicit, explained exceptions.
"""

import json
import sys
from collections import Counter
from typing import Any

from backend.demo_v2.catalogue import CATALOGUE, INVENTORY
from backend.demo_v2.plan import DEMO_DIR, LOOKALIKES, PROBLEMS, load_plan

OUT = DEMO_DIR / "final"
CATEGORIES = {
    "implemented_tested": "1. Implemented and tested (executed in the 70-visit simulation)",
    "implemented_not_tested": "2. Implemented in the site but not exercised by the simulation",
    "planned": "3. Planned (designed) but not implemented as a scenario",
    "not_supported": "4. Not supported: the site has no such feature",
    "not_observable": "5. Not observable from the available events",
}
# The site really has these behaviours, but no simulated scenario runs them (catalogue: designed).
IMPLEMENTED_NOT_SIMULATED = {
    "Failed request with error state": "The error state exists (release 1.0 message; release 1.1 retry) and is covered by browser "
                                       "tests, but no simulated visit receives a failed statements request.",
    "Duplicate actions (double download)": "The download button ignores clicks while busy; no simulated visit double-clicks it and "
                                           "no rule detects duplicates.",
}  # fmt: skip


def category(item: dict[str, Any]) -> str:
    if item["class"] in IMPLEMENTED_NOT_SIMULATED:
        return "implemented_not_tested"
    return {"executed": "implemented_tested", "designed": "planned", "not_applicable": "not_supported",
            "untestable": "not_observable", "existing_gap": "not_observable"}[item["status"]]  # fmt: skip


def audit() -> dict[str, Any]:
    plan, units = load_plan()
    rows = [{"category": c["category"], "class": c["class"], "catalogue_status": c["status"], "coverage": category(c),
             "inventory": c.get("inventory") or [], "detection": c["detection"],
             "note": IMPLEMENTED_NOT_SIMULATED.get(c["class"], c.get("note") or "")} for c in CATALOGUE]  # fmt: skip
    roles = Counter(u.role for u in units)
    devices = Counter(u.device for u in units)
    return {
        "about": "Coverage audit of demo V2. Synthetic visitors only; no claim of exhaustive real-world coverage.",
        "plan": {"version": plan["plan_version"], "sha256": plan["plan_sha256"], "visits": len(units),
                 "roles": dict(roles), "devices": dict(devices)},  # fmt: skip
        "counts": dict(Counter(r["coverage"] for r in rows)),
        "rows": rows,
        "problems": {k: {"name": v["name"], "page": v["page"], "rules": v["rules"], "cause": v["stressor"], "improvement": v["improvement"]}
                     for k, v in PROBLEMS.items()},  # fmt: skip
        "lookalikes": {k: {"name": v["name"], "expect": v["expect"]} for k, v in LOOKALIKES.items()},
        "inventory_items": len(INVENTORY),
    }


ENVIRONMENT = [
    ("Browsers", "Chromium only (Playwright). Firefox and WebKit not run.", "Not tested"),
    ("Viewports", "Desktop 1440x900 with mouse; mobile 390x844 with touch (is_mobile, has_touch). No tablet size.", "Partly"),
    ("Keyboard", "Synthetic visitors never use the keyboard; browser tests check focus order, tab keys and the T4 dismiss by keyboard.", "Browser tests only"),
    ("Accessibility", "axe audits and role and name checks run in the browser tests; disability or assistive-technology use is never simulated or inferred.", "Browser tests only"),
    ("Reduced motion", "The only animation (the T1 spinner) stops under prefers-reduced-motion; checked statically, not simulated.", "Static check"),
    ("Network", "Delays and failures are applied with browser routes on one computer (6.5 s statements delay; two export 503s). No real network variation.", "Simulated"),
]  # fmt: skip

UNTESTED = [
    "Two or more planted problems in the same visit (each visit carries at most one cause).",
    "A failed statements request in the simulation (only browser tests cover it).",
    "Keyboard-only and screen-reader journeys.",
    "Tablet viewports, landscape phones, and browsers other than Chromium.",
    "Slow or failing search (the search runs on the page; there is no request to slow).",
    "Visitors returning in a new session (every visit is a single session).",
    "More than one company (the catalogue has one fictional company, so T2's company switch is unit-tested only).",
]

NOT_REPRESENTED = [
    "Forms with validation, logins, payments, checkout or file upload: the site has none.",
    "Typed text, keystrokes and form values: never recorded by design (privacy).",
    "Unknown addresses (broken links), redirects and back/forward or reload navigation: no event or field records them.",
    "Whether content is clear, figures are correct, or a message is true: not observable from interaction events.",
    "Pointer coordinates and element bounds: not recorded, so a covered control is known only from viewport_cover.",
]


def markdown(a: dict[str, Any]) -> str:
    out = ["# Negative-interaction coverage audit (demo V2)", "", a["about"], "",
           f"Plan `{a['plan']['version']}` (sha256 `{a['plan']['sha256'][:16]}`): {a['plan']['visits']} visits; roles "
           f"{a['plan']['roles']}; devices {a['plan']['devices']}. {a['inventory_items']} interactive items inventoried from the source.", "",
           "## Coverage matrix summary", "", "| Category | Classes |", "|---|---|"]  # fmt: skip
    out += [f"| {label} | {a['counts'].get(key, 0)} |" for key, label in CATEGORIES.items()]
    out += ["", f"Total: {len(a['rows'])} classes. Only category 1 counts as covered.", ""]
    for key, label in CATEGORIES.items():
        out += [f"## {label}", "", "| Area | Class | Site items exercised (inventory) | Detection rule | Note |", "|---|---|---|---|---|"]
        out += [f"| {r['category']} | {r['class']} | {', '.join(r['inventory']) or '-'} | {r['detection']} | {r['note']} |"
                for r in a["rows"] if r["coverage"] == key] or ["| - | none | - | - | - |"]  # fmt: skip
        out.append("")
    out += ["## Planted problems and their intended signals", "", "| ID | Problem | Page | Expected rules | Cause applied by the test | Prepared change |", "|---|---|---|---|---|---|"]
    out += [f"| {k} | {v['name']} | {v['page']} | {', '.join(v['rules'])} | {v['cause']} | {v['improvement']} |" for k, v in a["problems"].items()]
    out += ["", "## Look-alike (harmless) behaviours and false-positive protections", "", "| ID | Behaviour | Expected |", "|---|---|---|"]
    out += [f"| {k} | {v['name']} | {v['expect']} |" for k, v in a["lookalikes"].items()]
    out += ["", "Protections: each problem visit has a matched normal visit (same device, persona and seed); ten baseline visits; "
            "look-alikes that resemble each problem; rule thresholds fixed before the runs; the evaluator never feeds the agents.", "",
            "## Browser, viewport, accessibility and environment coverage", "", "| Area | What was covered | Status |", "|---|---|---|"]  # fmt: skip
    out += [f"| {x} | {y} | {z} |" for x, y, z in ENVIRONMENT]
    out += ["", "## Untested combinations", ""] + [f"- {x}" for x in UNTESTED]
    out += ["", "## Interaction types not represented by the site or the event schema", ""] + [f"- {x}" for x in NOT_REPRESENTED]
    out += ["", "## Limits of synthetic visitors", "",
            "- Scripted journeys with seeded variation; reactions (for example waiting three times longer when a loading notice is "
            "visible) are modelled assumptions, not observed human behaviour.",
            "- Four pairs per problem: enough to show a signal, not to estimate a rate or claim significance.",
            "- The authors planted the problems and prepared the changes, so the before/after comparison tests the method, not independent product work.", "",
            "## The missed P2 problem and lessons learned", "",
            "P2 (the first click on a statement tab is ignored) fired its rule, S02, in all four problem visits and in no matched normal "
            "visit. The four-agent analysis still missed it: the evidence pack groups hits by page and rule with the component "
            "recorded as `unknown`, so `CL-financials-unknown-S02` mixed the four P2 visits with the two L2 visits (re-clicking the "
            "statement already shown, a harmless look-alike). The detection agent read the cluster as ordinary tab use and dismissed it.", "",
            "Lessons: (1) clusters need a component or element dimension so different causes on the same rule are not merged "
            "(deferred G11); (2) an ignored click should carry whether the clicked control was already selected, which separates P2 "
            "from L2 directly; (3) the evaluation should report missed problems per cluster, as it now does; (4) a look-alike that "
            "shares a rule with a planted problem tests the agents, not only the rules, and should be kept."]  # fmt: skip
    return "\n".join(out) + "\n"


def main() -> int:
    a = audit()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "coverage_audit.json").write_bytes((json.dumps(a, indent=2) + "\n").encode())
    (OUT / "coverage_audit.md").write_bytes(markdown(a).encode())
    print(a["counts"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
