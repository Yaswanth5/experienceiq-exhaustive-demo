"""The API side must have no route, import, setting, or query that reaches the answer key.

These tests cover accidental access. They cannot prove safety against code that
deliberately opens the file as the same Windows user.
"""

import ast
import json
import subprocess
import sys
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from pydantic import ValidationError
from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError

from backend.config import PROJECT_ROOT, Settings
from backend.database.engine import Base, create_database_engine
from backend.evaluation.answer_key import (
    AnswerKeyBase,
    AnswerKeyReader,
    AnswerKeyWriter,
    Assignment,
    EvaluationSettings,
    create_reader_engine,
    create_writer_engine,
)
from backend.main import create_app
from tests.event_helpers import SESSION_ID, make_batch, make_event, migrate_answer_key
from tests.event_helpers import LocalClient as TestClient
from tests.event_helpers import migrate_with_test_runs as migrate

# Invented for this test; not a real answer.
SEED = "test-seed-zebra"
CODE = "TESTCODE"


@pytest.fixture
def answer_key(tmp_path: Path) -> Path:
    path = tmp_path / "answer_key.sqlite"
    migrate_answer_key(path)
    engine = create_writer_engine(path)
    AnswerKeyWriter(engine).add_assignment(Assignment(SESSION_ID, "PAIR-1", SEED, CODE, False))
    engine.dispose()
    return path


def test_evaluator_can_read_it(answer_key: Path) -> None:
    engine = create_reader_engine(answer_key)
    found = AnswerKeyReader(engine).get_assignment(SESSION_ID)
    assert found is not None and found.friction_code == CODE
    assert AnswerKeyReader(engine).get_assignment("SES-404404") is None
    engine.dispose()


def test_reader_cannot_write(answer_key: Path) -> None:
    engine = create_reader_engine(answer_key)
    with pytest.raises(SQLAlchemyError), engine.begin() as connection:
        connection.execute(text("DELETE FROM assignment"))
    with pytest.raises(SQLAlchemyError):
        AnswerKeyWriter(engine).add_assignment(Assignment("SES-000002", None, "s", None, False))
    engine.dispose()


def test_reader_does_not_create_a_missing_file(tmp_path: Path) -> None:
    path = tmp_path / "answer_key.sqlite"
    engine = create_reader_engine(path)
    with pytest.raises(SQLAlchemyError):
        AnswerKeyReader(engine).get_assignment(SESSION_ID)
    assert not path.exists()


def test_writer_has_no_read_method() -> None:
    assert {n for n in vars(AnswerKeyWriter) if not n.startswith("_")} == {"add_assignment"}


def test_answers_do_not_print() -> None:
    assignment = Assignment(SESSION_ID, "PAIR-1", SEED, CODE, False)
    assert SEED not in repr(assignment) and CODE not in repr(assignment)


def test_tables_are_separate(tmp_path: Path, answer_key: Path) -> None:
    assert not set(Base.metadata.tables) & set(AnswerKeyBase.metadata.tables)
    path = tmp_path / "main.sqlite"
    migrate(path)
    engine = create_database_engine(path)
    assert not set(inspect(engine).get_table_names()) & set(AnswerKeyBase.metadata.tables)
    for table in AnswerKeyBase.metadata.tables:
        with pytest.raises(SQLAlchemyError), engine.connect() as connection:
            connection.execute(text(f"SELECT * FROM {table}"))
    engine.dispose()


def test_event_database_cannot_attach_the_answer_key(tmp_path: Path, answer_key: Path) -> None:
    engine = create_database_engine(tmp_path / "main.sqlite")
    with engine.connect() as connection:
        with pytest.raises(SQLAlchemyError, match="too many attached databases"):
            connection.execute(text("ATTACH DATABASE :p AS secret"), {"p": str(answer_key)})
    engine.dispose()


def test_api_settings_refuse_the_answer_key(answer_key: Path) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, database_path=answer_key)


def test_api_refuses_to_start_if_given_the_path(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, answer_key: Path
) -> None:
    monkeypatch.setenv("EIQ_EVAL_ANSWER_KEY_PATH", str(answer_key))
    with pytest.raises(RuntimeError) as caught:
        create_app(settings)
    assert str(answer_key) not in str(caught.value)


def test_evaluation_path_is_explicit_and_recognisable() -> None:
    with pytest.raises(ValidationError):
        EvaluationSettings(_env_file=None)
    with pytest.raises(ValidationError):
        EvaluationSettings(_env_file=None, answer_key_path="data/other.sqlite")
    with pytest.raises(ValidationError):
        EvaluationSettings(_env_file=None, answer_key_path="data/experienceiq.sqlite")


def test_no_code_outside_evaluation_imports_it() -> None:
    for file in (PROJECT_ROOT / "backend").rglob("*.py"):
        if "evaluation" in file.relative_to(PROJECT_ROOT).parts:
            continue
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [f"{node.module}.{alias.name}" for alias in node.names]
            assert not any("evaluation" in name for name in names), file


def test_running_api_does_not_load_it() -> None:
    code = "import sys, backend.__main__; print([m for m in sys.modules if 'evaluation' in m])"
    done = subprocess.run(
        [sys.executable, "-c", code], cwd=PROJECT_ROOT, capture_output=True, text=True, check=True
    )
    assert done.stdout.strip() == "[]"


def test_no_answer_key_route(app: FastAPI) -> None:
    with TestClient(app) as client:
        schema = client.get("/api/v1/openapi.json").json()
        assert set(schema["paths"]) == {"/api/v1/health", "/api/v1/events"}
        for word in ("assignment", "friction", "planted", "answer_key", "raw_seed"):
            assert word not in json.dumps(schema)
        for path in ("answer-key", "answer_key", "assignments", "evaluation"):
            assert client.get(f"/api/v1/{path}").status_code == 404


def test_replies_and_logs_contain_no_answers(
    settings: Settings, answer_key: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    migrate(settings.database_path)
    with TestClient(create_app(settings)) as client:
        replies = client.post("/api/v1/events", json=make_batch(make_event())).text
        replies += client.get("/health").text
    output = replies + capsys.readouterr().err
    assert SEED not in output and CODE not in output


def test_git_ignores_answer_key_files() -> None:
    for name in (
        "data/answer_key.sqlite",
        "data/answer_key.sqlite-wal",
        "data/answer_key.sqlite-journal",
        ".env.evaluation",
    ):
        done = subprocess.run(["git", "check-ignore", "-q", name], cwd=PROJECT_ROOT, check=False)
        assert done.returncode == 0, name


# --- What the writer and reader really enforce ---


def test_writer_cannot_replace_an_answer(answer_key: Path) -> None:
    engine = create_writer_engine(answer_key)
    with pytest.raises(SQLAlchemyError) as caught:
        AnswerKeyWriter(engine).add_assignment(Assignment(SESSION_ID, None, "other", None, True))
    assert "other" not in str(caught.value)  # hidden values stay out of errors
    engine.dispose()
    reader = create_reader_engine(answer_key)
    found = AnswerKeyReader(reader).get_assignment(SESSION_ID)
    assert found is not None and found.raw_seed == SEED
    reader.dispose()


def test_reader_has_both_write_blocks(answer_key: Path) -> None:
    engine = create_reader_engine(answer_key)
    with engine.connect() as connection:
        assert connection.execute(text("PRAGMA query_only")).scalar() == 1
        # Even with the first block off, the file itself was opened read-only.
        connection.execute(text("PRAGMA query_only=OFF"))
        with pytest.raises(SQLAlchemyError, match="readonly"):
            connection.execute(text("DELETE FROM assignment"))
    engine.dispose()


def test_reader_has_no_write_method() -> None:
    assert {n for n in vars(AnswerKeyReader) if not n.startswith("_")} == {"get_assignment"}


@pytest.mark.parametrize("target", ["base", "-1"])
def test_answer_key_downgrade_never_deletes(answer_key: Path, target: str) -> None:
    config = Config(PROJECT_ROOT / "alembic_evaluation.ini")
    config.attributes["answer_key_path"] = answer_key
    with pytest.raises(NotImplementedError):
        command.downgrade(config, target)
    engine = create_reader_engine(answer_key)
    assert set(AnswerKeyBase.metadata.tables) <= set(inspect(engine).get_table_names())
    assert AnswerKeyReader(engine).get_assignment(SESSION_ID) is not None
    engine.dispose()


def test_main_migration_refuses_the_answer_key(answer_key: Path) -> None:
    before = answer_key.read_bytes()
    with pytest.raises(SystemExit):
        migrate(answer_key)
    assert answer_key.read_bytes() == before
