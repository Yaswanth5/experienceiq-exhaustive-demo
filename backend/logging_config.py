"""Structured (JSON) logging with redaction."""

import json
import logging
import re
import sys
from contextvars import ContextVar
from datetime import UTC, datetime

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)

# Only these extra fields are written, so stray data cannot leak through `extra=`.
_EXTRA_FIELDS = ("method", "route", "status_code", "duration_ms")

_REDACTED = "[REDACTED]"
_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    # Authorization and cookie values can contain spaces: drop the rest of the line.
    (
        re.compile(r"(?i)\b((?:proxy-)?authorization|(?:set-)?cookie)(['\"]?\s*[:=]\s*)[^\r\n]+"),
        rf"\1\2{_REDACTED}",
    ),
    (re.compile(r"(?i)\bbearer\s+[^\s'\",]+"), f"Bearer {_REDACTED}"),
    (re.compile(r"\bsk-ant-[\w-]+"), _REDACTED),
    (re.compile(r"eiq_rt_[\w-]+"), _REDACTED),  # run tokens
    # user:password@host inside URLs.
    (re.compile(r"(://[^\s/:@]*:)[^\s/@]+(@)"), rf"\1{_REDACTED}\2"),
    # name=value and "name": "value", including names such as ANTHROPIC_API_KEY.
    (
        re.compile(
            r"(?i)([\w-]*(?:password|passwd|secret|token|api[_-]?key|credential)[\w-]*"
            r"['\"]?\s*[:=]\s*)(?:\"[^\"]*\"|'[^']*'|[^\s,;&}\]]+)"
        ),
        rf"\1{_REDACTED}",
    ),
)


def redact(text: str) -> str:
    """Remove values that look like secrets. A safety net: do not log secrets at all."""
    for pattern, replacement in _SECRET_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


class JsonFormatter(logging.Formatter):
    """Write each record as one JSON line."""

    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, object] = {
            "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(
                timespec="milliseconds"
            ),
            "level": record.levelname,
            "logger": record.name,
            "message": redact(record.getMessage()),
        }
        if request_id := request_id_var.get():
            entry["request_id"] = request_id
        for name in _EXTRA_FIELDS:
            if (value := getattr(record, name, None)) is not None:
                entry[name] = redact(value) if isinstance(value, str) else value
        if record.exc_info:
            entry["exception"] = redact(self.formatException(record.exc_info))
        return json.dumps(entry, default=str)


class _AppHandler(logging.StreamHandler):
    """Marks our handler, so repeated setup replaces it instead of adding another."""


def configure_logging(level: str) -> None:
    """Send all logs to stderr as JSON. Safe to call more than once."""
    root = logging.getLogger()
    for handler in list(root.handlers):
        if isinstance(handler, _AppHandler):
            root.removeHandler(handler)
    handler = _AppHandler(sys.stderr)
    handler.setFormatter(JsonFormatter())
    root.addHandler(handler)
    root.setLevel(level)
