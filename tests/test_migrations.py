from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, insert, inspect
from sqlalchemy.exc import IntegrityError, StatementError

from backend.config import PROJECT_ROOT
from backend.database.engine import create_database_engine
from backend.database.models import EventRow, SessionRow
from tests.event_helpers import migrate, migrate_answer_key

NOW = datetime(2027, 1, 15, tzinfo=UTC)


@pytest.fixture
def engine(tmp_path: Path):
    path = tmp_path / "main.sqlite"
    migrate(path)
    engine = create_database_engine(path)
    yield engine
    engine.dispose()


def add_session(engine: Engine, **changes: Any) -> None:
    values = {
        "session_id": "SES-000001",
        "run_id": "RUN-A",
        "data_class": "simulated",
        "first_received_at": NOW,
        "duplicate_count": 0,
    } | changes
    with engine.begin() as connection:
        connection.execute(insert(SessionRow).values(**values))


def add_event(engine: Engine, **changes: Any) -> None:
    values = {
        "event_id": "a",
        "session_id": "SES-000001",
        "seq": 1,
        "type": "click",
        "schema_version": "1.0",
        "source": "veridane_tracker",
        "mono_ms": 0.0,
        "occurred_at": NOW,
        "received_at": NOW,
        "request_id": "REQ-1",
        "page_id": "home",
        "page_load_id": "b",
        "device": "desktop",
        "viewport_json": "{}",
        "payload_json": "{}",
        "content_sha256": "c",
    } | changes
    with engine.begin() as connection:
        connection.execute(insert(EventRow).values(**values))


def test_only_expected_tables_exist(engine: Engine) -> None:
    assert set(inspect(engine).get_table_names()) == {
        "alembic_version",
        "session",
        "event",
        "rejected_event",
        "rejection_count",
        "run",
        "run_token",
        "issued_session",
    }


def test_indexes_and_unique_rules(engine: Engine) -> None:
    inspector = inspect(engine)
    unique = {tuple(u["column_names"]) for u in inspector.get_unique_constraints("event")}
    assert unique == {("event_id",), ("session_id", "seq")}
    indexes = {i["name"] for t in inspector.get_table_names() for i in inspector.get_indexes(t)}
    assert {
        "ix_event_type_page_id",
        "ix_session_run_id",
        "ix_rejected_event_session_id_reason_code",
    } <= indexes


@pytest.mark.parametrize(
    "changes",
    [
        {"seq": 2},  # same event ID
        {"event_id": "z"},  # same session and sequence
        {"event_id": "z", "seq": 0},
        {"event_id": "z", "seq": 2, "session_id": "SES-404404"},
        {"event_id": "z", "seq": 2, "device": "tablet"},
        {"event_id": "z", "seq": 2, "mono_ms": -1.0},
        {"event_id": "z", "seq": 2, "type": None},
    ],
)
def test_database_itself_refuses_bad_rows(engine: Engine, changes: dict[str, Any]) -> None:
    add_session(engine)
    add_event(engine)
    with pytest.raises(IntegrityError):
        add_event(engine, **changes)


def test_database_refuses_real_data(engine: Engine) -> None:
    with pytest.raises(IntegrityError):
        add_session(engine, data_class="real")


def test_database_refuses_times_without_a_zone(engine: Engine) -> None:
    with pytest.raises(StatementError):
        add_session(engine, first_received_at=datetime(2027, 1, 15))


def test_rollback_leaves_nothing(engine: Engine) -> None:
    add_session(engine)
    with pytest.raises(RuntimeError), engine.begin() as connection:
        connection.execute(insert(SessionRow).values(
            session_id="SES-000002", run_id="RUN-A", data_class="simulated",
            first_received_at=NOW, duplicate_count=0,
        ))  # fmt: skip
        raise RuntimeError
    with engine.connect() as connection:
        assert connection.exec_driver_sql("SELECT count(*) FROM session").scalar() == 1


def test_upgrading_twice_keeps_data(tmp_path: Path, engine: Engine) -> None:
    add_session(engine)
    migrate(tmp_path / "main.sqlite")
    with engine.connect() as connection:
        assert connection.exec_driver_sql("SELECT count(*) FROM session").scalar() == 1


def test_upgrade_from_an_empty_m0_database(tmp_path: Path) -> None:
    path = tmp_path / "m0.sqlite"
    engine = create_database_engine(path)
    engine.connect().close()
    engine.dispose()
    migrate(path)
    engine = create_database_engine(path)
    assert inspect(engine).has_table("event")
    engine.dispose()


def test_failed_migration_leaves_nothing_half_done(tmp_path: Path) -> None:
    path = tmp_path / "broken.sqlite"
    engine = create_database_engine(path)
    with engine.begin() as connection:
        # The migration creates "session" first, then fails on this table.
        connection.exec_driver_sql("CREATE TABLE event (x INTEGER)")
    with pytest.raises(Exception, match="already exists"):
        migrate(path)
    assert set(inspect(engine).get_table_names()) == {"event"}
    engine.dispose()


def test_models_match_migrations(tmp_path: Path) -> None:
    for ini, key, name, run in (
        ("alembic.ini", "database_path", "main.sqlite", migrate),
        ("alembic_evaluation.ini", "answer_key_path", "answer_key.sqlite", migrate_answer_key),
    ):
        run(tmp_path / name)
        config = Config(PROJECT_ROOT / ini)
        config.attributes[key] = tmp_path / name
        command.check(config)  # raises if they differ


def test_downgrade_never_deletes_data(tmp_path: Path, engine: Engine) -> None:
    add_session(engine)
    config = Config(PROJECT_ROOT / "alembic.ini")
    config.attributes["database_path"] = tmp_path / "main.sqlite"
    with pytest.raises(NotImplementedError):
        command.downgrade(config, "base")
    assert inspect(engine).has_table("session")


@pytest.mark.parametrize("ini", ["alembic.ini", "alembic_evaluation.ini"])
def test_every_migration_blocks_downgrade_by_itself(ini: str) -> None:
    # Checked one by one: a later migration's block must not hide a missing earlier one.
    revisions = list(ScriptDirectory.from_config(Config(PROJECT_ROOT / ini)).walk_revisions())
    assert revisions
    for revision in revisions:
        with pytest.raises(NotImplementedError):
            revision.module.downgrade()
