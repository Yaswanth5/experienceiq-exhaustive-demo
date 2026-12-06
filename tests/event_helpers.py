"""Shared builders for event tests."""

import hashlib
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.config import PROJECT_ROOT
from backend.database.engine import create_database_engine
from backend.database.models import IssuedSessionRow, RunRow, RunTokenRow

RUN_ID = "RUN-TEST-001"
SESSION_ID = "SES-000001"
PAGE_LOAD_ID = "018f0a4c-7a11-7cc2-9f10-000000000002"


def migrate(path: Path) -> None:
    config = Config(PROJECT_ROOT / "alembic.ini")
    config.attributes["database_path"] = path
    command.upgrade(config, "head")


# Runs and sessions the older tests use, with fixed names so they stay easy to read.
TEST_RUNS = (RUN_ID, "RUN-OTHER", *(f"RUN-{number}" for number in range(24)))
TEST_SESSIONS = (SESSION_ID, "SES-000002")
TOKEN_HEADER = "X-Run-Token"


def test_token(run_id: str) -> str:
    """The same token every time, so separate test processes agree."""
    return "eiq_rt_" + hashlib.sha256(run_id.encode()).hexdigest()[:43]


test_token.__test__ = False  # a helper, not a test


def migrate_with_test_runs(path: Path) -> None:
    migrate(path)
    now = datetime.now(UTC)
    engine = create_database_engine(path)
    with Session(engine) as db, db.begin():
        for run_id in TEST_RUNS:
            db.add(RunRow(run_id=run_id, data_class="simulated", created_at=now))
        db.flush()
        for run_id in TEST_RUNS:
            token_hash = hashlib.sha256(test_token(run_id).encode()).hexdigest()
            db.add(
                RunTokenRow(
                    token_sha256=token_hash,
                    run_id=run_id,
                    created_at=now,
                    expires_at=now + timedelta(hours=1),
                )
            )
        for session_id in TEST_SESSIONS:
            db.add(IssuedSessionRow(session_id=session_id, run_id=RUN_ID, created_at=now))
    engine.dispose()


class LocalClient(TestClient):
    """Uses the real host name, and sends the token of the run named in the batch."""

    def __init__(self, app: Any, **options: Any) -> None:
        super().__init__(app, **({"base_url": "http://127.0.0.1:8000"} | options))

    def post(self, url: str, **options: Any) -> Any:
        body = options.get("json")
        run_id = body.get("run_id", RUN_ID) if isinstance(body, dict) else RUN_ID
        headers = {TOKEN_HEADER: test_token(run_id)} | (options.pop("headers", None) or {})
        return super().post(url, headers=headers, **options)


def migrate_answer_key(path: Path) -> None:
    config = Config(PROJECT_ROOT / "alembic_evaluation.ini")
    config.attributes["answer_key_path"] = path
    command.upgrade(config, "head")


def make_event(
    seq: int = 1, event_type: str | None = None, properties: dict[str, Any] | None = None, **changes: Any
) -> dict[str, Any]:
    """A valid event. Sequence 1 is session_start; others are page views."""
    if event_type is None:
        event_type = "session_start" if seq == 1 else "page_view"
        properties = {"entry_page": "home"} if seq == 1 else {"from_page": "home", "load_ms": 120.5}
    return {
        "event_id": str(uuid4()),
        "schema_version": "1.0",
        "data_class": "simulated",
        "source": "veridane_tracker",
        "run_id": RUN_ID,
        "session_id": SESSION_ID,
        "sequence_number": seq,
        "event_type": event_type,
        "mono_ms": float(seq * 100) if isinstance(seq, int) else 0.0,
        "occurred_at": datetime.now(UTC).isoformat(),
        "page_path": "/financials",
        "page_load_id": PAGE_LOAD_ID,
        "element_id": None,
        "device": "desktop",
        "viewport": {"width": 1440, "height": 900},
        "event_properties": properties or {},
    } | changes


def make_batch(*events: Any, **changes: Any) -> dict[str, Any]:
    return {"run_id": RUN_ID, "session_id": SESSION_ID, "events": list(events)} | changes


SAMPLE_PROPERTIES: dict[str, dict[str, Any]] = {
    "session_start": {"entry_page": "home"},
    "session_end": {"reason": "left", "dropped_count": 0},
    "page_view": {"from_page": None, "load_ms": 10},
    "page_hidden": {"visible_ms": 10.0},
    "click": {"x": 602, "y": 318.5, "target_kind": "tab", "enabled": True},
    "ui_response": {
        "cause_event_id": str(UUID(int=1)),
        "response_kind": "content_change",
        "delay_ms": 92.3,
    },
    "scroll_sample": {"from_y": 0, "to_y": 300},
    "search_submit": {"query_token": "q_001", "query_length": 6},
    "search_result": {"result_count": 0, "latency_ms": 5},
    "result_open": {"rank": 1, "company_id": "AVL7"},
    "filter_change": {"filter_id": "sector", "active_count": 2},
    "tab_change": {"from_tab": "income_statement", "to_tab": "balance_sheet"},
    "form_start": {"form_id": "register"},
    "field_error": {"form_id": "register", "field_id": "pass_rule", "error_code": "too_short"},
    "form_submit": {"form_id": "alert", "result": "success"},
    "request_end": {"route_id": "quote.get", "status": 200, "duration_ms": 30},
    "client_error": {"error_code": "render_failed", "component": "chart"},
    "layout_shift": {"score": 0.4, "nearby_element": None},
    "viewport_cover": {"cover_id": "notice.banner", "target_id": "fin.next", "cover_ratio": 0.9},
    "state_loss": {"state_kind": "filters", "before_count": 3, "after_count": 0},
    "goal_visible": {"goal_type": "alert_saved"},
    "help_open": {"source_page": "support"},
    "download_attempt": {"file_kind": "csv"},
    "download_result": {"result": "failure", "error_code": "no_file"},
}
