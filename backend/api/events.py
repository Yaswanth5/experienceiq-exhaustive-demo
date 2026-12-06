"""Event intake."""

import json
import logging
import sqlite3
from datetime import UTC, datetime, timedelta
from typing import Any, NoReturn

from fastapi import APIRouter, HTTPException, Request
from pydantic import ValidationError
from sqlalchemy.exc import DatabaseError, IntegrityError
from starlette.concurrency import run_in_threadpool

from backend.api.browser_access import TOKEN_HEADER
from backend.config import Settings
from backend.logging_config import request_id_var
from backend.schemas.common import ErrorResponse
from backend.tracking.intake import (
    IngestResponse,
    IntakeLimits,
    SessionRunConflict,
    ingest_batch,
)
from backend.tracking.runs import RunNotAllowed, TokenRejected, check_token
from backend.tracking.schemas import EventBatch

logger = logging.getLogger(__name__)

router = APIRouter(tags=["events"])

_BODY_DOCS: dict[str, Any] = {
    "parameters": [
        {
            "name": TOKEN_HEADER,
            "in": "header",
            "required": True,
            "schema": {"type": "string"},
        }
    ],
    "requestBody": {
        "required": True,
        "description": "One run, one session, 1 to 100 events. See docs/event_core_setup.md.",
        "content": {
            "application/json": {
                "schema": {
                    "type": "object",
                    "required": ["run_id", "session_id", "events"],
                    "additionalProperties": False,
                    "properties": {
                        "run_id": {"type": "string"},
                        "session_id": {"type": "string"},
                        "events": {"type": "array", "items": {"type": "object"}, "minItems": 1},
                    },
                }
            }
        },
    }
}


# /events:batch is the path in api_specification.md; both do the same thing.
@router.post("/events:batch", status_code=202, include_in_schema=False)
@router.post(
    "/events",
    status_code=202,
    summary="Store a batch of events",
    openapi_extra=_BODY_DOCS,
    responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 409, 413, 422, 503)},
)
async def post_events(request: Request) -> IngestResponse:
    """Store valid events. Invalid ones are listed in `rejected`, so always read it."""
    settings: Settings = request.app.state.settings
    session_factory = request.app.state.session_factory
    tokens = request.headers.getlist(TOKEN_HEADER)
    token = tokens[0] if len(tokens) == 1 else None
    try:
        # Checked again with the events, in case it expires while the body arrives.
        await run_in_threadpool(check_token, session_factory, token, datetime.now(UTC))
    except TokenRejected:
        _token_rejected()
    except (DatabaseError, sqlite3.Error):
        _unavailable()

    # Requiring JSON makes other websites' browser requests fail their CORS check.
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        raise HTTPException(400, "Content-Type must be application/json.")

    batch = _parse_batch(await _read_body(request, settings.max_batch_bytes))
    if len(batch.events) > settings.max_batch_events:
        raise HTTPException(413, "Too many events in one batch.")

    limits = IntakeLimits(
        max_event_bytes=settings.max_event_bytes,
        max_rejected_details=settings.max_rejected_details_per_session,
        late_after=timedelta(seconds=settings.late_after_seconds),
        idle_after=timedelta(seconds=settings.session_idle_seconds),
    )
    try:
        # Database work blocks, so keep it off the event loop.
        return await run_in_threadpool(
            ingest_batch,
            session_factory,
            batch,
            limits,
            request_id_var.get() or "REQ-unknown",
            datetime.now(UTC),
            token,
        )
    except TokenRejected:
        _token_rejected()
    except RunNotAllowed:
        raise HTTPException(403, "Token does not allow this run or session.") from None
    except SessionRunConflict:
        raise HTTPException(409, "Session belongs to another run.") from None
    except IntegrityError:
        raise  # a bug, not an outage: let it be reported as 500
    except (DatabaseError, sqlite3.Error):
        _unavailable()


def _token_rejected() -> NoReturn:
    raise HTTPException(401, "Run token is missing, invalid, or expired.") from None


def _unavailable() -> NoReturn:
    logger.exception("Event intake failed: database unavailable")
    raise HTTPException(503, "Events were not stored. It is safe to try again.") from None


async def _read_body(request: Request, limit: int) -> bytes:
    """Stop reading as soon as the limit is passed."""
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > limit:
            raise HTTPException(413, "Request body is too large.")
    return bytes(body)


def _reject_constant(_name: str) -> NoReturn:
    raise ValueError("NaN and Infinity are not JSON")


def _parse_batch(body: bytes) -> EventBatch:
    try:
        data = json.loads(body.decode("utf-8"), parse_constant=_reject_constant)
    except (ValueError, RecursionError):
        raise HTTPException(400, "Request body is not valid JSON.") from None
    try:
        return EventBatch.model_validate(data)
    except ValidationError as exc:
        names = {str(error["loc"][0]) for error in exc.errors() if error["loc"]}
        known = sorted(names & EventBatch.model_fields.keys())  # never echo made-up names
        raise HTTPException(422, f"Invalid field: {', '.join(known) or 'body'}") from None
