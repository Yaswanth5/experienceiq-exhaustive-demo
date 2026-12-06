"""Load and check the persona and scenario catalogue.

Hidden data: agents never receive these files or anything made from them, including
personas, goals, journey steps, scenario codes and family assignments.

The JSON files in data/personas and data/scenarios are the source of truth. They still
must never hold roles, faults, look-alike labels, seeds, pairs or true outcomes: those
belong only in the roles file and the answer key. The checker refuses such content as a
second line of defence, in case a file is ever shown by mistake.
"""

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, model_validator

from backend.config import PROJECT_ROOT
from backend.tracking import vocabulary
from backend.tracking.schemas import PageId

DATA_DIR = PROJECT_ROOT / "data"
FILES = {
    "personas": Path("personas/personas_v1.json"),
    "families": Path("scenarios/families_v1.json"),
    "scenarios": Path("scenarios/scenarios_v1.json"),
}
SITE_DIR = PROJECT_ROOT / "frontend" / "site" / "src"

# How the Financials page opens. Tests compare these with the site's own code.
FIRST_STATEMENT = "income_statement"
FIRST_PERIOD = "annual"
# Menu links and the page each one opens.
NAV_LINKS = {"nav.home": "home", "nav.financials": "financials", "nav.help": "support"}

PERSONA_IDS = [f"P{n:02d}" for n in range(1, 13)]
FAMILY_IDS = [f"J{n:02d}" for n in range(1, 17)]
MIN_SCENARIOS_PER_FAMILY = 7
MIN_SCENARIOS = 112

# Scenario codes avoid S, F, P and J, so no code can look like S1, F03, P06 or J03.
CODE_LETTERS = "ABCDEGHKMNQRTUVWXYZ23456789"

# Field names and words that would reveal the answer key. Names are compared in lower
# case with everything except letters removed, so "is_decoy" and "isDecoy" both match.
HIDDEN_NAMES = {
    "role", "roles", "isdecoy", "decoy", "lookalike", "friction", "frictioncode", "fault",
    "faultcode", "condition", "plantedcondition", "pair", "pairid", "seed", "rawseed",
    "masterseed", "trueoutcome", "outcome", "goalmet", "exitreason", "answer", "answerkey",
    "expectedsignals", "causecategory", "intensity", "group", "number", "designnumber",
}  # fmt: skip
HIDDEN_TEXT = re.compile(
    r"decoy|look-?alike|on purpose|deliberate|friction|\bfaults?\b|planted|matched|"
    r"control group|baseline|\bseeds?\b|answer key|give(s)? up|abandon|\bquit|\bstop|"
    r"\bleaves?\b|\bcancel|decides? not|\bF\d{2}\b|\bS[1-7]\b",
    re.IGNORECASE,
)
SENSITIVE_TEXT = re.compile(
    r"[\w.+-]+@[\w-]+\.[a-z]|eiq_rt_|sk-ant-|password\s*[:=]|https?://|BEGIN [A-Z ]*PRIVATE",
    re.IGNORECASE,
)


class CatalogueError(Exception):
    """The catalogue breaks one or more rules. `problems` lists every one found."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


Text = Annotated[str, StringConstraints(min_length=3, max_length=200)]
Ratio = Annotated[float, Field(ge=0, le=1)]
Control = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$")]
Device = Literal["desktop", "mobile"]
Statement = Literal["income_statement", "balance_sheet", "cash_flow"]
Period = Literal["annual", "quarterly"]
WhichPeriod = Literal["latest", "previous"]

# --- Personas ---


class Settings(Model):
    skill: Ratio
    patience: Ratio
    reading_speed_wpm: Annotated[int, Field(ge=50, le=800)]
    typing_speed_cpm: Annotated[int, Field(ge=30, le=600)]
    retry_chance: Ratio
    help_chance: Ratio
    leave_after_failures: Annotated[int, Field(ge=1, le=5)]


class Accessibility(Model):
    keyboard_first: bool
    reduced_motion: bool
    text_scale: Literal[1.0, 1.25, 1.5]


class Persona(Model):
    persona_id: Annotated[str, StringConstraints(pattern=r"^P(0[1-9]|1[0-2])$")]
    version: Literal[1]
    label: Text
    main_goal: Text
    style: Text
    settings: Settings
    devices: Annotated[list[Device], Field(min_length=1)]
    # How the persona changes the statement on each device. "tab_enter" means Tab, then
    # Enter. Nobody uses arrow keys for this: arrow keys are not an eligible selection.
    input: dict[Device, Literal["pointer", "tab_enter", "touch"]]
    accessibility: Accessibility
    note: Text | None = None

    @model_validator(mode="after")
    def _check(self) -> "Persona":
        if len(set(self.devices)) != len(self.devices):
            raise ValueError("devices are repeated")
        if set(self.input) != set(self.devices):
            raise ValueError("input must name exactly the persona's devices")
        if self.input.get("desktop", "pointer") not in ("pointer", "tab_enter"):
            raise ValueError("desktop input must be pointer or tab_enter")
        if self.input.get("mobile", "touch") != "touch":
            raise ValueError("mobile input must be touch")
        uses_keys = self.input.get("desktop") == "tab_enter"
        if self.accessibility.keyboard_first != uses_keys:
            raise ValueError("keyboard_first must match tab_enter on desktop")
        return self


# --- Families and scenarios ---


class GoTo(Model):
    do: Literal["go_to"]
    page: PageId
    via: Control


class ChooseStatement(Model):
    do: Literal["choose_statement"]
    statement: Statement
    input: Literal["eligible"]  # a pointer, a tap, or Tab then Enter


class ChoosePeriod(Model):
    do: Literal["choose_period"]
    period: Period


class FindFigure(Model):
    do: Literal["find_figure"]
    line: str
    period: WhichPeriod


class ComparePeriods(Model):
    do: Literal["compare_periods"]
    line: str
    periods: tuple[WhichPeriod, WhichPeriod]


Step = Annotated[
    GoTo | ChooseStatement | ChoosePeriod | FindFigure | ComparePeriods,
    Field(discriminator="do"),
]


class Family(Model):
    family_id: Annotated[str, StringConstraints(pattern=r"^J(0[1-9]|1[0-6])$")]
    version: Literal[1]
    name: Text
    goal: Text
    pages: Annotated[list[PageId], Field(min_length=1)]
    controls: Annotated[list[Control], Field(min_length=1)]


class Scenario(Model):
    scenario_id: Annotated[
        str, StringConstraints(pattern=rf"^J(0[1-9]|1[0-6])-[{CODE_LETTERS}]{{4}}$")
    ]
    version: Literal[1]
    family_id: str
    goal: Text
    start_page: PageId
    pages: Annotated[list[PageId], Field(min_length=1)]
    controls: Annotated[list[Control], Field(min_length=1)]
    status: Literal["runnable", "needs_future_pages"]
    missing_pages: list[PageId]
    steps: list[Step]


class PersonaFile(Model):
    catalogue: Literal["personas"]
    data_class: Literal["simulated"]
    version: Literal[1]
    about: Text
    personas: list[Persona]


class FamilyFile(Model):
    catalogue: Literal["families"]
    data_class: Literal["simulated"]
    version: Literal[1]
    about: Text
    families: list[Family]


class ScenarioFile(Model):
    catalogue: Literal["scenarios"]
    data_class: Literal["simulated"]
    version: Literal[1]
    about: Text
    scenarios: list[Scenario]


@dataclass(frozen=True)
class Site:
    """What the website offers today, read from the site's own files."""

    pages: frozenset[str]
    controls: frozenset[str]  # tracked by the site and allowed by the event API
    lines: dict[str, frozenset[str]]  # statement -> its line names


@dataclass(frozen=True)
class Catalogue:
    personas: tuple[Persona, ...]
    families: tuple[Family, ...]
    scenarios: tuple[Scenario, ...]
    sha256: str = ""  # hash of exactly the content that was checked; set by load_catalogue

    def runnable(self) -> tuple[Scenario, ...]:
        return tuple(s for s in self.scenarios if s.status == "runnable")


def read_site() -> Site:
    contract = json.loads((SITE_DIR / "tracker" / "contract.json").read_text(encoding="utf-8"))
    data = json.loads((SITE_DIR / "data" / "zvq7.json").read_text(encoding="utf-8"))
    latest = data["annual"][0]
    return Site(
        pages=frozenset(contract["pages"]),
        controls=frozenset(contract["elements"]) & vocabulary.ELEMENTS,
        lines={name: frozenset(latest[name]) for name in ("income_statement", "balance_sheet",
                                                          "cash_flow")},
    )


def canonical(value: Any) -> bytes:
    """One fixed byte form of parsed JSON: sorted keys, no spaces."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def canonical_sha256(documents: list[Any]) -> str:
    """Hash of parsed files, so a change of line endings or spacing does not change it."""
    return hashlib.sha256(canonical(documents)).hexdigest()


def load_catalogue(data_dir: Path = DATA_DIR) -> Catalogue:
    """Read and check all three files. Raises CatalogueError listing every problem."""
    problems: list[str] = []
    parsed: dict[str, Any] = {}
    documents: list[Any] = []
    for name, (model, path) in {
        "personas": (PersonaFile, FILES["personas"]),
        "families": (FamilyFile, FILES["families"]),
        "scenarios": (ScenarioFile, FILES["scenarios"]),
    }.items():
        text = (data_dir / path).read_text(encoding="utf-8")
        try:
            document = json.loads(text)
        except json.JSONDecodeError as error:
            problems.append(f"{path.as_posix()}: not valid JSON (line {error.lineno})")
            continue
        documents.append(document)
        problems += [f"{path.as_posix()}: {p}" for p in _hidden_content(document)]
        try:
            parsed[name] = model.model_validate_json(text)
        except ValidationError as error:
            for item in error.errors():
                where = ".".join(str(part) for part in item["loc"])
                problems.append(f"{path.as_posix()}: {where}: {item['msg']}")
    if problems:
        raise CatalogueError(problems)
    catalogue = Catalogue(
        personas=tuple(parsed["personas"].personas),
        families=tuple(parsed["families"].families),
        scenarios=tuple(parsed["scenarios"].scenarios),
        sha256=canonical_sha256(documents),
    )
    problems = check(catalogue, read_site())
    if problems:
        raise CatalogueError(problems)
    return catalogue


def _hidden_content(value: Any, where: str = "") -> list[str]:
    """Answer-key names and words, and anything that looks like a secret or a person."""
    found: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            if re.sub(r"[^a-z]", "", key.lower()) in HIDDEN_NAMES:
                found.append(f"{where}{key}: hidden field name")
            found += _hidden_content(item, f"{where}{key}.")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            found += _hidden_content(item, f"{where}{index}.")
    elif isinstance(value, str):
        if HIDDEN_TEXT.search(value):
            found.append(f"{where.rstrip('.')}: text hints at a hidden role")
        if SENSITIVE_TEXT.search(value):
            found.append(f"{where.rstrip('.')}: text looks like a secret or contact detail")
    return found


def check(catalogue: Catalogue, site: Site) -> list[str]:
    """Rules across files. Returns every problem found; an empty list means it is valid."""
    problems: list[str] = []
    problems += _check_personas(catalogue.personas)
    families = {f.family_id: f for f in catalogue.families}
    problems += _check_families(catalogue.families, site)
    problems += _check_scenarios(catalogue.scenarios, families, site)
    return problems


def _repeats(values: list[str]) -> list[str]:
    return sorted({v for v in values if values.count(v) > 1})


def _check_personas(personas: tuple[Persona, ...]) -> list[str]:
    problems: list[str] = []
    ids = [p.persona_id for p in personas]
    for repeated in _repeats(ids):
        problems.append(f"persona {repeated}: ID is used more than once")
    if sorted(ids) != PERSONA_IDS:
        problems.append(f"personas must be exactly {PERSONA_IDS[0]} to {PERSONA_IDS[-1]}")
    for repeated in _repeats([p.label for p in personas]):
        problems.append(f"persona label {repeated!r} is used more than once")
    behaviours = [p.model_dump_json(include={"settings", "devices", "input", "accessibility"})
                  for p in personas]
    if _repeats(behaviours):
        problems.append("two personas behave exactly alike")
    for p in personas:
        if p.persona_id == "P10" and p.devices != ["mobile"]:
            problems.append("persona P10: must be mobile only")
    return problems


def _check_families(families: tuple[Family, ...], site: Site) -> list[str]:
    problems: list[str] = []
    ids = [f.family_id for f in families]
    for repeated in _repeats(ids):
        problems.append(f"family {repeated}: ID is used more than once")
    if sorted(ids) != FAMILY_IDS:
        problems.append(f"families must be exactly {FAMILY_IDS[0]} to {FAMILY_IDS[-1]}")
    for repeated in _repeats([f.name for f in families]):
        problems.append(f"family name {repeated!r} is used more than once")
    for f in families:
        if _repeats(f.pages) or _repeats(f.controls):
            problems.append(f"family {f.family_id}: a page or control is listed twice")
        if set(f.pages) <= site.pages:  # its pages exist, so its controls must too
            for control in sorted(set(f.controls) - site.controls):
                problems.append(f"family {f.family_id}: control {control} is not on the site")
    return problems


def _check_scenarios(
    scenarios: tuple[Scenario, ...], families: dict[str, Family], site: Site
) -> list[str]:
    problems: list[str] = []
    ids = [s.scenario_id for s in scenarios]
    for repeated in _repeats(ids):
        problems.append(f"scenario {repeated}: ID is used more than once")
    for repeated in _repeats([s.goal for s in scenarios]):
        problems.append(f"scenario goal {repeated!r} is used more than once")
    if len(scenarios) < MIN_SCENARIOS:
        problems.append(f"at least {MIN_SCENARIOS} scenarios are needed, found {len(scenarios)}")
    if ids != sorted(ids):
        problems.append("scenarios must be listed in code order, so the order reveals nothing")
    for family_id in families:
        count = sum(s.family_id == family_id for s in scenarios)
        if count < MIN_SCENARIOS_PER_FAMILY:
            problems.append(f"family {family_id}: needs at least 7 scenarios, has {count}")
    j03 = [s for s in scenarios if s.family_id == "J03"]
    if len(j03) != 7 or any(s.status != "runnable" for s in j03):
        problems.append("J03 must have exactly 7 scenarios, all runnable")
    for s in scenarios:
        problems += [f"scenario {s.scenario_id}: {p}" for p in _scenario_problems(s, families, site)]
    return problems


def _scenario_problems(s: Scenario, families: dict[str, Family], site: Site) -> list[str]:
    family = families.get(s.family_id)
    if family is None:
        return [f"family {s.family_id} does not exist"]
    problems: list[str] = []
    if not s.scenario_id.startswith(f"{s.family_id}-"):
        problems.append("code does not start with its family")
    if _repeats(s.pages) or _repeats(s.controls):
        problems.append("a page or control is listed twice")
    if s.start_page not in s.pages:
        problems.append(f"start page {s.start_page} is not in its pages")
    for page in sorted(set(s.pages) - set(family.pages)):
        problems.append(f"page {page} is not one of its family's pages")
    for control in sorted(set(s.controls) - set(family.controls)):
        problems.append(f"control {control} is not one of its family's controls")
    missing_pages = sorted(set(s.pages) - site.pages)
    if s.missing_pages != missing_pages:
        problems.append(f"missing_pages should be {missing_pages}")
    can_run = not missing_pages and set(s.controls) <= site.controls
    if (s.status == "runnable") != can_run:
        expected = "runnable" if can_run else "needs_future_pages"
        problems.append(f"status should be {expected}")
    if s.status == "needs_future_pages" and s.steps:
        problems.append("steps are only written for runnable scenarios")
    if s.status == "runnable":
        problems += _step_problems(s, site)
    return problems


def _step_problems(s: Scenario, site: Site) -> list[str]:
    """Walk the steps the way the site behaves, starting from how Financials opens."""
    if not s.steps:
        return ["a runnable scenario needs steps"]
    problems: list[str] = []
    page, statement, period = s.start_page, FIRST_STATEMENT, FIRST_PERIOD
    pages, controls = {page}, set()
    tab_chosen = False
    for number, step in enumerate(s.steps, start=1):
        where = f"step {number}"
        if isinstance(step, GoTo):
            if NAV_LINKS.get(step.via) != step.page:
                problems.append(f"{where}: {step.via} does not open {step.page}")
            page = step.page
            pages.add(page)
            controls.add(step.via)
            if page == "financials":  # each visit opens the same way
                statement, period = FIRST_STATEMENT, FIRST_PERIOD
            continue
        if page != "financials":
            problems.append(f"{where}: needs the financials page, but is on {page}")
            continue
        if isinstance(step, ChooseStatement):
            if step.statement == statement:
                problems.append(f"{where}: {step.statement} is already showing, so nothing changes")
            statement = step.statement
            tab_chosen = True
            controls.add(f"fin.tab.{step.statement}")
        elif isinstance(step, ChoosePeriod):
            if step.period == period:
                problems.append(f"{where}: {step.period} is already showing, so nothing changes")
            period = step.period
            controls.add(f"fin.period.{step.period}")
        else:
            if step.line not in site.lines[statement]:
                problems.append(f"{where}: {statement} has no line {step.line}")
            if isinstance(step, ComparePeriods) and step.periods[0] == step.periods[1]:
                problems.append(f"{where}: needs two different periods")
            controls.add("fin.table")
        if s.family_id == "J03" and not tab_chosen and not isinstance(step, ChooseStatement):
            problems.append(f"{where}: comes before any statement tab is chosen")
    if s.family_id == "J03" and not tab_chosen:
        problems.append("never chooses a different statement tab")
    if controls != set(s.controls):
        problems.append(f"controls should be exactly {sorted(controls)}")
    if pages != set(s.pages):
        problems.append(f"pages should be exactly {sorted(pages)}")
    for control in sorted(controls - site.controls):
        problems.append(f"control {control} is not on the site")
    return problems
