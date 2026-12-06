"""Event core: session, event, rejected_event."""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "session",
        sa.Column("session_id", sa.String(40), nullable=False),
        sa.Column("run_id", sa.String(50), nullable=False),
        sa.Column("data_class", sa.String(10), nullable=False),
        sa.Column("first_received_at", sa.String(27), nullable=False),
        sa.Column("duplicate_count", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("session_id", name="pk_session"),
        sa.CheckConstraint("data_class = 'simulated'", name=op.f("ck_session_data_class")),
    )
    op.create_index("ix_session_run_id", "session", ["run_id"])

    op.create_table(
        "event",
        sa.Column("ingest_id", sa.Integer(), nullable=False),
        sa.Column("event_id", sa.String(36), nullable=False),
        sa.Column("session_id", sa.String(40), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("type", sa.String(32), nullable=False),
        sa.Column("schema_version", sa.String(8), nullable=False),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("mono_ms", sa.Float(), nullable=False),
        sa.Column("occurred_at", sa.String(27), nullable=False),
        sa.Column("received_at", sa.String(27), nullable=False),
        sa.Column("request_id", sa.String(40), nullable=False),
        sa.Column("page_id", sa.String(16), nullable=False),
        sa.Column("page_load_id", sa.String(36), nullable=False),
        sa.Column("element_id", sa.String(64), nullable=True),
        sa.Column("device", sa.String(8), nullable=False),
        sa.Column("viewport_json", sa.Text(), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("content_sha256", sa.String(64), nullable=False),
        sa.PrimaryKeyConstraint("ingest_id", name="pk_event"),
        sa.UniqueConstraint("event_id", name="uq_event_event_id"),
        # Also serves as the (session_id, seq) index.
        sa.UniqueConstraint("session_id", "seq", name="uq_event_session_id_seq"),
        sa.ForeignKeyConstraint(
            ["session_id"], ["session.session_id"], name="fk_event_session_id_session"
        ),
        sa.CheckConstraint("seq >= 1", name=op.f("ck_event_seq_positive")),
        sa.CheckConstraint("mono_ms >= 0", name=op.f("ck_event_mono_ms_not_negative")),
        sa.CheckConstraint("device IN ('desktop', 'mobile')", name=op.f("ck_event_device")),
        sqlite_autoincrement=True,
    )
    op.create_index("ix_event_type_page_id", "event", ["type", "page_id"])

    op.create_table(
        "rejected_event",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("run_id", sa.String(50), nullable=False),
        sa.Column("session_id", sa.String(40), nullable=False),
        sa.Column("reason_code", sa.String(32), nullable=False),
        sa.Column("sequence_error", sa.Boolean(), nullable=False),
        sa.Column("safe_detail", sa.String(64), nullable=False),
        sa.Column("event_id", sa.String(36), nullable=True),
        sa.Column("seq", sa.Integer(), nullable=True),
        sa.Column("request_id", sa.String(40), nullable=False),
        sa.Column("received_at", sa.String(27), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_rejected_event"),
        sa.CheckConstraint(
            "sequence_error IN (0, 1)", name=op.f("ck_rejected_event_sequence_error")
        ),
    )
    op.create_index(
        "ix_rejected_event_session_id_reason_code",
        "rejected_event",
        ["session_id", "reason_code"],
    )


def downgrade() -> None:
    raise NotImplementedError("Downgrades would delete data. Restore a backup instead.")
