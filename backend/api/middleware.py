"""Request IDs, the simulated-data label, request logging, and crash handling."""

import logging
import time
import uuid

from starlette.datastructures import MutableHeaders
from starlette.requests import ClientDisconnect
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from backend.api.errors import error_response
from backend.logging_config import request_id_var
from backend.schemas.common import DATA_CLASS

logger = logging.getLogger(__name__)

_METHODS = frozenset({"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"})


def _route_label(scope: Scope) -> str:
    """The route as written in our code, such as /runs/{id}; the router sets it."""
    path = getattr(scope.get("route"), "path", None)
    return path if isinstance(path, str) else "unmatched"


class RequestContextMiddleware:
    """Plain ASGI, so it also covers streamed replies.

    Logs the matched route template, never the raw path, query string, headers, or body:
    a raw path can hold anything a caller types.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        # Always made here: a caller-supplied ID could inject text into logs.
        request_id = f"REQ-{uuid.uuid4().hex}"
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status_code: int | None = None

        async def send_with_headers(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = request_id
                headers["X-Data-Class"] = DATA_CLASS
                headers["X-Content-Type-Options"] = "nosniff"
            await send(message)

        try:
            try:
                await self.app(scope, receive, send_with_headers)
            except ClientDisconnect:
                # The caller left before sending everything. Not a server fault.
                logger.info("Client disconnected")
            except Exception:
                logger.exception("Unhandled error")
                if status_code is not None:
                    raise  # reply already started; it cannot be replaced
                response = error_response(500, "Internal server error.")
                await response(scope, receive, send_with_headers)
        finally:
            logger.info(
                "Request finished",
                extra={
                    "method": scope["method"] if scope["method"] in _METHODS else "OTHER",
                    "route": _route_label(scope),
                    "status_code": status_code,
                    "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                },
            )
            request_id_var.reset(token)
