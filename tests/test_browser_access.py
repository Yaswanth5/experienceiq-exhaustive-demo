"""Host, origin, and preflight rules. test_chromium.py checks them in a real browser."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.config import Settings
from backend.main import create_app
from backend.tracking import intake
from tests.event_helpers import LocalClient, make_batch, make_event, migrate_with_test_runs

PATH = "/api/v1/events"
SITE = "http://127.0.0.1:5174"
ASK = {
    "Origin": SITE,
    "Access-Control-Request-Method": "POST",
    "Access-Control-Request-Headers": "content-type,x-run-token",
}


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    migrate_with_test_runs(settings.database_path)
    with LocalClient(create_app(settings)) as client:
        yield client


@pytest.mark.parametrize("path", [PATH, "/api/v1/events:batch"])
def test_preflight(client: TestClient, path: str) -> None:
    reply = client.options(path, headers=ASK)
    assert reply.status_code == 204
    assert reply.headers["Access-Control-Allow-Origin"] == SITE
    assert reply.headers["Access-Control-Allow-Methods"] == "POST"
    assert reply.headers["Access-Control-Allow-Headers"] == "Content-Type, X-Run-Token"
    assert "Origin" in reply.headers["Vary"]
    assert "Access-Control-Allow-Credentials" not in reply.headers
    assert reply.headers["X-Request-ID"].startswith("REQ-")


@pytest.mark.parametrize(
    "changes",
    [
        {"Access-Control-Request-Method": "DELETE"},
        {"Access-Control-Request-Method": "GET"},
        {"Access-Control-Request-Headers": "content-type,x-other"},
    ],
)
def test_preflight_for_anything_else_is_refused(
    client: TestClient, changes: dict[str, str]
) -> None:
    reply = client.options(PATH, headers=ASK | changes)
    assert (reply.status_code, reply.json()["error"]["code"]) == (403, "NOT_ALLOWED")


def test_preflight_for_another_route_is_refused(client: TestClient) -> None:
    assert client.options("/api/v1/health", headers=ASK).status_code == 403


@pytest.mark.parametrize(
    "origin",
    [
        "http://evil.example",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:8000",
        "https://127.0.0.1:5174",
        "http://localhost:5174",
        "http://127.0.0.1:5174/",
        "http://127.0.0.1:51740",
        "http://127.0.0.1:5174.evil.example",
        "HTTP://127.0.0.1:5174",
        "null",
        "*",
        "",
    ],
)
def test_other_origins_are_refused_even_with_a_good_token(
    client: TestClient, origin: str
) -> None:
    for reply in (
        client.options(PATH, headers=ASK | {"Origin": origin}),
        client.post(PATH, json=make_batch(make_event()), headers={"Origin": origin}),
    ):
        assert (reply.status_code, reply.json()["error"]["code"]) == (403, "NOT_ALLOWED")
        assert "Access-Control-Allow-Origin" not in reply.headers
        assert "evil" not in reply.text
    again = client.post(PATH, json=make_batch(make_event())).json()
    assert again["session_quality"]["event_count"] == 1  # nothing was stored before


def test_two_origins_are_refused(client: TestClient) -> None:
    headers = [("Origin", SITE), ("Origin", SITE)]
    assert client.get("/health", headers=headers).status_code == 403


def test_approved_origin_is_not_a_login(client: TestClient) -> None:
    reply = client.post(
        PATH, json=make_batch(make_event()), headers={"Origin": SITE, "X-Run-Token": "x"}
    )
    assert reply.status_code == 401


def test_page_can_read_good_and_bad_replies(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def post(**options: object) -> tuple[int, str | None]:
        options["headers"] = {"Origin": SITE} | dict(options.get("headers", {}))
        reply = client.post(PATH, **options)
        return reply.status_code, reply.headers.get("Access-Control-Allow-Origin")

    batch = make_batch(make_event())
    assert post(json=batch) == (202, SITE)
    assert post(json=batch, headers={"X-Run-Token": "x"}) == (401, SITE)
    assert post(json={}) == (422, SITE)
    assert post(content=b" " * 262_145, headers={"Content-Type": "application/json"}) == (413, SITE)

    def crash(*_args: object) -> None:
        raise RuntimeError

    monkeypatch.setattr(intake, "load_session_quality", crash)
    assert post(json=batch) == (500, SITE)


@pytest.mark.parametrize(
    "host",
    [
        "evil.example",
        "evil.example:8000",
        "127.0.0.1",
        "127.0.0.1:8001",
        "localhost:8000",
        "127.0.0.1:8000.evil.example",
        "[::1]:8000",
        "",
    ],
)
@pytest.mark.parametrize("path", ["/health", PATH, "/api/v1/docs", "/api/v1/openapi.json"])
def test_other_hosts_are_refused(client: TestClient, host: str, path: str) -> None:
    reply = client.get(path, headers={"Host": host})
    assert (reply.status_code, reply.json()["error"]["code"]) == (400, "BAD_REQUEST")
    assert reply.headers["X-Request-ID"].startswith("REQ-")


def test_host_follows_the_port_setting(settings: Settings) -> None:
    app = create_app(settings.model_copy(update={"port": 9001}))
    with LocalClient(app, base_url="http://127.0.0.1:9001") as client:
        assert client.get("/health").status_code == 200
        assert client.get("/health", headers={"Host": "127.0.0.1:8000"}).status_code == 400


def test_default_port_may_be_left_out(settings: Settings) -> None:
    app = create_app(settings.model_copy(update={"port": 80}))
    with LocalClient(app, base_url="http://127.0.0.1") as client:
        assert client.get("/health").status_code == 200


@pytest.mark.parametrize(
    "origin",
    ["*", "null", "http://evil.example", "https://127.0.0.1:5174", "http://127.0.0.1:5174/"],
)
def test_settings_refuse_outside_origins(origin: str) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, allowed_origins=(origin,))


def test_default_origin_is_only_the_test_site() -> None:
    assert Settings(_env_file=None).allowed_origins == (SITE,)
