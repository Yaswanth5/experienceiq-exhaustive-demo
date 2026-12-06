from pathlib import Path

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError

from backend.database.engine import (
    check_database,
    create_database_engine,
    create_session_factory,
)


def test_required_sqlite_settings(tmp_path: Path) -> None:
    engine = create_database_engine(tmp_path / "test.sqlite")
    with create_session_factory(engine)() as session:
        assert session.scalar(text("PRAGMA journal_mode")) == "wal"
        assert session.scalar(text("PRAGMA foreign_keys")) == 1
        assert session.scalar(text("PRAGMA busy_timeout")) == 5000
    engine.dispose()


def test_connecting_creates_no_tables(tmp_path: Path) -> None:
    engine = create_database_engine(tmp_path / "test.sqlite")
    check_database(engine)
    assert inspect(engine).get_table_names() == []
    engine.dispose()


def test_only_the_main_database_is_created(tmp_path: Path) -> None:
    engine = create_database_engine(tmp_path / "main.sqlite")
    check_database(engine)
    engine.dispose()
    assert {path.name for path in tmp_path.iterdir()} <= {
        "main.sqlite",
        "main.sqlite-wal",
        "main.sqlite-shm",
    }


def test_missing_folder_fails_the_check(tmp_path: Path) -> None:
    engine = create_database_engine(tmp_path / "missing" / "test.sqlite")
    with pytest.raises(SQLAlchemyError):
        check_database(engine)
    engine.dispose()
