"""Session plans: allocation, reproducibility, pairs, codes, and the execution record."""

import dataclasses
import hashlib
import json
import re
import secrets
import shutil
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from backend.simulation import plan as planning
from backend.simulation.catalogue import DATA_DIR, FILES, Catalogue, load_catalogue
from backend.simulation.plan import (
    HiddenPlan,
    HiddenSession,
    PlanError,
    bind,
    build_plan,
    check_plan,
    plan_hash,
    runnable_problems,
    visible_records,
)
from backend.simulation.roles import ROLES_FILE, Roles, load_roles
from backend.simulation.seeds import MasterSeed

SEED = MasterSeed.for_tests(1)
NOW = datetime(2026, 12, 4, 9, 30, tzinfo=UTC)
ID_LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"


def random_id(prefix: str) -> str:
    return prefix + "".join(secrets.choice(ID_LETTERS) for _ in range(26))


@pytest.fixture(scope="module")
def catalogue() -> Catalogue:
    return load_catalogue()


@pytest.fixture(scope="module")
def roles(catalogue: Catalogue) -> Roles:
    return load_roles(catalogue=catalogue)


@pytest.fixture(scope="module")
def smoke() -> HiddenPlan:
    return build_plan(SEED, "smoke-20-v3")


@pytest.fixture(scope="module")
def main() -> HiddenPlan:
    return build_plan(SEED, "standard-500-v3")


def pairs_of(plan: HiddenPlan) -> dict[str, list[HiddenSession]]:
    found: dict[str, list[HiddenSession]] = {}
    for s in plan.sessions:
        if s.pair_id:
            found.setdefault(s.pair_id, []).append(s)
    return found


# --- Reproducibility ---


def test_fixed_plan_hashes_never_change(smoke: HiddenPlan, main: HiddenPlan) -> None:
    """A change here breaks old runs. It needs a new plan version, not a new number."""
    # Version 3 (fair device shares per persona). Deliberately re-pinned from version 2.
    assert smoke.plan_sha256 == "a20190b00e2ed609ba8a4c04620d4e6bda77e0548ff133add0f7019d9c202e77"
    assert main.plan_sha256 == "32cc495a024a353073bf217d2d700ea4894ee39ad1cd6b1ea4ece81495e0abad"


@pytest.mark.parametrize("version", ["smoke-20-v3", "standard-500-v3"])
def test_same_inputs_give_the_same_plan(version: str) -> None:  # T01
    first, again = build_plan(SEED, version), build_plan(MasterSeed.for_tests(1), version)
    assert first == again
    assert first.model_dump_json() == again.model_dump_json()


def test_another_seed_gives_another_plan(main: HiddenPlan) -> None:
    other = build_plan(MasterSeed.for_tests(2), "standard-500-v3")
    assert other.plan_sha256 != main.plan_sha256
    assert [s.scenario_id for s in other.sessions] != [s.scenario_id for s in main.sessions]
    codes = {s.scenario_id: s.run_code for s in main.sessions}
    other_codes = {s.scenario_id: s.run_code for s in other.sessions}
    assert sum(codes[k] != other_codes[k] for k in codes) >= 110


def test_plan_records_the_hash_of_its_input_files(tmp_path: Path, smoke: HiddenPlan) -> None:
    for path in [*FILES.values(), ROLES_FILE]:
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(DATA_DIR / path, tmp_path / path)
    assert build_plan(SEED, "smoke-20-v3", tmp_path) == smoke  # same content, same plan
    personas = tmp_path / FILES["personas"]
    personas.write_text(personas.read_text(encoding="utf-8").replace(
        "Reads carefully and asks for help", "Reads slowly and asks for help"), encoding="utf-8")
    changed = build_plan(SEED, "smoke-20-v3", tmp_path)
    assert changed.catalogue_sha256 != smoke.catalogue_sha256
    assert changed.plan_sha256 != smoke.plan_sha256


def test_only_approved_plan_versions_exist() -> None:
    retired = ("smoke-20-v1", "standard-500-v1", "smoke-20-v2", "standard-500-v2")  # never run
    for version in ("tuning-120-v1", "reserve-120-v1", "standard-500-v4", *retired):
        with pytest.raises(ValueError, match="unknown plan version"):
            build_plan(SEED, version)


# --- Plan hash versus execution record ---


def test_plan_holds_no_run_ids_session_ids_or_times(main: HiddenPlan) -> None:
    text = main.model_dump_json()
    assert "RUN-" not in text and "SES-" not in text
    assert not re.search(r"\d{4}-\d{2}-\d{2}T\d{2}:", text)
    assert set(HiddenPlan.model_fields) == {
        "plan_version", "purpose", "catalogue_sha256", "roles_sha256", "sessions", "plan_sha256"
    }  # fmt: skip


def test_binding_to_a_run_never_changes_the_plan_or_its_hash(smoke: HiddenPlan) -> None:
    before = smoke.model_dump_json()
    first = bind(smoke, random_id("RUN-"), [random_id("SES-") for _ in range(20)], NOW)
    second = bind(smoke, random_id("RUN-"), [random_id("SES-") for _ in range(20)],
                  datetime(2027, 1, 1, tzinfo=UTC))  # fmt: skip
    assert smoke.model_dump_json() == before and plan_hash(smoke) == smoke.plan_sha256
    assert first.plan_sha256 == second.plan_sha256 == smoke.plan_sha256
    assert first.run_id != second.run_id and first.session_ids != second.session_ids
    assert set(type(first).model_fields) == {"plan_sha256", "run_id", "created_at", "session_ids"}


def test_binding_refuses_bad_ids_and_times(smoke: HiddenPlan) -> None:
    ids = [random_id("SES-") for _ in range(20)]
    with pytest.raises(ValueError):
        bind(smoke, random_id("RUN-"), ids[:19], NOW)
    with pytest.raises(ValueError):
        bind(smoke, random_id("RUN-"), [ids[0]] * 20, NOW)
    with pytest.raises(ValueError):
        bind(smoke, random_id("RUN-"), ids, datetime(2026, 12, 4))
    with pytest.raises(ValidationError):
        bind(smoke, "run-lowercase", ids, NOW)


def test_visible_records_refuse_another_plans_record(smoke: HiddenPlan, main: HiddenPlan) -> None:
    record = bind(main, random_id("RUN-"), [random_id("SES-") for _ in range(500)], NOW)
    with pytest.raises(ValueError):
        visible_records(smoke, record)


# --- The 500-session main plan: every rule together ---


def test_main_plan_passes_every_rule(main: HiddenPlan, catalogue: Catalogue, roles: Roles) -> None:
    assert check_plan(main, catalogue, roles) == []


def test_exact_mobile_arithmetic(main: HiddenPlan, roles: Roles) -> None:
    faults = [f.fault for f in roles.families if f.fault]
    mobile_only = [f.code for f in faults if f.devices == ["mobile"]]
    assert len(faults) == 10 and mobile_only == ["F08"]
    assert 9 * 8 + 20 == 92 == planning.MAIN_MOBILE_PAIRS
    assert 92 * 2 == 184 and 184 + 12 + 8 + 20 == 224 == planning.MAIN_MOBILE
    assert (200 - 92) * 2 + 18 + 12 + 30 == 276 == planning.MAIN_DESKTOP

    pairs = pairs_of(main)
    mobile_pairs = {k for k, v in pairs.items() if v[0].device == "mobile"}
    assert len(pairs) == 200 and len(mobile_pairs) == 92
    by_fault = Counter(pairs[k][0].fault_code or pairs[k][1].fault_code for k in mobile_pairs)
    assert by_fault == {f.code: 20 if f.code == "F08" else 8 for f in faults}
    singles = Counter(s.role for s in main.sessions if s.pair_id is None and s.device == "mobile")
    assert singles == {"look_alike": 12, "chose_to_leave": 8, "baseline": 20}
    assert sum(len(v) for k, v in pairs.items() if k in mobile_pairs) == 184
    assert Counter(s.device for s in main.sessions) == {"mobile": 224, "desktop": 276}


def test_main_group_sizes(main: HiddenPlan) -> None:
    assert Counter(s.role for s in main.sessions) == {
        "fault": 200, "control": 200, "look_alike": 30, "chose_to_leave": 20, "baseline": 50
    }  # fmt: skip


def test_main_plan_uses_all_112_scenarios_the_right_number_of_times(
    main: HiddenPlan, catalogue: Catalogue, roles: Roles
) -> None:
    uses = Counter(s.scenario_id for s in main.sessions)
    assert set(uses) == {s.scenario_id for s in catalogue.scenarios} and len(uses) == 112
    by_class: dict[str, Counter[int]] = {}
    for scenario, count in uses.items():
        by_class.setdefault(roles.class_of(scenario), Counter())[count] += 1
    assert by_class == {
        "fault_eligible": Counter({8: 50}),
        "look_alike": Counter({3: 10}),
        "chose_to_leave": Counter({2: 10}),
        "ordinary": Counter({1: 34, 2: 8}),
    }


def test_personas_are_balanced_and_p10_stays_mobile(main: HiddenPlan) -> None:
    per_persona = Counter(s.persona_id for s in main.sessions)
    assert len(per_persona) == 12 and min(per_persona.values()) >= 25
    assert max(per_persona.values()) - min(per_persona.values()) <= 3  # even balance
    assert {s.device for s in main.sessions if s.persona_id == "P10"} == {"mobile"}


# --- The 20-session J03 test run ---


def test_smoke_plan_matches_the_approved_split(smoke: HiddenPlan, catalogue: Catalogue,
                                               roles: Roles) -> None:  # fmt: skip
    assert check_plan(smoke, catalogue, roles) == []
    sessions = smoke.sessions
    assert len(sessions) == 20 and {s.family_id for s in sessions} == {"J03"}
    assert Counter(s.role for s in sessions) == {
        "fault": 6, "control": 6, "look_alike": 3, "chose_to_leave": 2, "baseline": 3
    }  # fmt: skip
    eligible = set(roles.with_class("J03", "fault_eligible"))
    assert {s.scenario_id for s in sessions if s.role == "fault"} == eligible
    baseline = [s.scenario_id for s in sessions if s.role == "baseline"]
    assert len(set(baseline)) == 3 and set(baseline) <= eligible
    pairs = pairs_of(smoke)
    assert sum(v[0].device == "mobile" for v in pairs.values()) == 3
    assert Counter(s.device for s in sessions) == {"mobile": 9, "desktop": 11}
    assert any(s.persona_id == "P06" and s.pair_id and s.device == "desktop" for s in sessions)
    assert len({s.persona_id for s in sessions}) >= 8
    assert {s.device for s in sessions if s.persona_id == "P10"} <= {"mobile"}


# --- Pairs, strength, order and codes ---


@pytest.mark.parametrize("name", ["smoke", "main"])
def test_pairs_differ_only_in_the_planted_fault(name: str, request: pytest.FixtureRequest) -> None:
    plan: HiddenPlan = request.getfixturevalue(name)  # T02
    for pair_id, (a, b) in pairs_of(plan).items():
        fault, control = (a, b) if a.role == "fault" else (b, a)
        assert (fault.role, control.role) == ("fault", "control"), pair_id
        differ = {k for k in HiddenSession.model_fields if getattr(a, k) != getattr(b, k)}
        assert differ == {"slot", "role", "fault_code", "intensity"}, pair_id
        assert fault.intensity == "medium" and control.intensity is None


@pytest.mark.parametrize("name", ["smoke", "main"])
def test_strength_is_medium_only_on_fault_sessions(name: str, request: pytest.FixtureRequest) -> None:
    plan: HiddenPlan = request.getfixturevalue(name)
    assert {(s.role == "fault", s.intensity) for s in plan.sessions} == {(True, "medium"), (False, None)}
    row = plan.sessions[0].model_dump() | {"intensity": "high"}
    with pytest.raises(ValidationError):
        HiddenSession.model_validate(row)


def test_run_order_hides_roles_and_pairs(main: HiddenPlan) -> None:
    pairs = pairs_of(main)
    fault_first = sum(
        next(s for s in v if s.role == "fault").slot < next(s for s in v if s.role == "control").slot
        for v in pairs.values()
    )
    assert 70 <= fault_first <= 130  # about half of 200
    assert len({s.family_id for s in main.sessions[:40]}) >= 8  # not grouped by family
    early = Counter(s.role for s in main.sessions[:250])  # not grouped by role
    assert 80 <= early["fault"] <= 120 and 80 <= early["control"] <= 120
    assert 15 <= early["baseline"] + early["look_alike"] + early["chose_to_leave"] <= 85


@pytest.mark.parametrize("name", ["smoke", "main"])
def test_run_codes_are_new_unique_and_consistent(name: str, request: pytest.FixtureRequest,
                                                 catalogue: Catalogue) -> None:  # fmt: skip
    plan: HiddenPlan = request.getfixturevalue(name)
    code_of: dict[str, set[str]] = {}
    for s in plan.sessions:
        code_of.setdefault(s.scenario_id, set()).add(s.run_code)
        assert s.run_code.startswith(s.family_id + "-")
        assert not re.search(r"[SFPJ]", s.run_code.split("-")[1])
    assert all(len(codes) == 1 for codes in code_of.values())
    run_codes = [next(iter(codes)) for codes in code_of.values()]
    assert len(set(run_codes)) == len(run_codes)
    assert not set(run_codes) & {s.scenario_id for s in catalogue.scenarios}


# --- Building a plan is not the same as being able to run it ---


def test_runner_check_refuses_the_main_plan_and_accepts_the_smoke_plan(
    main: HiddenPlan, smoke: HiddenPlan, catalogue: Catalogue
) -> None:
    problems = runnable_problems(main, catalogue)
    assert len(problems) == 105 and all(p.endswith("needs future pages") for p in problems)
    assert runnable_problems(smoke, catalogue) == []


# --- Plans broken on purpose: each must be reported ---

Rows = list[dict[str, Any]]


def broken(plan: HiddenPlan, change: Callable[[Rows], None]) -> HiddenPlan:
    rows = [s.model_dump() for s in plan.sessions]
    change(rows)
    draft = plan.model_copy(update={"sessions": tuple(HiddenSession.model_validate(r) for r in rows)})
    return draft.model_copy(update={"plan_sha256": plan_hash(draft)})  # so only the fault shows


def partner(rows: Rows, row: dict[str, Any]) -> dict[str, Any]:
    return next(r for r in rows if r["pair_id"] == row["pair_id"] and r is not row)


def first(rows: Rows, **match: Any) -> dict[str, Any]:
    return next(r for r in rows if all(r[k] == v for k, v in match.items()))


def desktop_control(rows: Rows) -> dict[str, Any]:
    return first(rows, role="control", device="desktop")


def set_both(rows: Rows, row: dict[str, Any], **values: Any) -> None:
    row.update(values)
    partner(rows, row).update(values)


def reuse_seed(rows: Rows) -> None:
    a, b = [r for r in rows if r["pair_id"] is None][:2]
    b["behaviour_seed"] = a["behaviour_seed"]


def share_code(rows: Rows) -> None:
    a = first(rows, role="fault")
    other = next(r for r in rows if r["family_id"] == a["family_id"]
                 and r["scenario_id"] != a["scenario_id"])  # fmt: skip
    for r in rows:
        if r["scenario_id"] == other["scenario_id"]:
            r["run_code"] = a["run_code"]


def drop_scenario(rows: Rows) -> None:
    once = Counter(r["scenario_id"] for r in rows if r["role"] == "baseline")
    single = [k for k, v in once.items() if v == 1]
    target = first(rows, scenario_id=single[0])
    donor = first(rows, scenario_id=single[1])
    target.update(scenario_id=donor["scenario_id"], run_code=donor["run_code"],
                  family_id=donor["family_id"])  # fmt: skip


def swap_slots(rows: Rows) -> None:
    rows[0]["slot"], rows[1]["slot"] = rows[1]["slot"], rows[0]["slot"]


def rename_persona(old: str, new: str) -> Callable[[Rows], None]:
    def change(rows: Rows) -> None:
        for r in rows:
            if r["persona_id"] == old:
                r["persona_id"] = new

    return change


BROKEN: dict[str, tuple[str, Callable[[Rows], None], str]] = {
    "pair halves with different personas": (
        "main", lambda rows: desktop_control(rows).update(
            persona_id="P01" if desktop_control(rows)["persona_id"] != "P01" else "P02"),
        "halves differ in persona_id",
    ),
    "pair halves on different devices": (
        "main", lambda rows: desktop_control(rows).update(device="mobile"),
        "halves differ in device",
    ),
    "pair halves with different behaviour seeds": (
        "smoke", lambda rows: first(rows, role="control").update(behaviour_seed="0" * 64),
        "halves differ in behaviour_seed",
    ),
    "pair halves with different scenarios": (
        "smoke", lambda rows: first(rows, role="control").update(
            scenario_id=first(rows, role="look_alike")["scenario_id"]),
        "halves differ in scenario_id",
    ),
    "P10 on desktop": (
        "main", lambda rows: [r.update(device="desktop") for r in rows if r["persona_id"] == "P10"],
        "persona P10 does not use desktop",
    ),
    "fault code on a control session": (
        "smoke", lambda rows: first(rows, role="control").update(fault_code="F03"),
        "only fault sessions carry a fault",
    ),
    "fault session without its strength": (
        "smoke", lambda rows: first(rows, role="fault").update(intensity=None),
        "a fault session needs its family's fault at medium",
    ),
    "control session without a pair": (
        "smoke", lambda rows: first(rows, role="control").update(pair_id=None),
        "only fault and control sessions have a pair",
    ),
    "two scenarios share a run code": ("main", share_code, "two scenarios share a run code"),
    "catalogue code used as a run code": (
        "smoke", lambda rows: [r.update(run_code=r["scenario_id"]) for r in rows],
        "run code must be new",
    ),
    "behaviour seed reused": ("main", reuse_seed, "behaviour seed is shared outside its pair"),
    "slots out of order": ("smoke", swap_slots, "slots must run from 0 in order"),
    "role that does not suit the scenario": (
        "main", lambda rows: first(rows, role="look_alike").update(role="baseline"),
        "role baseline cannot use a look_alike scenario",
    ),
    "F08 pair on desktop": (
        "main", lambda rows: set_both(rows, first(rows, role="fault", fault_code="F08"),
                                      device="desktop"),
        "fault F08 only appears on ['mobile']",
    ),
    "one mobile look-alike too few": (
        "main", lambda rows: first(rows, role="look_alike", device="mobile").update(device="desktop"),
        "mobile look_alike visits must be 12, found 11",
    ),
    "scenario left out": ("main", drop_scenario, "used 0 times"),
    "persona below 25 sessions": (
        "main", rename_persona("P01", "P02"), "persona P01: needs at least 25 sessions",
    ),
    "P06 missing from the test run": (
        "smoke", rename_persona("P06", "P01"), "P06 must be in a desktop pair",
    ),
}


@pytest.mark.parametrize("name", BROKEN)
def test_broken_plan_is_reported(name: str, request: pytest.FixtureRequest,
                                 catalogue: Catalogue, roles: Roles) -> None:  # fmt: skip
    which, change, expected = BROKEN[name]
    plan = broken(request.getfixturevalue(which), change)
    problems = check_plan(plan, catalogue, roles)
    assert any(expected in p for p in problems), problems


def test_changed_plan_with_old_hash_is_reported(smoke: HiddenPlan, catalogue: Catalogue,
                                                roles: Roles) -> None:  # fmt: skip
    rows = [s.model_dump() for s in smoke.sessions]
    rows[0]["persona_id"], rows[1]["persona_id"] = rows[1]["persona_id"], rows[0]["persona_id"]
    tampered = smoke.model_copy(
        update={"sessions": tuple(HiddenSession.model_validate(r) for r in rows)}
    )
    assert "plan hash does not match the plan" in check_plan(tampered, catalogue, roles)


def test_builder_refuses_to_return_a_broken_plan(monkeypatch: pytest.MonkeyPatch) -> None:
    # One mobile look-alike too few: the separate 224-mobile total must still catch it.
    monkeypatch.setattr(planning, "MOBILE_SINGLE_VISITS",
                        {"look_alike": 11, "chose_to_leave": 8, "baseline": 20})  # fmt: skip
    with pytest.raises(PlanError, match="devices must be 224 mobile and 276 desktop"):
        build_plan(SEED, "standard-500-v3")


class _ScriptedCodes:
    """Stands in for the codes stream, giving letters in a fixed order."""

    def __init__(self, letters: str) -> None:
        self.codes = self
        self._letters = iter(letters)

    def pick(self, _choices: str) -> str:
        return next(self._letters)


def test_run_code_never_repeats_a_catalogue_code_or_another_run_code(
    catalogue: Catalogue,
) -> None:
    j03 = sorted(s.scenario_id for s in catalogue.scenarios if s.family_id == "J03")
    clash = j03[0].split("-")[1]  # the first draw spells an existing catalogue code
    draws = _ScriptedCodes(clash + "AAAA" + "AAAA" + "BBBB")
    codes = planning._run_codes(set(j03[:2]), catalogue, draws)  # type: ignore[arg-type]
    assert codes == {j03[0]: "J03-AAAA", j03[1]: "J03-BBBB"}


# --- The plan must match the files it is checked against (D2) ---


def copy_inputs(tmp_path: Path) -> Path:
    for path in [*FILES.values(), ROLES_FILE]:
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(DATA_DIR / path, tmp_path / path)
    return tmp_path


def expected_hash(*paths: Path) -> str:
    """Worked out here, from the files on disk, without the code under test."""
    docs = [json.loads((DATA_DIR / path).read_text(encoding="utf-8")) for path in paths]
    text = json.dumps(docs, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(text.encode()).hexdigest()


def test_stored_input_hashes_match_the_files(smoke: HiddenPlan) -> None:
    assert smoke.catalogue_sha256 == expected_hash(*FILES.values())
    assert smoke.roles_sha256 == expected_hash(ROLES_FILE)


def test_false_input_hashes_are_reported_even_with_a_fresh_plan_hash(
    smoke: HiddenPlan, catalogue: Catalogue, roles: Roles
) -> None:
    faked = smoke.model_copy(update={"catalogue_sha256": "0" * 64, "roles_sha256": "1" * 64})
    faked = faked.model_copy(update={"plan_sha256": plan_hash(faked)})
    problems = check_plan(faked, catalogue, roles)
    assert "plan was built from a different catalogue" in problems
    assert "plan was built from a different roles file" in problems


def test_stored_plan_is_refused_after_the_catalogue_changes(tmp_path: Path, smoke: HiddenPlan) -> None:
    data = copy_inputs(tmp_path)
    personas = data / FILES["personas"]
    personas.write_text(personas.read_text(encoding="utf-8").replace(
        "Reads carefully and asks for help", "Reads slowly and asks for help"), encoding="utf-8")
    changed = load_catalogue(data)
    problems = check_plan(smoke, changed, load_roles(data, changed))
    assert problems == ["plan was built from a different catalogue"]


def test_stored_plan_is_refused_after_the_roles_file_changes(tmp_path: Path, smoke: HiddenPlan,
                                                             catalogue: Catalogue) -> None:  # fmt: skip
    data = copy_inputs(tmp_path)
    roles_file = data / ROLES_FILE
    doc = json.loads(roles_file.read_text(encoding="utf-8"))
    doc["about"] += " Edited."
    roles_file.write_text(json.dumps(doc), encoding="utf-8")
    assert check_plan(smoke, catalogue, load_roles(data, catalogue)) == [
        "plan was built from a different roles file"
    ]


def reversed_keys(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: reversed_keys(value[k]) for k in reversed(list(value))}
    if isinstance(value, list):
        return [reversed_keys(v) for v in value]
    return value


def test_input_hashes_cover_content_not_layout(tmp_path: Path, catalogue: Catalogue,
                                               roles: Roles) -> None:  # fmt: skip
    """Same content, new spacing and key order: the raw text changes, the hashes must not."""
    data = copy_inputs(tmp_path)
    for path in [*FILES.values(), ROLES_FILE]:
        before = (data / path).read_bytes()
        doc = json.loads(before)
        (data / path).write_text(json.dumps(reversed_keys(doc), indent=7), encoding="utf-8")
        assert hashlib.sha256((data / path).read_bytes()).digest() != hashlib.sha256(before).digest()
    relaid = load_catalogue(data)
    assert relaid.sha256 == catalogue.sha256
    assert load_roles(data, relaid).sha256 == roles.sha256


# --- Bad inputs give a list of problems, not a crash (D9) ---


def test_roles_that_do_not_fit_give_problems_not_a_crash(smoke: HiddenPlan,
                                                         catalogue: Catalogue, roles: Roles) -> None:  # fmt: skip
    without_j03 = dataclasses.replace(
        roles, families=tuple(f for f in roles.families if f.family_id != "J03")
    )
    problems = check_plan(smoke, catalogue, without_j03)
    assert problems and all(p.startswith("roles do not fit the catalogue") for p in problems)


# --- Personas are balanced within each role (L3), on many seeds ---

SEEDS = range(1, 11)


@pytest.fixture(scope="module")
def many_plans() -> list[HiddenPlan]:
    return [build_plan(MasterSeed.for_tests(n), v) for n in SEEDS
            for v in ("smoke-20-v3", "standard-500-v3")]  # fmt: skip


def test_every_seed_gives_its_own_plan(many_plans: list[HiddenPlan]) -> None:
    # build_plan already refuses an invalid plan, so building them all is the validity check.
    assert len({p.plan_sha256 for p in many_plans}) == len(many_plans)


def test_personas_are_balanced_within_each_role_on_every_seed(many_plans: list[HiddenPlan]) -> None:
    personas = [f"P{n:02d}" for n in range(1, 13)]
    for plan in many_plans:
        for role in planning.ROLES:
            counts = Counter(s.persona_id for s in plan.sessions if s.role == role)
            spread = max(counts[p] for p in personas) - min(counts[p] for p in personas)
            assert spread <= 1, (plan.plan_version, role, dict(counts))


def test_main_plan_invariants_hold_on_every_seed(many_plans: list[HiddenPlan]) -> None:
    for plan in [p for p in many_plans if p.plan_version == "standard-500-v3"]:
        sessions = plan.sessions
        assert Counter(s.role for s in sessions) == planning.MAIN_TOTALS
        assert Counter(s.device for s in sessions) == {"mobile": 224, "desktop": 276}
        assert len({s.pair_id for s in sessions if s.pair_id and s.device == "mobile"}) == 92
        totals = Counter(s.persona_id for s in sessions)
        assert min(totals.values()) >= 25 and max(totals.values()) - min(totals.values()) <= 2
        assert {s.device for s in sessions if s.persona_id == "P10"} == {"mobile"}


def test_smoke_plan_invariants_hold_on_every_seed(many_plans: list[HiddenPlan]) -> None:
    for plan in [p for p in many_plans if p.plan_version == "smoke-20-v3"]:
        sessions = plan.sessions
        assert Counter(s.role for s in sessions) == planning.SMOKE_TOTALS
        assert Counter(s.device for s in sessions) == {"mobile": 9, "desktop": 11}
        assert any(s.persona_id == "P06" and s.pair_id and s.device == "desktop" for s in sessions)
        assert len({s.persona_id for s in sessions}) >= 8
        assert {s.device for s in sessions if s.persona_id == "P10"} <= {"mobile"}


def test_pairs_share_persona_after_rebalancing(many_plans: list[HiddenPlan]) -> None:
    for plan in many_plans:
        for pair_id, (a, b) in pairs_of(plan).items():
            assert a.persona_id == b.persona_id and a.device == b.device, pair_id


def test_imbalance_within_a_role_is_reported(main: HiddenPlan, catalogue: Catalogue,
                                             roles: Roles) -> None:  # fmt: skip
    def overload(rows: Rows) -> None:
        looks = [r for r in rows if r["role"] == "look_alike" and r["device"] == "desktop"]
        counts = Counter(r["persona_id"] for r in rows if r["role"] == "look_alike")
        most = max((p for p in counts if p != "P10"), key=lambda p: (counts[p], p))
        donors = [r for r in looks if r["persona_id"] != most][:2]
        for r in donors:
            r["persona_id"] = most

    problems = check_plan(broken(main, overload), catalogue, roles)
    assert any(p.startswith("role look_alike: personas are unbalanced") for p in problems), problems


# --- Device shares: personas that use both devices get a fair share of mobile (N1) ---

FLEXIBLE = [f"P{n:02d}" for n in range(1, 13) if n != 10]  # P10 is mobile only


def mobile_and_total(sessions: Any, persona: str) -> tuple[int, int]:
    mine = [s for s in sessions if s.persona_id == persona]
    return sum(s.device == "mobile" for s in mine), len(mine)


def test_device_shares_are_fair_within_every_role(many_plans: list[HiddenPlan]) -> None:
    """Each flexible persona's mobile count is within one of its fair share, in every role.

    Version 2 failed this: P01 got almost no mobile visits, since P10 took mobile units
    from the front of the same shuffled list that P01 was dealt from next.
    """
    for plan in many_plans:
        for role in planning.ROLES:
            flexible = [s for s in plan.sessions if s.role == role and s.persona_id in FLEXIBLE]
            rate = sum(s.device == "mobile" for s in flexible) / len(flexible)
            for persona in FLEXIBLE:
                on_mobile, total = mobile_and_total(flexible, persona)
                assert abs(on_mobile - total * rate) < 1, (plan.plan_version, role, persona)


def test_device_shares_are_even_across_the_whole_main_plan(many_plans: list[HiddenPlan]) -> None:
    for plan in [p for p in many_plans if p.plan_version == "standard-500-v3"]:
        counts = {p: mobile_and_total(plan.sessions, p) for p in FLEXIBLE}
        on_mobile = [m for m, _ in counts.values()]
        assert max(on_mobile) - min(on_mobile) <= 3, counts  # of 41 or 42 sessions each
        assert all(0.35 <= m / t <= 0.45 for m, t in counts.values()), counts
        p10_mobile, p10_total = mobile_and_total(plan.sessions, "P10")
        assert p10_mobile == p10_total


def test_every_flexible_persona_meets_the_mobile_only_fault(many_plans: list[HiddenPlan]) -> None:
    """F08 shows only on mobile, so a persona kept off mobile would never meet it."""
    seen: Counter[str] = Counter()
    for plan in [p for p in many_plans if p.plan_version == "standard-500-v3"]:
        seen.update(s.persona_id for s in plan.sessions if s.fault_code == "F08")
    assert all(seen[p] >= 5 for p in FLEXIBLE), seen  # v2: P01 averaged 0.1 per plan


def test_unfair_device_share_is_reported(main: HiddenPlan, catalogue: Catalogue,
                                         roles: Roles) -> None:  # fmt: skip
    def p01_off_mobile(rows: Rows) -> None:
        # Swap personas between P01's mobile baselines and other personas' desktop baselines.
        mine = [r for r in rows if r["role"] == "baseline" and r["persona_id"] == "P01"
                and r["device"] == "mobile"]  # fmt: skip
        theirs = [r for r in rows if r["role"] == "baseline" and r["persona_id"] not in ("P01", "P10")
                  and r["device"] == "desktop"]  # fmt: skip
        assert mine
        for a, b in zip(mine, theirs, strict=False):
            a["persona_id"], b["persona_id"] = b["persona_id"], "P01"

    problems = check_plan(broken(main, p01_off_mobile), catalogue, roles)
    assert any(p.startswith("role baseline: persona P01 has 0 of") for p in problems), problems
