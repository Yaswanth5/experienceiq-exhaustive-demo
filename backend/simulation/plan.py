"""Session plans: which sessions a run will have, built only from recorded inputs.

Hidden data: agents must never import this module or see a plan.

A plan depends only on the master seed, the plan version (which fixes the purpose), the
catalogue files and the roles file. The same inputs always give the same plan and the
same plan hash. Run IDs, session IDs and times are made later, when a run is created.
They live in a separate execution record, so they can never change the plan hash.

Version 3 balances personas within each role, and gives every persona that uses both
devices a fair share of mobile visits in each role. Versions 1 and 2 were never used
for a run and can no longer be built.
"""

import hashlib
from collections import Counter
from fractions import Fraction
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import Field, StringConstraints

from backend.simulation.catalogue import (
    CODE_LETTERS,
    DATA_DIR,
    Catalogue,
    Model,
    canonical,
    load_catalogue,
)
from backend.simulation.roles import Roles, check_roles, load_roles
from backend.simulation.seeds import PLAN_VERSIONS, MasterSeed, Stream, derive
from backend.simulation.visible import VisibleSession, visible_sessions
from backend.tracking.schemas import RunId, SessionId

Role = Literal["fault", "control", "look_alike", "chose_to_leave", "baseline"]
Device = Literal["desktop", "mobile"]
PlanVersion = Literal["smoke-20-v3", "standard-500-v3"]
SMOKE_VERSION = "smoke-20-v3"
MAIN_VERSION = "standard-500-v3"

# Each plan version has one approved purpose. The ledger in seeds.py holds the list.
PURPOSE_OF = PLAN_VERSIONS
ROLES: tuple[str, ...] = ("fault", "control", "look_alike", "chose_to_leave", "baseline")

# The one approved strength. No other level exists.
INTENSITY = "medium"

# --- The approved 500-session main plan ---
PAIRS_PER_FAULT_SCENARIO = 4
MOBILE_PAIRS_PER_FAULT = 8  # a fault that only shows on mobile has all its pairs on mobile
LOOK_ALIKE_RUNS = 3
CHOSE_TO_LEAVE_RUNS = 2
BASELINE_SECOND_RUNS = 8
MOBILE_SINGLE_VISITS = {"look_alike": 12, "chose_to_leave": 8, "baseline": 20}
MIN_SESSIONS_PER_PERSONA = 25
MAIN_TOTALS = {"fault": 200, "control": 200, "look_alike": 30, "chose_to_leave": 20, "baseline": 50}
MAIN_MOBILE_PAIRS = 92  # 9 faults x 8, plus F08's 20
MAIN_MOBILE = 224  # 92 pairs x 2 = 184, plus 40 single visits
MAIN_DESKTOP = 276

# --- The approved 20-session J03 test run ---
SMOKE_FAMILY = "J03"
SMOKE_PAIRS = 6
SMOKE_MOBILE_PAIRS = 3
SMOKE_TOTALS = {"fault": 6, "control": 6, "look_alike": 3, "chose_to_leave": 2, "baseline": 3}
SMOKE_MOBILE_SINGLE_VISITS = 3
SMOKE_MOBILE = 9
SMOKE_MIN_PERSONAS = 8
SMOKE_REQUIRED_PERSONA = "P06"  # must appear in at least one desktop pair

CODE_PATTERN = rf"^J(0[1-9]|1[0-6])-[{CODE_LETTERS}]{{4}}$"


class HiddenSession(Model):
    slot: Annotated[int, Field(ge=0)]  # run order
    scenario_id: str  # the catalogue code
    run_code: Annotated[str, StringConstraints(pattern=CODE_PATTERN)]  # this run's code
    family_id: str
    role: Role
    fault_code: str | None
    intensity: Literal["medium"] | None
    pair_id: str | None
    persona_id: str
    device: Device
    behaviour_seed: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class HiddenPlan(Model):
    plan_version: PlanVersion
    purpose: Literal["smoke", "main"]
    catalogue_sha256: str
    roles_sha256: str
    sessions: tuple[HiddenSession, ...]
    plan_sha256: str


class ExecutionRecord(Model):
    """Made when a run is created. Never part of the plan or its hash."""

    plan_sha256: str
    run_id: RunId
    created_at: datetime
    session_ids: tuple[SessionId, ...]  # index = slot


class PlanError(Exception):
    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


# --- Hashes ---


def plan_hash(plan: HiddenPlan) -> str:
    """Covers inputs and assignments only. A plan holds no run ID, session ID or time."""
    return hashlib.sha256(canonical(plan.model_dump(mode="json", exclude={"plan_sha256"}))).hexdigest()


# --- Building ---


@dataclass
class _Unit:
    """A pair, or one single visit, before it becomes sessions."""

    kind: Literal["pair", "look_alike", "chose_to_leave", "baseline"]
    scenario_id: str
    family_id: str
    fault_code: str | None
    device: str = "desktop"
    persona_id: str = ""

    @property
    def size(self) -> int:
        return 2 if self.kind == "pair" else 1


class _Draws:
    """One stream per kind of choice, all from the master seed."""

    def __init__(self, seed: MasterSeed, plan_version: str) -> None:
        purpose = PURPOSE_OF[plan_version]
        self._seed, self._version, self._purpose = seed, plan_version, purpose
        self.assign = self._stream("assign")
        self.devices = self._stream("devices")
        self.personas = self._stream("personas")
        self.codes = self._stream("codes")
        self.order = self._stream("order")

    def _stream(self, name: str) -> Stream:
        return Stream(derive(self._seed, self._version, self._purpose, name))

    def behaviour(self, kind: str, number: int) -> str:
        return derive(self._seed, self._version, self._purpose, kind, number).hex()


def build_plan(
    seed: MasterSeed,
    plan_version: str,
    data_dir: Path = DATA_DIR,
) -> HiddenPlan:
    if plan_version not in PURPOSE_OF:
        raise ValueError(f"unknown plan version {plan_version!r}")
    catalogue = load_catalogue(data_dir)
    roles = load_roles(data_dir, catalogue)
    draws = _Draws(seed, plan_version)
    smoke = plan_version == SMOKE_VERSION
    units = _smoke_units(roles, draws) if smoke else _main_units(roles, draws)
    _assign_personas(units, catalogue, draws, smoke=smoke)
    sessions = _sessions(units, catalogue, draws)
    draft = HiddenPlan(
        plan_version=plan_version,  # type: ignore[arg-type]
        purpose=PURPOSE_OF[plan_version],  # type: ignore[arg-type]
        catalogue_sha256=catalogue.sha256,  # hashes of exactly what was checked
        roles_sha256=roles.sha256,
        sessions=sessions,
        plan_sha256="",
    )
    plan = draft.model_copy(update={"plan_sha256": plan_hash(draft)})
    problems = check_plan(plan, catalogue, roles)
    if problems:
        raise PlanError(problems)
    return plan


def _smoke_units(roles: Roles, draws: _Draws) -> list[_Unit]:
    family = roles.family(SMOKE_FAMILY)
    assert family.fault is not None
    code = family.fault.code
    eligible = roles.with_class(SMOKE_FAMILY, "fault_eligible")
    paired = [*eligible, draws.assign.pick(eligible)]
    pairs = [_Unit("pair", s, SMOKE_FAMILY, code) for s in paired]
    for unit in draws.devices.shuffle(pairs)[:SMOKE_MOBILE_PAIRS]:
        unit.device = "mobile"
    look = roles.with_class(SMOKE_FAMILY, "look_alike")[0]
    leave = roles.with_class(SMOKE_FAMILY, "chose_to_leave")[0]
    singles = [_Unit("look_alike", look, SMOKE_FAMILY, None) for _ in range(3)]
    singles += [_Unit("chose_to_leave", leave, SMOKE_FAMILY, None) for _ in range(2)]
    singles += [
        _Unit("baseline", s, SMOKE_FAMILY, None) for s in draws.assign.shuffle(eligible)[:3]
    ]
    for unit in draws.devices.shuffle(singles)[:SMOKE_MOBILE_SINGLE_VISITS]:
        unit.device = "mobile"
    return pairs + singles


def _main_units(roles: Roles, draws: _Draws) -> list[_Unit]:
    units: list[_Unit] = []
    ordinary: list[tuple[str, str]] = []
    for family in sorted(roles.families, key=lambda f: f.family_id):
        fid = family.family_id
        if family.fault is None:
            ordinary += [(s, fid) for s in roles.with_class(fid, "ordinary")]
            continue
        eligible = roles.with_class(fid, "fault_eligible")
        total = len(eligible) * PAIRS_PER_FAULT_SCENARIO
        mobile = total if family.fault.devices == ["mobile"] else MOBILE_PAIRS_PER_FAULT
        # Spread mobile pairs evenly; the seed picks which scenarios get one more.
        base, extra = divmod(mobile, len(eligible))
        lucky = set(draws.devices.shuffle(eligible)[:extra])
        for scenario in eligible:
            mobile_here = base + (scenario in lucky)
            for index in range(PAIRS_PER_FAULT_SCENARIO):
                device = "mobile" if index < mobile_here else "desktop"
                units.append(_Unit("pair", scenario, fid, family.fault.code, device))
        look = roles.with_class(fid, "look_alike")[0]
        leave = roles.with_class(fid, "chose_to_leave")[0]
        units += [_Unit("look_alike", look, fid, None) for _ in range(LOOK_ALIKE_RUNS)]
        units += [_Unit("chose_to_leave", leave, fid, None) for _ in range(CHOSE_TO_LEAVE_RUNS)]
    units += [_Unit("baseline", s, fid, None) for s, fid in ordinary]
    repeats = draws.assign.shuffle(ordinary)[:BASELINE_SECOND_RUNS]
    units += [_Unit("baseline", s, fid, None) for s, fid in repeats]
    for kind, count in MOBILE_SINGLE_VISITS.items():
        group = [u for u in units if u.kind == kind]
        for unit in draws.devices.shuffle(group)[:count]:
            unit.device = "mobile"
    return units


UNIT_KINDS = ("pair", "look_alike", "chose_to_leave", "baseline")  # a pair is one fault + one control


def _assign_personas(units: list[_Unit], catalogue: Catalogue, draws: _Draws, smoke: bool) -> None:
    """Balance personas within each role, then in total, then by device.

    For each kind of unit, every persona that can use at least one of its devices gets
    the same number of units, give or take one. The personas with the fewest sessions so
    far get the spare units, so totals stay even too. Then each persona that uses both
    devices gets its fair share of that kind's mobile units (see `_mobile_counts`).
    """
    devices = {p.persona_id: frozenset(p.devices) for p in catalogue.personas}
    totals = dict.fromkeys(sorted(devices), 0)  # sessions so far, all kinds
    mobile = dict.fromkeys(sorted(devices), 0)  # mobile sessions so far, all kinds
    for kind in UNIT_KINDS:
        group = [u for u in units if u.kind == kind]
        if not group:
            continue
        # In the test run, P06 must take one desktop pair.
        forced = {SMOKE_REQUIRED_PERSONA: "desktop"} if smoke and kind == "pair" else {}
        quotas = _quotas(group, devices, totals, forced, draws)
        on_mobile = _mobile_counts(group, quotas, devices, forced, totals, mobile, draws)
        _deal(group, quotas, on_mobile, draws)
        for unit in group:
            totals[unit.persona_id] += unit.size
            mobile[unit.persona_id] += unit.size * (unit.device == "mobile")


def _quotas(
    group: list[_Unit], devices: dict[str, frozenset[str]], totals: dict[str, int],
    forced: dict[str, str], draws: _Draws,
) -> dict[str, int]:  # fmt: skip
    """How many units of this kind each persona gets: equal, give or take one."""
    usable = {p: sum(u.device in devices[p] for u in group) for p in totals}
    able = [p for p in totals if usable[p] > 0]
    base, spare = divmod(len(group), len(able))
    if any(base > usable[p] for p in able):
        raise PlanError([f"{group[0].kind}: too few units on some persona's device to balance"])
    quotas = {p: base for p in able}
    # Spare units: forced personas first, then the fewest sessions so far (seed breaks ties).
    candidates = [p for p in draws.personas.shuffle(able) if base + 1 <= usable[p]]
    candidates.sort(key=lambda p: (p not in forced, totals[p]))
    for persona in candidates[:spare]:
        quotas[persona] += 1
    for persona in forced:
        if quotas.get(persona, 0) < 1:
            raise PlanError([f"{persona} could not be given a {group[0].kind}"])
    return quotas


def _mobile_counts(
    group: list[_Unit], quotas: dict[str, int], devices: dict[str, frozenset[str]],
    forced: dict[str, str], totals: dict[str, int], mobile: dict[str, int], draws: _Draws,
) -> dict[str, int]:  # fmt: skip
    """How many of each persona's units of this kind are on mobile.

    A persona with one device takes all its units there. The mobile units that are left
    are shared among personas that use both devices, in proportion to their quotas: each
    gets its share rounded down, and the units left over go to the shares that were
    rounded down the most. Among equal shares, the personas with the smallest mobile
    share so far go first, so totals across kinds stay even too.
    """
    kind = group[0].kind
    counts: dict[str, int] = {}
    flexible: list[str] = []
    for persona, quota in quotas.items():
        if devices[persona] == {"mobile"}:
            counts[persona] = quota
        elif "mobile" not in devices[persona]:
            counts[persona] = 0
        else:
            flexible.append(persona)
    left = sum(u.device == "mobile" for u in group) - sum(counts.values())
    room = sum(quotas[p] for p in flexible)
    if not 0 <= left <= room:
        raise PlanError([f"{kind}: personas' devices cannot take this kind's mobile units"])
    low = {p: int(forced.get(p) == "mobile") for p in flexible}
    high = {p: quotas[p] - int(forced.get(p) == "desktop") for p in flexible}
    for persona in flexible:
        counts[persona] = left * quotas[persona] // room if room else 0
    if any(not low[p] <= counts[p] <= high[p] for p in flexible):
        raise PlanError([f"{kind}: a forced device does not fit the fair mobile share"])
    extra = left - sum(counts[p] for p in flexible)

    def share(persona: str) -> Fraction:
        return Fraction(mobile[persona], totals[persona]) if totals[persona] else Fraction(0)

    def rounded_off(persona: str) -> int:
        return left * quotas[persona] % room if room else 0

    # Largest rounding first, then smallest mobile share so far; the seed breaks ties.
    order = sorted(draws.personas.shuffle(flexible), key=lambda p: (-rounded_off(p), share(p)))
    for persona in order:
        if extra and counts[persona] < high[persona]:
            counts[persona] += 1
            extra -= 1
    if extra:
        raise PlanError([f"{kind}: could not place every mobile unit"])
    return counts


def _deal(group: list[_Unit], quotas: dict[str, int], on_mobile: dict[str, int], draws: _Draws) -> None:
    """Hand out units: each device's units are shuffled, then dealt by count."""
    stacks = {
        device: draws.personas.shuffle([u for u in group if u.device == device])
        for device in ("mobile", "desktop")
    }
    for persona in sorted(quotas):  # the stacks are shuffled, so this order favours nobody
        wanted = {"mobile": on_mobile[persona], "desktop": quotas[persona] - on_mobile[persona]}
        for device, count in wanted.items():
            mine, stacks[device] = stacks[device][:count], stacks[device][count:]
            if len(mine) != count:
                raise PlanError([f"{persona}: not enough {group[0].kind} units on {device}"])
            for unit in mine:
                unit.persona_id = persona
    if any(stacks.values()):
        raise PlanError([f"{group[0].kind}: some units have no persona"])


def _run_codes(scenario_ids: set[str], catalogue: Catalogue, draws: _Draws) -> dict[str, str]:
    """Fresh codes for this run: same inputs, same codes; unique within the run."""
    taken = {s.scenario_id for s in catalogue.scenarios}  # never reuse a catalogue code
    codes: dict[str, str] = {}
    for scenario in sorted(scenario_ids):
        family = scenario.split("-")[0]
        while True:
            code = family + "-" + "".join(draws.codes.pick(CODE_LETTERS) for _ in range(4))
            if code not in taken:
                break
        taken.add(code)
        codes[scenario] = code
    return codes


def _sessions(units: list[_Unit], catalogue: Catalogue, draws: _Draws) -> tuple[HiddenSession, ...]:
    codes = _run_codes({u.scenario_id for u in units}, catalogue, draws)
    rows: list[dict[str, Any]] = []
    pair_number = solo_number = 0
    for unit in units:
        shared = {
            "scenario_id": unit.scenario_id,
            "run_code": codes[unit.scenario_id],
            "family_id": unit.family_id,
            "persona_id": unit.persona_id,
            "device": unit.device,
        }
        if unit.kind == "pair":
            pair_number += 1
            seed = draws.behaviour("pair", pair_number)
            pair_id = f"PAIR-{pair_number:03d}"
            rows.append(shared | {"role": "fault", "fault_code": unit.fault_code,
                                  "intensity": INTENSITY, "pair_id": pair_id,
                                  "behaviour_seed": seed})
            rows.append(shared | {"role": "control", "fault_code": None, "intensity": None,
                                  "pair_id": pair_id, "behaviour_seed": seed})
        else:
            solo_number += 1
            rows.append(shared | {"role": unit.kind, "fault_code": None, "intensity": None,
                                  "pair_id": None,
                                  "behaviour_seed": draws.behaviour("solo", solo_number)})
    ordered = draws.order.shuffle(rows)
    return tuple(HiddenSession(slot=i, **row) for i, row in enumerate(ordered))


# --- Checking ---


def check_plan(plan: HiddenPlan, catalogue: Catalogue, roles: Roles) -> list[str]:
    """Every rule at once. An empty list means the plan is valid. Never raises for a bad plan."""
    mismatch = check_roles(roles, catalogue)
    if mismatch:  # the later checks need roles that fit the catalogue
        return [f"roles do not fit the catalogue: {p}" for p in mismatch]
    problems: list[str] = []
    if plan.catalogue_sha256 != catalogue.sha256:
        problems.append("plan was built from a different catalogue")
    if plan.roles_sha256 != roles.sha256:
        problems.append("plan was built from a different roles file")
    problems += _check_common(plan, catalogue, roles)
    problems += _check_persona_balance(plan, catalogue)
    problems += _check_device_balance(plan, catalogue)
    if plan.plan_version == MAIN_VERSION:
        problems += _check_main(plan, catalogue, roles)
    else:
        problems += _check_smoke(plan, roles)
    if plan.plan_sha256 != plan_hash(plan):
        problems.append("plan hash does not match the plan")
    return problems


def _check_common(plan: HiddenPlan, catalogue: Catalogue, roles: Roles) -> list[str]:
    problems: list[str] = []
    if plan.purpose != PURPOSE_OF[plan.plan_version]:
        problems.append(f"purpose must be {PURPOSE_OF[plan.plan_version]}")
    if [s.slot for s in plan.sessions] != list(range(len(plan.sessions))):
        problems.append("slots must run from 0 in order")
    scenarios = {s.scenario_id: s for s in catalogue.scenarios}
    persona_devices = {p.persona_id: set(p.devices) for p in catalogue.personas}
    code_for: dict[str, set[str]] = {}
    for s in plan.sessions:
        where = f"slot {s.slot}"
        scenario = scenarios.get(s.scenario_id)
        if scenario is None or scenario.family_id != s.family_id:
            problems.append(f"{where}: scenario {s.scenario_id} is not in family {s.family_id}")
            continue
        code_for.setdefault(s.scenario_id, set()).add(s.run_code)
        if not s.run_code.startswith(s.family_id + "-") or s.run_code in scenarios:
            problems.append(f"{where}: run code must be new and start with its family")
        if s.persona_id not in persona_devices:
            problems.append(f"{where}: unknown persona {s.persona_id}")
        elif s.device not in persona_devices[s.persona_id]:
            problems.append(f"{where}: persona {s.persona_id} does not use {s.device}")
        scenario_class = roles.class_of(s.scenario_id)
        allowed = {
            "fault": {"fault_eligible"},
            "control": {"fault_eligible"},
            "look_alike": {"look_alike"},
            "chose_to_leave": {"chose_to_leave"},
            "baseline": {"ordinary", "fault_eligible"} if plan.purpose == "smoke" else {"ordinary"},
        }[s.role]
        if scenario_class not in allowed:
            problems.append(f"{where}: role {s.role} cannot use a {scenario_class} scenario")
        fault = roles.family(s.family_id).fault
        if s.role == "fault":
            if fault is None or s.fault_code != fault.code or s.intensity != INTENSITY:
                problems.append(f"{where}: a fault session needs its family's fault at medium")
            elif s.device not in fault.devices:
                problems.append(f"{where}: fault {fault.code} only appears on {fault.devices}")
        elif s.fault_code is not None or s.intensity is not None:
            problems.append(f"{where}: only fault sessions carry a fault")
        if (s.pair_id is not None) != (s.role in ("fault", "control")):
            problems.append(f"{where}: only fault and control sessions have a pair")
    for scenario, codes in code_for.items():
        if len(codes) != 1:
            problems.append(f"{scenario}: has more than one run code")
    all_codes = [next(iter(c)) for c in code_for.values() if len(c) == 1]
    if len(set(all_codes)) != len(all_codes):
        problems.append("two scenarios share a run code")
    problems += _check_pairs(plan)
    return problems


def _check_pairs(plan: HiddenPlan) -> list[str]:
    problems: list[str] = []
    pairs: dict[str, list[HiddenSession]] = {}
    for s in plan.sessions:
        if s.pair_id is not None:
            pairs.setdefault(s.pair_id, []).append(s)
    shared = ("scenario_id", "run_code", "family_id", "persona_id", "device", "behaviour_seed")
    for pair_id, members in sorted(pairs.items()):
        if sorted(m.role for m in members) != ["control", "fault"]:
            problems.append(f"{pair_id}: needs one fault and one control session")
            continue
        for name in shared:
            if getattr(members[0], name) != getattr(members[1], name):
                problems.append(f"{pair_id}: halves differ in {name}")
    seeds = Counter(s.behaviour_seed for s in plan.sessions)
    for s in plan.sessions:
        if seeds[s.behaviour_seed] > (2 if s.pair_id else 1):
            problems.append(f"slot {s.slot}: behaviour seed is shared outside its pair")
    return problems


def _check_persona_balance(plan: HiddenPlan, catalogue: Catalogue) -> list[str]:
    """Within each role, personas that could take its sessions differ by at most one."""
    problems: list[str] = []
    devices = {p.persona_id: set(p.devices) for p in catalogue.personas}
    for role in ROLES:
        sessions = [s for s in plan.sessions if s.role == role]
        used = {s.device for s in sessions}
        able = [p for p in sorted(devices) if devices[p] & used]
        if not able:
            continue
        counts = Counter(s.persona_id for s in sessions)
        low, high = min(counts[p] for p in able), max(counts[p] for p in able)
        if high - low > 1:
            problems.append(f"role {role}: personas are unbalanced ({low} to {high} sessions)")
    return problems


def _check_device_balance(plan: HiddenPlan, catalogue: Catalogue) -> list[str]:
    """Within each role, personas that use both devices get a fair share of its mobile visits.

    Fair means: within one of (that persona's sessions in the role) x (the mobile share of
    all such personas' sessions in the role).
    """
    problems: list[str] = []
    flexible = sorted(p.persona_id for p in catalogue.personas if set(p.devices) == {"desktop", "mobile"})
    for role in ROLES:
        sessions = [s for s in plan.sessions if s.role == role and s.persona_id in flexible]
        if not sessions:
            continue
        rate = Fraction(sum(s.device == "mobile" for s in sessions), len(sessions))
        for persona in flexible:
            mine = [s for s in sessions if s.persona_id == persona]
            on_mobile = sum(s.device == "mobile" for s in mine)
            if abs(on_mobile - len(mine) * rate) >= 1:
                problems.append(
                    f"role {role}: persona {persona} has {on_mobile} of {len(mine)} sessions on mobile, "
                    f"not a fair share ({float(rate):.0%})"
                )
    return problems


def _role_and_device_counts(plan: HiddenPlan) -> tuple[Counter[str], Counter[str]]:
    return Counter(s.role for s in plan.sessions), Counter(s.device for s in plan.sessions)


def _check_main(plan: HiddenPlan, catalogue: Catalogue, roles: Roles) -> list[str]:
    problems: list[str] = []
    by_role, by_device = _role_and_device_counts(plan)
    if dict(by_role) != MAIN_TOTALS or len(plan.sessions) != 500:
        problems.append(f"group sizes must be {MAIN_TOTALS}, found {dict(by_role)}")
    mobile_pairs = len({s.pair_id for s in plan.sessions if s.pair_id and s.device == "mobile"})
    if mobile_pairs != MAIN_MOBILE_PAIRS:
        problems.append(f"mobile pairs must be {MAIN_MOBILE_PAIRS}, found {mobile_pairs}")
    for kind, wanted in MOBILE_SINGLE_VISITS.items():
        found = sum(s.role == kind and s.device == "mobile" for s in plan.sessions)
        if found != wanted:
            problems.append(f"mobile {kind} visits must be {wanted}, found {found}")
    if by_device["mobile"] != MAIN_MOBILE or by_device["desktop"] != MAIN_DESKTOP:
        problems.append(
            f"devices must be {MAIN_MOBILE} mobile and {MAIN_DESKTOP} desktop, found {dict(by_device)}"
        )
    for family in roles.families:
        if family.fault is None:
            continue
        pairs = {s.pair_id for s in plan.sessions if s.fault_code == family.fault.code}
        on_mobile = {
            s.pair_id for s in plan.sessions if s.fault_code == family.fault.code and s.device == "mobile"
        }
        wanted = len(pairs) if family.fault.devices == ["mobile"] else MOBILE_PAIRS_PER_FAULT
        if len(on_mobile) != wanted:
            problems.append(f"{family.fault.code}: needs {wanted} mobile pairs, has {len(on_mobile)}")
    uses = Counter(s.scenario_id for s in plan.sessions)
    for scenario in catalogue.scenarios:
        found, kind = uses[scenario.scenario_id], roles.class_of(scenario.scenario_id)
        wanted_uses = {
            "fault_eligible": {2 * PAIRS_PER_FAULT_SCENARIO},
            "look_alike": {LOOK_ALIKE_RUNS},
            "chose_to_leave": {CHOSE_TO_LEAVE_RUNS},
            "ordinary": {1, 2},
        }[kind]
        if found not in wanted_uses:
            problems.append(f"{scenario.scenario_id}: used {found} times, needs {sorted(wanted_uses)}")
    twice = sum(1 for s in catalogue.scenarios if roles.class_of(s.scenario_id) == "ordinary"
                and uses[s.scenario_id] == 2)
    if twice != BASELINE_SECOND_RUNS:
        problems.append(f"{BASELINE_SECOND_RUNS} baseline scenarios must run twice, found {twice}")
    per_persona = Counter(s.persona_id for s in plan.sessions)
    for persona in catalogue.personas:
        if per_persona[persona.persona_id] < MIN_SESSIONS_PER_PERSONA:
            problems.append(
                f"persona {persona.persona_id}: needs at least {MIN_SESSIONS_PER_PERSONA} sessions, "
                f"has {per_persona[persona.persona_id]}"
            )
    return problems


def _check_smoke(plan: HiddenPlan, roles: Roles) -> list[str]:
    problems: list[str] = []
    by_role, by_device = _role_and_device_counts(plan)
    if dict(by_role) != SMOKE_TOTALS or len(plan.sessions) != 20:
        problems.append(f"group sizes must be {SMOKE_TOTALS}, found {dict(by_role)}")
    if any(s.family_id != SMOKE_FAMILY for s in plan.sessions):
        problems.append("the test run uses J03 only")
    eligible = set(roles.with_class(SMOKE_FAMILY, "fault_eligible"))
    if {s.scenario_id for s in plan.sessions if s.role == "fault"} != eligible:
        problems.append("the test run's pairs must cover all five fault scenarios")
    baseline = [s.scenario_id for s in plan.sessions if s.role == "baseline"]
    if len(set(baseline)) != len(baseline):
        problems.append("the test run's baseline visits must use different scenarios")
    mobile_pairs = len({s.pair_id for s in plan.sessions if s.pair_id and s.device == "mobile"})
    if mobile_pairs != SMOKE_MOBILE_PAIRS or by_device["mobile"] != SMOKE_MOBILE:
        problems.append(f"the test run needs {SMOKE_MOBILE_PAIRS} mobile pairs and {SMOKE_MOBILE} mobile sessions")
    if not any(s.persona_id == SMOKE_REQUIRED_PERSONA and s.pair_id and s.device == "desktop"
               for s in plan.sessions):
        problems.append(f"{SMOKE_REQUIRED_PERSONA} must be in a desktop pair")
    if len({s.persona_id for s in plan.sessions}) < SMOKE_MIN_PERSONAS:
        problems.append(f"the test run needs at least {SMOKE_MIN_PERSONAS} personas")
    return problems


def runnable_problems(plan: HiddenPlan, catalogue: Catalogue) -> list[str]:
    """The runner must refuse any plan for which this returns problems."""
    status = {s.scenario_id: s.status for s in catalogue.scenarios}
    waiting = sorted({s.scenario_id for s in plan.sessions if status.get(s.scenario_id) != "runnable"})
    return [f"{scenario}: needs future pages" for scenario in waiting]


# --- Running: kept apart from the plan ---


def bind(plan: HiddenPlan, run_id: str, session_ids: list[str], created_at: datetime) -> ExecutionRecord:
    """Link a plan to the run and session IDs that run creation issued."""
    if len(session_ids) != len(plan.sessions) or len(set(session_ids)) != len(session_ids):
        raise ValueError("need exactly one unique session ID per planned session")
    if created_at.tzinfo is None:
        raise ValueError("created_at needs a time zone")
    return ExecutionRecord(
        plan_sha256=plan.plan_sha256,
        run_id=run_id,
        created_at=created_at,
        session_ids=tuple(session_ids),
    )


def visible_records(plan: HiddenPlan, record: ExecutionRecord) -> list[VisibleSession]:
    """What agents may later see: only plain session ID, run ID and device values."""
    if record.plan_sha256 != plan.plan_sha256:
        raise ValueError("the execution record belongs to another plan")
    return visible_sessions(
        (session_id, record.run_id, plan.sessions[slot].device)
        for slot, session_id in enumerate(record.session_ids)
    )
