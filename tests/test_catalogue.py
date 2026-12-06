"""The persona and scenario catalogue: real files, and copies broken on purpose."""

import ast
import copy
import hashlib
import json
import re
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from backend.config import PROJECT_ROOT
from backend.simulation import catalogue as cat
from backend.simulation.catalogue import (
    DATA_DIR,
    FILES,
    ChooseStatement,
    CatalogueError,
    GoTo,
    load_catalogue,
)

Docs = dict[str, Any]


@pytest.fixture(scope="module")
def real() -> cat.Catalogue:
    return load_catalogue()


@pytest.fixture(scope="module")
def originals() -> Docs:
    return {
        name: json.loads((cat.DATA_DIR / path).read_text(encoding="utf-8"))
        for name, path in cat.FILES.items()
    }


def problems_after(tmp_path: Path, originals: Docs, change: Callable[[Docs], None]) -> list[str]:
    docs = copy.deepcopy(originals)
    change(docs)
    for name, path in cat.FILES.items():
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(docs[name], indent=2), encoding="utf-8")
    try:
        load_catalogue(tmp_path)
    except CatalogueError as error:
        return error.problems
    return []


def j03(docs: Docs) -> list[dict[str, Any]]:
    return [s for s in docs["scenarios"]["scenarios"] if s["family_id"] == "J03"]


def other(docs: Docs) -> dict[str, Any]:
    return next(s for s in docs["scenarios"]["scenarios"] if s["family_id"] != "J03")


def persona(docs: Docs, persona_id: str) -> dict[str, Any]:
    return next(p for p in docs["personas"]["personas"] if p["persona_id"] == persona_id)


# --- The real catalogue ---


def test_counts(real: cat.Catalogue) -> None:
    assert len(real.personas) == 12
    assert len(real.families) == 16
    assert len(real.scenarios) >= 112
    assert len({p.persona_id for p in real.personas}) == 12
    assert len({s.scenario_id for s in real.scenarios}) == len(real.scenarios)
    for family in real.families:
        assert sum(s.family_id == family.family_id for s in real.scenarios) >= 7


def test_only_j03_can_run_today(real: cat.Catalogue) -> None:
    runnable = real.runnable()
    assert len(runnable) == 7 and {s.family_id for s in runnable} == {"J03"}
    for s in real.scenarios:
        if s.family_id != "J03":
            assert s.status == "needs_future_pages" and s.missing_pages and not s.steps


def test_every_j03_scenario_starts_by_choosing_a_different_statement(real: cat.Catalogue) -> None:
    for s in real.runnable():
        first = next(step for step in s.steps if not isinstance(step, GoTo))
        assert isinstance(first, ChooseStatement), s.scenario_id
        assert first.statement != cat.FIRST_STATEMENT and first.input == "eligible"


def test_p10_is_mobile_only_and_keyboard_users_press_tab_then_enter(real: cat.Catalogue) -> None:
    by_id = {p.persona_id: p for p in real.personas}
    assert by_id["P10"].devices == ["mobile"]
    keyboard = {p.persona_id for p in real.personas if p.accessibility.keyboard_first}
    assert keyboard == {"P06", "P11"}
    assert all(by_id[k].input["desktop"] == "tab_enter" for k in keyboard)
    assert by_id["P11"].accessibility.reduced_motion and by_id["P11"].note


def test_what_the_checker_assumes_matches_the_site() -> None:
    statements = (cat.SITE_DIR / "components" / "Statements.tsx").read_text(encoding="utf-8")
    # Without the approved "keep selection" fix (demo V2), nothing is kept and these apply.
    assert f'useState<StatementId>(kept?.statement ?? "{cat.FIRST_STATEMENT}")' in statements
    assert f'useState<PeriodId>(kept?.period ?? "{cat.FIRST_PERIOD}")' in statements
    # T2 keeps choices per company (release 1.1); without the fix nothing is read from the memory.
    assert "const kept = keep ? remembered.get(COMPANY.ticker) : undefined;" in statements
    routes = (cat.SITE_DIR / "routes.ts").read_text(encoding="utf-8")
    found = dict(re.findall(r'path: "/(\w+)", label: "\w+", trackId: "([\w.]+)"', routes))
    assert {track: page for page, track in found.items()} == cat.NAV_LINKS


def test_codes_reveal_nothing(real: cat.Catalogue, originals: Docs) -> None:
    codes = [s.scenario_id for s in real.scenarios]
    assert codes == sorted(codes)  # listed by code, not by design order
    for code in codes:
        assert not re.search(r"[SFPJ]", code.split("-")[1]), code
    text = json.dumps(originals)
    assert not re.search(r"\bJ\d{2}-S\d\b|\bF\d{2}\b", text)


def test_files_hold_no_hidden_or_sensitive_content(originals: Docs) -> None:
    for name, doc in originals.items():
        assert cat._hidden_content(doc) == [], name


def test_catalogue_files_are_tracked_and_generated_data_is_not() -> None:
    def ignored(path: str) -> bool:
        result = subprocess.run(
            ["git", "check-ignore", "-q", path], cwd=PROJECT_ROOT, check=False
        )
        return result.returncode == 0

    for path in cat.FILES.values():
        assert not ignored(f"data/{path.as_posix()}")
    for path in ("data/events/x.json", "data/sessions/x.json", "data/answer_key/x.json",
                 "data/backups/x.sqlite", "output/x.png"):  # fmt: skip
        assert ignored(path), path


def test_simulation_code_never_touches_the_answer_key() -> None:
    for file in (PROJECT_ROOT / "backend" / "simulation").rglob("*.py"):
        tree = ast.parse(file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            assert not any("evaluation" in n or "answer" in n for n in names), file


# --- Copies broken on purpose: each must be refused with a clear reason ---


def first_j03(docs: Docs) -> dict[str, Any]:
    return next(s for s in j03(docs) if s["start_page"] == "financials")


def j03_steps(*steps: dict[str, Any], controls: list[str] | None = None):  # type: ignore[no-untyped-def]
    def change(docs: Docs) -> None:
        s = first_j03(docs)
        s["steps"] = list(steps)
        if controls is not None:
            s["controls"] = controls

    return change


def tab(statement: str, how: str = "eligible") -> dict[str, Any]:
    return {"do": "choose_statement", "statement": statement, "input": how}


def figure(line: str) -> dict[str, Any]:
    return {"do": "find_figure", "line": line, "period": "latest"}


def remove_last_other(docs: Docs) -> None:
    items = docs["scenarios"]["scenarios"]
    items.remove(next(s for s in reversed(items) if s["family_id"] == "J16"))


BROKEN: dict[str, tuple[Callable[[Docs], None], str]] = {
    # personas
    "repeated persona ID": (
        lambda d: d["personas"]["personas"][1].update(persona_id="P01"),
        "persona P01: ID is used more than once",
    ),
    "eleven personas": (
        lambda d: d["personas"]["personas"].pop(),
        "personas must be exactly P01 to P12",
    ),
    "P10 also on desktop": (
        lambda d: persona(d, "P10").update(
            devices=["desktop", "mobile"], input={"desktop": "pointer", "mobile": "touch"}
        ),
        "persona P10: must be mobile only",
    ),
    "arrow keys as a persona's input": (
        lambda d: persona(d, "P06")["input"].update(desktop="arrow_keys"),
        "personas.5.input.desktop",
    ),
    "keyboard flag that does not match input": (
        lambda d: persona(d, "P06")["accessibility"].update(keyboard_first=False),
        "keyboard_first must match tab_enter",
    ),
    "two personas that behave alike": (
        lambda d: persona(d, "P02").update(
            {k: copy.deepcopy(persona(d, "P01")[k])
             for k in ("settings", "devices", "input", "accessibility")}  # fmt: skip
        ),
        "two personas behave exactly alike",
    ),
    "skill above 1": (
        lambda d: persona(d, "P01")["settings"].update(skill=1.5),
        "settings.skill",
    ),
    # families
    "repeated family ID": (
        lambda d: d["families"]["families"][1].update(family_id="J01"),
        "family J01: ID is used more than once",
    ),
    "page that the API does not know": (
        lambda d: d["families"]["families"][0]["pages"].append("portfolio"),
        "families.0.pages.3",
    ),
    "runnable family with a control the site lacks": (
        lambda d: next(f for f in d["families"]["families"] if f["family_id"] == "J03")[
            "controls"
        ].append("fin.tab.notes"),
        "family J03: control fin.tab.notes is not on the site",
    ),
    # scenario references and status
    "unknown family": (
        lambda d: other(d).update(family_id="J99"),
        "family J99 does not exist",
    ),
    "page outside its family": (
        lambda d: first_j03(d)["pages"].append("support"),
        "page support is not one of its family's pages",
    ),
    "control outside its family": (
        lambda d: first_j03(d)["controls"].append("fin.tab.notes"),
        "control fin.tab.notes is not one of its family's controls",
    ),
    "future scenario marked runnable": (
        lambda d: other(d).update(status="runnable"),
        "status should be needs_future_pages",
    ),
    "J03 scenario marked not runnable": (
        lambda d: first_j03(d).update(status="needs_future_pages"),
        "J03 must have exactly 7 scenarios, all runnable",
    ),
    "wrong missing pages": (
        lambda d: other(d).update(missing_pages=[]),
        "missing_pages should be",
    ),
    "steps for a future scenario": (
        lambda d: other(d).update(steps=[figure("cash")]),
        "steps are only written for runnable scenarios",
    ),
    "unused control listed": (
        lambda d: first_j03(d)["controls"].append("nav.financials"),
        "controls should be exactly",
    ),
    "menu link to the wrong page": (
        lambda d: next(s for s in j03(d) if s["start_page"] == "home")["steps"][0].update(
            via="nav.help"
        ),
        "nav.help does not open financials",
    ),
    # J03: an eligible statement-tab choice must come first
    "first tab is the one already showing": (
        j03_steps(tab("income_statement"), figure("netIncome"),
                  controls=["fin.tab.income_statement", "fin.table"]),
        "income_statement is already showing, so nothing changes",
    ),
    "arrow keys for the tab": (
        j03_steps(tab("cash_flow", "arrow_keys"), figure("closingCash"),
                  controls=["fin.tab.cash_flow", "fin.table"]),
        "input",
    ),
    "no tab chosen at all": (
        j03_steps(figure("netIncome"), controls=["fin.table"]),
        "never chooses a different statement tab",
    ),
    "period changed before any tab": (
        j03_steps({"do": "choose_period", "period": "quarterly"}, tab("balance_sheet"),
                  figure("cash"),
                  controls=["fin.period.quarterly", "fin.tab.balance_sheet", "fin.table"]),
        "step 1: comes before any statement tab is chosen",
    ),
    "line that the statement lacks": (
        j03_steps(tab("balance_sheet"), figure("revenue"),
                  controls=["fin.tab.balance_sheet", "fin.table"]),
        "balance_sheet has no line revenue",
    ),
    "comparing a period with itself": (
        j03_steps(tab("cash_flow"),
                  {"do": "compare_periods", "line": "operatingCash",
                   "periods": ["latest", "latest"]},
                  controls=["fin.tab.cash_flow", "fin.table"]),
        "needs two different periods",
    ),
    # hidden roles and answers
    "role field on a scenario": (
        lambda d: other(d).update(role="decoy"),
        "role: hidden field name",
    ),
    "look-alike flag in another spelling": (
        lambda d: persona(d, "P01")["settings"].update(isDecoy=True),
        "isDecoy: hidden field name",
    ),
    "seed at the top of a file": (
        lambda d: d["families"].update(master_seed=7),
        "master_seed: hidden field name",
    ),
    "goal that gives the role away": (
        lambda d: other(d).update(goal="Switch tabs quickly on purpose."),
        "text hints at a hidden role",
    ),
    "fault code in a goal": (
        lambda d: other(d).update(goal="Meet the F03 tab problem."),
        "text hints at a hidden role",
    ),
    "design number in a goal": (
        lambda d: other(d).update(goal="Same as S6, with tabs."),
        "text hints at a hidden role",
    ),
    "leaving by choice in a goal": (
        lambda d: other(d).update(goal="Read one figure, then leave."),
        "text hints at a hidden role",
    ),
    # identifiers and order
    "code that looks like a design number": (
        lambda d: first_j03(d).update(scenario_id="J03-S6AB"),
        "scenario_id",
    ),
    "repeated scenario code": (
        lambda d: j03(d)[1].update(scenario_id=j03(d)[0]["scenario_id"]),
        "ID is used more than once",
    ),
    "repeated goal": (
        lambda d: j03(d)[1].update(goal=j03(d)[0]["goal"]),
        "is used more than once",
    ),
    "shuffled order": (
        lambda d: d["scenarios"]["scenarios"].reverse(),
        "scenarios must be listed in code order",
    ),
    "too few scenarios": (
        remove_last_other,
        "family J16: needs at least 7 scenarios, has 6",
    ),
    # data class, secrets and people
    "real data": (
        lambda d: d["personas"].update(data_class="real"),
        "data_class",
    ),
    "email address": (
        lambda d: persona(d, "P01").update(note="Write to someone@example.com for help."),
        "text looks like a secret or contact detail",
    ),
    "token": (
        lambda d: persona(d, "P01").update(note="eiq_rt_" + "a" * 43),
        "text looks like a secret or contact detail",
    ),
    "extra field": (
        lambda d: persona(d, "P01").update(nickname="Sam"),
        "nickname",
    ),
}


@pytest.mark.parametrize("name", BROKEN)
def test_broken_copy_is_refused(tmp_path: Path, originals: Docs, name: str) -> None:
    change, expected = BROKEN[name]
    problems = problems_after(tmp_path, originals, change)
    assert any(expected in p for p in problems), problems


def test_unchanged_copy_is_accepted(tmp_path: Path, originals: Docs) -> None:
    assert problems_after(tmp_path, originals, lambda d: None) == []


def test_every_problem_is_listed_at_once(tmp_path: Path, originals: Docs) -> None:
    def two_faults(docs: Docs) -> None:
        persona(docs, "P10").update(
            devices=["desktop", "mobile"], input={"desktop": "pointer", "mobile": "touch"}
        )
        other(docs).update(status="runnable")

    problems = problems_after(tmp_path, originals, two_faults)
    assert any("P10" in p for p in problems)
    assert any("status should be" in p for p in problems)


# --- Broken JSON gives listed problems, not a crash (D9) ---


@pytest.mark.parametrize("name", ["personas", "families", "scenarios"])
def test_broken_json_is_listed_as_a_problem(tmp_path: Path, name: str) -> None:
    for path in FILES.values():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(DATA_DIR / path, tmp_path / path)
    (tmp_path / FILES[name]).write_text('{"catalogue": "x",\n  oops', encoding="utf-8")
    with pytest.raises(CatalogueError) as caught:
        load_catalogue(tmp_path)
    assert caught.value.problems == [f"{FILES[name].as_posix()}: not valid JSON (line 2)"]


def test_catalogue_hash_covers_exactly_the_checked_files(tmp_path: Path) -> None:
    # Worked out here from the three files, in FILES order, without the code under test.
    docs = [json.loads((DATA_DIR / path).read_text(encoding="utf-8")) for path in FILES.values()]
    text = json.dumps(docs, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    assert load_catalogue().sha256 == hashlib.sha256(text.encode()).hexdigest()
    # Other files next to the catalogue, such as the roles file, are not part of it.
    for path in FILES.values():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(DATA_DIR / path, tmp_path / path)
    (tmp_path / "scenarios" / "notes.json").write_text('{"x": 1}', encoding="utf-8")
    (tmp_path / "hidden").mkdir()
    (tmp_path / "hidden" / "roles_v1.json").write_text('{"y": 2}', encoding="utf-8")
    assert load_catalogue(tmp_path).sha256 == hashlib.sha256(text.encode()).hexdigest()
