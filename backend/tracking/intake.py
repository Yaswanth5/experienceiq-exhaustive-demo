"""Check and store one batch of events in a single transaction."""

import json
import logging
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta

from pydantic import ValidationError
from sqlalchemy import exists, func, or_, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session, sessionmaker

from backend.database.models import (
    EventRow,
    IssuedSessionRow,
    RejectedEventRow,
    RejectionCountRow,
    SessionRow,
)
from backend.schemas.common import ApiModel, DataResponse
from backend.tracking.quality import (
    IntakeProblems,
    SessionQuality,
    StoredEvent,
    analyze_session,
)
from backend.tracking.runs import RunNotAllowed, find_token_run
from backend.tracking.schemas import (
    Event,
    EventBatch,
    canonical_json,
    describe_error,
    has_sequence_error,
)

logger = logging.getLogger(__name__)


class RejectedItem(ApiModel):
    index: int
    reason_code: str
    field: str
    sequence_error: bool


class IngestResponse(DataResponse):
    accepted: int
    duplicates: int
    rejected: list[RejectedItem]
    session_quality: SessionQuality | None  # null until the session has a stored event


class SessionRunConflict(Exception):
    """The session already belongs to another run."""


class UnexplainedInsertError(Exception):
    """The database kept an event out, but no stored event explains why."""


@dataclass(frozen=True)
class IntakeLimits:
    max_event_bytes: int
    max_rejected_details: int
    late_after: timedelta
    idle_after: timedelta = timedelta(seconds=60)


def ingest_batch(
    session_factory: sessionmaker[Session],
    batch: EventBatch,
    limits: IntakeLimits,
    request_id: str,
    received_at: datetime,
    token: str | None,
) -> IngestResponse:
    """Store valid events; report the rest. Any database error undoes the whole batch."""
    accepted = duplicates = 0
    rejected: list[RejectedItem] = []

    with session_factory.begin() as db:
        # Take SQLite's write lock before reading, so nothing can change in between.
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        if find_token_run(db, token, received_at) != batch.run_id:
            raise RunNotAllowed
        session_exists = _check_run(db, batch)
        details_left = limits.max_rejected_details - _count_details(db, batch)

        def reject(index: int, reason: str, field: str, event: Event | None = None) -> None:
            nonlocal details_left
            sequence_error = has_sequence_error(batch.events[index])
            rejected.append(
                RejectedItem(
                    index=index, reason_code=reason, field=field, sequence_error=sequence_error
                )
            )
            _count_rejection(db, batch, reason, sequence_error)
            if details_left <= 0:
                return  # still counted above
            details_left -= 1
            db.add(
                RejectedEventRow(
                    run_id=batch.run_id,
                    session_id=batch.session_id,
                    reason_code=reason,
                    sequence_error=sequence_error,
                    safe_detail=field,
                    event_id=str(event.event_id) if event else None,
                    seq=event.sequence_number if event else None,
                    request_id=request_id,
                    received_at=received_at,
                )
            )

        for index, raw in enumerate(batch.events):
            item = _check_event(raw, batch, limits)
            if not isinstance(item, Event):
                reject(index, *item)
                continue
            if not session_exists:
                _add_session(db, batch, received_at)
                session_exists = True
            if _insert_event(db, item, request_id, received_at):
                accepted += 1
                continue
            conflict = _find_conflict(db, item)
            if conflict is None:
                duplicates += 1
            else:
                reject(index, *conflict, item)

        if accepted:
            _record_activity(db, batch.session_id, received_at)
            _recalculate_timeout(db, batch.session_id, limits.idle_after)
        elif session_exists:
            _record_silence(db, batch.session_id, received_at, limits.idle_after)
        if duplicates:
            db.execute(
                update(SessionRow)
                .where(SessionRow.session_id == batch.session_id)
                .values(duplicate_count=SessionRow.duplicate_count + duplicates)
            )
        db.flush()
        quality = load_session_quality(db, batch.session_id, limits.late_after)

    # Counts and reason codes only: never event contents.
    reasons = Counter(item.reason_code for item in rejected)
    logger.info(
        "Event batch stored: accepted=%d duplicates=%d rejected=%s",
        accepted,
        duplicates,
        dict(sorted(reasons.items())),
    )
    return IngestResponse(
        accepted=accepted, duplicates=duplicates, rejected=rejected, session_quality=quality
    )


def load_session_quality(
    db: Session, session_id: str, late_after: timedelta
) -> SessionQuality | None:
    """Work out quality from stored facts. None if the session is unknown."""
    session_row = db.get(SessionRow, session_id, populate_existing=True)
    if session_row is None:
        return None
    rows = db.execute(
        select(
            EventRow.seq,
            EventRow.type,
            EventRow.mono_ms,
            EventRow.occurred_at,
            EventRow.received_at,
            EventRow.payload_json,
        )
        .where(EventRow.session_id == session_id)
        .order_by(EventRow.ingest_id)
    )
    arrivals = [
        StoredEvent(
            sequence_number=row.seq,
            event_type=row.type,
            mono_ms=row.mono_ms,
            occurred_at=row.occurred_at,
            received_at=row.received_at,
            dropped_count=(
                json.loads(row.payload_json)["dropped_count"] if row.type == "session_end" else 0
            ),
        )
        for row in rows
    ]
    # Filter by run too: attempts made under another run must not count here.
    counts = db.execute(
        select(
            RejectionCountRow.reason_code,
            RejectionCountRow.count,
            RejectionCountRow.sequence_error_count,
        ).where(
            RejectionCountRow.session_id == session_id,
            RejectionCountRow.run_id == session_row.run_id,
        )
    ).all()
    details = db.execute(
        select(RejectedEventRow.reason_code, RejectedEventRow.event_id, RejectedEventRow.seq).where(
            RejectedEventRow.session_id == session_id,
            RejectedEventRow.run_id == session_row.run_id,
        )
    ).all()
    reasons = {row.reason_code: row.count for row in counts}
    problems = IntakeProblems(
        duplicate_count=session_row.duplicate_count,
        rejected_reasons=reasons,
        rejected_details_truncated=len(details) < sum(reasons.values()),
        invalid_sequence_count=sum(row.sequence_error_count for row in counts),
        sequence_conflicts=tuple(
            d.seq for d in details if d.reason_code == "SEQUENCE_CONFLICT" and d.seq is not None
        ),
        event_id_conflicts=tuple(
            d.event_id
            for d in details
            if d.reason_code == "EVENT_ID_CONFLICT" and d.event_id is not None
        ),
        timed_out_at=session_row.timed_out_at,
    )
    return analyze_session(session_id, arrivals, problems, late_after)


def _check_run(db: Session, batch: EventBatch) -> bool:
    """Return whether the session has events. Refuse it unless the server issued it to this run.

    Sessions from before migration 0003 were never issued, so they stay closed.
    """
    run_id = db.scalar(select(SessionRow.run_id).where(SessionRow.session_id == batch.session_id))
    if run_id is not None and run_id != batch.run_id:
        raise SessionRunConflict
    issued_to = db.scalar(
        select(IssuedSessionRow.run_id).where(IssuedSessionRow.session_id == batch.session_id)
    )
    if issued_to is None:
        raise RunNotAllowed
    if issued_to != batch.run_id:
        raise SessionRunConflict
    return run_id is not None


def _record_silence(
    db: Session, session_id: str, received_at: datetime, idle_after: timedelta
) -> None:
    """For a batch that stored nothing new: it can reveal a timeout, never remove one."""
    ended = exists().where(EventRow.session_id == session_id, EventRow.type == "session_end")
    row = db.execute(
        select(SessionRow.last_activity_at, SessionRow.timed_out_at, ended.label("ended")).where(
            SessionRow.session_id == session_id
        )
    ).one()
    last = row.last_activity_at
    if last is None or row.timed_out_at is not None or row.ended:
        return
    if received_at - last >= idle_after:
        db.execute(
            update(SessionRow)
            .where(SessionRow.session_id == session_id)
            .values(timed_out_at=last + idle_after)
        )


def _recalculate_timeout(db: Session, session_id: str, idle_after: timedelta) -> None:
    """Find the first long silence between stored arrivals, whatever order they were saved in.

    A sweep or a newer batch may have been saved before an event that arrived in time.
    """
    ends = func.max(EventRow.type == "session_end")
    arrivals = db.execute(
        select(EventRow.received_at, ends.label("is_end"))
        .where(EventRow.session_id == session_id)
        .group_by(EventRow.received_at)
        .order_by(EventRow.received_at)
    ).all()
    timed_out_at = None
    for earlier, later in zip(arrivals, arrivals[1:], strict=False):
        if earlier.is_end:
            break
        if later.received_at - earlier.received_at >= idle_after:
            timed_out_at = earlier.received_at + idle_after
            break
    db.execute(
        update(SessionRow)
        .where(SessionRow.session_id == session_id)
        .values(timed_out_at=timed_out_at)
    )


def _record_activity(db: Session, session_id: str, received_at: datetime) -> None:
    """Only newly stored events count. An older batch cannot move the time back."""
    db.execute(
        update(SessionRow)
        .where(SessionRow.session_id == session_id)
        .where(
            or_(
                SessionRow.last_activity_at.is_(None),
                SessionRow.last_activity_at < received_at,
            )
        )
        .values(last_activity_at=received_at)
    )


def _count_details(db: Session, batch: EventBatch) -> int:
    statement = (
        select(func.count())
        .select_from(RejectedEventRow)
        .where(
            RejectedEventRow.session_id == batch.session_id,
            RejectedEventRow.run_id == batch.run_id,
        )
    )
    return db.scalar(statement) or 0


def _count_rejection(db: Session, batch: EventBatch, reason: str, sequence_error: bool) -> None:
    statement = insert(RejectionCountRow).values(
        session_id=batch.session_id,
        run_id=batch.run_id,
        reason_code=reason,
        count=1,
        sequence_error_count=int(sequence_error),
    )
    db.execute(
        statement.on_conflict_do_update(
            index_elements=["session_id", "run_id", "reason_code"],
            set_={
                "count": RejectionCountRow.count + 1,
                "sequence_error_count": (
                    RejectionCountRow.sequence_error_count + int(sequence_error)
                ),
            },
        )
    )


def _check_event(raw: object, batch: EventBatch, limits: IntakeLimits) -> Event | tuple[str, str]:
    """Return a valid event, or a reason code and field name."""
    text = json.dumps(raw, separators=(",", ":"))
    if len(text) > limits.max_event_bytes:
        return "EVENT_TOO_LARGE", "event"
    try:
        event = Event.model_validate_json(text)
    except ValidationError as exc:
        return describe_error(exc)
    if event.run_id != batch.run_id:
        return "BATCH_MISMATCH", "run_id"
    if event.session_id != batch.session_id:
        return "BATCH_MISMATCH", "session_id"
    return event


def _add_session(db: Session, batch: EventBatch, received_at: datetime) -> None:
    db.execute(
        insert(SessionRow).values(
            session_id=batch.session_id,
            run_id=batch.run_id,
            data_class="simulated",
            first_received_at=received_at,
            duplicate_count=0,
        )
    )


def _insert_event(db: Session, event: Event, request_id: str, received_at: datetime) -> bool:
    """Insert unless a unique constraint says no. The database decides, not a prior read."""
    statement = (
        insert(EventRow)
        .values(
            event_id=str(event.event_id),
            session_id=event.session_id,
            seq=event.sequence_number,
            type=event.event_type,
            schema_version=event.schema_version,
            source=event.source,
            mono_ms=event.mono_ms,
            occurred_at=event.occurred_at,
            received_at=received_at,
            request_id=request_id,
            page_id=event.page_id,
            page_load_id=str(event.page_load_id),
            element_id=event.element_id,
            device=event.device,
            viewport_json=canonical_json(event.viewport.model_dump()),
            payload_json=canonical_json(event.event_properties),
            content_sha256=event.content_sha256,
        )
        .on_conflict_do_nothing()
        .returning(EventRow.ingest_id)
    )
    return db.scalar(statement) is not None


def _find_conflict(db: Session, event: Event) -> tuple[str, str] | None:
    """Explain a refused insert. None means an exact duplicate."""
    stored_hash = db.scalar(
        select(EventRow.content_sha256).where(EventRow.event_id == str(event.event_id))
    )
    if stored_hash == event.content_sha256:
        return None
    if stored_hash is not None:
        return "EVENT_ID_CONFLICT", "event_id"
    same_sequence = exists().where(
        EventRow.session_id == event.session_id, EventRow.seq == event.sequence_number
    )
    if db.scalar(select(same_sequence)):
        return "SEQUENCE_CONFLICT", "sequence_number"
    raise UnexplainedInsertError("Event was not stored and no conflicting row exists.")
