"""Run creation, run tokens, and server-made session IDs."""

import hashlib
import json
import logging
import re
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from backend import create_run as command_line
from backend.config import Settings
from backend.database.engine import create_database_engine, create_session_factory
from backend.database.models import IssuedSessionRow, RunRow, RunTokenRow
from backend.logging_config import redact
from backend.main import create_app
from backend.tracking import runs
from backend.tracking.runs import NewRun, TokenRejected, create_run, find_token_run
from backend.tracking.schemas import EventBatch
from tests.event_helpers import TOKEN_HEADER, make_batch, make_event, migrate

PATH = "/api/v1/events"
NOW = datetime(2027, 1, 15, tzinfo=UTC)
TABLES = ("session", "event", "rejected_event", "rejection_count")


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    migrate(settings.database_path)
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8000") as client:
        yield client


def new_run(client: TestClient, sessions: int = 2, **options: Any) -> NewRun:
    now = options.get("now", datetime.now(UTC))
    life = options.get("life", timedelta(hours=1))
    return create_run(client.app.state.session_factory, sessions, life, now)


def batch_for(run: NewRun, session: str | None = None, **changes: Any) -> dict[str, Any]:
    ids = {"run_id": run.run_id, "session_id": session or run.session_ids[0]}
    return make_batch(make_event(1, **ids), **ids) | changes


def post(client: TestClient, batch: Any, token: str | None) -> Any:
    return client.post(PATH, json=batch, headers={} if token is None else {TOKEN_HEADER: token})


def stored(client: TestClient) -> int:
    with client.app.state.engine.connect() as db:
        return sum(db.scalar(text(f"SELECT count(*) FROM {table}")) for table in TABLES)


def test_run_has_random_ids_that_the_event_rules_accept(client: TestClient) -> None:
    first, second = new_run(client, 50), new_run(client, 50)
    assert len({*first.session_ids, *second.session_ids}) == 100
    assert first.run_id != second.run_id and first.token != second.token
    assert re.fullmatch(r"eiq_rt_[A-Za-z0-9_-]{43}", first.token)
    for session_id in first.session_ids:
        EventBatch(run_id=first.run_id, session_id=session_id, events=[{}])
    assert first.token not in repr(first)


def test_only_the_hash_is_stored(client: TestClient) -> None:
    run = new_run(client)
    with Session(client.app.state.engine) as db:
        row = db.scalars(select(RunTokenRow)).one()
    assert row.token_sha256 == hashlib.sha256(run.token.encode()).hexdigest()
    assert (row.run_id, row.expires_at) == (run.run_id, run.expires_at)


@pytest.mark.parametrize("count", [0, -1, 1001])
def test_bad_session_counts(client: TestClient, count: int) -> None:
    with pytest.raises(ValueError):
        new_run(client, count)


@pytest.mark.parametrize("life", [timedelta(0), timedelta(hours=-1), timedelta(hours=24.1)])
def test_bad_token_life(client: TestClient, life: timedelta) -> None:
    with pytest.raises(ValueError):
        new_run(client, life=life)


def test_failed_creation_leaves_nothing(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    new_run(client, 1)
    used = iter(["RUN-NEW", "SES-SAMEID"])
    with Session(client.app.state.engine) as db, db.begin():
        db.add(
            IssuedSessionRow(
                session_id="SES-SAMEID",
                run_id=db.scalars(select(RunRow.run_id)).one(),
                created_at=NOW,
            )
        )
    monkeypatch.setattr(runs, "_random_id", lambda _prefix: next(used))
    with pytest.raises(Exception, match="UNIQUE"):
        new_run(client, 1)
    with Session(client.app.state.engine) as db:
        counts = [
            db.scalar(select(func.count()).select_from(model))
            for model in (RunRow, RunTokenRow, IssuedSessionRow)
        ]
    assert counts == [1, 1, 2]  # exactly what was there before


def test_good_token_is_accepted(client: TestClient) -> None:
    run = new_run(client)
    reply = post(client, batch_for(run), run.token)
    assert (reply.status_code, reply.json()["accepted"]) == (202, 1)


@pytest.mark.parametrize("path", [PATH, "/api/v1/events:batch"])
@pytest.mark.parametrize(
    "token",
    [None, "", "x", "eiq_rt_" + "A" * 43, "eiq_rt_" + "A" * 44, "eiq_rt_" + "!" * 43, "A" * 5000],
)
def test_missing_and_wrong_tokens_store_nothing(
    client: TestClient, path: str, token: str | None
) -> None:
    run = new_run(client)
    headers = {} if token is None else {TOKEN_HEADER: token}
    reply = client.post(path, json=batch_for(run), headers=headers)
    assert (reply.status_code, reply.json()["error"]["code"]) == (401, "NOT_SIGNED_IN")
    assert stored(client) == 0


def test_the_stored_hash_is_not_a_token(client: TestClient) -> None:
    run = new_run(client)
    digest = hashlib.sha256(run.token.encode()).hexdigest()
    assert post(client, batch_for(run), digest).status_code == 401


def test_two_token_headers_are_refused(client: TestClient) -> None:
    run = new_run(client)
    headers = [(TOKEN_HEADER, run.token), (TOKEN_HEADER, run.token)]
    assert client.post(PATH, json=batch_for(run), headers=headers).status_code == 401


def test_token_elsewhere_does_not_work(client: TestClient) -> None:
    run = new_run(client)
    assert client.post(f"{PATH}?run_token={run.token}", json=batch_for(run)).status_code == 401
    assert post(client, batch_for(run, run_token=run.token), None).status_code == 401
    reply = post(client, batch_for(run, run_token=run.token), run.token)
    assert reply.status_code == 422 and run.token not in reply.text
    assert stored(client) == 0


def test_expired_token_reads_like_a_wrong_one(client: TestClient) -> None:
    run = new_run(client, now=datetime.now(UTC) - timedelta(hours=2))
    expired = post(client, batch_for(run), run.token)
    wrong = post(client, batch_for(run), "eiq_rt_" + "A" * 43)
    assert expired.status_code == 401
    assert expired.json()["error"]["message"] == wrong.json()["error"]["message"]
    assert stored(client) == 0


def test_exact_expiry_moment(client: TestClient) -> None:
    run = new_run(client, now=NOW)
    with client.app.state.session_factory() as db:
        just_before = run.expires_at - timedelta(microseconds=1)
        assert find_token_run(db, run.token, just_before) == run.run_id
        with pytest.raises(TokenRejected):
            find_token_run(db, run.token, run.expires_at)


def test_expiry_is_checked_again_with_the_events(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = new_run(client, now=datetime.now(UTC) - timedelta(hours=2))
    monkeypatch.setattr("backend.api.events.check_token", lambda *_args: None)
    assert post(client, batch_for(run), run.token).status_code == 401
    assert stored(client) == 0


def test_bad_token_is_refused_before_the_body_is_read(client: TestClient) -> None:
    reply = client.post(PATH, content=b"{broken", headers={TOKEN_HEADER: "x"})
    assert reply.status_code == 401


def test_token_cannot_be_used_for_another_run(client: TestClient) -> None:
    mine, other = new_run(client), new_run(client)
    reply = post(client, batch_for(other), mine.token)
    assert (reply.status_code, reply.json()["error"]["code"]) == (403, "NOT_ALLOWED")
    # Naming my own run does not help either: the session belongs to the other run.
    batch = batch_for(mine, other.session_ids[0])
    assert post(client, batch, mine.token).status_code == 409
    assert stored(client) == 0


def test_made_up_session_is_refused(client: TestClient) -> None:
    run = new_run(client)
    reply = post(client, batch_for(run, "SES-MADEUP0001"), run.token)
    assert (reply.status_code, reply.json()["error"]["code"]) == (403, "NOT_ALLOWED")
    assert stored(client) == 0


def test_older_session_stays_closed(client: TestClient) -> None:
    run = new_run(client)
    with client.app.state.engine.begin() as db:
        db.execute(
            text("INSERT INTO session VALUES (:s, :r, 'simulated', :t, 0, NULL, NULL)"),
            {"s": "SES-OLD001", "r": run.run_id, "t": "2027-01-15T00:00:00.000000Z"},
        )
    assert post(client, batch_for(run, "SES-OLD001"), run.token).status_code == 403


def test_no_web_address_creates_a_run(client: TestClient) -> None:
    for path in ("/api/v1/runs", "/api/v1/run", "/runs"):
        assert client.post(path, json={}).status_code == 404


def test_token_reaches_no_reply_log_or_file(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    migrate(settings.database_path)
    # Start the app here, not in a fixture: pytest changes its output stream in between.
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8000") as client:
        logging.getLogger().setLevel(logging.DEBUG)
        run, other = new_run(client), new_run(client)
        event = batch_for(run)["events"][0]
        unused = run.session_ids[1]
        replies = [
            post(client, batch_for(run), run.token),
            post(client, batch_for(other), run.token),
            post(client, batch_for(run, unused, events=[event | {"x": run.token}]), run.token),
            post(client, batch_for(run, events=[event | {"element_id": run.token}]), run.token),
            post(client, {"run_id": run.token}, run.token),
            client.post(f"/nothing/{run.token}"),
        ]
    assert [reply.status_code for reply in replies] == [202, 403, 202, 202, 422, 404]
    for reply in replies:
        assert run.token not in reply.text + str(reply.headers)
    logs = capsys.readouterr().err
    assert "Request finished" in logs and run.token not in logs
    for file in settings.database_path.parent.iterdir():
        assert run.token.encode() not in file.read_bytes(), file


def test_log_filter_hides_a_token_anywhere() -> None:
    token = "eiq_rt_" + "aB3-_" * 8 + "xyz"
    assert redact(f"oops {token} here") == "oops [REDACTED] here"


# --- Command line ---


def run_command(path: Path, monkeypatch: pytest.MonkeyPatch, *arguments: str) -> int:
    settings = Settings(_env_file=None, database_path=path)
    monkeypatch.setattr(command_line, "get_settings", lambda: settings)
    return command_line.main(arguments)


def test_command_creates_a_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "main.sqlite"
    migrate(path)
    assert run_command(path, monkeypatch, "--sessions", "3") == 0
    shown = capsys.readouterr()
    body = json.loads(shown.out)
    assert len(body["session_ids"]) == 3
    assert body["run_token"] not in shown.err
    engine = create_database_engine(path)
    with create_session_factory(engine)() as db:
        assert find_token_run(db, body["run_token"], datetime.now(UTC)) == body["run_id"]
    engine.dispose()


@pytest.mark.parametrize(
    "arguments",
    [("0",), ("1001",), ("5", "--hours", "25"), ("5", "--hours", "nan"), ("5", "--hours", "inf")],
)
def test_command_refuses_bad_numbers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, arguments: tuple[str, ...]
) -> None:
    path = tmp_path / "main.sqlite"
    migrate(path)
    assert run_command(path, monkeypatch, "--sessions", *arguments) == 2


def test_command_needs_a_ready_database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "missing.sqlite"
    assert run_command(path, monkeypatch, "--sessions", "3") == 1
    assert not path.exists()
    path.touch()
    assert run_command(path, monkeypatch, "--sessions", "3") == 1
