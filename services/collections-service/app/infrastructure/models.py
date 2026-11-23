"""SQLAlchemy models for the `collections` schema (owned by this service).

No foreign keys point into the IAM schema or the banking tables: IAM users / teams / branches and banking accounts /
customers are referenced by stable ids stored locally (`assigned_user_id` is an IAM user UUID; `account_id` is the banking
account UUID). Referential integrity *inside* the Collections schema is enforced with real foreign keys.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Numeric,
    Sequence,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.core.config import get_settings

SCHEMA = get_settings().database_schema
NAMING = {"ix": "ix_%(column_0_label)s", "uq": "uq_%(table_name)s_%(column_0_name)s", "ck": "ck_%(table_name)s_%(constraint_name)s",
          "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s", "pk": "pk_%(table_name)s"}
MONEY = Numeric(16, 2)
TS = DateTime(timezone=True)


class Base(DeclarativeBase):
    metadata = MetaData(schema=SCHEMA, naming_convention=NAMING)
    __mapper_args__ = {"eager_defaults": True}


def _in(col: str, values) -> str:
    return f"{col} IN (" + ",".join(f"'{getattr(v, 'value', v)}'" for v in values) + ")"


CASE_STATUSES = ("OPEN", "IN_PROGRESS", "ESCALATED", "CLOSED")
PRIORITIES = ("LOW", "MEDIUM", "HIGH", "CRITICAL")
BUCKETS = ("CURRENT", "DPD_1_30", "DPD_31_60", "DPD_61_90", "DPD_90_PLUS")
case_number_seq = Sequence("case_number_seq", schema=SCHEMA, start=1)


class CollectionCase(Base):
    __tablename__ = "collection_cases"

    case_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    case_number: Mapped[str] = mapped_column(String(20), unique=True)
    # --- upstream references (stored, never FK'd) ---
    account_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    account_number: Mapped[str] = mapped_column(String(30))
    customer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    customer_ref: Mapped[str] = mapped_column(String(30))
    customer_name: Mapped[str] = mapped_column(String(120))
    source_run_id: Mapped[str | None] = mapped_column(String(80))
    product_code: Mapped[str] = mapped_column(String(30))
    product_category: Mapped[str] = mapped_column(String(20))
    bank_branch_code: Mapped[str | None] = mapped_column(String(20))
    currency: Mapped[str] = mapped_column(String(3), default="PKR")
    # --- lifecycle ---
    status: Mapped[str] = mapped_column(String(16), default="OPEN")
    priority: Mapped[str] = mapped_column(String(10))
    opening_source: Mapped[str] = mapped_column(String(10))
    opening_event_id: Mapped[str | None] = mapped_column(String(80))
    policy_version: Mapped[str] = mapped_column(String(200))
    # Provenance of policy decisions applied to this case: LOCAL (development assumptions) | POLICY_SERVICE | LEGACY_FALLBACK (dev only)
    policy_source: Mapped[str] = mapped_column(String(20), default="LOCAL", server_default="LOCAL")
    policy_decisions: Mapped[list | None] = mapped_column(JSONB)  # [{category, decision_id, policy_code, policy_version, status}] (last 20)
    opened_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    closed_at: Mapped[datetime | None] = mapped_column(TS)
    closure_reason: Mapped[str | None] = mapped_column(String(30))
    closed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    closed_business_date: Mapped[date | None] = mapped_column(Date)  # business date of closure (reopen-window maths; never wall clock)
    reopen_count: Mapped[int] = mapped_column(Integer, default=0)
    # --- synchronised financial read model (authoritative source = banking / delinquency system) ---
    dpd: Mapped[int] = mapped_column(Integer)
    bucket: Mapped[str] = mapped_column(String(12))
    overdue_amount: Mapped[Decimal] = mapped_column(MONEY)
    outstanding_balance: Mapped[Decimal | None] = mapped_column(MONEY)
    balance_as_of: Mapped[date | None] = mapped_column(Date)
    financial_as_of: Mapped[date] = mapped_column(Date)  # business as-of date of the last synchronisation
    delinquency_snapshot_date: Mapped[date | None] = mapped_column(Date)  # the bank snapshot that state came from
    financial_synced_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    cure_detected_at: Mapped[datetime | None] = mapped_column(TS)
    last_event_sequence: Mapped[int | None] = mapped_column(Integer)
    # --- ownership / authorization attributes (set by routing & assignment; never taken from request bodies) ---
    assigned_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    assigned_team_id: Mapped[str | None] = mapped_column(String(64))
    branch_id: Mapped[str | None] = mapped_column(String(64))
    region_id: Mapped[str | None] = mapped_column(String(64))
    portfolio_id: Mapped[str | None] = mapped_column(String(64))
    # --- activity ---
    last_activity_at: Mapped[datetime | None] = mapped_column(TS)
    next_followup_at: Mapped[datetime | None] = mapped_column(TS)
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(TS, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        CheckConstraint(_in("status", CASE_STATUSES), name="status"),
        CheckConstraint(_in("priority", PRIORITIES), name="priority"),
        CheckConstraint(_in("bucket", BUCKETS), name="bucket"),
        CheckConstraint(_in("opening_source", ("EVENT", "SNAPSHOT", "MANUAL", "REOPEN")), name="opening_source"),
        CheckConstraint(_in("policy_source", ("LOCAL", "POLICY_SERVICE", "LEGACY_FALLBACK")), name="policy_source"),
        CheckConstraint("dpd >= 0 AND overdue_amount >= 0 AND reopen_count >= 0", name="nonneg"),
        CheckConstraint("(status = 'CLOSED') = (closed_at IS NOT NULL)", name="closed_consistent"),
        CheckConstraint("closed_at IS NULL OR closure_reason IS NOT NULL", name="closure_reason_required"),
        # At most ONE active (non-closed) case per account, enforced by the database itself.
        Index("uq_collection_cases_one_active_per_account", "account_id", unique=True, postgresql_where=text("status <> 'CLOSED'")),
        Index("ix_collection_cases_status", "status"),
        Index("ix_collection_cases_account", "account_id", "opened_at"),
        Index("ix_collection_cases_assignee", "assigned_user_id", "status"),
        Index("ix_collection_cases_team", "assigned_team_id", "status"),
        Index("ix_collection_cases_branch", "branch_id"),
        Index("ix_collection_cases_portfolio", "portfolio_id"),
        Index("ix_collection_cases_bucket", "bucket", "status"),
        Index("ix_collection_cases_priority", "priority", "status"),
        Index("ix_collection_cases_followup", "next_followup_at", postgresql_where=text("status <> 'CLOSED'")),
        Index("ix_collection_cases_opened", "opened_at"),
    )


class CaseAssignment(Base):
    __tablename__ = "case_assignments"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.collection_cases.case_id", ondelete="RESTRICT"))
    assignment_type: Mapped[str] = mapped_column(String(12))
    assigned_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    assigned_team_id: Mapped[str | None] = mapped_column(String(64))
    previous_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    previous_team_id: Mapped[str | None] = mapped_column(String(64))
    assigned_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # null = system
    reason: Mapped[str | None] = mapped_column(String(500))
    request_id: Mapped[str | None] = mapped_column(String(64))
    assigned_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    __table_args__ = (
        CheckConstraint(_in("assignment_type", ("AUTO_ROUTE", "INITIAL", "MANUAL", "REASSIGN", "UNASSIGN", "ESCALATION")), name="type"),
        Index("ix_case_assignments_case", "case_id", "assigned_at"),
    )


class CaseStatusHistory(Base):
    __tablename__ = "case_status_history"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.collection_cases.case_id", ondelete="RESTRICT"))
    from_status: Mapped[str | None] = mapped_column(String(16))
    to_status: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str | None] = mapped_column(String(500))
    actor_type: Mapped[str] = mapped_column(String(8))
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    source_event_id: Mapped[str | None] = mapped_column(String(80))
    request_id: Mapped[str | None] = mapped_column(String(64))
    occurred_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    __table_args__ = (
        CheckConstraint(_in("to_status", CASE_STATUSES), name="to_status"),
        CheckConstraint("from_status IS NULL OR " + _in("from_status", CASE_STATUSES), name="from_status"),
        Index("ix_case_status_history_case", "case_id", "occurred_at"),
    )


class CollectionInteraction(Base):
    __tablename__ = "collection_interactions"

    interaction_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.collection_cases.case_id", ondelete="RESTRICT"))
    agent_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    channel: Mapped[str] = mapped_column(String(16))
    outcome: Mapped[str] = mapped_column(String(24))
    notes: Mapped[str | None] = mapped_column(Text)
    contacted_at: Mapped[datetime] = mapped_column(TS)
    follow_up_action: Mapped[str | None] = mapped_column(String(200))
    next_follow_up_at: Mapped[datetime | None] = mapped_column(TS)
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    __table_args__ = (
        CheckConstraint(_in("channel", ("CALL_OUTBOUND", "CALL_INBOUND", "SMS", "EMAIL", "FIELD_VISIT", "BRANCH_VISIT", "LETTER", "OTHER")),
                        name="channel"),
        CheckConstraint(_in("outcome", ("CUSTOMER_CONTACTED", "NO_ANSWER", "WRONG_NUMBER", "CALLBACK_REQUESTED", "PROMISE_OBTAINED",
                                        "AMOUNT_DISPUTED", "HARDSHIP_REPORTED", "ESCALATION_REQUESTED", "REFUSED_TO_PAY", "LEFT_MESSAGE")),
                        name="outcome"),
        Index("ix_collection_interactions_case", "case_id", "contacted_at"),
    )


class PromiseToPay(Base):
    __tablename__ = "promises_to_pay"

    ptp_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.collection_cases.case_id", ondelete="RESTRICT"))
    promised_amount: Mapped[Decimal] = mapped_column(MONEY)
    promise_date: Mapped[date] = mapped_column(Date)
    created_business_date: Mapped[date] = mapped_column(Date)  # business date of creation (never the wall clock of a replay)
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE")
    notes: Mapped[str | None] = mapped_column(String(500))
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    fulfilled_amount: Mapped[Decimal] = mapped_column(MONEY, default=Decimal("0.00"))
    fulfillment_date: Mapped[date | None] = mapped_column(Date)
    demo_received_amount: Mapped[Decimal] = mapped_column(MONEY, default=Decimal("0.00"), server_default="0")
    demo_received_on: Mapped[date | None] = mapped_column(Date)
    evaluated_at: Mapped[datetime | None] = mapped_column(TS)
    evaluated_as_of: Mapped[date | None] = mapped_column(Date)
    status_reason: Mapped[str | None] = mapped_column(String(80))
    payment_refs: Mapped[list[Any]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    updated_at: Mapped[datetime] = mapped_column(TS, server_default=func.now(), onupdate=func.now())
    __table_args__ = (
        CheckConstraint("promised_amount > 0", name="amount_pos"),
        CheckConstraint("fulfilled_amount >= 0", name="fulfilled_nonneg"),
        CheckConstraint(_in("status", ("ACTIVE", "KEPT", "PARTIALLY_KEPT", "BROKEN", "CANCELLED")), name="status"),
        CheckConstraint("promise_date >= created_business_date", name="date_not_before_creation"),
        Index("ix_promises_to_pay_case", "case_id", "created_at"),
        Index("ix_promises_to_pay_due", "promise_date", postgresql_where=text("status = 'ACTIVE'")),
    )


class CaseTask(Base):
    __tablename__ = "case_tasks"

    task_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.collection_cases.case_id", ondelete="RESTRICT"))
    task_type: Mapped[str] = mapped_column(String(20), default="FOLLOW_UP")
    title: Mapped[str] = mapped_column(String(200))
    notes: Mapped[str | None] = mapped_column(String(1000))
    assigned_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    due_at: Mapped[datetime] = mapped_column(TS)
    status: Mapped[str] = mapped_column(String(12), default="PENDING")
    completed_at: Mapped[datetime | None] = mapped_column(TS)
    outcome: Mapped[str | None] = mapped_column(String(500))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(TS, server_default=func.now(), onupdate=func.now())
    __table_args__ = (
        CheckConstraint(_in("status", ("PENDING", "COMPLETED", "CANCELLED")), name="status"),
        CheckConstraint(_in("task_type", ("CALL_BACK", "FOLLOW_UP", "FIELD_VISIT", "VERIFY_PAYMENT", "DOCUMENT_REQUEST", "OTHER")), name="type"),
        CheckConstraint("(status = 'COMPLETED') = (completed_at IS NOT NULL)", name="completed_consistent"),
        Index("ix_case_tasks_case", "case_id", "due_at"),
        Index("ix_case_tasks_pending_due", "due_at", postgresql_where=text("status = 'PENDING'")),
        Index("ix_case_tasks_assignee", "assigned_user_id", "status"),
    )


class Escalation(Base):
    __tablename__ = "escalations"

    escalation_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.collection_cases.case_id", ondelete="RESTRICT"))
    destination_type: Mapped[str] = mapped_column(String(24))
    from_team_id: Mapped[str | None] = mapped_column(String(64))
    to_team_id: Mapped[str | None] = mapped_column(String(64))
    to_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    reason: Mapped[str] = mapped_column(Text)
    escalated_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    previous_status: Mapped[str] = mapped_column(String(16))
    resulting_status: Mapped[str] = mapped_column(String(16))
    escalated_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    __table_args__ = (
        CheckConstraint(_in("destination_type", ("COLLECTION_SUPERVISOR", "COLLECTION_MANAGER", "RECOVERY_LEGAL", "OTHER")), name="destination"),
        Index("ix_escalations_case", "case_id", "escalated_at"),
    )


class CaseAuditLog(Base):
    """Append-only (UPDATE/DELETE blocked by trigger; the runtime role has only SELECT, INSERT)."""

    __tablename__ = "case_audit_logs"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    occurred_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    case_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # not an FK: denials may reference unknown ids
    actor_type: Mapped[str] = mapped_column(String(8))
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    actor_ref: Mapped[str | None] = mapped_column(String(255))
    action: Mapped[str] = mapped_column(String(60))
    outcome: Mapped[str] = mapped_column(String(10))
    before: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    after: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    request_id: Mapped[str | None] = mapped_column(String(64))
    source_event_id: Mapped[str | None] = mapped_column(String(80))
    __table_args__ = (
        CheckConstraint(_in("actor_type", ("USER", "SYSTEM", "SERVICE")), name="actor_type"),
        CheckConstraint(_in("outcome", ("SUCCESS", "DENIED", "FAILURE")), name="outcome"),
        Index("ix_case_audit_logs_case", "case_id", "occurred_at"),
        Index("ix_case_audit_logs_action", "action"),
        Index("ix_case_audit_logs_actor", "actor_id"),
    )


class ProcessedEvent(Base):
    __tablename__ = "processed_events"

    event_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    event_type: Mapped[str] = mapped_column(String(40))
    account_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    account_sequence: Mapped[int | None] = mapped_column(Integer)
    occurred_at: Mapped[datetime | None] = mapped_column(TS)
    outcome: Mapped[str] = mapped_column(String(16))
    attempts: Mapped[int] = mapped_column(Integer, default=1)
    error: Mapped[str | None] = mapped_column(String(500))
    case_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    first_seen_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    processed_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    duplicate_deliveries: Mapped[int] = mapped_column(Integer, default=0)
    __table_args__ = (
        CheckConstraint(_in("outcome", ("APPLIED", "NO_ACTION", "SKIPPED_STALE", "FAILED")), name="outcome"),
        Index("ix_processed_events_failed", "attempts", postgresql_where=text("outcome = 'FAILED'")),
        Index("ix_processed_events_account", "account_id", "account_sequence"),
    )


class AccountEventState(Base):
    """Per-account high-water mark of the upstream event sequence (guards against out-of-order overwrites)."""

    __tablename__ = "account_event_state"

    account_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    last_sequence: Mapped[int] = mapped_column(Integer)
    last_event_id: Mapped[str] = mapped_column(String(80))
    updated_at: Mapped[datetime] = mapped_column(TS, server_default=func.now(), onupdate=func.now())


class EventConsumerState(Base):
    """Checkpoint of the polling consumer: (delivered_at, delivery_id) of the last delivery handled."""

    __tablename__ = "event_consumer_state"

    consumer: Mapped[str] = mapped_column(String(80), primary_key=True)
    cursor_delivered_at: Mapped[datetime | None] = mapped_column(TS)
    cursor_delivery_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    updated_at: Mapped[datetime] = mapped_column(TS, server_default=func.now(), onupdate=func.now())
    events_applied: Mapped[int] = mapped_column(BigInteger, default=0)
    events_duplicate: Mapped[int] = mapped_column(BigInteger, default=0)
    events_failed: Mapped[int] = mapped_column(BigInteger, default=0)
    events_stale: Mapped[int] = mapped_column(BigInteger, default=0)
    events_no_action: Mapped[int] = mapped_column(BigInteger, default=0)


class TeamRoutingRule(Base):
    """Maps banking attributes to the IAM team / branch / region used for authorization (first match wins)."""

    __tablename__ = "team_routing_rules"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    priority: Mapped[int] = mapped_column(Integer)
    bank_branch_code: Mapped[str | None] = mapped_column(String(20))
    city: Mapped[str | None] = mapped_column(String(60))
    product_category: Mapped[str | None] = mapped_column(String(20))
    dpd_min: Mapped[int | None] = mapped_column(Integer)
    dpd_max: Mapped[int | None] = mapped_column(Integer)
    team_id: Mapped[str] = mapped_column(String(64))
    branch_id: Mapped[str | None] = mapped_column(String(64))
    region_id: Mapped[str | None] = mapped_column(String(64))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    description: Mapped[str | None] = mapped_column(String(200))
    __table_args__ = (UniqueConstraint("priority", name="uq_team_routing_rules_priority"),)
