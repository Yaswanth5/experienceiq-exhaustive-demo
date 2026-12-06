"""The pack: evidence links, determinism, hidden data, the three views, and the command."""

import ast
import json
import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from backend.analysis import pack as pack_module
from backend.analysis.models import EvidencePack
from backend.analysis.pack import analyse, pack_hash, write_pack
from backend.analysis.reader import AnalysisError
from backend.config import PROJECT_ROOT, get_settings
from tests.analysis_helpers import Ev, Sess, add_run, click, end, new_db, response, start, view


def ev(kind: str, mono: float, **props: Any) -> Ev:
    return Ev(kind, props, mono)


@pytest.fixture
def run(tmp_path: Path) -> Path:
    """Three sessions: one valid with a dead click and direct symptoms, one gapped, one without a start."""
    path = new_db(tmp_path)
    add_run(path, "RUN-PACK", [
        Sess("SES-PPPPPP01", [start(), view("financials", 10), click(1000), click(1100, "fin.tab.balance_sheet"),
                              response("00000000-0000-0000-0000-000000000000", 1200, 100),
                              ev("viewport_cover", 1300, cover_id="notice.banner", target_id="fin.next", cover_ratio=0.9),
                              ev("state_loss", 1400, state_kind="filters", before_count=2, after_count=0),
                              ev("goal_visible", 1500, goal_type="statement_opened"), end(9000)]),
        Sess("SES-PPPPPP02", [start(), view("financials", 10), click(500),
                              Ev("session_end", {"reason": "left", "dropped_count": 1}, 4000, seq=5)]),
        Sess("SES-PPPPPP03", [view("financials", 10), end(500)]),
    ], issued_extra=("SES-PPPPPP04",))  # fmt: skip
    return path


def view_of(pack: EvidencePack, name: str) -> Any:
    return next(v for v in pack.views if v.view == name)


def test_every_reference_resolves_to_a_stored_event(run: Path) -> None:
    pack = analyse("RUN-PACK", run)
    entries = {e.evidence_id: e for e in pack.evidence}
    referenced = {i for v in pack.views for m in v.metrics for i in m.evidence_ids}
    referenced |= {i for v in pack.views for c in v.clusters for h in c.hits for i in h.evidence_ids}
    assert referenced == set(entries)
    with sqlite3.connect(run) as db:
        for entry in pack.evidence:
            row = db.execute("SELECT event_id, type, page_id FROM event WHERE session_id = ? AND seq = ?",
                             (entry.session_id, entry.seq)).fetchone()  # fmt: skip
            assert row == (entry.event_id, entry.type, entry.page_id), entry.evidence_id
            assert entry.evidence_id == f"EV:{entry.session_id}:{entry.seq:06d}"


def test_same_input_gives_the_same_pack(run: Path) -> None:
    first = analyse("RUN-PACK", run, datetime(2026, 1, 1, tzinfo=UTC))
    second = analyse("RUN-PACK", run, datetime(2027, 6, 1, tzinfo=UTC))
    assert first.generated_at != second.generated_at
    assert first.pack_sha256 == second.pack_sha256
    strip = lambda p: {k: v for k, v in p.model_dump().items() if k != "generated_at"}  # noqa: E731
    assert strip(first) == strip(second)
    assert pack_hash(first.model_dump()) == first.pack_sha256


def test_views_are_kept_distinct(run: Path) -> None:
    pack = analyse("RUN-PACK", run)
    full, fair, valid = (view_of(pack, n) for n in ("all_observed", "without_direct_symptoms", "valid_only"))
    assert full.session_ids == fair.session_ids == ["SES-PPPPPP01", "SES-PPPPPP02", "SES-PPPPPP03"]
    assert valid.session_ids == ["SES-PPPPPP01"]
    assert fair.excluded_event_types == ["state_loss", "viewport_cover"] and full.excluded_event_types == []

    def count(v: Any, metric_id: str) -> int:
        return next(m.count for m in v.metrics if m.metric_id == metric_id)

    assert count(full, "MET-TECH-STATE-LOSS") == count(full, "MET-TECH-VIEWPORT-COVERS") == 1
    assert count(fair, "MET-TECH-STATE-LOSS") == count(fair, "MET-TECH-VIEWPORT-COVERS") == 0
    assert "S12" in {c.rule_id for c in full.clusters} and "S12" not in {c.rule_id for c in fair.clusters}
    fair_refs = {i for m in fair.metrics for i in m.evidence_ids} | {
        i for c in fair.clusters for h in c.hits for i in h.evidence_ids}  # fmt: skip
    symptom_refs = {e.evidence_id for e in pack.evidence if e.type in ("state_loss", "viewport_cover")}
    assert symptom_refs and not fair_refs & symptom_refs


def test_quality_and_missing_ends_are_reported_not_guessed(run: Path) -> None:
    pack = analyse("RUN-PACK", run)
    assert (pack.quality.valid, pack.quality.incomplete, pack.quality.invalid, pack.quality.no_events) == (1, 1, 1, 1)
    full = view_of(pack, "all_observed")
    goal = next(m for m in full.metrics if m.metric_id == "MET-OUT-SESSIONS-WITH-GOAL-STATEMENT-OPENED")
    # Session 1: yes. Session 2 has a gap, session 3 no start, session 4 no events: all unknown.
    assert (goal.numerator, goal.denominator, goal.unknown_sessions) == (1, 1, 3)


def test_severity_is_partial_when_the_unmet_goal_rule_cannot_be_judged(run: Path) -> None:
    pack = analyse("RUN-PACK", run)
    levels = {s.session_id: s for s in view_of(pack, "all_observed").severities}
    first = levels["SES-PPPPPP01"]
    assert first.signal_types == ["S02", "S12"] and first.severity == "medium"
    assert first.severity_status == "partial" and "high_b_two_types_then_unmet_visible_goal" in first.unassessed
    fair = {s.session_id: s for s in view_of(pack, "without_direct_symptoms").severities}
    assert fair["SES-PPPPPP01"].signal_types == ["S02"] and fair["SES-PPPPPP01"].severity == "low"
    assert levels["SES-PPPPPP02"].unassessed == ["rule_not_assessable:S02"]  # the gap hides any response


def test_components_are_never_inferred_from_elements(run: Path) -> None:
    pack = analyse("RUN-PACK", run)
    for v in pack.views:
        for c in v.clusters:
            assert c.component == "unknown"
            for h in c.hits:
                assert h.component == "unknown"
    s02 = next(c for c in view_of(pack, "all_observed").clusters if c.rule_id == "S02")
    assert s02.element_ids == {"fin.tab.balance_sheet": 1, "fin.tab.cash_flow": 1}


# --- Hidden data ---

FORBIDDEN_KEYS = {"persona", "persona_id", "scenario", "scenario_id", "role", "pair", "pair_id", "seed",
                  "master_seed", "behaviour_seed", "raw_seed", "fault", "fault_code", "friction_code",
                  "family", "family_id", "run_code", "plan", "plan_version", "plan_sha256", "intensity",
                  "is_decoy", "answer_key", "true_outcome", "slot"}  # fmt: skip


def keys(value: Any) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in keys(v)}
    if isinstance(value, list):
        return {k for v in value for k in keys(v)}
    return set()


def test_no_forbidden_field_names(run: Path) -> None:
    data = analyse("RUN-PACK", run).model_dump()
    assert not keys(data) & FORBIDDEN_KEYS


def test_no_real_hidden_identifiers(run: Path) -> None:
    from backend.simulation.catalogue import load_catalogue
    from backend.simulation.plan import SMOKE_VERSION, build_plan
    from backend.simulation.seeds import MasterSeed

    text = analyse("RUN-PACK", run).model_dump_json()
    catalogue = load_catalogue()
    plan = build_plan(MasterSeed.for_tests(3), SMOKE_VERSION)
    hidden = {s.scenario_id for s in catalogue.scenarios} | {p.persona_id for p in catalogue.personas}
    hidden |= {s.run_code for s in plan.sessions} | {s.behaviour_seed for s in plan.sessions}
    hidden |= {s.pair_id for s in plan.sessions if s.pair_id} | {plan.plan_sha256, plan.plan_version}
    found = sorted(h for h in hidden if re.search(rf"(?<![A-Za-z0-9]){re.escape(h)}(?![A-Za-z0-9])", text))
    assert found == []
    assert not re.search(r"\bF\d{2}\b", text)  # fault codes


def test_analysis_imports_nothing_hidden() -> None:
    for path in (PROJECT_ROOT / "backend" / "analysis").glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        names = {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        names |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        for name in names:
            assert not name.startswith(("backend.simulation", "backend.evaluation", "backend.api")), (path.name, name)


# --- The command ---


def test_write_pack_creates_a_new_file_and_never_overwrites(run: Path, tmp_path: Path,
                                                             monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    folder = tmp_path / "evidence"
    monkeypatch.setattr(pack_module, "OUTPUT_DIR", folder)
    built = analyse("RUN-PACK", run, datetime(2026, 12, 4, 12, 0, tzinfo=UTC))
    path = write_pack(built, folder)
    assert path.parent == folder.resolve() and json.loads(path.read_text(encoding="utf-8"))["run"]["run_id"] == "RUN-PACK"
    with pytest.raises(FileExistsError):
        write_pack(built, folder)
    with pytest.raises(AnalysisError, match="only to"):
        write_pack(built, tmp_path / "elsewhere")


def test_output_folder_is_ignored_by_git() -> None:
    import subprocess

    target = pack_module.OUTPUT_DIR.relative_to(PROJECT_ROOT).as_posix() + "/RUN-X.json"
    assert subprocess.run(["git", "check-ignore", "-q", target], cwd=PROJECT_ROOT).returncode == 0


def test_cli_uses_the_configured_database(run: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                          capsys: pytest.CaptureFixture[str]) -> None:  # fmt: skip
    folder = tmp_path / "evidence"
    monkeypatch.setattr(pack_module, "OUTPUT_DIR", folder)
    monkeypatch.setattr(pack_module.write_pack, "__defaults__", (folder,))
    monkeypatch.setenv("EIQ_DATABASE_PATH", str(run))
    get_settings.cache_clear()
    try:
        assert pack_module.main(["RUN-PACK"]) == 0
        assert "RUN-PACK" in capsys.readouterr().out and len(list(folder.glob("RUN-PACK-*.json"))) == 1
        assert pack_module.main(["RUN-NOPE"]) == 1
        assert "unknown run" in capsys.readouterr().err
    finally:
        get_settings.cache_clear()


def test_analyse_cannot_bypass_the_answer_key_check(run: Path, tmp_path: Path) -> None:
    import shutil

    copy = tmp_path / "answer_key.sqlite"
    shutil.copyfile(run, copy)  # a real, readable database under an answer-key name
    with pytest.raises(AnalysisError, match="never opens an answer-key database"):
        analyse("RUN-PACK", copy)
