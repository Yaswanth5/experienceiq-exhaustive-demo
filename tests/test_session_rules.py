"""Approved words, hidden test data, timeouts, late ends, and second starts."""

import json
import random
import re
import sqlite3
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from itertools import permutations
from typing import Any

import pytest
from sqlalchemy import Engine, inspect, select, text, update

from backend.config import PROJECT_ROOT, Settings
from backend.database.models import SessionRow
from backend.main import create_app
from backend.tracking import timeouts, vocabulary
from backend.tracking.intake import IntakeLimits, ingest_batch
from backend.tracking.quality import IntakeProblems, SessionQuality, StoredEvent, analyze_session
from backend.tracking.schemas import FORBIDDEN_NAMES, EventBatch
from backend.tracking.timeouts import close_silent_sessions
from tests.event_helpers import (
    RUN_ID,
    SAMPLE_PROPERTIES,
    SESSION_ID,
    LocalClient,
    make_batch,
    make_event,
    migrate_with_test_runs,
    test_token,
)

PATH = "/api/v1/events"
IDLE = timedelta(seconds=60)
LIMITS = IntakeLimits(8192, 100, timedelta(seconds=30), IDLE)
END = ("session_end", {"reason": "left", "dropped_count": 0})


@pytest.fixture
def client(settings: Settings) -> Iterator[LocalClient]:
    migrate_with_test_runs(settings.database_path)
    with LocalClient(create_app(settings)) as client:
        yield client


def send(client: LocalClient, *events: Any) -> dict[str, Any]:
    reply = client.post(PATH, json=make_batch(*events))
    assert reply.status_code == 202, reply.text
    return reply.json()


# --- Approved words ---


@pytest.mark.parametrize("element", sorted(vocabulary.ELEMENTS))
def test_approved_elements(client: LocalClient, element: str) -> None:
    assert send(client, make_event(1, element_id=element))["accepted"] == 1


def test_unknown_element_is_refused_and_counted(client: LocalClient) -> None:
    body = send(client, make_event(1), make_event(2, element_id="nav.unknown"))
    assert body["rejected"][0]["reason_code"] == "UNKNOWN_ELEMENT"
    assert body["rejected"][0]["field"] == "element_id"
    assert body["session_quality"]["rejected_reasons"] == {"UNKNOWN_ELEMENT": 1}
    assert "nav.unknown" not in json.dumps(body)


SITE_WORDS = [
    ("goal_visible", "goal_type", "period_changed"),
    ("goal_visible", "goal_type", "periods_compared"),
    ("filter_change", "filter_id", "period"),
    ("client_error", "error_code", "script_error"),
    ("client_error", "component", "app"),
]


@pytest.mark.parametrize(("kind", "name", "word"), SITE_WORDS)
def test_site_word_is_accepted_only_in_its_own_list(
    client: LocalClient, kind: str, name: str, word: str
) -> None:
    good = make_event(1, kind, SAMPLE_PROPERTIES[kind] | {name: word})
    assert send(client, good)["accepted"] == 1
    number = 2
    for other_kind, other_name in TEXT_FIELDS:
        if other_name == name:
            continue  # the same list, perhaps used by another event type
        bad = make_event(
            number, other_kind, SAMPLE_PROPERTIES[other_kind] | {other_name: word}
        )
        assert send(client, bad)["accepted"] == 0, (other_kind, other_name)
        number += 1
    near_miss = make_event(number, kind, SAMPLE_PROPERTIES[kind] | {name: word + "_x"})
    assert send(client, near_miss)["accepted"] == 0


def test_guide_lists_exactly_the_approved_words() -> None:
    guide = (PROJECT_ROOT / "docs" / "event_core_setup.md").read_text(encoding="utf-8")
    for title in (
        "Elements", "Filters", "Tabs", "Fields", "Errors", "Routes", "Components", "States", "Goals",
    ):  # fmt: skip
        (line,) = re.findall(rf"^\| {title} \| (.+) \|$", guide, flags=re.MULTILINE)
        assert set(re.findall(r"`([^`]+)`", line)) == getattr(vocabulary, title.upper()), title


# Every property that holds text. Found from the samples, so none can be forgotten.
TEXT_FIELDS = [
    (kind, name)
    for kind, properties in SAMPLE_PROPERTIES.items()
    for name, value in properties.items()
    if isinstance(value, str)
] + [("layout_shift", "nearby_element")]


@pytest.mark.parametrize(("kind", "name"), TEXT_FIELDS)
def test_no_property_accepts_a_hidden_code(client: LocalClient, kind: str, name: str) -> None:
    for word in ("f03", "p06", "j03-s6", "friction", "seed.1", "jane"):
        body = send(client, make_event(2, kind, SAMPLE_PROPERTIES[kind] | {name: word}))
        assert body["accepted"] == 0
        assert f'"{word}"' not in json.dumps(body)


HIDDEN = (
    "persona_id", "scenario", "scenarioId", "pair_id", "seed", "raw_seed", "master_seed",
    "friction_code", "is_decoy", "answer_key", "planted_condition", "true_outcome", "goal_met",
)  # fmt: skip


@pytest.mark.parametrize("name", HIDDEN)
def test_hidden_names_are_refused_anywhere(client: LocalClient, name: str) -> None:
    event = make_event(1)
    nested = event | {"event_properties": {"entry_page": {name: "x"}}}
    for bad in (event | {name: "x"}, nested):
        assert send(client, bad)["rejected"][0]["reason_code"] == "FORBIDDEN_PROPERTY"
    assert client.post(PATH, json=make_batch(event, **{name: "x"})).status_code == 422


def test_hidden_names_are_in_the_shared_list() -> None:
    assert {name.replace("_", "").lower() for name in HIDDEN} <= FORBIDDEN_NAMES


def test_main_tables_have_no_hidden_columns(client: LocalClient) -> None:
    inspector = inspect(client.app.state.engine)
    hidden = ("persona", "scenario", "pair", "seed", "friction", "decoy", "goalmet")
    for table in inspector.get_table_names():
        for column in inspector.get_columns(table):
            plain = column["name"].replace("_", "")
            assert not any(word in plain for word in hidden), f"{table}.{plain}"


# --- After the end, and second starts ---


def test_event_after_the_end(client: LocalClient) -> None:
    quality = send(client, make_event(1), make_event(2, *END), make_event(3))["session_quality"]
    assert quality["event_count"] == 3  # kept, but flagged
    assert (quality["after_end_sequences"], quality["quality"]) == ([3], "incomplete")


def test_second_end_is_after_the_end(client: LocalClient) -> None:
    body = send(client, make_event(1), make_event(2, *END), make_event(3, *END))
    assert body["session_quality"]["after_end_sequences"] == [3]


def test_event_that_only_arrives_after_the_end_is_fine(client: LocalClient) -> None:
    send(client, make_event(1), make_event(3, *END))
    quality = send(client, make_event(2))["session_quality"]
    assert (quality["after_end_sequences"], quality["quality"]) == ([], "valid")


def test_second_start(client: LocalClient) -> None:
    again = make_event(2, "session_start", {"entry_page": "home"})
    quality = send(client, make_event(1), again)["session_quality"]
    assert (quality["duplicate_start_sequences"], quality["quality"]) == ([2], "incomplete")


def test_resending_the_start_is_not_a_second_start(client: LocalClient) -> None:
    start = make_event(1)
    quality = send(client, start, start)["session_quality"]
    assert (quality["duplicate_start_sequences"], quality["quality"]) == ([], "valid")


# --- Timeouts ---


T0 = datetime(2027, 1, 15, tzinfo=UTC)


def ingest_at(client: LocalClient, seconds: float, *events: Any) -> SessionQuality:
    quality = ingest_batch(
        client.app.state.session_factory,
        EventBatch.model_validate(make_batch(*events)),
        LIMITS,
        "REQ-test",
        T0 + timedelta(seconds=seconds),
        test_token(RUN_ID),
    ).session_quality
    assert quality is not None
    return quality


@pytest.fixture
def timed(client: LocalClient, monkeypatch: pytest.MonkeyPatch) -> LocalClient:
    # These tests choose the time, so the real clock must not matter.
    monkeypatch.setattr("backend.tracking.intake.find_token_run", lambda *_args: RUN_ID)
    return client


def timed_out_at(engine: Engine) -> datetime | None:
    with engine.connect() as connection:
        return connection.scalar(select(SessionRow.timed_out_at))


@pytest.mark.parametrize(("seconds", "silent"), [(59.999, False), (60, True), (61, True)])
@pytest.mark.parametrize("by_sweep", [False, True])
def test_limit_is_the_same_for_a_batch_and_a_sweep(
    timed: LocalClient, seconds: float, silent: bool, by_sweep: bool
) -> None:
    ingest_at(timed, 0, make_event(1))
    if by_sweep:
        now = T0 + timedelta(seconds=seconds)
        assert close_silent_sessions(timed.app.state.session_factory, IDLE, now) == int(silent)
    else:
        assert ingest_at(timed, seconds, make_event(2)).timed_out is silent
    assert timed_out_at(timed.app.state.engine) == (T0 + IDLE if silent else None)


def test_events_after_a_timeout_are_kept_and_flagged(timed: LocalClient) -> None:
    ingest_at(timed, 0, make_event(1))
    quality = ingest_at(timed, 90, make_event(2), make_event(3, *END))
    assert (quality.event_count, quality.quality) == (3, "incomplete")
    assert quality.after_timeout_sequences == [2, 3]
    assert ingest_at(timed, 91, make_event(4)).timed_out is True  # an end does not undo it


def test_steady_activity_never_times_out(timed: LocalClient) -> None:
    for number in range(1, 6):
        quality = ingest_at(timed, number * 59, make_event(number))
    assert (quality.timed_out, quality.quality) == (False, "valid")


def at(seconds: float) -> datetime:
    return T0 + timedelta(seconds=seconds)


def last_activity(client: LocalClient, session_id: str = SESSION_ID) -> datetime | None:
    """Fails if the session does not exist, so None always means an empty value."""
    statement = select(SessionRow.last_activity_at).where(SessionRow.session_id == session_id)
    with client.app.state.engine.connect() as connection:
        return connection.execute(statement).scalar_one()


@pytest.mark.parametrize(
    "kind", ["refused", "duplicate", "refused_and_duplicate", "sequence_conflict", "id_conflict"]
)
def test_batch_with_nothing_new_is_not_activity(timed: LocalClient, kind: str) -> None:
    start = make_event(1)
    ingest_at(timed, 0, start)
    events = {
        "refused": [make_event(0)],
        "duplicate": [start],
        "refused_and_duplicate": [make_event(0), start],
        "sequence_conflict": [make_event(1)],
        "id_conflict": [start | {"mono_ms": 999.0}],
    }[kind]
    assert ingest_at(timed, 50, *events).event_count == 1  # nothing new was stored
    assert last_activity(timed) == T0
    factory = timed.app.state.session_factory
    assert close_silent_sessions(factory, IDLE, at(59.999)) == 0
    assert close_silent_sessions(factory, IDLE, at(60)) == 1


@pytest.mark.parametrize("kind", ["refused", "duplicate"])
def test_repeats_cannot_hold_a_session_open(timed: LocalClient, kind: str) -> None:
    start = make_event(1)
    ingest_at(timed, 0, start)
    for seconds in range(50, 601, 50):
        ingest_at(timed, seconds, make_event(0) if kind == "refused" else start)
    assert timed_out_at(timed.app.state.engine) == at(60)


@pytest.mark.parametrize(("seconds", "silent"), [(109.999, False), (110, True)])
@pytest.mark.parametrize("new_first", [True, False])
@pytest.mark.parametrize("other", ["refused", "duplicate"])
def test_one_new_event_makes_a_mixed_batch_activity(
    timed: LocalClient, other: str, new_first: bool, seconds: float, silent: bool
) -> None:
    start, new = make_event(1), make_event(2)
    ingest_at(timed, 0, start)
    extra = make_event(0) if other == "refused" else start
    ingest_at(timed, 50, *([new, extra] if new_first else [extra, new]))
    assert last_activity(timed) == at(50)
    assert ingest_at(timed, seconds, make_event(3)).timed_out is silent


@pytest.mark.parametrize(("seconds", "silent"), [(59.999, False), (60, True), (90, True)])
@pytest.mark.parametrize("kind", ["refused", "duplicate"])
def test_batch_with_nothing_new_still_reveals_a_timeout(
    timed: LocalClient, kind: str, seconds: float, silent: bool
) -> None:
    start = make_event(1)
    ingest_at(timed, 0, start)
    quality = ingest_at(timed, seconds, make_event(0) if kind == "refused" else start)
    assert quality.timed_out is silent
    assert timed_out_at(timed.app.state.engine) == (at(60) if silent else None)
    assert last_activity(timed) == T0


@pytest.mark.parametrize(("seconds", "silent"), [(59.999, False), (60, True), (90, True)])
def test_late_end_does_not_hide_silence(
    timed: LocalClient, seconds: float, silent: bool
) -> None:
    ingest_at(timed, 0, make_event(1))
    assert ingest_at(timed, seconds, make_event(2, *END)).timed_out is silent


def test_first_stored_event_sets_activity(timed: LocalClient) -> None:
    ingest_at(timed, 5, make_event(0), make_event(1))
    assert last_activity(timed) == at(5)


def test_new_session_with_only_a_conflict_has_no_activity(timed: LocalClient) -> None:
    other = {"session_id": "SES-000002"}

    def send_other(seconds: float, event: dict[str, Any]) -> list[str]:
        reply = ingest_batch(
            timed.app.state.session_factory,
            EventBatch.model_validate(make_batch(event | other, **other)),
            LIMITS,
            "REQ-test",
            at(seconds),
            test_token(RUN_ID),
        )
        return [item.reason_code for item in reply.rejected]

    event = make_event(1)
    ingest_at(timed, 0, event)
    assert send_other(1, event) == ["EVENT_ID_CONFLICT"]
    assert last_activity(timed, "SES-000002") is None
    # The first session times out; the other has not really begun.
    assert close_silent_sessions(timed.app.state.session_factory, IDLE, at(120)) == 1
    assert send_other(130, make_event(1)) == []
    assert last_activity(timed, "SES-000002") == at(130)
    with timed.app.state.engine.connect() as connection:
        times = connection.execute(select(SessionRow.session_id, SessionRow.timed_out_at)).all()
    assert dict(map(tuple, times)) == {SESSION_ID: at(60), "SES-000002": None}


def test_failed_batch_does_not_change_activity(
    timed: LocalClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    ingest_at(timed, 0, make_event(1))

    def fail(*_args: object) -> None:
        raise RuntimeError

    monkeypatch.setattr("backend.tracking.intake.load_session_quality", fail)
    for seconds in (50, 90):  # would change the activity time, then the timeout too
        with pytest.raises(RuntimeError):
            ingest_at(timed, seconds, make_event(2))
    assert last_activity(timed) == T0
    assert timed_out_at(timed.app.state.engine) is None


def test_older_batch_keeps_the_newer_activity_time(timed: LocalClient) -> None:
    ingest_at(timed, 50, make_event(1))
    ingest_at(timed, 10, make_event(2))
    assert last_activity(timed) == at(50)


def test_parallel_batches_keep_the_newest_stored_time(timed: LocalClient) -> None:
    ingest_at(timed, 0, make_event(1))

    def send_one(number: int) -> None:
        # Even numbers are new events. Odd ones are refused, including the latest, 41.
        ingest_at(timed, number, make_event(number if number % 2 == 0 else 0))

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(send_one, range(2, 42)))
    assert last_activity(timed) == at(40)


def test_ended_session_does_not_time_out(timed: LocalClient) -> None:
    ingest_at(timed, 0, make_event(1), make_event(2, *END))
    later = T0 + timedelta(hours=1)
    assert close_silent_sessions(timed.app.state.session_factory, IDLE, later) == 0
    assert ingest_at(timed, 3600, make_event(3)).timed_out is False


def test_older_batch_cannot_move_activity_back(timed: LocalClient) -> None:
    ingest_at(timed, 50, make_event(1))
    ingest_at(timed, 10, make_event(2))
    assert ingest_at(timed, 100, make_event(3)).timed_out is False


def test_sweep_runs_once_and_skips_old_and_unused_sessions(timed: LocalClient) -> None:
    factory = timed.app.state.session_factory
    later = T0 + timedelta(hours=1)
    assert close_silent_sessions(factory, IDLE, later) == 0  # issued, but never used
    ingest_at(timed, 0, make_event(1))
    assert close_silent_sessions(factory, IDLE, later) == 1
    assert close_silent_sessions(factory, IDLE, later) == 0
    with timed.app.state.engine.begin() as connection:
        connection.execute(update(SessionRow).values(last_activity_at=None, timed_out_at=None))
    assert close_silent_sessions(factory, IDLE, later) == 0  # from before migration 0003


def test_running_api_closes_silent_sessions(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(timeouts, "SWEEP_SECONDS", 0.05)
    migrate_with_test_runs(settings.database_path)
    app = create_app(settings.model_copy(update={"session_idle_seconds": 1}))
    with LocalClient(app) as client:
        send(client, make_event(1))
        deadline = time.monotonic() + 10
        while timed_out_at(app.state.engine) is None and time.monotonic() < deadline:
            time.sleep(0.05)
        assert timed_out_at(app.state.engine) is not None
        assert send(client, make_event(2))["session_quality"]["timed_out"] is True


def test_sweep_without_tables_warns_once(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(timeouts, "SWEEP_SECONDS", 0.02)
    with LocalClient(create_app(settings)) as client:
        time.sleep(0.5)
        assert client.get("/health").status_code == 200
    assert capsys.readouterr().err.count("could not be checked") == 1


def test_timeout_rule_by_itself() -> None:
    start = StoredEvent(1, "session_start", 0, T0, T0)
    problems = IntakeProblems(timed_out_at=T0 + IDLE)
    result = analyze_session(SESSION_ID, [start], problems, timedelta(seconds=30))
    assert (result.quality, result.timed_out) == ("incomplete", True)
    assert result.after_timeout_sequences == []


# --- Timeouts do not depend on who gets the database lock first ---


def sweep_at(client: LocalClient, seconds: float) -> int:
    return close_silent_sessions(client.app.state.session_factory, IDLE, at(seconds))


def deadline(client: LocalClient) -> datetime | None:
    return timed_out_at(client.app.state.engine)


@pytest.mark.parametrize(
    ("arrived", "late"), [(59.9, False), (59.999999, False), (60, True), (60.05, True)]
)
@pytest.mark.parametrize("kind", ["event", "end"])
def test_sweep_that_commits_first(
    timed: LocalClient, arrived: float, late: bool, kind: str
) -> None:
    ingest_at(timed, 0, make_event(1))
    assert sweep_at(timed, 60.1) == 1
    quality = ingest_at(timed, arrived, make_event(2, *END) if kind == "end" else make_event(2))
    assert quality.timed_out is late
    assert quality.after_timeout_sequences == ([2] if late else [])
    assert quality.quality == ("incomplete" if late else "valid")
    assert deadline(timed) == (at(60) if late else None)


@pytest.mark.parametrize(
    ("times", "expected"),
    [
        ((0, 59, 61), None),
        ((0, 59, 118, 177), None),
        ((0, 60, 61), 60),
        ((0, 61), 60),
        ((0, 59, 119, 120), 119),
        ((0, 100, 300), 60),
    ],
)
def test_commit_order_does_not_matter(
    timed: LocalClient, times: tuple[int, ...], expected: int | None
) -> None:
    events = {t: make_event(n) for n, t in enumerate(times, start=1)}
    for order in permutations(times):
        with timed.app.state.engine.begin() as connection:
            connection.exec_driver_sql("DELETE FROM event")
            connection.exec_driver_sql("DELETE FROM session")
        for t in order:
            ingest_at(timed, t, events[t])
        assert deadline(timed) == (None if expected is None else at(expected)), order


@pytest.mark.parametrize("kind", ["refused", "duplicate"])
def test_batch_with_nothing_new_that_commits_too_early(timed: LocalClient, kind: str) -> None:
    start = make_event(1)
    ingest_at(timed, 0, start)
    assert ingest_at(timed, 61, make_event(0) if kind == "refused" else start).timed_out is True
    assert ingest_at(timed, 59, make_event(2)).timed_out is False


@pytest.mark.parametrize("kind", ["refused", "duplicate"])
def test_old_batch_with_nothing_new_cannot_undo_a_timeout(timed: LocalClient, kind: str) -> None:
    start = make_event(1)
    ingest_at(timed, 0, start)
    assert sweep_at(timed, 60.1) == 1
    assert ingest_at(timed, 59, make_event(0) if kind == "refused" else start).timed_out is True


def test_waiting_batch_moves_the_deadline(timed: LocalClient) -> None:
    ingest_at(timed, 0, make_event(1))
    assert sweep_at(timed, 200) == 1
    ingest_at(timed, 30, make_event(2))
    assert sweep_at(timed, 200) == 1
    assert deadline(timed) == at(90)


def test_real_timeout_stays(timed: LocalClient) -> None:
    ingest_at(timed, 0, make_event(1))
    sweep_at(timed, 65)
    for number, seconds in enumerate((70, 75, 80), start=2):
        assert ingest_at(timed, seconds, make_event(number)).timed_out is True
    assert ingest_at(timed, 85, make_event(5, *END)).timed_out is True
    assert deadline(timed) == at(60)


def test_end_stops_the_clock_in_any_order(timed: LocalClient) -> None:
    ingest_at(timed, 0, make_event(1))
    ingest_at(timed, 200, make_event(3))  # looks silent until the end at 30 is stored
    assert deadline(timed) == at(60)
    quality = ingest_at(timed, 30, make_event(2, *END))
    assert (quality.timed_out, quality.after_end_sequences) == (False, [3])


def test_failed_batch_does_not_undo_a_timeout(
    timed: LocalClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    ingest_at(timed, 0, make_event(1))
    sweep_at(timed, 60.1)

    def fail(*_args: object) -> None:
        raise RuntimeError

    monkeypatch.setattr("backend.tracking.intake.load_session_quality", fail)
    with pytest.raises(RuntimeError):
        ingest_at(timed, 59, make_event(2))
    assert (deadline(timed), last_activity(timed)) == (at(60), T0)


def test_batch_and_sweep_both_waiting_for_a_held_lock(timed: LocalClient) -> None:
    ingest_at(timed, 0, make_event(1))
    path = timed.app.state.settings.database_path
    other = sqlite3.connect(path, isolation_level=None)
    other.execute("BEGIN IMMEDIATE")
    with ThreadPoolExecutor(2) as pool:
        swept = pool.submit(sweep_at, timed, 60.1)
        stored = pool.submit(ingest_at, timed, 59.9, make_event(2))
        time.sleep(0.3)
        assert not swept.done() and not stored.done()
        other.execute("ROLLBACK")
        swept.result()
        stored.result()
    other.close()
    assert deadline(timed) is None  # whichever of the two went first


@pytest.mark.parametrize("gap", [False, True])
@pytest.mark.parametrize("seed", range(5))
def test_parallel_batches_and_sweeps(timed: LocalClient, gap: bool, seed: int) -> None:
    times = [t for t in range(0, 401, 20) if not (gap and 120 < t < 240)]
    jobs: list[tuple[str, float, Any]] = [
        ("batch", t, make_event(n)) for n, t in enumerate(times, start=1)
    ]
    jobs += [("sweep", t + 0.5, None) for t in range(0, 420, 20)]
    jobs += [("batch", t + 1, make_event(0)) for t in times[:5]]
    random.Random(seed).shuffle(jobs)
    factory = timed.app.state.session_factory

    def do(job: tuple[str, float, Any]) -> None:
        kind, seconds, event = job
        if kind == "sweep":
            sweep_at(timed, seconds)
            return
        # A refused event can come before the session exists, so quality may be empty.
        batch = EventBatch.model_validate(make_batch(event))
        ingest_batch(factory, batch, LIMITS, "REQ-test", at(seconds), test_token(RUN_ID))

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(do, jobs))
    assert deadline(timed) == (at(180) if gap else None)
    assert last_activity(timed) == at(400)


def test_random_histories_match_a_simple_calculation(timed: LocalClient) -> None:
    for seed in range(40):
        rng = random.Random(seed)
        with timed.app.state.engine.begin() as connection:
            connection.exec_driver_sql("DELETE FROM event")
            connection.exec_driver_sql("DELETE FROM session")
        times = sorted(rng.sample(range(0, 500), rng.randint(2, 8)))
        end = rng.choice([None, *times[1:]])
        events = [
            (t, make_event(n, *(END if t == end else ())))
            for n, t in enumerate(times, start=1)
        ]
        rng.shuffle(events)
        for t, event in events:
            ingest_at(timed, t, event)
            sweep_at(timed, rng.randint(0, 600))
        sweep_at(timed, 10_000)
        expected = None
        for earlier, later in zip(times, [*times[1:], 10_000], strict=True):
            if end is not None and end <= earlier:
                break
            if later - earlier >= 60:
                expected = at(earlier + 60)
                break
        assert deadline(timed) == expected, seed


def test_real_request_that_waits_for_the_lock(settings: Settings) -> None:
    migrate_with_test_runs(settings.database_path)
    app = create_app(settings.model_copy(update={"session_idle_seconds": 2}))
    with LocalClient(app) as client:
        send(client, make_event(1))
        other = sqlite3.connect(settings.database_path, isolation_level=None)
        other.execute("BEGIN IMMEDIATE")
        with ThreadPoolExecutor(2) as pool:
            reply = pool.submit(send, client, make_event(2, *END))
            time.sleep(2.5)  # past the deadline, inside the 5-second lock wait
            swept = pool.submit(
                close_silent_sessions,
                app.state.session_factory,
                timedelta(seconds=2),
                datetime.now(UTC),
            )
            time.sleep(0.2)
            other.execute("ROLLBACK")
            swept.result()
            assert reply.result()["accepted"] == 1
        other.close()
        assert deadline(client) is None


# --- Shared arrival times, and what may or may not remove a timeout ---


NOTHING_NEW = ["refused", "duplicate", "refused_and_duplicate", "sequence_conflict", "id_conflict"]


def nothing_new(kind: str, stored: dict[str, Any]) -> list[dict[str, Any]]:
    return {
        "refused": [make_event(0)],
        "duplicate": [stored],
        "refused_and_duplicate": [make_event(0), stored],
        "sequence_conflict": [make_event(stored["sequence_number"])],
        "id_conflict": [stored | {"mono_ms": 999.0}],
    }[kind]


def test_shared_arrival_time_with_an_end_stops_the_clock(timed: LocalClient) -> None:
    ingest_at(timed, 0, make_event(1))
    ingest_at(timed, 30, make_event(2), make_event(3, *END))
    assert sweep_at(timed, 500) == 0
    quality = ingest_at(timed, 500, make_event(4))
    assert (quality.timed_out, quality.after_end_sequences) == (False, [4])


@pytest.mark.parametrize("end_first", [True, False])
def test_separate_batches_with_the_same_arrival_time(timed: LocalClient, end_first: bool) -> None:
    ingest_at(timed, 0, make_event(1))
    batches = [make_event(2), make_event(3, *END)]
    for event in reversed(batches) if end_first else batches:
        ingest_at(timed, 30, event)
    assert sweep_at(timed, 500) == 0
    quality = ingest_at(timed, 500, make_event(4))
    assert (quality.timed_out, quality.after_end_sequences) == (False, [4])


def test_shared_arrival_time_with_a_late_end_keeps_the_timeout(timed: LocalClient) -> None:
    ingest_at(timed, 0, make_event(1))
    quality = ingest_at(timed, 90, make_event(2), make_event(3, *END))
    assert quality.timed_out is True
    assert quality.after_timeout_sequences == [2, 3]
    assert deadline(timed) == at(60)


@pytest.mark.parametrize(("seconds", "silent"), [(59.999999, False), (60, True)])
def test_shared_arrival_times_count_as_one_moment(
    timed: LocalClient, seconds: float, silent: bool
) -> None:
    ingest_at(timed, 0, make_event(1), make_event(2))
    ingest_at(timed, 0, make_event(3))
    quality = ingest_at(timed, seconds, make_event(4), make_event(5))
    assert quality.timed_out is silent
    assert deadline(timed) == (at(60) if silent else None)


@pytest.mark.parametrize("seconds", [10, 59.999999, 60, 90])
@pytest.mark.parametrize("kind", NOTHING_NEW)
def test_batch_with_nothing_new_never_clears_a_timeout(
    timed: LocalClient, kind: str, seconds: float
) -> None:
    start = make_event(1)
    ingest_at(timed, 0, start)
    assert sweep_at(timed, 60.1) == 1
    quality = ingest_at(timed, seconds, *nothing_new(kind, start))
    assert (quality.timed_out, quality.event_count) == (True, 1)
    assert (deadline(timed), last_activity(timed)) == (at(60), T0)


@pytest.mark.parametrize("kind", NOTHING_NEW)
def test_nothing_new_never_clears_a_timeout_between_events(
    timed: LocalClient, kind: str
) -> None:
    start = make_event(1)
    ingest_at(timed, 0, start)
    ingest_at(timed, 90, make_event(2))
    for seconds in (30, 95):
        assert ingest_at(timed, seconds, *nothing_new(kind, start)).timed_out is True
    assert (deadline(timed), last_activity(timed)) == (at(60), at(90))


@pytest.mark.parametrize("swept", [True, False])
@pytest.mark.parametrize("seconds", [60, 60.000001, 61, 3600])
def test_late_event_never_clears_a_timeout(
    timed: LocalClient, seconds: float, swept: bool
) -> None:
    ingest_at(timed, 0, make_event(1))
    if swept:
        assert sweep_at(timed, seconds) == 1
    for number, later in enumerate((seconds, seconds + 1, seconds + 2), start=2):
        assert ingest_at(timed, later, make_event(number)).timed_out is True
    assert deadline(timed) == at(60)


def test_in_time_event_corrects_a_provisional_timeout(timed: LocalClient) -> None:
    ingest_at(timed, 0, make_event(1))
    before = ingest_at(timed, 61, make_event(3))
    assert (before.timed_out, before.after_timeout_sequences) == (True, [3])
    after = ingest_at(timed, 59, make_event(2))
    assert (after.timed_out, after.after_timeout_sequences) == (False, [])
    assert after.quality == "valid"
    assert (deadline(timed), last_activity(timed)) == (None, at(61))


def test_in_time_event_does_not_hide_a_second_real_silence(timed: LocalClient) -> None:
    ingest_at(timed, 0, make_event(1))
    ingest_at(timed, 61, make_event(3))
    ingest_at(timed, 200, make_event(4))
    assert deadline(timed) == at(60)
    assert ingest_at(timed, 59, make_event(2)).timed_out is True
    assert deadline(timed) == at(121)  # the silence from 61 to 200 is real


@pytest.mark.parametrize("swept", [True, False])
@pytest.mark.parametrize("seconds", [60, 90, 3600])
def test_late_end_never_erases_a_timeout(
    timed: LocalClient, seconds: float, swept: bool
) -> None:
    ingest_at(timed, 0, make_event(1))
    if swept:
        assert sweep_at(timed, seconds) == 1
    quality = ingest_at(timed, seconds, make_event(2, *END))
    assert (quality.timed_out, quality.has_end) == (True, True)
    assert deadline(timed) == at(60)
    assert sweep_at(timed, 10_000) == 0
    assert deadline(timed) == at(60)


@pytest.mark.parametrize("swept", [True, False])
@pytest.mark.parametrize("seconds", [30, 59, 90])
@pytest.mark.parametrize("ends", [True, False])
def test_failed_batch_keeps_events_activity_and_timeout(
    timed: LocalClient,
    monkeypatch: pytest.MonkeyPatch,
    ends: bool,
    seconds: float,
    swept: bool,
) -> None:
    ingest_at(timed, 0, make_event(1))
    if swept:
        assert sweep_at(timed, 60.1) == 1
    statement = text(
        "SELECT (SELECT count(*) FROM event), last_activity_at, timed_out_at FROM session"
    )

    def state() -> tuple[Any, ...]:
        with timed.app.state.engine.connect() as connection:
            return tuple(connection.execute(statement).one())

    before = state()

    def fail(*_args: object) -> None:
        raise RuntimeError

    with monkeypatch.context() as patch:
        patch.setattr("backend.tracking.intake.load_session_quality", fail)
        with pytest.raises(RuntimeError):
            ingest_at(timed, seconds, make_event(2, *(END if ends else ())))
    assert state() == before
    # The same batch works afterwards, so the failure left nothing behind.
    ingest_at(timed, seconds, make_event(2, *(END if ends else ())))
    assert deadline(timed) == (at(60) if seconds == 90 else None)
