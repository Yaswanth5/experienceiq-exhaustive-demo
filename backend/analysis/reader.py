"""Loads one run from the main database, read-only, in one consistent snapshot.

The connection is opened with SQLite's read-only mode and query_only, so any write
fails inside SQLite itself. A missing database file is refused, never created, and so is
any answer-key or evaluation database (see check_database_path).
"""

import json
import os
import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine, event, select
from sqlalchemy.orm import Session

from backend.config import PROJECT_ROOT
from backend.database.models import EventRow, IssuedSessionRow, RejectionCountRow, RunRow, SessionRow
from backend.tracking.intake import load_session_quality
from backend.tracking.quality import SessionQuality
from backend.tracking.schemas import EVENT_PROPERTIES

RUN_ID = re.compile(r"^RUN-[A-Z0-9-]{1,40}$")  # as backend.tracking.schemas.RunId


class AnalysisError(Exception):
    """The run cannot be analysed: bad ID, unknown run, or no readable database."""


@dataclass(frozen=True)
class EventView:
    """One stored event. Properties are limited to the fields its event type allows."""

    event_id: str
    session_id: str
    seq: int
    type: str
    mono_ms: float
    page_id: str
    page_load_id: str
    element_id: str | None
    device: str
    props: dict[str, Any]

    @property
    def evidence_id(self) -> str:
        return evidence_id(self.session_id, self.seq)


def evidence_id(session_id: str, seq: int) -> str:
    """Stable, and points at exactly one stored row: the session and its sequence number."""
    return f"EV:{session_id}:{seq:06d}"


@dataclass(frozen=True)
class SessionData:
    session_id: str
    quality: SessionQuality
    events: tuple[EventView, ...]  # in sequence order

    @property
    def device(self) -> str:
        devices = sorted({e.device for e in self.events})
        return devices[0] if len(devices) == 1 else "mixed"


@dataclass(frozen=True)
class RunSnapshot:
    run_id: str
    data_class: str
    created_at: datetime
    issued_session_ids: tuple[str, ...]
    sessions: tuple[SessionData, ...]  # stored sessions, by session ID
    no_event_session_ids: tuple[str, ...]  # issued, but no event was ever stored
    run_rejections: dict[str, int]  # every refused event of the run, by reason


# --- Which database files the analysis may open ---
#
# Defence in depth, not a security boundary: a renamed copy of the answer key would pass
# these name checks. They stop mistakes, such as pointing the analysis at the wrong file.

EVALUATION_ENV_FILE = PROJECT_ROOT / ".env.evaluation"  # where the evaluator's settings live
ANSWER_KEY_SETTING = "EIQ_EVAL_ANSWER_KEY_PATH"  # backend/evaluation/answer_key.py, read without importing it
EVALUATION_STEM = "evaluation"  # data/evaluation.sqlite, planned in database_design.md


def _plain(name: str) -> str:
    return re.sub(r"[\s._-]", "", name.lower())


def _configured_answer_keys() -> list[Path]:
    """The answer-key path the evaluator is configured with, if any. Reads only that value."""
    values = [value for name, value in os.environ.items() if name.upper() == ANSWER_KEY_SETTING]
    try:
        lines = EVALUATION_ENV_FILE.read_text(encoding="utf-8").splitlines()
    except OSError:
        lines = []
    for line in lines:
        name, sep, value = line.strip().partition("=")
        if sep and name.strip().upper() == ANSWER_KEY_SETTING:
            values.append(value.strip().strip("\"'"))
    return [(PROJECT_ROOT / value).resolve() for value in values if value]


def check_database_path(path: Path) -> Path:
    """Resolve a path as the API settings do, and refuse answer-key and evaluation files."""
    resolved = (PROJECT_ROOT / path).resolve()
    if "answerkey" in _plain(resolved.name):
        raise AnalysisError("the analysis never opens an answer-key database")
    if resolved.stem.lower() == EVALUATION_STEM:
        raise AnalysisError("the analysis never opens the evaluation database")
    for configured in _configured_answer_keys():
        same = configured == resolved
        if not same and configured.is_file() and resolved.is_file():
            same = os.path.samefile(configured, resolved)  # a link to the same file
        if same:
            raise AnalysisError("the analysis never opens the configured answer-key database")
    return resolved


def read_only_engine(path: Path) -> Engine:
    """An engine that SQLite itself keeps read-only. Refuses answer-key paths and missing files."""
    path = check_database_path(path)
    if not path.is_file():  # connecting to a missing file would create it
        raise AnalysisError(f"no database at {path}")
    uri = path.as_uri() + "?mode=ro"

    def connect() -> sqlite3.Connection:
        # isolation_level=None: SQLAlchemy's "begin" hook below starts the transaction.
        connection = sqlite3.connect(uri, uri=True, isolation_level=None, check_same_thread=False)
        connection.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)
        connection.execute("PRAGMA query_only=ON")
        connection.execute("PRAGMA busy_timeout=5000")
        return connection

    engine = create_engine("sqlite://", creator=connect, hide_parameters=True)

    @event.listens_for(engine, "begin")
    def _begin(connection: Any) -> None:
        connection.exec_driver_sql("BEGIN")  # one read transaction: one snapshot

    return engine


@contextmanager
def snapshot_session(path: Path) -> Iterator[Session]:
    engine = read_only_engine(path)
    try:
        with Session(engine) as db:
            try:
                yield db  # the first query starts the read transaction
            finally:
                db.rollback()  # nothing to keep: this session only reads
    finally:
        engine.dispose()


def check_run_id(run_id: object) -> str:
    if not isinstance(run_id, str) or not RUN_ID.fullmatch(run_id):
        raise AnalysisError("not a run ID (expected RUN- followed by capitals, digits or hyphens)")
    return run_id


def load_run(db: Session, run_id: str, late_after: timedelta) -> RunSnapshot:
    """Everything the analysis needs about one run, and nothing from any other run."""
    check_run_id(run_id)
    run = db.get(RunRow, run_id)
    if run is None:
        raise AnalysisError(f"unknown run {run_id}")
    issued = tuple(sorted(db.scalars(select(IssuedSessionRow.session_id).where(IssuedSessionRow.run_id == run_id))))
    stored_ids = tuple(sorted(db.scalars(select(SessionRow.session_id).where(SessionRow.run_id == run_id))))
    sessions = []
    for session_id in stored_ids:
        quality = load_session_quality(db, session_id, late_after)
        if quality is None:  # cannot happen inside one snapshot; kept as a guard
            raise AnalysisError(f"session {session_id} disappeared while reading")
        rows = db.scalars(
            select(EventRow)
            .join(SessionRow, SessionRow.session_id == EventRow.session_id)
            .where(SessionRow.run_id == run_id, EventRow.session_id == session_id)
            .order_by(EventRow.seq)
        )
        sessions.append(SessionData(session_id, quality, tuple(_view(row) for row in rows)))
    stored = set(stored_ids)
    rejections: dict[str, int] = {}
    for reason, count in db.execute(
        select(RejectionCountRow.reason_code, RejectionCountRow.count).where(RejectionCountRow.run_id == run_id)
    ):
        rejections[reason] = rejections.get(reason, 0) + count
    return RunSnapshot(
        run_id=run.run_id,
        data_class=run.data_class,
        created_at=run.created_at,
        issued_session_ids=issued,
        sessions=tuple(sessions),
        no_event_session_ids=tuple(s for s in issued if s not in stored),
        run_rejections=dict(sorted(rejections.items())),
    )


def _view(row: EventRow) -> EventView:
    allowed = EVENT_PROPERTIES[row.type].model_fields
    payload = json.loads(row.payload_json)
    return EventView(
        event_id=row.event_id,
        session_id=row.session_id,
        seq=row.seq,
        type=row.type,
        mono_ms=row.mono_ms,
        page_id=row.page_id,
        page_load_id=row.page_load_id,
        element_id=row.element_id,
        device=row.device,
        props={name: payload[name] for name in sorted(allowed) if name in payload},
    )


# --- What the stored data can and cannot show ---
#
# A lost event still uses a sequence number (frontend/site/src/tracker/tracker.ts), so most
# losses show as gaps at known places. Two kinds have no known place: events refused for a
# bad sequence number, and conflicts beyond the stored detail limit.


def unknown_position_loss(session: SessionData) -> bool:
    q = session.quality
    return q.invalid_sequence_count > 0 or q.rejected_details_truncated


def possible_loss(session: SessionData, low_seq: int, high_seq: int) -> bool:
    """Could an event between these two sequence numbers be missing from storage?"""
    if unknown_position_loss(session):
        return True
    q = session.quality
    if any(r.first < high_seq and r.last > low_seq for r in q.missing_ranges):
        return True
    if any(low_seq <= s <= high_seq for s in q.sequence_conflicts):
        return True
    return any(low_seq < s <= high_seq for s in q.clock_backward_sequences)  # times unreliable here


def session_end(session: SessionData) -> EventView | None:
    return next((e for e in session.events if e.type == "session_end"), None)


def observed_until_end(session: SessionData, from_seq: int, until_ms: float | None = None) -> bool:
    """True only if nothing after from_seq can be missing, up to a recorded session_end.

    Without a recorded end, the tail of the session is unknown, so no negative
    conclusion about what happened after from_seq can be drawn.
    """
    end = session_end(session)
    if end is None or end.seq <= from_seq:
        return False
    if until_ms is not None and end.mono_ms < until_ms:
        return False  # the visit ended before the window closed
    return not possible_loss(session, from_seq, end.seq)


def fully_observed(session: SessionData) -> bool:
    """A start, a recorded end, and no possible loss anywhere between them."""
    q = session.quality
    end = session_end(session)
    return q.has_start and end is not None and not possible_loss(session, 1, end.seq)
