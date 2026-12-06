"""SQLite engine and sessions for the main database."""

import sqlite3
from pathlib import Path

from sqlalchemy import URL, Engine, MetaData, create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


class Base(DeclarativeBase):
    """Base for main-database models. Fixed constraint names help later migrations."""

    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(column_0_N_label)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


def create_database_engine(path: Path) -> Engine:
    """Create a SQLite engine. The file is opened on first use, not here."""
    engine = create_engine(
        URL.create("sqlite", database=str(path)),
        hide_parameters=True,  # keep row values out of error messages
    )

    @event.listens_for(engine, "connect")
    def _set_pragmas(dbapi_connection: sqlite3.Connection, _record: object) -> None:
        # Block ATTACH, so no query here can reach another database file.
        dbapi_connection.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)
        # Settings from database_design.md, section 4.6.
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA busy_timeout=5000")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA foreign_keys=ON")
        finally:
            cursor.close()

    return engine


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False)


def check_database(engine: Engine) -> None:
    """Raise SQLAlchemyError if the database cannot be read."""
    with engine.connect() as connection:
        # Unlike SELECT 1, this reads the file, so it also catches corruption.
        connection.execute(text("SELECT count(*) FROM sqlite_master"))
