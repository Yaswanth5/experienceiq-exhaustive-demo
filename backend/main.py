"""FastAPI application factory."""

import asyncio
import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta

from fastapi import FastAPI

from backend.api import events, health
from backend.api.browser_access import BrowserGuardMiddleware, CorsHeadersMiddleware
from backend.api.errors import register_error_handlers
from backend.api.middleware import RequestContextMiddleware
from backend.config import Settings, get_settings
from backend.database.engine import create_database_engine, create_session_factory
from backend.logging_config import configure_logging
from backend.tracking.timeouts import sweep_forever

logger = logging.getLogger(__name__)

API_PREFIX = "/api/v1"

DESCRIPTION = (
    "All data is simulated. Veridane Markets is a fictional website. "
    "Independent educational demonstration. Not affiliated with any real company or organisation. "
    "All companies, figures and visits are fictional."
)


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    settings.database_path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_database_engine(settings.database_path)
    app.state.engine = engine
    app.state.session_factory = create_session_factory(engine)
    sweeper = asyncio.create_task(
        sweep_forever(
            app.state.session_factory, timedelta(seconds=settings.session_idle_seconds)
        )
    )
    logger.info("API started (environment: %s)", settings.environment)
    try:
        yield
    finally:
        sweeper.cancel()
        await asyncio.gather(sweeper, return_exceptions=True)
        engine.dispose()
        logger.info("API stopped")


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the API. Tests pass their own settings."""
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    # Fail closed: this process must not even know where the answer key is.
    if any(name.upper().startswith("EIQ_EVAL_") for name in os.environ):
        raise RuntimeError("Remove EIQ_EVAL_* settings before starting the API.")

    app = FastAPI(
        title="ExperienceIQ API",
        description=DESCRIPTION,
        version="0.1.0",
        openapi_url=f"{API_PREFIX}/openapi.json" if settings.docs_enabled else None,
        docs_url=f"{API_PREFIX}/docs" if settings.docs_enabled else None,
        redoc_url=None,
        lifespan=_lifespan,
    )
    app.state.settings = settings
    register_error_handlers(app)
    origins = frozenset(settings.allowed_origins)
    hosts = {f"{settings.host}:{settings.port}"}
    if settings.port == 80:
        hosts.add(settings.host)  # browsers leave out the default port
    # The last one added runs first: CORS headers, then request IDs, then the guard.
    app.add_middleware(
        BrowserGuardMiddleware,
        allowed_hosts=frozenset(hosts),
        allowed_origins=origins,
        event_paths=frozenset({f"{API_PREFIX}/events", f"{API_PREFIX}/events:batch"}),
    )
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(CorsHeadersMiddleware, allowed_origins=origins)

    app.include_router(health.router, prefix=API_PREFIX)
    app.include_router(events.router, prefix=API_PREFIX)
    # Short path for local tools; left out of the API docs to avoid a duplicate.
    app.include_router(health.router, include_in_schema=False)
    return app
