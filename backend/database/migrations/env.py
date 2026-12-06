"""Alembic setup for the main database."""

from alembic import context

from backend.config import Settings
from backend.database import models  # noqa: F401  (registers the tables)
from backend.database.engine import Base, create_database_engine

if context.is_offline_mode():
    raise SystemExit("Offline migrations are not supported.")

# Tests pass a path; the command line uses the normal settings.
path = context.config.attributes.get("database_path") or Settings().database_path
if "answer_key" in path.name.lower():
    raise SystemExit("Main migrations must never touch the answer key.")
path.parent.mkdir(parents=True, exist_ok=True)
engine = create_database_engine(path)
try:
    with engine.connect() as connection:
        # Python's SQLite driver does not start transactions for table changes.
        # Starting one here means a failed migration leaves nothing half done.
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        context.configure(
            connection=connection, target_metadata=Base.metadata, render_as_batch=True
        )
        context.run_migrations()
        connection.commit()
finally:
    engine.dispose()
