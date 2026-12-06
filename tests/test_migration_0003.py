"""Migration 0003: fresh databases, upgrades from 0002, and database rules."""

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, inspect, text
from sqlalchemy.exc import IntegrityError

from backend.config import PROJECT_ROOT
from backend.database.engine import create_database_engine
from tests.event_helpers import migrate

T1, T2 = "2027-01-15T00:00:00.000000Z", "2027-01-15T01:00:00.000000Z"
HASH = "ab" * 32
OLD_DATA = (
    f"INSERT INTO session VALUES ('SES-000001', 'RUN-OLD', 'simulated', '{T1}', 4)",
    "INSERT INTO event (event_id, session_id, seq, type, schema_version, source, mono_ms,"
    " occurred_at, received_at, request_id, page_id, page_load_id, device, viewport_json,"
    f" payload_json, content_sha256) VALUES ('e', 'SES-000001', 1, 'click', '1.0', 's', 0,"
    f" '{T1}', '{T1}', 'r', 'home', 'p', 'desktop', '{{}}', '{{}}', 'c')",
    "INSERT INTO rejected_event (run_id, session_id, reason_code, sequence_error, safe_detail,"
    f" request_id, received_at) VALUES ('RUN-OLD', 'SES-000001', 'X', 0, 'd', 'r', '{T1}')",
    "INSERT INTO rejection_count VALUES ('SES-000001', 'RUN-OLD', 'X', 1, 0)",
)
OLD_TABLES = ("event", "rejected_event", "rejection_count")


def config_for(path: Path) -> Config:
    config = Config(PROJECT_ROOT / "alembic.ini")
    config.attributes["database_path"] = path
    return config


def rows(engine: Engine, table: str) -> list[tuple]:
    with engine.connect() as db:
        return [tuple(row) for row in db.execute(text(f"SELECT * FROM {table}"))]


def execute(engine: Engine, *statements: str) -> None:
    with engine.begin() as db:
        for statement in statements:
            db.exec_driver_sql(statement)


@pytest.fixture
def engine(tmp_path: Path):
    migrate(tmp_path / "main.sqlite")
    engine = create_database_engine(tmp_path / "main.sqlite")
    execute(engine, f"INSERT INTO run VALUES ('RUN-A', 'simulated', '{T1}')")
    yield engine
    engine.dispose()


def test_fresh_database_reaches_0003(engine: Engine, tmp_path: Path) -> None:
    assert rows(engine, "alembic_version") == [("0003",)]
    command.check(config_for(tmp_path / "main.sqlite"))


def test_upgrade_from_0002_keeps_every_row(tmp_path: Path) -> None:
    path = tmp_path / "old.sqlite"
    command.upgrade(config_for(path), "0002")
    engine = create_database_engine(path)
    execute(engine, *OLD_DATA)
    before = {table: rows(engine, table) for table in OLD_TABLES}
    sessions = rows(engine, "session")
    engine.dispose()

    command.upgrade(config_for(path), "0003")
    command.check(config_for(path))
    assert {table: rows(engine, table) for table in OLD_TABLES} == before
    assert rows(engine, "session") == [row + (None, None) for row in sessions]
    for table in ("run", "run_token", "issued_session"):
        assert rows(engine, table) == []
    with engine.connect() as db:
        assert db.exec_driver_sql("PRAGMA integrity_check").scalar() == "ok"
        assert db.exec_driver_sql("PRAGMA foreign_key_check").all() == []
    engine.dispose()


def test_failed_upgrade_changes_nothing(tmp_path: Path) -> None:
    path = tmp_path / "old.sqlite"
    command.upgrade(config_for(path), "0002")
    engine = create_database_engine(path)
    execute(engine, "CREATE TABLE issued_session (x INTEGER)")  # makes 0003 fail halfway
    with pytest.raises(Exception, match="already exists"):
        command.upgrade(config_for(path), "0003")
    assert rows(engine, "alembic_version") == [("0002",)]
    assert not {"run", "run_token"} & set(inspect(engine).get_table_names())
    engine.dispose()


@pytest.mark.parametrize("target", ["0002", "-1", "base"])
def test_downgrade_is_blocked(engine: Engine, tmp_path: Path, target: str) -> None:
    with pytest.raises(NotImplementedError):
        command.downgrade(config_for(tmp_path / "main.sqlite"), target)
    assert rows(engine, "alembic_version") == [("0003",)]


def test_indexes_and_links(engine: Engine) -> None:
    inspector = inspect(engine)
    for table in ("run_token", "issued_session"):
        assert [i["column_names"] for i in inspector.get_indexes(table)] == [["run_id"]]
        (link,) = inspector.get_foreign_keys(table)
        assert (link["referred_table"], link["constrained_columns"]) == ("run", ["run_id"])
    assert inspector.get_pk_constraint("run_token")["constrained_columns"] == ["token_sha256"]
    assert inspector.get_pk_constraint("issued_session")["constrained_columns"] == ["session_id"]


@pytest.mark.parametrize(
    "statement",
    [
        f"INSERT INTO run VALUES ('RUN-A', 'simulated', '{T1}')",  # same ID
        f"INSERT INTO run VALUES ('RUN-B', 'real', '{T1}')",
        f"INSERT INTO run_token VALUES ('eiq_rt_{'A' * 43}', 'RUN-A', '{T1}', '{T2}')",
        f"INSERT INTO run_token VALUES ('{'z' * 64}', 'RUN-A', '{T1}', '{T2}')",
        f"INSERT INTO run_token VALUES ('{'AB' * 32}', 'RUN-A', '{T1}', '{T2}')",
        f"INSERT INTO run_token VALUES ('{HASH}', 'RUN-NONE', '{T1}', '{T2}')",
        f"INSERT INTO run_token VALUES ('{HASH}', 'RUN-A', '{T1}', '{T1}')",
        f"INSERT INTO run_token VALUES ('{HASH}', 'RUN-A', '{T2}', '{T1}')",
        f"INSERT INTO run_token VALUES ('{HASH}', 'RUN-A', '{T1}', NULL)",
        f"INSERT INTO issued_session VALUES ('SES-000001', 'RUN-NONE', '{T1}')",
    ],
)
def test_bad_rows_are_refused(engine: Engine, statement: str) -> None:
    with pytest.raises(IntegrityError):
        execute(engine, statement)


@pytest.mark.parametrize(
    "statement",
    [
        f"INSERT INTO run_token VALUES ('{HASH}', 'RUN-A', '{T1}', '{T2}')",
        f"INSERT INTO issued_session VALUES ('SES-000001', 'RUN-A', '{T1}')",
    ],
)
def test_good_rows_are_accepted_once(engine: Engine, statement: str) -> None:
    execute(engine, statement)
    with pytest.raises(IntegrityError):
        execute(engine, statement)
