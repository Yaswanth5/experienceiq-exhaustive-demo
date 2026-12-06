import json
import logging
from datetime import datetime, timedelta

import pytest

from backend.logging_config import configure_logging, redact

logger = logging.getLogger("test")


def last_entry(capsys: pytest.CaptureFixture[str]) -> dict[str, object]:
    return json.loads(capsys.readouterr().err.splitlines()[-1])


def test_entry_is_json_with_utc_time(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO")
    logger.info("hello %s", "there")
    entry = last_entry(capsys)
    assert (entry["level"], entry["message"]) == ("INFO", "hello there")
    assert datetime.fromisoformat(str(entry["timestamp"])).utcoffset() == timedelta(0)


def test_level_is_respected(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("WARNING")
    logger.info("hidden")
    assert capsys.readouterr().err == ""


def test_repeated_setup_does_not_repeat_lines(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO")
    configure_logging("INFO")
    logger.info("once")
    assert len(capsys.readouterr().err.splitlines()) == 1


def test_exception_is_logged_and_redacted(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO")
    try:
        raise ValueError("password=hunter2")
    except ValueError:
        logger.exception("failed")
    trace = str(last_entry(capsys)["exception"])
    assert "ValueError" in trace and "Traceback" in trace
    assert "hunter2" not in trace


def test_unlisted_extra_fields_are_dropped(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO")
    logger.info("hello", extra={"session_cookie": "hunter2"})
    assert "hunter2" not in capsys.readouterr().err


@pytest.mark.parametrize(
    "text",
    [
        "password=hunter2",
        "{'password': 'hunter2'}",
        '{"password": "has spaces hunter2"}',
        "run_token: hunter2",
        "ANTHROPIC_API_KEY=hunter2",
        "client_secret=hunter2&x=1",
        "Authorization: Bearer hunter2",
        "authorization: Basic hunter2",
        "Cookie: a=1; session=hunter2",
        "sent Bearer hunter2 to server",
        "key sk-ant-hunter2 used",
        "https://user:hunter2@example.test/",
    ],
)
def test_secrets_are_redacted(text: str) -> None:
    assert "hunter2" not in redact(text)


def test_ordinary_text_is_unchanged() -> None:
    text = "GET /api/v1/health finished with 200"
    assert redact(text) == text
