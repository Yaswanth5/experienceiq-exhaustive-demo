"""Create runs, and check run tokens.

A run token is shown once, when it is made. Only its hash is stored.
"""

import hashlib
import re
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from backend.database.models import IssuedSessionRow, RunRow, RunTokenRow

MAX_SESSIONS = 1000
MAX_TOKEN_LIFE = timedelta(hours=24)

_TOKEN_PREFIX = "eiq_rt_"  # lets the log filter recognise a token
_TOKEN_PATTERN = re.compile(r"eiq_rt_[A-Za-z0-9_-]{43}")
_ID_LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"


class TokenRejected(Exception):
    """The token is missing, wrong, or expired. Callers are never told which."""


class RunNotAllowed(Exception):
    """The token is for another run, or the session was not issued by the server."""


@dataclass(frozen=True)
class NewRun:
    run_id: str
    session_ids: tuple[str, ...]
    expires_at: datetime
    token: str = field(repr=False)  # a stray log line must not show it


def _random_id(prefix: str) -> str:
    # 26 letters of 5 bits each: 130 random bits. Random order also hides the plan.
    return prefix + "".join(secrets.choice(_ID_LETTERS) for _ in range(26))


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_run(
    session_factory: sessionmaker[Session],
    session_count: int,
    token_life: timedelta,
    now: datetime,
) -> NewRun:
    """Make one run, its token, and its session IDs, all together or not at all."""
    if not 1 <= session_count <= MAX_SESSIONS:
        raise ValueError(f"session count must be 1 to {MAX_SESSIONS}")
    if not timedelta(0) < token_life <= MAX_TOKEN_LIFE:
        raise ValueError("token life must be above 0 and at most 24 hours")
    run = NewRun(
        run_id=_random_id("RUN-"),
        session_ids=tuple(_random_id("SES-") for _ in range(session_count)),
        expires_at=now + token_life,
        token=_TOKEN_PREFIX + secrets.token_urlsafe(32),
    )
    with session_factory.begin() as db:
        db.add(RunRow(run_id=run.run_id, data_class="simulated", created_at=now))
        db.flush()
        db.add(
            RunTokenRow(
                token_sha256=_hash(run.token),
                run_id=run.run_id,
                created_at=now,
                expires_at=run.expires_at,
            )
        )
        db.add_all(
            IssuedSessionRow(session_id=session_id, run_id=run.run_id, created_at=now)
            for session_id in run.session_ids
        )
    return run


def find_token_run(db: Session, token: str | None, now: datetime) -> str:
    """Return the run this token belongs to."""
    if token is None or not _TOKEN_PATTERN.fullmatch(token):
        raise TokenRejected
    row = db.execute(
        select(RunTokenRow.run_id, RunTokenRow.expires_at).where(
            RunTokenRow.token_sha256 == _hash(token)
        )
    ).one_or_none()
    if row is None or now >= row.expires_at:
        raise TokenRejected
    return row.run_id


def check_token(session_factory: sessionmaker[Session], token: str | None, now: datetime) -> None:
    """An early check, made before the request body is read."""
    with session_factory() as db:
        find_token_run(db, token, now)
