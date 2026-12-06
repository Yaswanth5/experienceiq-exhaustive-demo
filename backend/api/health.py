"""Health check."""

import logging
import sqlite3

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy.exc import SQLAlchemyError

from backend.database.engine import check_database
from backend.schemas.common import ErrorResponse, HealthResponse

logger = logging.getLogger(__name__)

router = APIRouter(tags=["health"])


# A plain function, so FastAPI runs the blocking database check in a thread.
@router.get("/health", summary="Service status", responses={503: {"model": ErrorResponse}})
def health(request: Request) -> HealthResponse:
    """Return 200 if the API and its database work, else 503. Reveals no details."""
    try:
        check_database(request.app.state.engine)
    except (SQLAlchemyError, sqlite3.Error):  # sqlite3: errors during connection setup
        logger.exception("Health check failed: database unavailable")
        raise HTTPException(503, "Service unavailable.") from None
    return HealthResponse()
