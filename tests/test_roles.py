"""The hidden roles file: the real one, and copies broken on purpose."""

import copy
import json
import shutil
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from backend.simulation.catalogue import DATA_DIR, FILES, load_catalogue
from backend.simulation.roles import ROLES_FILE, Roles, RolesError, load_roles


@pytest.fixture(scope="module")
def roles() -> Roles:
    return load_roles()


@pytest.fixture(scope="module")
def original() -> dict[str, Any]:
    return json.loads((DATA_DIR / ROLES_FILE).read_text(encoding="utf-8"))


def test_ten_faults_one_per_family(roles: Roles) -> None:
    faults = {f.family_id: f.fault.code for f in roles.families if f.fault}
    assert sorted(faults.values()) == [f"F{n:02d}" for n in range(1, 11)]
    assert faults["J03"] == "F03" and faults["J09"] == "F08"
    no_fault = sorted(f.family_id for f in roles.families if f.fault is None)
    assert no_fault == ["J08", "J10", "J11", "J13", "J15", "J16"]


def test_every_scenario_has_exactly_one_class(roles: Roles) -> None:
    catalogue = load_catalogue()
    listed = [code for f in roles.families for code in f.scenarios]
    assert sorted(listed) == sorted(s.scenario_id for s in catalogue.scenarios)
    for family in roles.families:
        counts = Counter(family.scenarios.values())
        if family.fault:
            assert counts == {"fault_eligible": 5, "look_alike": 1, "chose_to_leave": 1}
        else:
            assert counts == {"ordinary": 7}


def test_f03_matches_the_site_and_f08_is_mobile_only(roles: Roles) -> None:
    f03 = roles.family("J03").fault
    assert f03 and f03.component == "financial_tabs" and f03.cause_category == "control_response"
    f08 = roles.family("J09").fault
    assert f08 and f08.devices == ["mobile"]
    assert all(f.fault.devices == ["desktop", "mobile"] for f in roles.families
               if f.fault and f.fault.code != "F08")  # fmt: skip


def test_j03_roles_match_the_design(roles: Roles) -> None:
    goals = {s.scenario_id: s.goal for s in load_catalogue().scenarios}
    j03 = roles.family("J03").scenarios
    by_class = {k: sorted(goals[c] for c, v in j03.items() if v == k) for k in set(j03.values())}
    assert by_class["look_alike"] == ["Look through all three statements, one after another."]
    assert by_class["chose_to_leave"] == ["Find the closing cash for the latest year."]


# --- Broken copies ---


def problems_after(tmp_path: Path, original: dict[str, Any], change: Callable[[dict[str, Any]], None]) -> list[str]:
    for path in FILES.values():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(DATA_DIR / path, tmp_path / path)
    doc = copy.deepcopy(original)
    change(doc)
    (tmp_path / ROLES_FILE).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / ROLES_FILE).write_text(json.dumps(doc), encoding="utf-8")
    try:
        load_roles(tmp_path)
    except RolesError as error:
        return error.problems
    return []


def family(doc: dict[str, Any], family_id: str) -> dict[str, Any]:
    return next(f for f in doc["families"] if f["family_id"] == family_id)


def first_with(doc: dict[str, Any], family_id: str, scenario_class: str) -> str:
    return next(c for c, k in family(doc, family_id)["scenarios"].items() if k == scenario_class)


def move_scenario(doc: dict[str, Any]) -> None:
    code = first_with(doc, "J01", "fault_eligible")
    family(doc, "J02")["scenarios"][code] = family(doc, "J01")["scenarios"].pop(code)


BROKEN: dict[str, tuple[Callable[[dict[str, Any]], None], str]] = {
    "scenario with no role": (
        lambda d: family(d, "J08")["scenarios"].popitem(),
        "has no role",
    ),
    "scenario under the wrong family": (move_scenario, "is not a scenario of this family"),
    "second look-alike": (
        lambda d: family(d, "J03")["scenarios"].update(
            {first_with(d, "J03", "fault_eligible"): "look_alike"}
        ),
        "J03: needs 1 look_alike, has 2",
    ),
    "ordinary scenario in a family with a fault": (
        lambda d: family(d, "J03")["scenarios"].update(
            {first_with(d, "J03", "chose_to_leave"): "ordinary"}
        ),
        "a family with a fault has no ordinary scenarios",
    ),
    "look-alike in a family without a fault": (
        lambda d: family(d, "J08")["scenarios"].update(
            {first_with(d, "J08", "ordinary"): "look_alike"}
        ),
        "a family without a fault has only ordinary scenarios",
    ),
    "repeated fault code": (
        lambda d: family(d, "J02")["fault"].update(code="F01"),
        "faults must be exactly F01 to F10",
    ),
    "unknown expected signal": (
        lambda d: family(d, "J03")["fault"].update(expected_signals=["mind_reading"]),
        "expected_signals must be event types",
    ),
    "F03 component the events cannot name": (
        lambda d: family(d, "J03")["fault"].update(component="statement_tabs"),
        "component statement_tabs is not an event component",
    ),
    "repeated expected signal": (
        lambda d: family(d, "J03")["fault"].update(
            expected_signals=family(d, "J03")["fault"]["expected_signals"][:1] * 2
        ),
        "expected_signals must list each event type once",
    ),
    "no expected signals": (
        lambda d: family(d, "J03")["fault"].update(expected_signals=[]),
        "expected_signals must be event types",
    ),
    "unknown cause category": (
        lambda d: family(d, "J03")["fault"].update(cause_category="bad_luck"),
        "cause_category",
    ),
    "strength field added": (
        lambda d: family(d, "J03")["fault"].update(intensity="high"),
        "intensity",
    ),
    "missing family": (
        lambda d: d["families"].pop(),
        "roles must list each catalogue family exactly once",
    ),
}


@pytest.mark.parametrize("name", BROKEN)
def test_broken_copy_is_refused(tmp_path: Path, original: dict[str, Any], name: str) -> None:
    change, expected = BROKEN[name]
    problems = problems_after(tmp_path, original, change)
    assert any(expected in p for p in problems), problems


def test_unchanged_copy_is_accepted(tmp_path: Path, original: dict[str, Any]) -> None:
    assert problems_after(tmp_path, original, lambda d: None) == []


def test_broken_roles_json_is_listed_as_a_problem(tmp_path: Path, original: dict[str, Any]) -> None:
    problems_after(tmp_path, original, lambda d: None)  # copies the catalogue files
    (tmp_path / ROLES_FILE).write_text('{"catalogue": "roles",\n  oops', encoding="utf-8")
    with pytest.raises(RolesError) as caught:
        load_roles(tmp_path)
    # The roles module's own JSON check, in the same form as the catalogue's.
    assert caught.value.problems == ["hidden/roles_v1.json: not valid JSON (line 2)"]
