"""What the agents may know about a session: its ID, its run, and its device. Nothing else.

This module is deliberately separate. It imports nothing that holds hidden data, and its
records are built from three plain values, never by trimming or saving a hidden object.
"""

from collections.abc import Iterable
from typing import Literal

from pydantic import BaseModel, ConfigDict

from backend.tracking.schemas import RunId, SessionId

VISIBLE_FIELDS = ("session_id", "run_id", "device")


class VisibleSession(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    session_id: SessionId
    run_id: RunId
    device: Literal["desktop", "mobile"]


def visible_session(session_id: str, run_id: str, device: str) -> VisibleSession:
    return VisibleSession(session_id=session_id, run_id=run_id, device=device)  # type: ignore[arg-type]


def visible_sessions(records: Iterable[tuple[str, str, str]]) -> list[VisibleSession]:
    """Sorted by session ID. IDs are random, so the order says nothing about run order."""
    built = [visible_session(*record) for record in records]
    return sorted(built, key=lambda item: item.session_id)
