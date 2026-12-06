"""Answer key storage. Creates empty tables only."""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "assignment",
        sa.Column("session_id", sa.String(40), nullable=False),
        sa.Column("pair_id", sa.String(40), nullable=True),
        sa.Column("raw_seed", sa.String(64), nullable=False),
        sa.Column("friction_code", sa.String(8), nullable=True),
        sa.Column("is_decoy", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("session_id", name="pk_assignment"),
        sa.CheckConstraint("is_decoy IN (0, 1)", name=op.f("ck_assignment_is_decoy")),
    )
    op.create_index("ix_assignment_pair_id", "assignment", ["pair_id"])
    op.create_table(
        "true_outcome",
        sa.Column("session_id", sa.String(40), nullable=False),
        sa.Column("goal_met", sa.Boolean(), nullable=False),
        sa.Column("exit_reason", sa.String(32), nullable=False),
        sa.PrimaryKeyConstraint("session_id", name="pk_true_outcome"),
        sa.CheckConstraint("goal_met IN (0, 1)", name=op.f("ck_true_outcome_goal_met")),
    )
    op.create_table(
        "planted_condition",
        sa.Column("friction_code", sa.String(8), nullable=False),
        sa.Column("family_id", sa.String(8), nullable=False),
        sa.Column("component", sa.String(64), nullable=False),
        sa.Column("cause_category", sa.String(32), nullable=False),
        sa.Column("expected_signals_json", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("friction_code", name="pk_planted_condition"),
    )


def downgrade() -> None:
    raise NotImplementedError("Downgrades would delete data. Restore a backup instead.")
