import json
import logging
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, func, select, text

from backend.config import Settings
from backend.database.engine import create_database_engine
from backend.database.models import EventRow, RejectedEventRow, SessionRow
from backend.main import create_app
from backend.tracking import intake
from tests.event_helpers import RUN_ID, SAMPLE_PROPERTIES, make_batch, make_event
from tests.event_helpers import LocalClient as TestClient
from tests.event_helpers import migrate_with_test_runs as migrate

PATH = "/api/v1/events"


@pytest.fixture
def event_client(settings: Settings) -> Iterator[TestClient]:
    migrate(settings.database_path)
    with TestClient(create_app(settings)) as client:
        yield client


@pytest.fixture
def engine(event_client: TestClient) -> Engine:
    return event_client.app.state.engine


def send(client: TestClient, *events: Any, **changes: Any) -> dict[str, Any]:
    response = client.post(PATH, json=make_batch(*events, **changes))
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["data_class"] == "simulated"
    assert body["accepted"] + body["duplicates"] + len(body["rejected"]) == len(events)
    return body


def count(engine: Engine, model: type) -> int:
    with engine.connect() as connection:
        return connection.scalar(select(func.count()).select_from(model)) or 0


def reasons(body: dict[str, Any]) -> list[tuple[int, str]]:
    return [(item["index"], item["reason_code"]) for item in body["rejected"]]


# --- Storing ---


@pytest.mark.parametrize("path", [PATH, "/api/v1/events:batch"])
def test_single_event_on_both_paths(event_client: TestClient, engine: Engine, path: str) -> None:
    response = event_client.post(path, json=make_batch(make_event()))
    assert response.status_code == 202
    assert response.json()["accepted"] == 1
    assert count(engine, EventRow) == 1


def test_batch_of_every_event_type(event_client: TestClient, engine: Engine) -> None:
    events = [
        make_event(number, kind, dict(properties))
        for number, (kind, properties) in enumerate(SAMPLE_PROPERTIES.items(), start=1)
    ]
    assert send(event_client, *events)["accepted"] == 24
    assert count(engine, EventRow) == 24


def test_stored_event_matches(event_client: TestClient, engine: Engine) -> None:
    event = make_event(occurred_at="2027-01-15T15:44:24.310+05:30", element_id="nav.home")
    response = event_client.post(PATH, json=make_batch(event))
    with engine.connect() as connection:
        row = connection.execute(select(EventRow)).one()
        raw = connection.execute(text("SELECT occurred_at, received_at FROM event")).one()
        session = connection.execute(select(SessionRow)).one()
    assert row.event_id == event["event_id"]
    assert (row.seq, row.type, row.page_id) == (1, "session_start", "financials")
    assert (row.schema_version, row.source) == ("1.0", "veridane_tracker")
    assert json.loads(row.payload_json) == {"entry_page": "home"}
    assert row.request_id == response.headers["X-Request-ID"]
    assert raw.occurred_at == "2027-01-15T10:14:24.310000Z"
    assert raw.received_at.endswith("Z") and raw.received_at != raw.occurred_at
    assert (session.run_id, session.data_class) == (RUN_ID, "simulated")


def test_events_survive_restart(settings: Settings) -> None:
    migrate(settings.database_path)
    event = make_event()
    with TestClient(create_app(settings)) as client:
        send(client, event)
    with TestClient(create_app(settings)) as client:
        body = send(client, event)
    assert (body["accepted"], body["duplicates"]) == (0, 1)
    assert body["session_quality"]["event_count"] == 1


# --- Duplicates and conflicts ---


def test_duplicate_in_later_request(event_client: TestClient, engine: Engine) -> None:
    event = make_event()
    send(event_client, event)
    for _ in range(2):
        body = send(event_client, event)
        assert (body["accepted"], body["duplicates"], body["rejected"]) == (0, 1, [])
    assert count(engine, EventRow) == 1
    assert body["session_quality"]["duplicate_count"] == 2
    assert body["session_quality"]["quality"] == "valid"


def test_duplicate_in_same_batch(event_client: TestClient, engine: Engine) -> None:
    event = make_event()
    body = send(event_client, event, event)
    assert (body["accepted"], body["duplicates"]) == (1, 1)
    assert count(engine, EventRow) == 1


def test_same_moment_in_another_time_zone_is_a_duplicate(event_client: TestClient) -> None:
    event = make_event(occurred_at="2027-01-15T10:00:00Z")
    body = send(event_client, event, event | {"occurred_at": "2027-01-15T15:30:00+05:30"})
    assert body["duplicates"] == 1


def test_event_id_conflict_keeps_the_first(event_client: TestClient, engine: Engine) -> None:
    event = make_event()
    send(event_client, event)
    body = send(event_client, event | {"mono_ms": 999.0})
    assert reasons(body) == [(0, "EVENT_ID_CONFLICT")]
    assert body["session_quality"]["event_id_conflicts"] == [event["event_id"]]
    with engine.connect() as connection:
        assert connection.scalar(select(EventRow.mono_ms)) == 100.0


def test_event_id_reused_in_another_session(event_client: TestClient) -> None:
    event = make_event()
    send(event_client, event)
    other = event | {"session_id": "SES-000002"}
    assert reasons(send(event_client, other, session_id="SES-000002")) == [
        (0, "EVENT_ID_CONFLICT")
    ]


def test_sequence_conflict_keeps_the_first(event_client: TestClient, engine: Engine) -> None:
    first = make_event(2)
    body = send(event_client, make_event(1), first, make_event(2))
    assert reasons(body) == [(2, "SEQUENCE_CONFLICT")]
    assert body["session_quality"]["sequence_conflicts"] == [2]
    assert body["session_quality"]["quality"] == "incomplete"
    with engine.connect() as connection:
        stored = connection.scalar(select(EventRow.event_id).where(EventRow.seq == 2))
    assert stored == first["event_id"]


def test_same_sequence_in_another_session_is_fine(event_client: TestClient) -> None:
    send(event_client, make_event())
    body = send(event_client, make_event(session_id="SES-000002"), session_id="SES-000002")
    assert body["accepted"] == 1


def test_session_cannot_move_to_another_run(event_client: TestClient, engine: Engine) -> None:
    send(event_client, make_event(1))
    event = make_event(2, run_id="RUN-OTHER")
    response = event_client.post(PATH, json=make_batch(event, run_id="RUN-OTHER"))
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "INVALID_STATE"
    assert count(engine, EventRow) == 1


def test_parallel_duplicates_store_one_copy(event_client: TestClient, engine: Engine) -> None:
    batch = make_batch(*(make_event(number) for number in range(1, 11)))
    with ThreadPoolExecutor(8) as pool:
        replies = list(pool.map(lambda _: event_client.post(PATH, json=batch), range(16)))
    assert {reply.status_code for reply in replies} == {202}
    assert sum(reply.json()["accepted"] for reply in replies) == 10
    assert sum(reply.json()["duplicates"] for reply in replies) == 150
    assert count(engine, EventRow) == 10


# --- Partial failure ---


def test_valid_events_survive_bad_neighbours(event_client: TestClient, engine: Engine) -> None:
    body = send(
        event_client,
        make_event(1),
        make_event(2, password="hunter2"),
        "not an object",
        make_event(3, session_id="SES-999999"),
        make_event(4, run_id="RUN-OTHER"),
        make_event(5, element_id="x" * 9000),
        make_event(-1),
        make_event(7),
    )
    assert body["accepted"] == 2
    assert reasons(body) == [
        (1, "FORBIDDEN_PROPERTY"),
        (2, "INVALID_FIELD"),
        (3, "BATCH_MISMATCH"),
        (4, "BATCH_MISMATCH"),
        (5, "EVENT_TOO_LARGE"),
        (6, "INVALID_SEQUENCE"),
    ]
    assert count(engine, EventRow) == 2
    assert count(engine, RejectedEventRow) == 6
    assert body["session_quality"]["missing_ranges"] == [{"first": 2, "last": 6}]
    assert body["session_quality"]["invalid_sequence_count"] == 1


def test_all_bad_creates_no_session(event_client: TestClient, engine: Engine) -> None:
    body = send(event_client, make_event(0))
    assert body["session_quality"] is None
    assert count(engine, SessionRow) == 0


def test_database_failure_undoes_the_batch(
    event_client: TestClient, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_args: object) -> None:
        raise RuntimeError("private detail")

    monkeypatch.setattr(intake, "load_session_quality", fail)
    response = event_client.post(PATH, json=make_batch(make_event(1), make_event(0)))
    assert response.status_code == 500
    assert "private detail" not in response.text
    assert [count(engine, m) for m in (EventRow, SessionRow, RejectedEventRow)] == [0, 0, 0]


def test_missing_tables_is_503(settings: Settings) -> None:
    with TestClient(create_app(settings)) as client:
        response = client.post(PATH, json=make_batch(make_event()))
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "SERVICE_UNAVAILABLE"
    assert "sqlite" not in response.text.lower()
    assert "no such table" not in response.text


# --- Sequence through the API ---


def test_gap_then_resolved(event_client: TestClient) -> None:
    gap = send(event_client, make_event(1), make_event(3))["session_quality"]
    assert gap["missing_ranges"] == [{"first": 2, "last": 2}]
    assert gap["quality"] == "incomplete"
    filled = send(event_client, make_event(2))["session_quality"]
    assert filled["missing_ranges"] == []
    assert filled["out_of_order_sequences"] == [2]
    assert filled["quality"] == "valid"


def test_out_of_order_events_are_accepted(event_client: TestClient) -> None:
    for number in (3, 1, 2):
        body = send(event_client, make_event(number))
        assert body["accepted"] == 1
    assert body["session_quality"]["out_of_order_sequences"] == [1, 2]
    assert body["session_quality"]["quality"] == "valid"


def test_late_event_is_accepted(event_client: TestClient) -> None:
    body = send(event_client, make_event(occurred_at="2026-01-01T00:00:00Z"))
    assert body["accepted"] == 1
    assert body["session_quality"]["late_sequences"] == [1]


# --- Whole-request errors ---


@pytest.mark.parametrize(
    ("content", "status"),
    [
        (b"{broken", 400),
        (b"\xff\xfe", 400),
        (b'{"a": NaN}', 400),
        (b"[" * 100_000, 400),
        (b"1" * 10_000, 400),
        (b"[]", 422),
        (b"{}", 422),
        (b'{"run_id":"RUN-A","session_id":"SES-000001","events":[]}', 422),
        (b'{"run_id":"bad","session_id":"SES-000001","events":[{}]}', 422),
        (b" " * 262_145, 413),
    ],
)
def test_bad_requests(event_client: TestClient, content: bytes, status: int) -> None:
    response = event_client.post(
        PATH, content=content, headers={"Content-Type": "application/json"}
    )
    assert response.status_code == status
    assert set(response.json()["error"]) == {"code", "message", "request_id"}


def test_json_content_type_is_required(event_client: TestClient) -> None:
    response = event_client.post(
        PATH, content=json.dumps(make_batch(make_event())), headers={"Content-Type": "text/plain"}
    )
    assert response.status_code == 400


def test_unknown_batch_field_is_not_repeated(event_client: TestClient) -> None:
    response = event_client.post(PATH, json=make_batch(make_event(), jane_doe="x"))
    assert response.status_code == 422
    assert "jane_doe" not in response.text


def test_batch_limit_is_configurable(settings: Settings) -> None:
    migrate(settings.database_path)
    with TestClient(create_app(settings.model_copy(update={"max_batch_events": 2}))) as client:
        assert send(client, make_event(1), make_event(2))["accepted"] == 2
        three = make_batch(*(make_event(number) for number in (3, 4, 5)))
        assert client.post(PATH, json=three).status_code == 413


def test_odd_text_is_rejected_safely(event_client: TestClient) -> None:
    body = r'{"run_id":"RUN-TEST-001","session_id":"SES-000001","events":[{"event_id":"\ud800"}]}'
    response = event_client.post(PATH, content=body, headers={"Content-Type": "application/json"})
    assert response.status_code == 202
    assert len(response.json()["rejected"]) == 1


# --- Privacy ---


def test_private_values_reach_no_log_reply_or_file(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    secret = "zebra-secret-77"
    migrate(settings.database_path)
    with TestClient(create_app(settings)) as client:
        logging.getLogger().setLevel(logging.DEBUG)
        for event in (
            make_event(password=secret),
            make_event(**{secret: 1}),
            make_event(2, "search_submit", {"query_token": secret, "query_length": 5}),
            make_event(page_path=f"/{secret}"),
            make_event(event_properties={"raw_input": {"value": secret}}),
            make_event(event_id=secret),
        ):
            body = send(client, event)
            assert secret not in json.dumps(body)
            assert body["accepted"] == 0
        assert secret not in client.post(PATH, json={secret: secret}).text
    assert secret not in capsys.readouterr().err
    for file in Path(settings.database_path.parent).iterdir():
        assert secret.encode() not in file.read_bytes()


def test_health_still_works_after_migration(event_client: TestClient) -> None:
    assert event_client.get("/health").json() == {"data_class": "simulated", "status": "ok"}


def test_separate_engine_sees_committed_events(
    event_client: TestClient, settings: Settings
) -> None:
    send(event_client, make_event())
    other = create_database_engine(settings.database_path)
    assert count(other, EventRow) == 1
    other.dispose()
