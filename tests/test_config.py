from pathlib import Path

import pytest
from pydantic import ValidationError

from backend.config import PROJECT_ROOT, Settings


def load(**values: object) -> Settings:
    return Settings(_env_file=None, **values)


def test_defaults_are_safe() -> None:
    settings = load()
    assert settings.environment == "development"
    assert settings.host == "127.0.0.1"
    assert settings.port == 8000
    assert settings.log_level == "INFO"
    assert settings.docs_enabled is True
    assert settings.database_path == PROJECT_ROOT / "data" / "experienceiq.sqlite"


def test_example_file_matches_defaults() -> None:
    assert Settings(_env_file=PROJECT_ROOT / ".env.example") == load()


def test_environment_variables_are_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EIQ_PORT", "9001")
    monkeypatch.setenv("EIQ_LOG_LEVEL", "debug")
    settings = load()
    assert settings.port == 9001
    assert settings.log_level == "DEBUG"


def test_environment_overrides_env_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("EIQ_PORT=9001\nEIQ_LOG_LEVEL=ERROR\n", encoding="utf-8")
    monkeypatch.setenv("EIQ_PORT", "9002")
    settings = Settings(_env_file=env_file)
    assert (settings.port, settings.log_level) == (9002, "ERROR")


def test_claude_key_in_env_file_is_not_loaded(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("ANTHROPIC_API_KEY=not-a-real-key\n", encoding="utf-8")
    assert "not-a-real-key" not in repr(Settings(_env_file=env_file))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("environment", "staging"),
        ("host", "0.0.0.0"),
        ("port", 0),
        ("port", 65536),
        ("port", "abc"),
        ("log_level", "LOUD"),
        ("docs_enabled", "maybe"),
        ("database_path", "data/experienceiq.txt"),
        ("database_path", "data/answer_key.sqlite"),
        ("database_path", "data/ANSWER_KEY.sqlite"),
    ],
)
def test_invalid_values_are_rejected(field: str, value: object) -> None:
    with pytest.raises(ValidationError) as caught:
        load(**{field: value})
    assert caught.value.errors()[0]["loc"] == (field,)


def test_validation_errors_hide_the_bad_value() -> None:
    with pytest.raises(ValidationError) as caught:
        load(log_level="private-value")
    assert "private-value" not in str(caught.value)
