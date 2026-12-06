"""Close sessions that went silent. A timeout is about our recording, not the visitor."""

import asyncio
import logging
import sqlite3
from datetime import UTC, datetime, timedelta

from sqlalchemy import exists, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from backend.database.models import EventRow, SessionRow

logger = logging.getLogger(__name__)

SWEEP_SECONDS = 5.0


def close_silent_sessions(
    session_factory: sessionmaker[Session], idle_after: timedelta, now: datetime
) -> int:
    """Mark every session that is silent and has no end event. Return how many."""
    silent = (
        select(SessionRow.session_id, SessionRow.last_activity_at)
        .where(SessionRow.timed_out_at.is_(None))
        .where(SessionRow.last_activity_at <= now - idle_after)
        .where(
            ~exists().where(
                EventRow.session_id == SessionRow.session_id, EventRow.type == "session_end"
            )
        )
    )
    with session_factory() as db:
        if db.execute(silent.limit(1)).first() is None:
            return 0  # nothing to do, so do not take the write lock
    with session_factory.begin() as db:
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        rows = db.execute(silent).all()  # read again: a batch may have just arrived
        for row in rows:
            db.execute(
                update(SessionRow)
                .where(SessionRow.session_id == row.session_id)
                .values(timed_out_at=row.last_activity_at + idle_after)
            )
    return len(rows)


async def sweep_forever(session_factory: sessionmaker[Session], idle_after: timedelta) -> None:
    failing = False
    while True:
        await asyncio.sleep(SWEEP_SECONDS)
        try:
            closed = await asyncio.to_thread(
                close_silent_sessions, session_factory, idle_after, datetime.now(UTC)
            )
        except (SQLAlchemyError, sqlite3.Error):
            if not failing:  # say it once, not every five seconds
                logger.warning("Silent sessions could not be checked")
            failing = True
            continue
        failing = False
        if closed:
            logger.info("Silent sessions closed: %d", closed)
