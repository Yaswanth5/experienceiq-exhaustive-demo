"""Several processes at once, real database failures, and process death."""

import os
import sqlite3
import subprocess
import sys
from collections import Counter
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from backend.config import PROJECT_ROOT, Settings
from backend.database.engine import create_database_engine, create_session_factory
from backend.main import create_app
from backend.tracking import intake
from backend.tracking.intake import IntakeLimits, SessionRunConflict, ingest_batch
from backend.tracking.schemas import EventBatch
from tests.event_helpers import RUN_ID, make_batch, make_event, test_token
from tests.event_helpers import LocalClient as TestClient
from tests.event_helpers import migrate_with_test_runs as migrate

PATH = "/api/v1/events"
LIMITS = IntakeLimits(
    max_event_bytes=8192, max_rejected_details=100, late_after=timedelta(seconds=30)
)
TABLES = ("session", "event", "rejected_event", "rejection_count")


def ingest(path: Path, batch: dict[str, Any]) -> dict[str, int]:
    """Also runs inside worker processes."""
    engine = create_database_engine(path)
    try:
        result = ingest_batch(
            create_session_factory(engine),
            EventBatch.model_validate(batch),
            LIMITS,
            "REQ-test",
            datetime.now(UTC),
            test_token(batch["run_id"]),
        )
    except SessionRunConflict:
        return {"run_conflict": 1}
    finally:
        engine.dispose()
    return {"accepted": result.accepted, "duplicates": result.duplicates} | Counter(
        item.reason_code for item in result.rejected
    )


def totals(path: Path) -> dict[str, int]:
    connection = sqlite3.connect(path)
    try:
        return {
            table: connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            for table in TABLES
        }
    finally:
        connection.close()


def run_sql(path: Path, sql: str) -> None:
    connection = sqlite3.connect(path)
    connection.execute(sql)
    connection.commit()
    connection.close()


@pytest.fixture
def path(tmp_path: Path) -> Path:
    path = tmp_path / "main.sqlite"
    migrate(path)
    return path


@pytest.fixture(scope="module")
def pool() -> Iterator[ProcessPoolExecutor]:
    with ProcessPoolExecutor(4) as pool:
        yield pool


@pytest.fixture
def client(path: Path) -> Iterator[TestClient]:
    with TestClient(create_app(Settings(_env_file=None, database_path=path))) as client:
        yield client


# --- Several processes ---


def race(pool: ProcessPoolExecutor, path: Path, batches: list[dict[str, Any]]) -> Counter[str]:
    result: Counter[str] = Counter()
    for counts in pool.map(ingest, [path] * len(batches), batches):
        result.update(counts)
    return +result


def test_processes_sending_the_same_batch(pool: ProcessPoolExecutor, path: Path) -> None:
    batch = make_batch(*(make_event(number) for number in range(1, 21)))
    assert race(pool, path, [batch] * 24) == {"accepted": 20, "duplicates": 460}
    assert totals(path)["event"] == 20
    connection = sqlite3.connect(path)
    assert connection.execute("SELECT duplicate_count FROM session").fetchone() == (460,)
    connection.close()


def test_processes_competing_for_one_sequence(pool: ProcessPoolExecutor, path: Path) -> None:
    result = race(pool, path, [make_batch(make_event(1)) for _ in range(24)])
    assert result == {"accepted": 1, "SEQUENCE_CONFLICT": 23}
    assert totals(path)["event"] == 1


def test_processes_competing_for_one_event_id(pool: ProcessPoolExecutor, path: Path) -> None:
    event = make_event(1)
    batches = [make_batch(event | {"mono_ms": float(number)}) for number in range(24)]
    assert race(pool, path, batches) == {"accepted": 1, "EVENT_ID_CONFLICT": 23}


def test_processes_claiming_one_session(pool: ProcessPoolExecutor, path: Path) -> None:
    runs = [RUN_ID, *(f"RUN-{number}" for number in range(23))]  # issued to the first only
    result = race(pool, path, [make_batch(make_event(1, run_id=r), run_id=r) for r in runs])
    assert result == {"accepted": 1, "run_conflict": 23}
    assert totals(path)["session"] == 1


def test_processes_counting_refusals(pool: ProcessPoolExecutor, path: Path) -> None:
    assert race(pool, path, [make_batch(make_event(0))] * 24) == {"INVALID_SEQUENCE": 24}
    connection = sqlite3.connect(path)
    assert connection.execute("SELECT count FROM rejection_count").fetchone() == (24,)
    connection.close()


def test_write_lock_is_held_before_the_run_is_read(
    path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = intake._check_run
    outcomes: list[str] = []

    def check(*args: Any) -> bool:
        other = sqlite3.connect(path, timeout=0)
        try:
            other.execute("BEGIN IMMEDIATE")
            outcomes.append("another writer got in")
        except sqlite3.OperationalError as exc:
            outcomes.append(str(exc))
        finally:
            other.close()
        return original(*args)

    monkeypatch.setattr(intake, "_check_run", check)
    ingest(path, make_batch(make_event(1)))
    assert outcomes == ["database is locked"]


# --- Database failures: all or nothing ---


@pytest.mark.parametrize("action", ["abort", "fail", "rollback"])
def test_unrelated_integrity_error_is_500_and_undone(
    client: TestClient, path: Path, action: str
) -> None:
    run_sql(
        path,
        "CREATE TRIGGER t BEFORE INSERT ON event WHEN new.seq = 3 "
        f"BEGIN SELECT raise({action}, 'private detail'); END",
    )
    batch = make_batch(make_event(0), *(make_event(number) for number in (1, 2, 3, 4)))
    response = client.post(PATH, json=batch)
    # A bug, not an outage: "try again" would be wrong.
    assert (response.status_code, response.json()["error"]["code"]) == (500, "INTERNAL_ERROR")
    assert "private detail" not in response.text
    assert set(totals(path).values()) == {0}


@pytest.mark.parametrize("table", ["rejected_event", "rejection_count"])
def test_failure_while_recording_a_refusal_is_undone(
    client: TestClient, path: Path, table: str
) -> None:
    run_sql(
        path, f"CREATE TRIGGER t BEFORE INSERT ON {table} BEGIN SELECT raise(abort, 'x'); END"
    )
    assert client.post(PATH, json=make_batch(make_event(1), make_event(0))).status_code == 500
    assert set(totals(path).values()) == {0}


def test_unexplained_insert_failure_is_not_called_a_conflict(
    client: TestClient, path: Path
) -> None:
    run_sql(
        path,
        "CREATE TRIGGER t BEFORE INSERT ON event WHEN new.seq = 3 BEGIN SELECT raise(ignore); END",
    )
    response = client.post(PATH, json=make_batch(*(make_event(n) for n in (1, 2, 3, 4))))
    assert (response.status_code, response.json()["error"]["code"]) == (500, "INTERNAL_ERROR")
    assert "CONFLICT" not in response.text
    assert set(totals(path).values()) == {0}


def test_full_database_is_503_and_undone(client: TestClient, path: Path) -> None:
    engine = client.app.state.engine
    with engine.connect() as connection:
        pages = connection.exec_driver_sql("PRAGMA page_count").scalar()
        connection.exec_driver_sql(f"PRAGMA max_page_count={pages + 1}")
    batch = make_batch(*(make_event(number) for number in range(1, 101)))
    response = client.post(PATH, json=batch)
    assert (response.status_code, response.json()["error"]["code"]) == (503, "SERVICE_UNAVAILABLE")
    assert set(totals(path).values()) == {0}


def test_locked_database_is_503_then_recovers(client: TestClient, path: Path) -> None:
    with client.app.state.engine.connect() as connection:
        connection.exec_driver_sql("PRAGMA busy_timeout=50")  # do not wait 5 s in a test
    other = sqlite3.connect(path, isolation_level=None)
    other.execute("BEGIN IMMEDIATE")
    batch = make_batch(make_event(1))
    assert client.post(PATH, json=batch).status_code == 503
    other.execute("ROLLBACK")
    other.close()
    assert client.post(PATH, json=batch).json()["accepted"] == 1


def test_killed_process_leaves_nothing(path: Path) -> None:
    code = """
import os, sys
from pathlib import Path
from backend.tracking import intake
from tests.event_helpers import make_batch, make_event
from tests.test_event_reliability import ingest
original = intake._insert_event
def insert(db, event, *args):
    stored = original(db, event, *args)
    if event.sequence_number == 3:
        os._exit(9)
    return stored
intake._insert_event = insert
ingest(Path(sys.argv[1]), make_batch(*(make_event(n) for n in range(1, 6))))
"""
    env = os.environ | {"PYTHONPATH": str(PROJECT_ROOT)}
    done = subprocess.run([sys.executable, "-c", code, str(path)], env=env, check=False)
    assert done.returncode == 9
    assert set(totals(path).values()) == {0}
