"""Alembic setup for the hidden answer key."""

from alembic import context

from backend.evaluation.answer_key import AnswerKeyBase, EvaluationSettings, create_writer_engine

if context.is_offline_mode():
    raise SystemExit("Offline migrations are not supported.")

path = context.config.attributes.get("answer_key_path") or EvaluationSettings().answer_key_path
path.parent.mkdir(parents=True, exist_ok=True)
engine = create_writer_engine(path)
try:
    with engine.connect() as connection:
        # See the main database's env.py: this makes a failed migration undo itself.
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        context.configure(
            connection=connection, target_metadata=AnswerKeyBase.metadata, render_as_batch=True
        )
        context.run_migrations()
        connection.commit()
finally:
    engine.dispose()
