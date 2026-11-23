"""event flow tracking, delinquency relay, date cursor

Revision ID: 0001
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0001"
down_revision = None
TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "event_flow",
        sa.Column("event_id", sa.String(80), primary_key=True),
        sa.Column("account_id", UUID(as_uuid=True), nullable=False),
        sa.Column("account_number", sa.String(30), nullable=False),
        sa.Column("event_type", sa.String(40), nullable=False),
        sa.Column("account_sequence", sa.Integer, nullable=False),
        sa.Column("correlation_id", sa.String(100), nullable=False),
        sa.Column("business_date", sa.Date),
        sa.Column("occurred_at", TS, nullable=False),
        sa.Column("recorded_at", TS, nullable=False),
        # PUBLISHED -> DELINQUENCY_PROCESSED -> COLLECTIONS_PROCESSED; FAILED = will retry; DEAD_LETTERED = gave up (see DLQ topic)
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("published_at", TS),
        sa.Column("kafka_partition", sa.Integer),
        sa.Column("kafka_offset", sa.BigInteger),
        sa.Column("delinquency_result", sa.String(20)),
        sa.Column("delinquency_processed_at", TS),
        sa.Column("delinquency_correlation_id", sa.String(100)),  # Delinquency's own request id: its outbox events carry it
        sa.Column("delinquency_event_ids", JSONB, nullable=False, server_default="[]"),
        sa.Column("collections_outcome", sa.String(20)),
        sa.Column("collections_processed_at", TS),
        sa.Column("case_id", UUID(as_uuid=True)),
        sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
        sa.Column("last_error", sa.String(300)),
        sa.Column("updated_at", TS, nullable=False, server_default=sa.text("now()")),
        schema="integration",
    )
    op.create_index("ix_event_flow_account", "event_flow", ["account_id", "account_sequence"], schema="integration")
    op.create_index("ix_event_flow_corr", "event_flow", ["correlation_id"], schema="integration")
    op.create_index("ix_event_flow_dcorr", "event_flow", ["delinquency_correlation_id"], schema="integration")
    op.create_index("ix_event_flow_status", "event_flow", ["status", "recorded_at"], schema="integration")
    op.create_table(
        "delinquency_relay",
        sa.Column("event_id", UUID(as_uuid=True), primary_key=True),
        sa.Column("account_id", UUID(as_uuid=True), nullable=False),
        sa.Column("event_type", sa.String(40), nullable=False),
        sa.Column("correlation_id", sa.String(100), nullable=False),
        sa.Column("published_at", TS, nullable=False),
        sa.Column("kafka_partition", sa.Integer),
        sa.Column("kafka_offset", sa.BigInteger),
        sa.Column("collections_outcome", sa.String(20)),
        sa.Column("collections_processed_at", TS),
        sa.Column("case_id", UUID(as_uuid=True)),
        sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
        sa.Column("last_error", sa.String(300)),
        schema="integration",
    )
    op.create_table(
        "date_cursor",
        sa.Column("run_id", sa.String(80), primary_key=True),
        sa.Column("business_date", sa.Date, nullable=False),
        sa.Column("updated_at", TS, nullable=False, server_default=sa.text("now()")),
        schema="integration",
    )


def downgrade() -> None:
    for table in ("date_cursor", "delinquency_relay", "event_flow"):
        op.drop_table(table, schema="integration")
