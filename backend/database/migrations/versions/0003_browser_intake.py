"""Runs, run tokens, and issued session IDs. Adds tables and columns; changes no existing rows."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "run",
        sa.Column("run_id", sa.String(50), nullable=False),
        sa.Column("data_class", sa.String(10), nullable=False),
        sa.Column("created_at", sa.String(27), nullable=False),
        sa.PrimaryKeyConstraint("run_id", name="pk_run"),
        sa.CheckConstraint("data_class = 'simulated'", name=op.f("ck_run_data_class")),
    )
    op.create_table(
        "run_token",
        sa.Column("token_sha256", sa.String(64), nullable=False),
        sa.Column("run_id", sa.String(50), nullable=False),
        sa.Column("created_at", sa.String(27), nullable=False),
        sa.Column("expires_at", sa.String(27), nullable=False),
        sa.PrimaryKeyConstraint("token_sha256", name="pk_run_token"),
        sa.ForeignKeyConstraint(["run_id"], ["run.run_id"], name="fk_run_token_run_id_run"),
        # A plain token has other characters, so it can never be stored here by mistake.
        sa.CheckConstraint(
            "length(token_sha256) = 64 AND token_sha256 NOT GLOB '*[^0-9a-f]*'",
            name=op.f("ck_run_token_is_hash"),
        ),
        sa.CheckConstraint("expires_at > created_at", name=op.f("ck_run_token_expires_later")),
    )
    op.create_index("ix_run_token_run_id", "run_token", ["run_id"])
    op.create_table(
        "issued_session",
        sa.Column("session_id", sa.String(40), nullable=False),
        sa.Column("run_id", sa.String(50), nullable=False),
        sa.Column("created_at", sa.String(27), nullable=False),
        sa.PrimaryKeyConstraint("session_id", name="pk_issued_session"),
        sa.ForeignKeyConstraint(["run_id"], ["run.run_id"], name="fk_issued_session_run_id_run"),
    )
    op.create_index("ix_issued_session_run_id", "issued_session", ["run_id"])

    # Plain added columns: rebuilding "session" could disturb the events that refer to it.
    # They stay empty for older sessions, which can no longer receive events.
    op.add_column("session", sa.Column("last_activity_at", sa.String(27), nullable=True))
    op.add_column("session", sa.Column("timed_out_at", sa.String(27), nullable=True))


def downgrade() -> None:
    raise NotImplementedError("Downgrades would delete data. Restore a backup instead.")
