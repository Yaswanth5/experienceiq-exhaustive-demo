"""What agents may see, and what hidden code may be reached from where."""

import ast
import hashlib
import json
import re
import secrets
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pytest

from backend.config import PROJECT_ROOT
from backend.simulation import visible
from backend.simulation.plan import (
    ExecutionRecord,
    HiddenPlan,
    bind,
    build_plan,
    visible_records,
)
from backend.simulation.seeds import MasterSeed
from backend.simulation.visible import VISIBLE_FIELDS, VisibleSession

SEED = MasterSeed.for_tests(1)
BACKEND = PROJECT_ROOT / "backend"
SIMULATION = BACKEND / "simulation"
# Agents never receive the catalogue either (personas, goals, steps, codes, families).
# The smoke runner reads the plan, so it is hidden too: nothing else may import it.
HIDDEN_MODULES = {"seeds", "roles", "plan", "catalogue", "runner"}
ID_LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"


def random_id(prefix: str) -> str:
    return prefix + "".join(secrets.choice(ID_LETTERS) for _ in range(26))


Bound = tuple[HiddenPlan, ExecutionRecord, list[VisibleSession]]


@pytest.fixture(scope="module", params=["smoke-20-v3", "standard-500-v3"])
def bound(request: pytest.FixtureRequest) -> Bound:
    plan = build_plan(SEED, request.param)
    record = bind(plan, random_id("RUN-"), [random_id("SES-") for _ in plan.sessions],
                  datetime(2026, 12, 4, tzinfo=UTC))  # fmt: skip
    return plan, record, visible_records(plan, record)


# --- Exactly three visible fields ---


def test_visible_record_has_exactly_three_fields() -> None:
    assert tuple(VisibleSession.model_fields) == VISIBLE_FIELDS == ("session_id", "run_id", "device")
    with pytest.raises(ValueError):
        VisibleSession.model_validate(
            {"session_id": random_id("SES-"), "run_id": random_id("RUN-"), "device": "mobile",
             "persona_id": "P10"}  # fmt: skip
        )


def test_visible_records_leak_nothing(bound: Bound) -> None:
    plan, _record, records = bound
    rows = [json.loads(r.model_dump_json()) for r in records]
    assert all(list(row) == list(VISIBLE_FIELDS) for row in rows)
    text = json.dumps(rows)
    hidden = {SEED.export_for_answer_key(), SEED.fingerprint(), "medium", "PAIR-"}
    for s in plan.sessions:
        hidden |= {s.behaviour_seed, s.scenario_id, s.run_code, s.role, s.persona_id}
        if s.fault_code:
            hidden.add(s.fault_code)
    for value in hidden:
        assert value not in text, value
    assert not re.search(r"\b(J\d{2}|P\d{2}|F\d{2})\b", text)


def test_visible_order_is_not_run_order(bound: Bound) -> None:
    _plan, _record, records = bound
    ids = [r.session_id for r in records]
    assert ids == sorted(ids)  # sorted by random ID, so position says nothing


def test_both_halves_of_a_pair_look_alike_to_agents(bound: Bound) -> None:
    plan, record, records = bound
    by_id = {r.session_id: r for r in records}
    halves: dict[str, list[dict[str, str]]] = {}
    for slot, session_id in enumerate(record.session_ids):
        pair = plan.sessions[slot].pair_id
        if pair is not None:
            halves.setdefault(pair, []).append(by_id[session_id].model_dump(exclude={"session_id"}))
    assert halves and all(len(v) == 2 and v[0] == v[1] for v in halves.values())


def test_visible_module_imports_nothing_hidden() -> None:
    allowed = {"collections.abc", "typing", "pydantic", "backend.tracking.schemas"}
    tree = ast.parse(Path(visible.__file__).read_text(encoding="utf-8"))
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            found.add(node.module or "")
    assert found <= allowed, found - allowed


# --- Hidden code and files cannot be reached from elsewhere ---


def imports_of(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
            names |= {f"{node.module}.{alias.name}" for alias in node.names}
    return names


def reaches_hidden(names: set[str]) -> bool:
    return any(
        name == f"backend.simulation.{m}" or name.startswith(f"backend.simulation.{m}.")
        for name in names
        for m in HIDDEN_MODULES
    )


def test_hidden_modules_are_imported_only_by_simulation_code() -> None:
    for path in BACKEND.rglob("*.py"):
        parts = path.relative_to(BACKEND).parts
        # demo_v2 holds demo V2's own hidden plan and scorer; tests/test_demo_v2.py checks that no
        # agent-side code imports it.
        hidden_side = parts[0] in ("evaluation", "demo_v2") or (
            parts[0] == "simulation" and path.stem in HIDDEN_MODULES
        )
        if hidden_side:
            continue
        assert not reaches_hidden(imports_of(path)), path


def test_the_guard_notices_a_hidden_import() -> None:
    assert reaches_hidden({"backend.simulation.plan"})
    assert reaches_hidden({"backend.simulation.seeds.MasterSeed"})
    assert reaches_hidden({"backend.simulation", "backend.simulation.roles"})
    assert reaches_hidden({"backend.simulation.catalogue.load_catalogue"})
    assert reaches_hidden({"backend.simulation.runner"})
    assert not reaches_hidden({"backend.simulation.visible", "backend.tracking.schemas"})


def test_hidden_modules_never_touch_the_answer_key() -> None:
    for name in HIDDEN_MODULES | {"visible", "catalogue"}:
        names = imports_of(SIMULATION / f"{name}.py")
        assert not any("evaluation" in n or "answer" in n for n in names), name


CODE_FILES = [*BACKEND.rglob("*.py"), *(PROJECT_ROOT / "frontend" / "site" / "src").rglob("*.*")]
# A file name, or the data folder used as a path: "hidden/x", or "hidden" / x.
ROLES_FILE_NAMES = re.compile(r"roles_v\d|data/hidden|[\"']hidden([\\/]|[\"']\s*/)")
CATALOGUE_FILE_NAMES = re.compile(
    r"(personas|families|scenarios)_v\d|data/(personas|scenarios)"
    r"|[\"'](personas|scenarios)([\\/]|[\"']\s*/)"
)


def test_only_the_roles_module_names_the_hidden_file() -> None:
    for path in CODE_FILES:
        if path == SIMULATION / "roles.py":
            continue
        assert not ROLES_FILE_NAMES.search(path.read_text(encoding="utf-8", errors="replace")), path


def test_only_the_catalogue_module_names_the_catalogue_files() -> None:
    for path in CODE_FILES:
        if path == SIMULATION / "catalogue.py":
            continue
        assert not CATALOGUE_FILE_NAMES.search(path.read_text(encoding="utf-8", errors="replace")), path


def test_the_file_name_guards_notice_every_spelling() -> None:
    for text in ('Path("personas/personas_v1.json")', '"scenarios/scenarios_v1.json"',
                 "families_v2", "data/personas", 'DATA_DIR / "scenarios" / name',
                 "open('scenarios/x.json')"):  # fmt: skip
        assert CATALOGUE_FILE_NAMES.search(text), text
    for text in ('Path("hidden/roles_v1.json")', "roles_v2", 'DATA_DIR / "hidden" / name'):
        assert ROLES_FILE_NAMES.search(text), text
    for text in ("persona_id", "scenario_id", "load_catalogue()", "hidden data", "scenarios.py"):
        assert not CATALOGUE_FILE_NAMES.search(text) and not ROLES_FILE_NAMES.search(text), text


# Every way code could read a seed's value: the export, the key, the hidden slots, state.
SEED_REVEALERS = re.compile(r"export_for_answer_key|\._key\(|_MasterSeed__|__getstate__")


def test_only_the_seed_module_can_reveal_a_seed() -> None:
    for path in BACKEND.rglob("*.py"):
        if path == SIMULATION / "seeds.py":
            continue
        assert not SEED_REVEALERS.search(path.read_text(encoding="utf-8")), path


def test_the_seed_guard_notices_every_way_in() -> None:
    for line in ("seed.export_for_answer_key()", "hmac.new(seed._key(), m, h)",
                 "seed._MasterSeed__value", "seed.__getstate__()"):  # fmt: skip
        assert SEED_REVEALERS.search(line), line
    assert not SEED_REVEALERS.search("seed.fingerprint(); api_key(x); self._keys")


# The existing answer-key guard, the helpers it uses, and the code it guards, pinned by
# content (line endings ignored). Any change, or any new file under backend/evaluation, fails here and needs a
# deliberate, reviewed update of this list.
GUARDED = {
    "tests/test_answer_key_isolation.py": "98e569e4283ed1ab513cbc2c130fe3aad82504bc96804d1c67f4848ff3aaed3f",
    "tests/event_helpers.py": "0bb9810238807f7b546f0882d1dda5e452c1ab496c873e148210594abc18d080",
    "backend/evaluation/__init__.py": "5e4e8799c46215364c565f5a0a89f3c4482e7195ef838b1c83cd13b563b99d00",
    "backend/evaluation/answer_key.py": "60b17d3021ddfbe00b7a563b911bb1e1fe3fcc759de728d1b20b382e141e9ab1",
    "backend/evaluation/migrations/env.py": "03319e6ba50cbbcb448e9f6e52b59810c1e116ae9a90e3283c4c284573640684",
    "backend/evaluation/migrations/script.py.mako": "f34685d93e2de7f5cc78d2e83c65ae610f9792056ea532469760a24cf4860ace",
    "backend/evaluation/migrations/versions/0001_answer_key.py": "c3e7020d5de98f2b5bc65599860604042060a793742ae237f017ea514eaa7c69",
}  # fmt: skip


def content_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_existing_answer_key_guard_is_unchanged() -> None:  # D10
    found = {
        path.relative_to(PROJECT_ROOT).as_posix()
        for path in (BACKEND / "evaluation").rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    } | {"tests/test_answer_key_isolation.py", "tests/event_helpers.py"}
    assert found == set(GUARDED)  # catches new files too, tracked or not
    for name, wanted in GUARDED.items():
        assert content_hash(PROJECT_ROOT / name) == wanted, name


# --- Git tracks the hidden roles file, and still ignores generated data ---


def test_git_tracks_the_roles_file_and_ignores_generated_data() -> None:
    def ignored(path: str) -> bool:
        return subprocess.run(["git", "check-ignore", "-q", path], cwd=PROJECT_ROOT,
                              check=False).returncode == 0  # fmt: skip

    for path in ("data/hidden/roles_v1.json", "data/personas/personas_v1.json",
                 "data/scenarios/families_v1.json", "data/scenarios/scenarios_v1.json"):  # fmt: skip
        assert not ignored(path), path
    for path in ("data/events/a.json", "data/sessions/a.json", "data/answer_key/a.json",
                 "data/answer_key/answer_key.sqlite", "data/backups/a.json",
                 "data/backups/a.sqlite", "output/a.png", "data/hidden/plan.sqlite",
                 # D7: anything generated next to the roles file stays out of Git
                 "data/hidden/plan_run1.json", "data/hidden/answers.csv",
                 "data/hidden/roles_v2.json", "data/hidden/runs/plan.json",
                 "data/hidden/notes.txt"):  # fmt: skip
        assert ignored(path), path
