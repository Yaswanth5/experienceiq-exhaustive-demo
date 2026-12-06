"""Hidden answer key: its own settings, tables, engine, writer, and reader.

The simulator will write it and the evaluator will read it. The API and the four
agents must never import this module. Nothing here is logged.
"""

import sqlite3
from dataclasses import dataclass
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL, CheckConstraint, Engine, MetaData, String, Text, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from backend.config import PROJECT_ROOT


class EvaluationSettings(BaseSettings):
    """Reads EIQ_EVAL_* or .env.evaluation, never the API's .env. The path has no default."""

    model_config = SettingsConfigDict(
        env_prefix="EIQ_EVAL_",
        env_file=PROJECT_ROOT / ".env.evaluation",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
        hide_input_in_errors=True,
    )

    answer_key_path: Path

    @field_validator("answer_key_path")
    @classmethod
    def _check_path(cls, value: Path) -> Path:
        path = (PROJECT_ROOT / value).resolve()
        # This name is what lets the API's own settings refuse the file.
        if path.suffix != ".sqlite" or "answer_key" not in path.name.lower():
            raise ValueError("file name must contain answer_key and end in .sqlite")
        return path


class AnswerKeyBase(DeclarativeBase):
    """Separate from the main database's Base, so the tables can never mix."""

    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(column_0_N_label)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


class AssignmentRow(AnswerKeyBase):
    __tablename__ = "assignment"
    __table_args__ = (CheckConstraint("is_decoy IN (0, 1)", name="is_decoy"),)

    session_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    pair_id: Mapped[str | None] = mapped_column(String(40), index=True)
    raw_seed: Mapped[str] = mapped_column(String(64))  # text: seeds exceed SQLite integers
    friction_code: Mapped[str | None] = mapped_column(String(8))
    is_decoy: Mapped[bool]


class TrueOutcomeRow(AnswerKeyBase):
    __tablename__ = "true_outcome"
    __table_args__ = (CheckConstraint("goal_met IN (0, 1)", name="goal_met"),)

    session_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    goal_met: Mapped[bool]
    exit_reason: Mapped[str] = mapped_column(String(32))


class PlantedConditionRow(AnswerKeyBase):
    __tablename__ = "planted_condition"

    friction_code: Mapped[str] = mapped_column(String(8), primary_key=True)
    family_id: Mapped[str] = mapped_column(String(8))
    component: Mapped[str] = mapped_column(String(64))
    cause_category: Mapped[str] = mapped_column(String(32))
    expected_signals_json: Mapped[str] = mapped_column(Text)


@dataclass(frozen=True, repr=False)  # no repr, so a stray log line shows nothing
class Assignment:
    session_id: str
    pair_id: str | None
    raw_seed: str
    friction_code: str | None
    is_decoy: bool


def create_writer_engine(path: Path) -> Engine:
    return create_engine(URL.create("sqlite", database=str(path)), hide_parameters=True)


def create_reader_engine(path: Path) -> Engine:
    """Open read-only. SQLite itself refuses writes, and a missing file is an error."""
    uri = f"{path.resolve().as_uri()}?mode=ro"
    engine = create_engine(
        "sqlite://", creator=lambda: sqlite3.connect(uri, uri=True), hide_parameters=True
    )

    @event.listens_for(engine, "connect")
    def _read_only(dbapi_connection: sqlite3.Connection, _record: object) -> None:
        dbapi_connection.execute("PRAGMA query_only=ON")

    return engine


class AnswerKeyWriter:
    """For the simulator only. Offers no way to read, change, or replace an answer.

    That limits accidents. Its database connection itself could still read the file.
    """

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def add_assignment(self, assignment: Assignment) -> None:
        with Session(self._engine) as db, db.begin():
            db.add(
                AssignmentRow(
                    session_id=assignment.session_id,
                    pair_id=assignment.pair_id,
                    raw_seed=assignment.raw_seed,
                    friction_code=assignment.friction_code,
                    is_decoy=assignment.is_decoy,
                )
            )


class AnswerKeyReader:
    """For the evaluator only, after findings freeze."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def get_assignment(self, session_id: str) -> Assignment | None:
        with Session(self._engine) as db:
            row = db.get(AssignmentRow, session_id)
            if row is None:
                return None
            return Assignment(
                session_id=row.session_id,
                pair_id=row.pair_id,
                raw_seed=row.raw_seed,
                friction_code=row.friction_code,
                is_decoy=row.is_decoy,
            )
