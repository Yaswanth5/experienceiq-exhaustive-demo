"""Logs name the route, never the raw address. A caller hanging up is not a crash."""

import asyncio
import json
from typing import Any

import pytest
from fastapi import FastAPI

from backend.config import Settings
from backend.main import create_app
from tests.event_helpers import RUN_ID, TOKEN_HEADER, test_token
from tests.event_helpers import LocalClient as TestClient
from tests.event_helpers import migrate_with_test_runs as migrate


def our_logs(capsys: pytest.CaptureFixture[str]) -> list[dict[str, Any]]:
    # The test client's own logger prints full addresses, so keep only our lines.
    entries = [json.loads(line) for line in capsys.readouterr().err.splitlines()]
    return [entry for entry in entries if entry["logger"].startswith("backend.")]


def finished(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [entry for entry in entries if entry["message"] == "Request finished"]


@pytest.mark.parametrize(
    "address",
    [
        "/jane.doe@example.test/5551234567",
        "/api/v1/jane.doe@example.test",
        "/api/v1/events/5551234567?email=jane.doe@example.test",
        "/api/v1/events/jane.doe%40example.test",
        "/health/5551234567",
        "/health/?phone=5551234567",
    ],
)
@pytest.mark.parametrize("method", ["GET", "POST", "DELETE"])
def test_private_address_text_is_not_logged(
    settings: Settings, capsys: pytest.CaptureFixture[str], address: str, method: str
) -> None:
    with TestClient(create_app(settings)) as client:
        client.request(method, address, follow_redirects=False)
    entries = our_logs(capsys)
    for private in ("jane", "example.test", "5551234567", "%40"):
        assert private not in json.dumps(entries)
    assert [entry["route"] for entry in finished(entries)] == ["unmatched"]


def test_route_template_is_logged_instead_of_its_value(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    app = create_app(settings)

    @app.get("/people/{name}")
    def person(name: str) -> None: ...

    @app.get("/crash/{name}")
    def crash(name: str) -> None:
        raise RuntimeError("no personal text here")

    with TestClient(app) as client:
        client.get("/people/jane.doe@example.test")
        client.post("/people/jane.doe@example.test")  # wrong method
        client.get("/crash/jane.doe@example.test")
    entries = our_logs(capsys)
    assert "jane" not in json.dumps(entries)
    assert [entry["route"] for entry in finished(entries)] == [
        "/people/{name}",
        "/people/{name}",
        "/crash/{name}",
    ]


def test_known_route_is_still_useful(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    with TestClient(create_app(settings)) as client:
        client.get("/health")
    (entry,) = finished(our_logs(capsys))
    assert (entry["method"], entry["route"], entry["status_code"]) == ("GET", "/health", 200)
    assert "path" not in entry


def test_odd_method_is_not_logged(settings: Settings, capsys: pytest.CaptureFixture[str]) -> None:
    with TestClient(create_app(settings)) as client:
        client.request("JANEDOE", "/health")
    entries = our_logs(capsys)
    assert "JANEDOE" not in json.dumps(entries)
    assert finished(entries)[0]["method"] == "OTHER"


def call_and_hang_up(app: FastAPI) -> list[dict[str, Any]]:
    incoming = iter(
        [
            {"type": "http.request", "body": b'{"run', "more_body": True},
            {"type": "http.disconnect"},
        ]
    )
    sent: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        return next(incoming)

    async def send(message: Any) -> None:
        sent.append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/api/v1/events",
        "raw_path": b"/api/v1/events",
        "query_string": b"",
        "root_path": "",
        "headers": [
            (b"host", b"127.0.0.1:8000"),
            (b"content-type", b"application/json"),
            (TOKEN_HEADER.lower().encode(), test_token(RUN_ID).encode()),
        ],
        "client": ("127.0.0.1", 1),
        "server": ("127.0.0.1", 8000),
    }
    asyncio.run(app(scope, receive, send))
    return sent


def test_hang_up_is_not_a_server_error(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    migrate(settings.database_path)
    app = create_app(settings)
    with TestClient(app):
        assert call_and_hang_up(app) == []  # nobody is left to answer
    entries = our_logs(capsys)
    assert any(entry["message"] == "Client disconnected" for entry in entries)
    assert not any(entry["level"] == "ERROR" for entry in entries)
    assert "status_code" not in finished(entries)[0]
