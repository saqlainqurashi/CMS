"""Owned schema only. Upstream identifiers are values, never cross-service foreign keys."""

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    MetaData,
    Numeric,
    String,
    Table,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

SCHEMA = "delinquency"
metadata = MetaData(schema=SCHEMA)
TS = DateTime(timezone=True)
state = Table(
    "account_delinquency_state",
    metadata,
    Column("account_id", UUID(as_uuid=True), primary_key=True),
    Column("source_context", String(250), primary_key=True),
    Column("version", BigInteger, nullable=False),
    Column("source_sequence", BigInteger, nullable=False, server_default="0"),
    Column("effective_date", Date, nullable=False),
    Column("posting_cutoff", TS, nullable=False),
    Column("dpd", Integer, nullable=False),
    Column("bucket", String(20), nullable=False),
    Column("overdue_amount", Numeric(16, 2), nullable=False),
    Column("eligible", Boolean, nullable=False),
    Column("product", String(30), nullable=False),
    Column("branch", String(30), nullable=False),
    Column("risk_band", String(20)),
    Column("resource", JSONB, nullable=False),
    Column("snapshot", JSONB, nullable=False),
    Column("updated_at", TS, nullable=False, server_default=text("now()")),
    CheckConstraint("dpd >= 0 AND overdue_amount >= 0 AND version > 0 AND source_sequence >= 0", name="state_nonnegative"),
    CheckConstraint("bucket IN ('CURRENT','DPD_1_30','DPD_31_60','DPD_61_90','DPD_90_PLUS')", name="state_bucket"),
)
Index("ix_state_portfolio", state.c.source_context, state.c.bucket, state.c.product, state.c.branch)
Index("ix_state_risk", state.c.source_context, state.c.risk_band)
Index("ix_state_eligible", state.c.source_context, state.c.eligible)
Index("ix_state_resource", state.c.resource, postgresql_using="gin")
history = Table(
    "delinquency_history",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("account_id", UUID(as_uuid=True), nullable=False),
    Column("source_context", String(250), nullable=False),
    Column("version", BigInteger, nullable=False),
    Column("effective_date", Date, nullable=False),
    Column("posting_cutoff", TS, nullable=False),
    Column("processed_at", TS, nullable=False),
    Column("event_id", String(100)),
    Column("event_type", String(40), nullable=False),
    Column("occurred_at", TS),
    Column("recorded_at", TS),
    Column("applied_to_current", Boolean, nullable=False),
    Column("previous", JSONB),
    Column("snapshot", JSONB, nullable=False),
    Column("fingerprint", String(64), nullable=False),
    Column("correlation_id", String(100), nullable=False),
    UniqueConstraint("account_id", "source_context", "fingerprint", name="uq_history_fingerprint"),
)
Index("ix_history_account_date", history.c.source_context, history.c.account_id, history.c.effective_date)
Index("ix_history_type_date", history.c.source_context, history.c.event_type, history.c.effective_date)
processed = Table(
    "processed_events",
    metadata,
    Column("event_id", String(100), primary_key=True),
    Column("source_context", String(250), primary_key=True),
    Column("account_id", UUID(as_uuid=True), nullable=False),
    Column("status", String(20), nullable=False),
    Column("attempts", Integer, nullable=False),
    Column("next_retry_at", TS),
    Column("error_code", String(80)),
    Column("evaluation", JSONB, nullable=False),
    Column("processed_at", TS, nullable=False),
    CheckConstraint("status IN ('PROCESSED','STALE','FAILED') AND attempts > 0", name="processed_status"),
)
Index("ix_processed_retry", processed.c.source_context, processed.c.status, processed.c.next_retry_at)
outbox = Table(
    "event_outbox",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("position", BigInteger, Identity(), unique=True, nullable=False),
    Column("account_id", UUID(as_uuid=True), nullable=False),
    Column("source_context", String(250), nullable=False),
    Column("account_sequence", BigInteger, nullable=False),
    Column("payload", JSONB, nullable=False),
    Column("created_at", TS, nullable=False),
    UniqueConstraint("account_id", "source_context", "account_sequence", name="uq_outbox_account_sequence"),
)
# Durable acknowledgement per consumer: one consumer cannot acknowledge another's delivery.
acks = Table(
    "outbox_acknowledgements",
    metadata,
    Column("event_id", UUID(as_uuid=True), ForeignKey("delinquency.event_outbox.id", ondelete="RESTRICT"), primary_key=True),
    Column("consumer", String(100), primary_key=True),
    Column("acknowledged_at", TS, nullable=False),
)
checkpoint = Table(
    "event_consumer_state",
    metadata,
    Column("source_context", String(250), primary_key=True),
    Column("delivered_at", TS, nullable=False),
    Column("delivery_id", UUID(as_uuid=True), nullable=False),
)
runs = Table(
    "reconciliation_runs",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("source_context", String(250), nullable=False),
    Column("account_id", UUID(as_uuid=True)),
    Column("business_date", Date, nullable=False),
    Column("started_at", TS, nullable=False),
    Column("finished_at", TS, nullable=False),
    Column("status", String(20), nullable=False),
    Column("error_code", String(80)),
    Column("correlation_id", String(100), nullable=False),
)
audit = Table(
    "delinquency_audit_logs",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("actor", String(255), nullable=False),
    Column("action", String(80), nullable=False),
    Column("account_id", UUID(as_uuid=True)),
    Column("recorded_at", TS, nullable=False),
    Column("correlation_id", String(100), nullable=False),
    Column("details", JSONB, nullable=False),
)
