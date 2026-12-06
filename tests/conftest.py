import logging
import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI

from backend.config import Settings
from backend.main import create_app
from tests.event_helpers import LocalClient as TestClient


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ignore the developer's own settings and Claude credentials."""
    for name in list(os.environ):
        if name.upper().startswith(("EIQ_", "ANTHROPIC_")):
            monkeypatch.delenv(name)


@pytest.fixture(autouse=True)
def restore_logging() -> Iterator[None]:
    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    yield
    root.handlers[:] = handlers
    root.setLevel(level)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(_env_file=None, environment="test", database_path=tmp_path / "test.sqlite")


@pytest.fixture
def app(settings: Settings) -> FastAPI:
    return create_app(settings)


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client
