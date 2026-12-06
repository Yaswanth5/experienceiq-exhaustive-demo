"""Central configuration, read from EIQ_* environment variables or a local .env."""

import re
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


class Settings(BaseSettings):
    """API settings.

    There are no Claude credentials here by design: only the live analysis worker
    needs them. Unrelated .env entries are ignored, not loaded.
    """

    model_config = SettingsConfigDict(
        env_prefix="EIQ_",
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
        hide_input_in_errors=True,
        validate_default=True,
    )

    environment: Literal["development", "test", "production"] = "development"
    # NFR-05: services listen only on the local machine.
    host: Literal["127.0.0.1"] = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)
    log_level: LogLevel = "INFO"
    docs_enabled: bool = True
    database_path: Path = Path("data/experienceiq.sqlite")

    # Event intake limits. The maximums come from the API and event documents.
    max_batch_events: int = Field(default=100, ge=1, le=100)
    max_batch_bytes: int = Field(default=262_144, ge=1024, le=262_144)
    max_event_bytes: int = Field(default=8192, ge=512, le=8192)
    max_rejected_details_per_session: int = Field(default=100, ge=0, le=1000)
    late_after_seconds: int = Field(default=30, ge=1, le=3600)
    session_idle_seconds: int = Field(default=60, ge=1, le=3600)

    # Web pages allowed to send events. Exact matches only.
    allowed_origins: tuple[str, ...] = ("http://127.0.0.1:5174",)

    @field_validator("log_level", mode="before")
    @classmethod
    def _uppercase_log_level(cls, value: object) -> object:
        return value.upper() if isinstance(value, str) else value

    @field_validator("allowed_origins")
    @classmethod
    def _check_origins(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        for origin in value:
            # Local pages only, so a typing mistake cannot open the API to the internet.
            if not re.fullmatch(r"http://127\.0\.0\.1:[1-9][0-9]{0,4}", origin):
                raise ValueError("each origin must look like http://127.0.0.1:5174")
        return value

    @field_validator("database_path")
    @classmethod
    def _resolve_database_path(cls, value: Path) -> Path:
        # Resolve first, so the checks below see the real file name.
        path = (PROJECT_ROOT / value).resolve()
        if path.suffix != ".sqlite":
            raise ValueError("must end in .sqlite")
        if "answer_key" in path.name.lower():
            raise ValueError("the API must never open the answer key")
        return path


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings, loaded once."""
    return Settings()
