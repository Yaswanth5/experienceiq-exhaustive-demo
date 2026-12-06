"""Which hosts and web pages may reach the API.

This is not a login: programs outside a browser can send any header they like.
Run tokens decide who may send events.
"""

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from backend.api.errors import error_response

TOKEN_HEADER = "X-Run-Token"
_REQUEST_HEADERS = frozenset({"content-type", TOKEN_HEADER.lower()})


def _allowed_origin(headers: Headers, allowed: frozenset[str]) -> str | None:
    origins = headers.getlist("origin")
    return origins[0] if len(origins) == 1 and origins[0] in allowed else None


class CorsHeadersMiddleware:
    """Outermost, so an approved page can also read error replies."""

    def __init__(self, app: ASGIApp, allowed_origins: frozenset[str]) -> None:
        self.app = app
        self.allowed_origins = allowed_origins

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        origin = _allowed_origin(Headers(scope=scope), self.allowed_origins)

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.add_vary_header("Origin")
                if origin is not None:
                    headers["Access-Control-Allow-Origin"] = origin
            await send(message)

        await self.app(scope, receive, send_with_headers)


class BrowserGuardMiddleware:
    """Refuse wrong hosts and pages, and answer preflights. Runs before any route."""

    def __init__(
        self,
        app: ASGIApp,
        allowed_hosts: frozenset[str],
        allowed_origins: frozenset[str],
        event_paths: frozenset[str],
    ) -> None:
        self.app = app
        self.allowed_hosts = allowed_hosts
        self.allowed_origins = allowed_origins
        self.event_paths = event_paths

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        await (self._refusal_or_preflight(scope) or self.app)(scope, receive, send)

    def _refusal_or_preflight(self, scope: Scope) -> Response | None:
        headers = Headers(scope=scope)
        hosts = headers.getlist("host")
        if len(hosts) != 1 or hosts[0].lower() not in self.allowed_hosts:
            return error_response(400, "Host is not allowed.")
        # Programs that are not browsers send no Origin. They still need a token.
        if "origin" not in headers:
            return None
        if _allowed_origin(headers, self.allowed_origins) is None:
            return error_response(403, "Origin is not allowed.")
        if scope["method"] != "OPTIONS" or "access-control-request-method" not in headers:
            return None
        wanted = {
            name.strip().lower()
            for value in headers.getlist("access-control-request-headers")
            for name in value.split(",")
            if name.strip()
        }
        if (
            scope["path"] not in self.event_paths
            or headers["access-control-request-method"] != "POST"
            or not wanted <= _REQUEST_HEADERS
        ):
            return error_response(403, "Browser request is not allowed.")
        return Response(
            status_code=204,
            headers={
                "Access-Control-Allow-Methods": "POST",
                "Access-Control-Allow-Headers": f"Content-Type, {TOKEN_HEADER}",
                "Access-Control-Max-Age": "600",
            },
        )
