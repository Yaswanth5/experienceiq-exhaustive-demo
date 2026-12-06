"""Refused events must show in session quality, and runs must stay separate."""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, func, select, text
from sqlalchemy.exc import IntegrityError

from backend.config import PROJECT_ROOT, Settings
from backend.database.engine import create_database_engine
from backend.database.models import EventRow, RejectedEventRow, RejectionCountRow, SessionRow
from backend.main import create_app
from backend.tracking.quality import IntakeProblems, analyze_session
from tests.event_helpers import SESSION_ID, make_batch, make_event
from tests.event_helpers import LocalClient as TestClient
from tests.event_helpers import migrate_with_test_runs as migrate
from tests.test_event_quality import LATE_AFTER

PATH = "/api/v1/events"


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    migrate(settings.database_path)
    with TestClient(create_app(settings)) as client:
        yield client


@pytest.fixture
def engine(client: TestClient) -> Engine:
    return client.app.state.engine


def send(client: TestClient, *events: Any, **changes: Any) -> dict[str, Any]:
    response = client.post(PATH, json=make_batch(*events, **changes))
    assert response.status_code == 202, response.text
    return response.json()


def count(engine: Engine, model: type) -> int:
    with engine.connect() as connection:
        return connection.scalar(select(func.count()).select_from(model)) or 0


# --- Refused events and quality ---


@pytest.mark.parametrize(
    ("bad", "reason"),
    [
        (make_event(3, zzz=1), "UNKNOWN_FIELD"),
        (make_event(3, password="x"), "FORBIDDEN_PROPERTY"),
        (make_event(3, element_id="A B"), "INVALID_FIELD"),
        (make_event(3, session_id="SES-999999"), "BATCH_MISMATCH"),
        (make_event(3, element_id="x" * 9000), "EVENT_TOO_LARGE"),
        ("not an object", "INVALID_FIELD"),
    ],
)
def test_refused_last_event_is_never_valid(client: TestClient, bad: Any, reason: str) -> None:
    quality = send(client, make_event(1), make_event(2), bad)["session_quality"]
    assert quality["quality"] == "incomplete"
    assert quality["missing_ranges"] == []  # refused is not the same as missing
    assert quality["rejected_count"] == 1
    assert quality["rejected_reasons"] == {reason: 1}


def test_refusal_and_gap_are_reported_separately(client: TestClient) -> None:
    quality = send(client, make_event(1), make_event(2, zzz=1), make_event(3))["session_quality"]
    assert quality["missing_ranges"] == [{"first": 2, "last": 2}]
    assert quality["rejected_count"] == 1


def test_earlier_refusal_still_counts_later(client: TestClient) -> None:
    send(client, make_event(1), make_event(2, zzz=1))
    quality = send(client, make_event(2))["session_quality"]
    assert (quality["quality"], quality["missing_ranges"]) == ("incomplete", [])
    assert quality["rejected_count"] == 1


def test_refusal_before_the_session_exists_is_kept(client: TestClient, engine: Engine) -> None:
    assert send(client, make_event(1, zzz=1))["session_quality"] is None
    assert count(engine, SessionRow) == 0
    quality = send(client, make_event(1))["session_quality"]
    assert (quality["quality"], quality["rejected_count"]) == ("incomplete", 1)


def test_conflicts_count_as_refused_but_duplicates_do_not(client: TestClient) -> None:
    first = make_event(1)
    quality = send(client, first, first, make_event(1), first | {"mono_ms": 5.0})["session_quality"]
    assert quality["rejected_reasons"] == {"EVENT_ID_CONFLICT": 1, "SEQUENCE_CONFLICT": 1}
    assert quality["duplicate_count"] == 1


def test_one_session_does_not_affect_another(client: TestClient) -> None:
    send(client, make_event(1), make_event(2, zzz=1))
    other = send(client, make_event(1, session_id="SES-000002"), session_id="SES-000002")
    assert other["session_quality"]["quality"] == "valid"


def test_quality_rule_by_itself() -> None:
    problems = IntakeProblems(rejected_reasons={"UNKNOWN_FIELD": 2})
    result = analyze_session("SES-000001", [], problems, LATE_AFTER)
    assert result.rejected_count == 2
    assert result.quality != "valid"


# --- Several errors at once ---


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"event_id": "bad"}, "INVALID_FIELD"),
        ({"password": "x"}, "FORBIDDEN_PROPERTY"),
        ({"zzz": 1, "occurred_at": "bad", "event_type": "bad"}, None),
        ({"element_id": "x" * 9000}, "EVENT_TOO_LARGE"),
        ({"session_id": "SES-999999"}, "INVALID_SEQUENCE"),
    ],
)
@pytest.mark.parametrize("sequence", [0, -1, "3", 2.0, True, None])
def test_sequence_error_is_seen_beside_other_errors(
    client: TestClient, changes: dict[str, Any], reason: str | None, sequence: object
) -> None:
    bad = make_event(2, **changes) | {"sequence_number": sequence}
    body = send(client, make_event(1), bad)
    assert body["rejected"][0]["sequence_error"] is True
    assert reason is None or body["rejected"][0]["reason_code"] == reason
    assert body["session_quality"]["invalid_sequence_count"] == 1
    assert body["session_quality"]["rejected_count"] == 1


def test_missing_sequence_number_is_a_sequence_error(client: TestClient) -> None:
    bad = make_event(2)
    del bad["sequence_number"]
    quality = send(client, make_event(1), bad)["session_quality"]
    assert quality["invalid_sequence_count"] == 1


def test_good_sequence_is_not_a_sequence_error(client: TestClient) -> None:
    body = send(client, make_event(1), make_event(2, event_id="bad", password="x"))
    assert body["rejected"][0]["sequence_error"] is False
    assert body["session_quality"]["invalid_sequence_count"] == 0


# --- Limited storage ---


def test_details_are_limited_but_counts_are_exact(settings: Settings) -> None:
    migrate(settings.database_path)
    limited = settings.model_copy(update={"max_rejected_details_per_session": 5})
    with TestClient(create_app(limited)) as client:
        for _ in range(3):
            body = send(client, make_event(1), *[make_event(0) for _ in range(4)])
        engine = client.app.state.engine
        assert count(engine, RejectedEventRow) == 5
        # Each later batch also refuses its new event 1, which reuses sequence 1.
        assert body["session_quality"]["rejected_reasons"] == {
            "INVALID_SEQUENCE": 12,
            "SEQUENCE_CONFLICT": 2,
        }
        assert body["session_quality"]["rejected_details_truncated"] is True
        assert count(engine, RejectionCountRow) == 2


def test_refused_contents_are_not_stored(client: TestClient, engine: Engine) -> None:
    secret = "zebra-secret-77"
    send(client, make_event(1), make_event(0, password=secret, event_id=secret))
    with engine.connect() as connection:
        for table in ("rejected_event", "rejection_count"):
            rows = connection.execute(text(f"SELECT * FROM {table}")).all()
            assert rows and secret not in str(rows)


def old_database(path: Path, rows: list[tuple[str, str, bool]]) -> Engine:
    """A database at revision 0001 holding (run, reason, sequence_error) rows."""
    command.upgrade(migration_config(path), "0001")
    engine = create_database_engine(path)
    with engine.begin() as connection:
        for run, reason, sequence_error in rows:
            connection.execute(
                text(
                    "INSERT INTO rejected_event (run_id, session_id, reason_code, sequence_error,"
                    " safe_detail, request_id, received_at)"
                    " VALUES (:run, 'SES-000001', :reason, :error, 'x', 'y', 'z')"
                ),
                {"run": run, "reason": reason, "error": sequence_error},
            )
    return engine


def migration_config(path: Path) -> Config:
    config = Config(PROJECT_ROOT / "alembic.ini")
    config.attributes["database_path"] = path
    return config


def read_counts(engine: Engine) -> list[tuple[str, str, int, int]]:
    statement = select(
        RejectionCountRow.run_id,
        RejectionCountRow.reason_code,
        RejectionCountRow.count,
        RejectionCountRow.sequence_error_count,
    ).order_by(RejectionCountRow.run_id, RejectionCountRow.reason_code)
    with engine.connect() as connection:
        return [tuple(row) for row in connection.execute(statement)]


def test_migration_counts_existing_refusals(tmp_path: Path) -> None:
    path = tmp_path / "old.sqlite"
    engine = old_database(
        path,
        [
            ("RUN-A", "INVALID_SEQUENCE", True),
            ("RUN-A", "INVALID_SEQUENCE", True),
            ("RUN-A", "UNKNOWN_FIELD", False),
        ],
    )
    command.upgrade(migration_config(path), "head")
    command.check(migration_config(path))
    assert read_counts(engine) == [
        ("RUN-A", "INVALID_SEQUENCE", 2, 2),
        ("RUN-A", "UNKNOWN_FIELD", 1, 0),
    ]
    assert count(engine, RejectedEventRow) == 3
    engine.dispose()


def test_migration_finds_sequence_errors_behind_another_reason(tmp_path: Path) -> None:
    path = tmp_path / "old.sqlite"
    engine = old_database(path, [("RUN-A", "FORBIDDEN_PROPERTY", True)])
    command.upgrade(migration_config(path), "0002")
    assert read_counts(engine) == [("RUN-A", "FORBIDDEN_PROPERTY", 1, 1)]
    engine.dispose()


def test_migration_handles_both_kinds_under_one_reason(tmp_path: Path) -> None:
    path = tmp_path / "old.sqlite"
    engine = old_database(
        path,
        [
            ("RUN-A", "INVALID_FIELD", True),
            ("RUN-A", "INVALID_FIELD", False),
            ("RUN-A", "INVALID_FIELD", False),
            ("RUN-B", "INVALID_FIELD", False),
            ("RUN-B", "INVALID_FIELD", True),
            # Trust the stored value, not the name of the reason.
            ("RUN-B", "INVALID_SEQUENCE", False),
        ],
    )
    command.upgrade(migration_config(path), "0002")
    assert read_counts(engine) == [
        ("RUN-A", "INVALID_FIELD", 3, 1),
        ("RUN-B", "INVALID_FIELD", 2, 1),
        ("RUN-B", "INVALID_SEQUENCE", 1, 0),
    ]
    engine.dispose()


def test_migration_gives_the_same_counts_as_live_intake(settings: Settings) -> None:
    path = settings.database_path
    migrate(path)
    with TestClient(create_app(settings)) as client:
        send(
            client,
            make_event(1),
            make_event(0),
            make_event(0, password="x"),
            make_event(2, password="x"),
            make_event(0, event_id="bad"),
            make_event(3, event_id="bad"),
            make_event(1),  # sequence conflict: a sound number, already used
            "not an object",
        )
    engine = create_database_engine(path)
    live = read_counts(engine)
    assert sum(row[3] for row in live) == 3
    # Put the database back to revision 0001, keeping its rows, then upgrade again.
    with engine.begin() as connection:
        connection.exec_driver_sql("DROP TABLE rejection_count")
    command.stamp(migration_config(path), "0001")
    command.upgrade(migration_config(path), "0002")
    assert read_counts(engine) == live
    engine.dispose()


def test_detail_row_stores_the_sequence_error(client: TestClient, engine: Engine) -> None:
    send(client, make_event(0, password="x"), make_event(2, password="x"))
    with engine.connect() as connection:
        rows = connection.execute(
            select(RejectedEventRow.reason_code, RejectedEventRow.sequence_error).order_by(
                RejectedEventRow.id
            )
        ).all()
    assert [tuple(row) for row in rows] == [
        ("FORBIDDEN_PROPERTY", True),
        ("FORBIDDEN_PROPERTY", False),
    ]


@pytest.mark.parametrize("value", ["NULL", "2", "-1", "'yes'"])
def test_database_refuses_a_bad_sequence_error(engine: Engine, value: str) -> None:
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.exec_driver_sql(
            "INSERT INTO rejected_event (run_id, session_id, reason_code, sequence_error,"
            f" safe_detail, request_id, received_at) VALUES ('r', 's', 'x', {value}, 'x', 'y', 'z')"
        )


# --- Runs ---


@pytest.mark.parametrize("sequence", [2, 0])  # a good event, and an all-rejected batch
def test_wrong_run_gets_409_and_learns_nothing(
    client: TestClient, engine: Engine, sequence: int
) -> None:
    send(client, make_event(1), make_event(5))
    response = client.post(
        PATH, json=make_batch(make_event(sequence, run_id="RUN-OTHER"), run_id="RUN-OTHER")
    )
    assert response.status_code == 409
    assert set(response.json()) == {"error"}
    for private in ("quality", "missing", SESSION_ID):
        assert private not in json.dumps(response.json())
    assert count(engine, EventRow) == 2
    assert count(engine, RejectedEventRow) == count(engine, RejectionCountRow) == 0


def test_run_is_checked_before_any_event(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    send(client, make_event(1))

    def fail(*_args: object) -> None:
        raise AssertionError("events were processed first")

    monkeypatch.setattr("backend.tracking.intake._check_event", fail)
    response = client.post(PATH, json=make_batch(make_event(0), run_id="RUN-OTHER"))
    assert response.status_code == 409


def test_quality_ignores_refusals_from_another_run(client: TestClient) -> None:
    # Issued sessions already belong to a run, so another run is refused from the start.
    other = {"run_id": "RUN-OTHER"}
    batch = make_batch(make_event(0, **other), make_event(2, zzz=1, **other), **other)
    assert client.post(PATH, json=batch).status_code == 409
    quality = send(client, make_event(1))["session_quality"]
    assert (quality["quality"], quality["rejected_count"]) == ("valid", 0)
    assert quality["invalid_sequence_count"] == 0
    assert quality["rejected_details_truncated"] is False


def test_conflict_details_ignore_another_run(client: TestClient, engine: Engine) -> None:
    send(client, make_event(1))
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO rejected_event (run_id, session_id, reason_code, sequence_error,"
                " safe_detail, seq, request_id, received_at)"
                " VALUES ('RUN-OTHER', :s, 'SEQUENCE_CONFLICT', 0, 'x', 9, 'y', 'z')"
            ),
            {"s": SESSION_ID},
        )
    assert send(client, make_event(2))["session_quality"]["sequence_conflicts"] == []
