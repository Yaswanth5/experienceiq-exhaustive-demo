"""The demo-v1 plan: 70 synthetic visits, the same for release 1.0 and release 1.1.

Hidden data. Each unit says which scenario it plays and whether it is a planted problem, its
matched normal visit, a look-alike or a baseline visit. Agents never see this file.

The plan is fully determined by MASTER_SEED: building it twice gives the same bytes. A problem
visit and its matched normal visit share device, persona and seed; only the cause differs.
"""

import hashlib
import json
import random
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

from backend.config import PROJECT_ROOT

PLAN_VERSION = "demo-v1"
SMOKE_VERSION = "demo-smoke-v1"
MASTER_SEED = "experienceiq-demo-v2-plan-1"
DEMO_DIR = PROJECT_ROOT / "demo" / "v2"
PLAN_FILE = DEMO_DIR / "simulation" / "plan_demo_v1.json"

Role = Literal["problem", "normal", "lookalike", "baseline"]
Device = Literal["desktop", "mobile"]

# Planted problems. "stressor" is what the test applies; "defect" is what release 1.0 does;
# "improvement" is the candidate fix that is switched on only after a person approves it.
PROBLEMS = {
    "P1": {"name": "Slow statements, no loading feedback", "page": "financials", "rules": ["S08"],
           "stressor": "statements request delayed 6.5 s (network route)",
           "defect": "nothing is shown while the statements load", "improvement": "loading_feedback"},
    "P2": {"name": "First tab click ignored", "page": "financials", "rules": ["S02"],
           "stressor": "first-click switch (existing F03 test switch)",
           "defect": "the first statement-tab click does nothing", "improvement": None},
    "P3": {"name": "Statement choices lost after visiting Support", "page": "financials", "rules": ["S12"],
           "stressor": "journey: choose statement and period, visit Support, come back",
           "defect": "the Financials page starts again from its defaults", "improvement": "keep_selection"},
    "P4": {"name": "Search by company name finds nothing", "page": "home", "rules": ["S04", "S03"],
           "stressor": "journey: visitor searches by company name",
           "defect": "search matches the exact ticker only", "improvement": "name_search"},
    "P5": {"name": "Notice layer covers the main button on phones", "page": "home", "rules": ["S02", "S01"],
           "stressor": "mobile notice switched on (automation-only switch)",
           "defect": "a fixed notice layer catches taps meant for 'View financial statements'",
           "improvement": "notice_in_flow"},
    "P6": {"name": "CSV export fails silently", "page": "financials", "rules": ["S10"],
           "stressor": "export request answers 503 twice (network route)",
           "defect": "a failed export shows nothing", "improvement": None},
}  # fmt: skip

LOOKALIKES = {
    "L1": {"name": "Deliberate cycling through every statement", "expect": "no rule fires"},
    "L2": {"name": "Re-clicking the statement already shown", "expect": "S02 fires (known false-positive path)"},
    "L3": {"name": "Explorer: repeated ticker searches, each result opened", "expect": "no rule fires"},
    "L4": {"name": "Quick look at the Home figures, then leaves", "expect": "no rule fires"},
    "L5": {"name": "Long, calm read of Support", "expect": "no rule fires"},
    "L6": {"name": "Two successful downloads", "expect": "no rule fires"},
}

DESKTOP_PERSONAS = ("P01", "P02", "P05")
MOBILE_PERSONAS = ("P01", "P02", "P05", "P10")


@dataclass(frozen=True)
class Unit:
    unit_id: str
    scenario: str  # P1..P6, L1..L6 or B
    role: Role
    pair_id: str | None
    device: Device
    persona: str
    seed: int


def _seed(*parts: str) -> int:
    return int(hashlib.sha256("|".join((MASTER_SEED, *parts)).encode()).hexdigest()[:12], 16)


def _devices(scenario: str) -> list[Device]:
    return ["mobile"] * 4 if scenario == "P5" else ["desktop", "desktop", "mobile", "mobile"]


def build_units() -> list[Unit]:
    units: list[Unit] = []
    counters = {"desktop": 0, "mobile": 0}

    def persona(device: Device) -> str:
        options = DESKTOP_PERSONAS if device == "desktop" else MOBILE_PERSONAS
        counters[device] += 1
        return options[counters[device] % len(options)]

    for scenario in PROBLEMS:
        for n, device in enumerate(_devices(scenario), start=1):
            pair = f"{scenario}-pair{n}"
            who, seed = persona(device), _seed(pair)
            units.append(Unit(f"{pair}-problem", scenario, "problem", pair, device, who, seed))
            units.append(Unit(f"{pair}-normal", scenario, "normal", pair, device, who, seed))
    for scenario in LOOKALIKES:
        for device in ("desktop", "mobile"):
            unit_id = f"{scenario}-{device}"
            units.append(Unit(unit_id, scenario, "lookalike", None, device, persona(device), _seed(unit_id)))
    for n in range(1, 11):
        device: Device = "desktop" if n <= 5 else "mobile"
        unit_id = f"B-{n:02d}"
        units.append(Unit(unit_id, "B", "baseline", None, device, persona(device), _seed(unit_id)))
    # Visit order is shuffled, so the order of sessions in a run says nothing about roles.
    random.Random(_seed("order")).shuffle(units)
    return units


def smoke_units(units: list[Unit]) -> list[Unit]:
    """14 visits: the first pair of each problem, the L2 desktop look-alike and one mobile baseline."""
    wanted = {f"{p}-pair1-{r}" for p in PROBLEMS for r in ("problem", "normal")}
    wanted |= {"L2-desktop", "B-06"}
    return [u for u in units if u.unit_id in wanted]


def plan_document(units: list[Unit], version: str = PLAN_VERSION) -> dict[str, object]:
    body = [asdict(u) for u in units]
    digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    return {
        "about": "Hidden demo plan: roles, pairs and planted problems. Never give this file to agents.",
        "plan_version": version,
        "master_seed": MASTER_SEED,
        "plan_sha256": digest,
        "problems": PROBLEMS,
        "lookalikes": LOOKALIKES,
        "units": body,
    }


def check_units(units: list[Unit]) -> list[str]:
    """The checks the plan must pass. An empty list means the plan is consistent."""
    problems: list[str] = []
    ids = [u.unit_id for u in units]
    if len(ids) != len(set(ids)):
        problems.append("duplicate unit IDs")
    pairs: dict[str, list[Unit]] = {}
    for u in units:
        if u.pair_id:
            pairs.setdefault(u.pair_id, []).append(u)
    for pair_id, members in pairs.items():
        roles = sorted(m.role for m in members)
        if roles != ["normal", "problem"]:
            problems.append(f"{pair_id}: needs one problem and one normal visit")
        elif len({(m.device, m.persona, m.seed) for m in members}) != 1:
            problems.append(f"{pair_id}: halves differ in device, persona or seed")
    if any(u.device != "mobile" for u in units if u.scenario == "P5"):
        problems.append("P5 must be mobile only")
    return problems


def write_plan(path: Path = PLAN_FILE) -> dict[str, object]:
    units = build_units()
    found = check_units(units)
    if found:
        raise ValueError("; ".join(found))
    document = plan_document(units)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps(document, indent=2) + "\n").encode())
    return document


def load_plan(path: Path = PLAN_FILE) -> tuple[dict[str, object], list[Unit]]:
    document = json.loads(path.read_text(encoding="utf-8"))
    units = [Unit(**u) for u in document["units"]]
    expected = plan_document(units, document["plan_version"])["plan_sha256"]
    if expected != document["plan_sha256"]:
        raise ValueError("the plan file was changed: its hash does not match")
    return document, units


if __name__ == "__main__":
    doc = write_plan()
    print(f"{doc['plan_version']}: {len(doc['units'])} units, plan {str(doc['plan_sha256'])[:12]} -> {PLAN_FILE}")
