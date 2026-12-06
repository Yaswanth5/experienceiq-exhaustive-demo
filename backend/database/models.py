"""Main-database tables needed for event intake. Column names follow database_design.md."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Dialect,
    Float,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import TypeDecorator

from backend.database.engine import Base


class UtcDateTime(TypeDecorator[datetime]):
    """Store UTC as fixed-width ISO text. SQLite would otherwise drop the time zone."""

    impl = String(27)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> str | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("time zone required")
        return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")

    def process_result_value(self, value: Any, dialect: Dialect) -> datetime | None:
        return None if value is None else datetime.fromisoformat(value)


class RunRow(Base):
    """No seed, plan, or purpose: those could help reveal the answer key."""

    __tablename__ = "run"
    __table_args__ = (CheckConstraint("data_class = 'simulated'", name="data_class"),)

    run_id: Mapped[str] = mapped_column(String(50), primary_key=True)
    data_class: Mapped[str] = mapped_column(String(10))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime)


class RunTokenRow(Base):
    """Only the hash of a token. The token itself is shown once and never stored."""

    __tablename__ = "run_token"
    __table_args__ = (
        CheckConstraint(
            "length(token_sha256) = 64 AND token_sha256 NOT GLOB '*[^0-9a-f]*'", name="is_hash"
        ),
        CheckConstraint("expires_at > created_at", name="expires_later"),
    )

    token_sha256: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("run.run_id"), index=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime)
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime)


class IssuedSessionRow(Base):
    """Session IDs the server made. Events for any other session are refused."""

    __tablename__ = "issued_session"

    session_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("run.run_id"), index=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime)


class SessionRow(Base):
    """Made when the first event is stored. Persona, scenario, and device are not kept here."""

    __tablename__ = "session"
    __table_args__ = (CheckConstraint("data_class = 'simulated'", name="data_class"),)

    session_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    run_id: Mapped[str] = mapped_column(String(50), index=True)
    data_class: Mapped[str] = mapped_column(String(10))
    first_received_at: Mapped[datetime] = mapped_column(UtcDateTime)
    duplicate_count: Mapped[int] = mapped_column(default=0)
    # Both are empty for sessions made before migration 0003, or with no stored event.
    last_activity_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    timed_out_at: Mapped[datetime | None] = mapped_column(UtcDateTime)  # an event that arrived in time can clear it


class EventRow(Base):
    __tablename__ = "event"
    __table_args__ = (
        UniqueConstraint("event_id"),
        UniqueConstraint("session_id", "seq"),
        Index("ix_event_type_page_id", "type", "page_id"),
        CheckConstraint("seq >= 1", name="seq_positive"),
        CheckConstraint("mono_ms >= 0", name="mono_ms_not_negative"),
        CheckConstraint("device IN ('desktop', 'mobile')", name="device"),
        {"sqlite_autoincrement": True},  # save-order numbers are never reused
    )

    ingest_id: Mapped[int] = mapped_column(primary_key=True)  # save order; received_at is arrival time
    event_id: Mapped[str] = mapped_column(String(36))
    session_id: Mapped[str] = mapped_column(ForeignKey("session.session_id"))
    seq: Mapped[int]
    type: Mapped[str] = mapped_column(String(32))
    schema_version: Mapped[str] = mapped_column(String(8))
    source: Mapped[str] = mapped_column(String(32))
    mono_ms: Mapped[float] = mapped_column(Float)
    occurred_at: Mapped[datetime] = mapped_column(UtcDateTime)
    received_at: Mapped[datetime] = mapped_column(UtcDateTime)
    request_id: Mapped[str] = mapped_column(String(40))
    page_id: Mapped[str] = mapped_column(String(16))
    page_load_id: Mapped[str] = mapped_column(String(36))
    element_id: Mapped[str | None] = mapped_column(String(64))
    device: Mapped[str] = mapped_column(String(8))
    viewport_json: Mapped[str] = mapped_column(Text)
    payload_json: Mapped[str] = mapped_column(Text)
    content_sha256: Mapped[str] = mapped_column(String(64))


class RejectionCountRow(Base):
    """Exact number of refused events. At most one row per session, run, and reason."""

    __tablename__ = "rejection_count"
    __table_args__ = (
        CheckConstraint("count >= 1", name="count_positive"),
        CheckConstraint("sequence_error_count BETWEEN 0 AND count", name="sequence_error_range"),
    )

    # No foreign key: an event can be refused before its session exists.
    session_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    run_id: Mapped[str] = mapped_column(String(50), primary_key=True)
    reason_code: Mapped[str] = mapped_column(String(32), primary_key=True)
    count: Mapped[int]
    sequence_error_count: Mapped[int]


class RejectedEventRow(Base):
    """Why an event was refused. Never holds the event itself.

    Rows per session are limited; RejectionCountRow keeps the exact totals.
    """

    __tablename__ = "rejected_event"
    __table_args__ = (
        Index("ix_rejected_event_session_id_reason_code", "session_id", "reason_code"),
        CheckConstraint("sequence_error IN (0, 1)", name="sequence_error"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[str] = mapped_column(String(50))
    session_id: Mapped[str] = mapped_column(String(40))
    reason_code: Mapped[str] = mapped_column(String(32))
    sequence_error: Mapped[bool]  # separate from reason_code: an event can have both
    safe_detail: Mapped[str] = mapped_column(String(64))
    event_id: Mapped[str | None] = mapped_column(String(36))  # conflicts only
    seq: Mapped[int | None]  # conflicts only
    request_id: Mapped[str] = mapped_column(String(40))
    received_at: Mapped[datetime] = mapped_column(UtcDateTime)
