"""The reader: read-only access, run isolation, run IDs, quality and ordering."""

import hashlib
import sqlite3
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from backend.analysis import reader as reader_module
from backend.analysis.pack import analyse
from backend.analysis.reader import (
    AnalysisError,
    check_database_path,
    load_run,
    read_only_engine,
    snapshot_session,
)
from backend.config import PROJECT_ROOT
from tests.analysis_helpers import LATE, Ev, Sess, add_run, click, end, new_db, start, view
from tests.event_helpers import migrate


def state(path: Path) -> tuple[str, int, dict[str, list[tuple[object, ...]]]]:
    """The main file's hash, the WAL's size, and every table's rows (read read-only)."""
    main = hashlib.sha256(path.read_bytes()).hexdigest()
    wal = Path(f"{path}-wal")
    with sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True) as db:
        tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")]
        rows = {name: sorted(db.execute(f'SELECT * FROM "{name}"').fetchall(), key=repr) for name in tables}
    return main, wal.stat().st_size if wal.exists() else 0, rows


@pytest.fixture
def two_runs(tmp_path: Path) -> Path:
    path = new_db(tmp_path)
    add_run(path, "RUN-A", [Sess("SES-AAAAAA01", [start(), view("financials", 1), click(5), end(10)]),
                            Sess("SES-AAAAAA02", [start(), view("financials", 1), end(10, "left")])],
            issued_extra=("SES-AAAAAA03",))  # fmt: skip
    add_run(path, "RUN-B", [Sess("SES-BBBBBB01", [start(page="home"), view("home", 1), end(10)])])
    return path


def test_each_run_sees_only_its_own_sessions_and_events(two_runs: Path) -> None:
    with snapshot_session(two_runs) as db:
        a, b = load_run(db, "RUN-A", LATE), load_run(db, "RUN-B", LATE)
    assert [s.session_id for s in a.sessions] == ["SES-AAAAAA01", "SES-AAAAAA02"]
    assert [s.session_id for s in b.sessions] == ["SES-BBBBBB01"]
    assert {e.session_id for s in a.sessions for e in s.events} == {"SES-AAAAAA01", "SES-AAAAAA02"}
    pack = analyse("RUN-B", two_runs)
    assert "SES-AAAAAA01" not in pack.model_dump_json() and pack.run.events == 3


def test_issued_sessions_without_events_stay_unknown_and_are_not_invented(two_runs: Path) -> None:
    pack = analyse("RUN-A", two_runs)
    assert pack.run.issued_sessions == 3 and pack.run.stored_sessions == 2 and pack.run.issued_no_events == 1
    assert pack.quality.no_event_session_ids == ["SES-AAAAAA03"]
    assert all(e.session_id != "SES-AAAAAA03" for e in pack.evidence)
    with sqlite3.connect(two_runs) as db:
        assert db.execute("SELECT count(*) FROM session WHERE session_id = 'SES-AAAAAA03'").fetchone() == (0,)
    reasons = next(m for m in pack.views[0].metrics if m.metric_id == "MET-OUT-END-REASONS")
    assert reasons.breakdown == {"completed": 1, "left": 1, "unknown_no_events": 1}


@pytest.mark.parametrize("bad", ["", "run-a", "RUN-", "RUN-A;DROP", "SES-AAAAAA01", None])
def test_malformed_run_ids_are_refused(two_runs: Path, bad: object) -> None:
    with pytest.raises(AnalysisError, match="not a run ID"):
        analyse(bad, two_runs)  # type: ignore[arg-type]


def test_unknown_run_is_refused(two_runs: Path) -> None:
    with pytest.raises(AnalysisError, match="unknown run RUN-NOPE"):
        analyse("RUN-NOPE", two_runs)


def test_known_run_without_events_gives_an_empty_pack(tmp_path: Path) -> None:
    path = new_db(tmp_path)
    add_run(path, "RUN-EMPTY", [], issued_extra=("SES-EEEEEE01",))
    pack = analyse("RUN-EMPTY", path)
    assert (pack.run.stored_sessions, pack.run.events, pack.quality.no_events) == (0, 0, 1)
    assert pack.evidence == []
    for m in pack.views[0].metrics:
        assert m.status in ("not_observed", "unknown") and m.value is None, m.metric_id


def test_quality_counts_valid_incomplete_and_invalid(tmp_path: Path) -> None:
    path = new_db(tmp_path)
    add_run(path, "RUN-Q", [
        Sess("SES-QQQQQQ01", [start(), view("financials", 1), end(5)]),
        Sess("SES-QQQQQQ02", [start(), view("financials", 1), Ev("session_end", {"reason": "left", "dropped_count": 0}, 5, seq=5)]),
        Sess("SES-QQQQQQ03", [view("financials", 1), end(5)]),
    ])  # fmt: skip
    pack = analyse("RUN-Q", path)
    assert (pack.quality.valid, pack.quality.incomplete, pack.quality.invalid) == (1, 1, 1)
    rows = {r.session_id: r for r in pack.quality.sessions}
    assert rows["SES-QQQQQQ02"].missing_ranges == [[3, 4]] and rows["SES-QQQQQQ03"].has_start is False
    assert pack.quality.sessions_with_gaps == 1


def test_events_come_back_in_sequence_order(tmp_path: Path) -> None:
    path = new_db(tmp_path)
    stored_backwards = [Ev("session_end", {"reason": "completed", "dropped_count": 0}, 30, seq=3),
                        Ev("page_view", {"from_page": None, "load_ms": 1}, 20, seq=2), Ev(
                            "session_start", {"entry_page": "financials"}, 10, seq=1)]  # fmt: skip
    add_run(path, "RUN-O", [Sess("SES-OOOOOO01", stored_backwards)])
    with snapshot_session(path) as db:
        (session,) = load_run(db, "RUN-O", LATE).sessions
    assert [e.seq for e in session.events] == [1, 2, 3]


def test_a_missing_database_is_refused_and_not_created(tmp_path: Path) -> None:
    path = tmp_path / "missing.sqlite"
    with pytest.raises(AnalysisError, match="no database"):
        analyse("RUN-A", path)
    assert not path.exists()


def test_the_reader_cannot_write(two_runs: Path) -> None:
    engine = read_only_engine(two_runs)
    try:
        with engine.connect() as db, pytest.raises(OperationalError):
            db.execute(text("DELETE FROM event"))
    finally:
        engine.dispose()


def test_analysis_leaves_the_database_unchanged(two_runs: Path) -> None:
    """SQLite may create the empty -wal and -shm side files it needs to read a WAL database.
    The database file itself, the WAL's contents and every record stay exactly the same."""
    main, wal, rows = state(two_runs)
    analyse("RUN-A", two_runs)
    analyse("RUN-B", two_runs)
    after_main, after_wal, after_rows = state(two_runs)
    assert after_main == main and after_rows == rows
    assert after_wal == wal == 0  # no page was written


# --- Answer-key and evaluation databases are refused (defence in depth, not a boundary) ---

@pytest.fixture
def no_eval_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """No configured answer key: no environment value, and an env file that does not exist."""
    monkeypatch.delenv(reader_module.ANSWER_KEY_SETTING, raising=False)
    env_file = tmp_path / "eval.env"
    monkeypatch.setattr(reader_module, "EVALUATION_ENV_FILE", env_file)
    return env_file


@pytest.mark.parametrize(
    "name",
    ["answer_key.sqlite", "ANSWER_KEY_backup.sqlite", "my-answer-key.sqlite", "answerkey.sqlite",
     "Answer Key copy.sqlite", "evaluation.sqlite", "EVALUATION.sqlite"],  # fmt: skip
)
def test_answer_key_and_evaluation_files_are_refused(tmp_path: Path, no_eval_config: Path, name: str) -> None:
    path = tmp_path / name
    sqlite3.connect(path).close()  # it exists: the name alone is enough to refuse it
    with pytest.raises(AnalysisError, match="never opens"):
        read_only_engine(path)


def test_configured_answer_key_is_refused_whatever_its_name(tmp_path: Path, no_eval_config: Path,
                                                            monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    path = new_db(tmp_path)  # "analysis.sqlite": an ordinary name
    read_only_engine(path).dispose()  # allowed while nothing names it
    monkeypatch.setenv(reader_module.ANSWER_KEY_SETTING, str(path))
    with pytest.raises(AnalysisError, match="configured answer-key"):
        read_only_engine(path)


def test_answer_key_in_the_evaluation_env_file_is_refused(tmp_path: Path, no_eval_config: Path) -> None:
    path = new_db(tmp_path)
    no_eval_config.write_text(f'# evaluator settings\nOTHER=1\nEIQ_EVAL_ANSWER_KEY_PATH="{path}"\n', encoding="utf-8")
    with pytest.raises(AnalysisError, match="configured answer-key"):
        read_only_engine(path)


@pytest.mark.parametrize("name", ["smoke_copy.sqlite", "answers.sqlite", "keys.sqlite", "evaluation_notes.sqlite"])
def test_ordinary_databases_stay_usable(tmp_path: Path, no_eval_config: Path, name: str) -> None:
    path = tmp_path / name
    migrate(path)
    add_run(path, "RUN-OK", [Sess("SES-OKOKOK01", [start(), view("financials", 1), end(5)])])
    assert analyse("RUN-OK", path).run.events == 3


def test_paths_are_resolved_against_the_project_like_the_api_settings(no_eval_config: Path) -> None:
    main = check_database_path(Path("data/experienceiq.sqlite"))  # validated only; never opened here
    assert main == (PROJECT_ROOT / "data" / "experienceiq.sqlite").resolve()
    with pytest.raises(AnalysisError, match="answer-key"):
        check_database_path(Path("data/../data/answer_key.sqlite"))


def test_a_refused_missing_file_is_never_created(tmp_path: Path, no_eval_config: Path) -> None:
    path = tmp_path / "answer_key.sqlite"
    with pytest.raises(AnalysisError, match="never opens"):
        analyse("RUN-A", path)
    assert not path.exists()
