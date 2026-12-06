from typing import Annotated

import pytest
from fastapi import Body, FastAPI

from backend.config import Settings
from backend.main import create_app
from tests.event_helpers import LocalClient as TestClient

HEALTH_PATHS = ["/health", "/api/v1/health"]


def assert_error(response, status: int, code: str) -> None:
    assert response.status_code == status
    body = response.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message", "request_id"}
    assert body["error"]["code"] == code
    assert body["error"]["request_id"] == response.headers["X-Request-ID"]
    assert response.headers["X-Data-Class"] == "simulated"


def test_app_is_created_with_metadata(app: FastAPI) -> None:
    assert isinstance(app, FastAPI)
    assert app.title == "ExperienceIQ API"
    assert "simulated" in app.description
    assert "Not affiliated" in app.description


def test_apps_are_independent(settings: Settings) -> None:
    assert create_app(settings) is not create_app(settings)


@pytest.mark.parametrize("path", HEALTH_PATHS)
def test_health(client: TestClient, path: str) -> None:
    response = client.get(path)
    assert response.status_code == 200
    # Exact match: nothing else may leak out.
    assert response.json() == {"data_class": "simulated", "status": "ok"}
    assert response.headers["X-Data-Class"] == "simulated"
    assert response.headers["X-Request-ID"].startswith("REQ-")


@pytest.mark.parametrize("path", HEALTH_PATHS)
def test_health_reports_a_broken_database(settings: Settings, path: str) -> None:
    settings.database_path.write_bytes(b"this is not a database " * 100)
    with TestClient(create_app(settings)) as client:
        response = client.get(path)
    assert_error(response, 503, "SERVICE_UNAVAILABLE")
    assert response.json()["error"]["message"] == "Service unavailable."


def test_caller_cannot_choose_the_request_id(client: TestClient) -> None:
    response = client.get("/health", headers={"X-Request-ID": "mine"})
    assert response.headers["X-Request-ID"] != "mine"


def test_unknown_path(client: TestClient) -> None:
    assert_error(client.get("/api/v1/nothing"), 404, "NOT_FOUND")


def test_wrong_method(client: TestClient) -> None:
    response = client.post("/health")
    assert_error(response, 405, "METHOD_NOT_ALLOWED")
    assert "GET" in response.headers["Allow"]


def test_bad_json_and_bad_fields(app: FastAPI) -> None:
    @app.post("/test-body")
    def read_body(count: Annotated[int, Body(embed=True)]) -> None: ...

    with TestClient(app) as client:
        headers = {"Content-Type": "application/json"}
        broken = client.post("/test-body", content="{broken", headers=headers)
        invalid = client.post("/test-body", json={"count": "private-value"})
    assert_error(broken, 400, "BAD_REQUEST")
    assert_error(invalid, 422, "INVALID_FIELD")
    assert "body.count" in invalid.json()["error"]["message"]
    assert "private-value" not in invalid.text


def test_crash_hides_details(app: FastAPI) -> None:
    @app.get("/test-crash")
    def crash() -> None:
        raise RuntimeError("private detail")

    with TestClient(app) as client:
        response = client.get("/test-crash")
    assert_error(response, 500, "INTERNAL_ERROR")
    assert "private detail" not in response.text


def test_query_text_is_not_logged(settings: Settings, capsys: pytest.CaptureFixture[str]) -> None:
    with TestClient(create_app(settings)) as client:
        client.get("/health?q=private-value")
    logs = capsys.readouterr().err
    assert "Request finished" in logs
    # The test client's own httpx2 logger prints full URLs, so check our lines only.
    ours = [line for line in logs.splitlines() if '"logger": "backend.' in line]
    assert ours
    assert not any("private-value" in line for line in ours)


def test_docs(client: TestClient) -> None:
    assert client.get("/api/v1/docs").status_code == 200
    paths = client.get("/api/v1/openapi.json").json()["paths"]
    assert set(paths) == {"/api/v1/health", "/api/v1/events"}


def test_docs_can_be_turned_off(settings: Settings) -> None:
    app = create_app(settings.model_copy(update={"docs_enabled": False}))
    with TestClient(app) as client:
        assert client.get("/api/v1/docs").status_code == 404
        assert client.get("/api/v1/openapi.json").status_code == 404
