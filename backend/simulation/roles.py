"""The hidden roles file: which scenarios can carry a planted fault.

Hidden data: agents must never import this module or read the file. It is committed to
the repository, so it is not secret from people; agents are kept away from it because
they get no file, shell or repository access and no tool that reads it.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

from pydantic import StringConstraints, ValidationError, model_validator

from backend.simulation.catalogue import (
    DATA_DIR,
    Catalogue,
    Model,
    Text,
    canonical_sha256,
    load_catalogue,
)
from backend.tracking import vocabulary
from backend.tracking.schemas import EVENT_PROPERTIES

ROLES_FILE = Path("hidden/roles_v1.json")

ScenarioClass = Literal["fault_eligible", "look_alike", "chose_to_leave", "ordinary"]
CauseCategory = Literal[
    "performance", "search_matching", "control_response", "layout_stability",
    "state_retention", "form_guidance", "screen_obstruction", "task_failure",
]  # fmt: skip
FAULT_CODES = [f"F{n:02d}" for n in range(1, 11)]
CLASS_COUNTS = {"fault_eligible": 5, "look_alike": 1, "chose_to_leave": 1}


class RolesError(Exception):
    """The roles file breaks one or more rules. `problems` lists every one found."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


class Fault(Model):
    code: Annotated[str, StringConstraints(pattern=r"^F(0[1-9]|10)$")]
    condition: Text
    component: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{1,39}$")]
    cause_category: CauseCategory
    expected_signals: list[str]
    other_explanation: Text
    devices: list[Literal["desktop", "mobile"]]

    @model_validator(mode="after")
    def _check(self) -> "Fault":
        unknown = sorted(set(self.expected_signals) - set(EVENT_PROPERTIES))
        if not self.expected_signals or unknown:
            raise ValueError(f"expected_signals must be event types; unknown: {unknown}")
        if len(set(self.expected_signals)) != len(self.expected_signals):
            raise ValueError("expected_signals must list each event type once")
        if not self.devices or len(set(self.devices)) != len(self.devices):
            raise ValueError("devices must be listed once each")
        return self


class FamilyRoles(Model):
    family_id: str
    fault: Fault | None
    scenarios: dict[str, ScenarioClass]


class RolesFile(Model):
    catalogue: Literal["roles"]
    data_class: Literal["simulated"]
    version: Literal[1]
    about: Text
    families: list[FamilyRoles]


@dataclass(frozen=True)
class Roles:
    families: tuple[FamilyRoles, ...]
    sha256: str = ""  # hash of exactly the content that was checked; set by load_roles

    def family(self, family_id: str) -> FamilyRoles:
        return next(f for f in self.families if f.family_id == family_id)

    def with_class(self, family_id: str, scenario_class: str) -> list[str]:
        """Scenario codes of one class in one family, in code order."""
        return sorted(c for c, k in self.family(family_id).scenarios.items() if k == scenario_class)

    def class_of(self, scenario_id: str) -> str:
        for family in self.families:
            if scenario_id in family.scenarios:
                return family.scenarios[scenario_id]
        raise KeyError(scenario_id)


def load_roles(data_dir: Path = DATA_DIR, catalogue: Catalogue | None = None) -> Roles:
    """Read the roles file and check it against the catalogue."""
    if catalogue is None:
        catalogue = load_catalogue(data_dir)
    text = (data_dir / ROLES_FILE).read_text(encoding="utf-8")
    try:
        document = json.loads(text)
    except json.JSONDecodeError as error:
        raise RolesError([f"{ROLES_FILE.as_posix()}: not valid JSON (line {error.lineno})"]) from None
    try:
        parsed = RolesFile.model_validate_json(text)
    except ValidationError as error:
        raise RolesError(
            [f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in error.errors()]
        ) from None
    roles = Roles(families=tuple(parsed.families), sha256=canonical_sha256([document]))
    problems = check_roles(roles, catalogue)
    if problems:
        raise RolesError(problems)
    return roles


def check_roles(roles: Roles, catalogue: Catalogue) -> list[str]:
    problems: list[str] = []
    ids = [f.family_id for f in roles.families]
    expected = sorted(f.family_id for f in catalogue.families)
    if sorted(ids) != expected or len(set(ids)) != len(ids):
        problems.append("roles must list each catalogue family exactly once")
    scenario_family = {s.scenario_id: s.family_id for s in catalogue.scenarios}
    listed: list[str] = []
    for family in roles.families:
        listed += list(family.scenarios)
        for code in family.scenarios:
            if scenario_family.get(code) != family.family_id:
                problems.append(f"{family.family_id}: {code} is not a scenario of this family")
        classes = list(family.scenarios.values())
        if family.fault is None:
            if any(c != "ordinary" for c in classes):
                problems.append(f"{family.family_id}: a family without a fault has only ordinary scenarios")
        else:
            for name, count in CLASS_COUNTS.items():
                if classes.count(name) != count:
                    problems.append(f"{family.family_id}: needs {count} {name}, has {classes.count(name)}")
            if "ordinary" in classes:
                problems.append(f"{family.family_id}: a family with a fault has no ordinary scenarios")
            runnable = all(
                s.status == "runnable" for s in catalogue.scenarios if s.family_id == family.family_id
            )
            if runnable and family.fault.component not in vocabulary.COMPONENTS:
                problems.append(
                    f"{family.family_id}: component {family.fault.component} is not an event component"
                )
    for code in sorted(set(scenario_family) - set(listed)):
        problems.append(f"{code}: has no role")
    for code in sorted({c for c in listed if listed.count(c) > 1}):
        problems.append(f"{code}: has more than one role")
    codes = [f.fault.code for f in roles.families if f.fault is not None]
    if sorted(codes) != FAULT_CODES:
        problems.append("faults must be exactly F01 to F10, once each")
    return problems
