"""Builds stored runs for analysis tests by writing rows straight into a migrated temp database.

Writing rows directly (not through intake) lets a test make exact gaps, conflicts and
orders. Event IDs are derived from session and sequence, so builds are repeatable.
"""

import hashlib
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy.orm import Session

from backend.analysis.reader import SessionData, load_run, snapshot_session
from backend.database.engine import create_database_engine
from backend.database.models import (
    EventRow,
    IssuedSessionRow,
    RejectedEventRow,
    RejectionCountRow,
    RunRow,
    SessionRow,
)
from tests.event_helpers import migrate

T0 = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
LATE = timedelta(seconds=30)


def event_uuid(session_id: str, seq: int, salt: str = "") -> str:
    return str(uuid5(NAMESPACE_URL, f"eiq-test/{session_id}/{seq}{salt}"))


@dataclass
class Ev:
    type: str
    props: dict[str, Any]
    mono: float
    page: str = "financials"
    element: str | None = None
    seq: int | None = None  # default: position in the list, from 1
    load: str = "load-1"
    device: str = "desktop"


@dataclass
class Sess:
    session_id: str
    events: list[Ev]
    duplicates: int = 0
    timed_out: bool = False
    rejections: dict[str, tuple[int, int]] = field(default_factory=dict)  # reason: (count, seq errors)
    conflicts: list[int] = field(default_factory=list)


def start(mono: float = 0, page: str = "financials") -> Ev:
    return Ev("session_start", {"entry_page": page}, mono, page)


def view(page: str, mono: float, from_page: str | None = None, load_ms: float = 100, load: str | None = None) -> Ev:
    return Ev("page_view", {"from_page": from_page, "load_ms": load_ms}, mono, page, load=load or f"load-{page}-{mono}")


def end(mono: float, reason: str = "completed", dropped: int = 0, page: str = "financials") -> Ev:
    return Ev("session_end", {"reason": reason, "dropped_count": dropped}, mono, page)


def click(mono: float, element: str = "fin.tab.cash_flow", kind: str = "tab", enabled: bool = True, **kw: Any) -> Ev:
    return Ev("click", {"x": 10, "y": 20, "target_kind": kind, "enabled": enabled}, mono, element=element, **kw)


def response(cause: str, mono: float, delay: float, kind: str = "content_change", **kw: Any) -> Ev:
    return Ev("ui_response", {"cause_event_id": cause, "response_kind": kind, "delay_ms": delay}, mono, **kw)


def add_run(db_path: Path, run_id: str, sessions: list[Sess], issued_extra: tuple[str, ...] = ()) -> None:
    engine = create_database_engine(db_path)
    with Session(engine) as db, db.begin():
        db.add(RunRow(run_id=run_id, data_class="simulated", created_at=T0))
        db.flush()
        for sid in [s.session_id for s in sessions] + list(issued_extra):
            db.add(IssuedSessionRow(session_id=sid, run_id=run_id, created_at=T0))
        for s in sessions:
            db.add(SessionRow(session_id=s.session_id, run_id=run_id, data_class="simulated",
                              first_received_at=T0, duplicate_count=s.duplicates,
                              last_activity_at=T0, timed_out_at=T0 + timedelta(minutes=5) if s.timed_out else None))  # fmt: skip
            db.flush()
            for i, ev in enumerate(s.events, start=1):
                seq = ev.seq or i
                at = T0 + timedelta(milliseconds=ev.mono)
                payload = json.dumps(ev.props, sort_keys=True)
                db.add(EventRow(
                    event_id=event_uuid(s.session_id, seq), session_id=s.session_id, seq=seq, type=ev.type,
                    schema_version="1.0", source="veridane_tracker", mono_ms=ev.mono, occurred_at=at,
                    received_at=at + timedelta(milliseconds=50), request_id="req-test", page_id=ev.page,
                    page_load_id=event_uuid(s.session_id, 0, ev.load), element_id=ev.element,
                    device=ev.device, viewport_json='{"height":900,"width":1440}', payload_json=payload,
                    content_sha256=hashlib.sha256(payload.encode()).hexdigest(),
                ))  # fmt: skip
            for reason, (count, seq_errors) in s.rejections.items():
                db.add(RejectionCountRow(session_id=s.session_id, run_id=run_id, reason_code=reason,
                                         count=count, sequence_error_count=seq_errors))  # fmt: skip
                for _ in range(count):
                    conflict = s.conflicts.pop(0) if reason == "SEQUENCE_CONFLICT" and s.conflicts else None
                    db.add(RejectedEventRow(run_id=run_id, session_id=s.session_id, reason_code=reason,
                                            sequence_error=seq_errors > 0, safe_detail="test", event_id=None,
                                            seq=conflict, request_id="req-test", received_at=T0))  # fmt: skip
    engine.dispose()


def new_db(tmp_path: Path) -> Path:
    path = tmp_path / "analysis.sqlite"
    migrate(path)
    return path


def one_session(tmp_path: Path, events: list[Ev], **kw: Any) -> SessionData:
    """Store one session in a fresh run and load it back exactly as the analysis sees it."""
    path = new_db(tmp_path)
    add_run(path, "RUN-ONE", [Sess("SES-AAAAAA01", events, **kw)])
    with snapshot_session(path) as db:
        return load_run(db, "RUN-ONE", LATE).sessions[0]


def ref(session: SessionData, seq: int) -> str:
    return next(e.evidence_id for e in session.events if e.seq == seq)


def mem_session(events: list[Ev], session_id: str = "SES-AAAAAA01", **problems: Any) -> SessionData:
    """The same SessionData the reader would build, without a database.

    Quality comes from the real analyze_session. problems go to IntakeProblems.
    """
    from backend.analysis.reader import EventView
    from backend.tracking.quality import IntakeProblems, StoredEvent, analyze_session

    views, stored = [], []
    for i, ev in enumerate(events, start=1):
        seq = ev.seq or i
        at = T0 + timedelta(milliseconds=ev.mono)
        views.append(EventView(
            event_id=event_uuid(session_id, seq), session_id=session_id, seq=seq, type=ev.type, mono_ms=ev.mono,
            page_id=ev.page, page_load_id=event_uuid(session_id, 0, ev.load), element_id=ev.element,
            device=ev.device, props=dict(sorted(ev.props.items())),
        ))  # fmt: skip
        stored.append(StoredEvent(seq, ev.type, ev.mono, at, at + timedelta(milliseconds=50),
                                  int(ev.props.get("dropped_count", 0)) if ev.type == "session_end" else 0))  # fmt: skip
    quality = analyze_session(session_id, stored, IntakeProblems(**problems), LATE)
    return SessionData(session_id, quality, tuple(sorted(views, key=lambda e: e.seq)))


def cid(session_id: str, seq: int) -> str:
    """The event ID the helpers give to a session's event at this sequence number."""
    return event_uuid(session_id, seq)
