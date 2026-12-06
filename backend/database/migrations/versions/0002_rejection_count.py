"""Exact counts of refused events. Adds a table and fills it; changes no existing rows."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "rejection_count",
        sa.Column("session_id", sa.String(40), nullable=False),
        sa.Column("run_id", sa.String(50), nullable=False),
        sa.Column("reason_code", sa.String(32), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.Column("sequence_error_count", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("session_id", "run_id", "reason_code", name="pk_rejection_count"),
        sa.CheckConstraint("count >= 1", name=op.f("ck_rejection_count_count_positive")),
        sa.CheckConstraint(
            "sequence_error_count BETWEEN 0 AND count",
            name=op.f("ck_rejection_count_sequence_error_range"),
        ),
    )
    op.execute(
        """
        INSERT INTO rejection_count
            (session_id, run_id, reason_code, count, sequence_error_count)
        SELECT session_id, run_id, reason_code, count(*), sum(sequence_error)
        FROM rejected_event
        GROUP BY session_id, run_id, reason_code
        """
    )


def downgrade() -> None:
    raise NotImplementedError("Downgrades would delete data. Restore a backup instead.")
