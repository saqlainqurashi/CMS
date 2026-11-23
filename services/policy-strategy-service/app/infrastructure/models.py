"""SQLAlchemy models for the dedicated PostgreSQL schema `policy_strategy`. No foreign keys leave the schema: user ids are IAM user ids
(opaque UUIDs), case/account references are opaque strings supplied by callers."""
from __future__ import annotations

import uuid
from datetime import date, datetime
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
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

SCHEMA = "policy_strategy"
NAMING = {"ix": "ix_%(column_0_label)s", "uq": "uq_%(table_name)s_%(column_0_name)s", "ck": "ck_%(table_name)s_%(constraint_name)s",
          "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s", "pk": "pk_%(table_name)s"}


class Base(DeclarativeBase):
    metadata = MetaData(schema=SCHEMA, naming_convention=NAMING)


def _id() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


def _ts() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class Policy(Base):
    """Stable identity of a policy (code + category). Content lives in immutable-once-submitted versions."""

    __tablename__ = "policies"
    id: Mapped[uuid.UUID] = _id()
    policy_code: Mapped[str] = mapped_column(String(64), unique=True)
    category: Mapped[str] = mapped_column(String(40))
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = _ts()
    versions: Mapped[list[PolicyVersion]] = relationship(back_populates="policy", order_by="PolicyVersion.version_no")
    __table_args__ = (Index("ix_policies_category", "category"),)


class PolicyVersion(Base):
    __tablename__ = "policy_versions"
    id: Mapped[uuid.UUID] = _id()
    policy_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.policies.id"))
    version_no: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(Text)
    scope: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))  # applicability: product_categories, region_ids ...
    fallback: Mapped[dict[str, Any] | None] = mapped_column(JSONB)  # explicit outcome when no rule matches
    rules_schema_version: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(12), default="DRAFT")
    effective_from: Mapped[date] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date)
    content_hash: Mapped[str | None] = mapped_column(String(64))  # sha256 sealed at submission; re-verified at approve/activate/evaluate
    synthetic: Mapped[bool] = mapped_column(Boolean, default=False)  # development fixture: can never be activated in production
    derived_from_version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    last_modified_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    submitted_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rejected_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    rejected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    activated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approval_comments: Mapped[str | None] = mapped_column(Text)
    row_version: Mapped[int] = mapped_column(Integer, default=1)  # optimistic concurrency token
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    policy: Mapped[Policy] = relationship(back_populates="versions")
    rules: Mapped[list[PolicyRule]] = relationship(back_populates="version", order_by="PolicyRule.position", cascade="all, delete-orphan")
    __table_args__ = (
        UniqueConstraint("policy_id", "version_no", name="uq_policy_versions_policy_version"),
        CheckConstraint("status IN ('DRAFT','SUBMITTED','APPROVED','REJECTED','ACTIVE','RETIRED')", name="status"),
        CheckConstraint("effective_to IS NULL OR effective_to >= effective_from", name="effective_window"),
        CheckConstraint("status = 'DRAFT' OR content_hash IS NOT NULL", name="sealed_has_hash"),
        # at most one editable draft per policy; at most one ACTIVE version per (policy, effective_from)
        Index("uq_policy_versions_one_draft", "policy_id", unique=True, postgresql_where=text("status = 'DRAFT'")),
        Index("uq_policy_versions_active_start", "policy_id", "effective_from", unique=True, postgresql_where=text("status = 'ACTIVE'")),
        Index("ix_policy_versions_status", "status", "effective_from"),
    )


class PolicyRule(Base):
    __tablename__ = "policy_rules"
    id: Mapped[uuid.UUID] = _id()
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.policy_versions.id", ondelete="CASCADE"))
    rule_code: Mapped[str] = mapped_column(String(64))
    position: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(Text)
    priority: Mapped[int] = mapped_column(Integer)
    specificity: Mapped[int] = mapped_column(Integer)
    condition: Mapped[dict[str, Any]] = mapped_column(JSONB)
    outcome: Mapped[dict[str, Any]] = mapped_column(JSONB)
    effective_from: Mapped[date | None] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    version: Mapped[PolicyVersion] = relationship(back_populates="rules")
    __table_args__ = (
        UniqueConstraint("version_id", "rule_code", name="uq_policy_rules_version_code"),
        CheckConstraint("effective_to IS NULL OR effective_from IS NULL OR effective_to >= effective_from", name="effective_window"),
        CheckConstraint("priority >= 0", name="priority"),
    )


class PolicyApprovalRequest(Base):
    __tablename__ = "policy_approval_requests"
    id: Mapped[uuid.UUID] = _id()
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.policy_versions.id"))
    status: Mapped[str] = mapped_column(String(10), default="PENDING")
    submitted_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    submitted_at: Mapped[datetime] = _ts()
    submission_comment: Mapped[str | None] = mapped_column(Text)
    validation_report: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    decided_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_comment: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (
        CheckConstraint("status IN ('PENDING','APPROVED','REJECTED')", name="status"),
        CheckConstraint("decided_by IS NULL OR decided_by <> submitted_by", name="maker_checker"),  # DB-level backstop
        Index("uq_policy_approval_requests_pending", "version_id", unique=True, postgresql_where=text("status = 'PENDING'")),
    )


class PolicyApprovalHistory(Base):
    """Append-only lifecycle ledger: SUBMITTED / APPROVED / REJECTED / ACTIVATED / ROLLED_BACK / RETIRED / DRAFT_CREATED."""

    __tablename__ = "policy_approval_history"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    policy_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    event: Mapped[str] = mapped_column(String(20))
    from_status: Mapped[str | None] = mapped_column(String(12))
    to_status: Mapped[str] = mapped_column(String(12))
    actor_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    comment: Mapped[str | None] = mapped_column(Text)
    content_hash: Mapped[str | None] = mapped_column(String(64))
    request_id: Mapped[str | None] = mapped_column(String(64))
    occurred_at: Mapped[datetime] = _ts()
    __table_args__ = (Index("ix_policy_approval_history_policy", "policy_id", "occurred_at"),
                      Index("ix_policy_approval_history_version", "version_id", "occurred_at"))


class PolicyActivation(Base):
    """Append-only record of every activation (kind ACTIVATE or ROLLBACK)."""

    __tablename__ = "policy_activations"
    id: Mapped[uuid.UUID] = _id()
    policy_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    kind: Mapped[str] = mapped_column(String(10))
    effective_from: Mapped[date] = mapped_column(Date)
    replaced_version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    activated_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    activated_at: Mapped[datetime] = _ts()
    business_date: Mapped[date] = mapped_column(Date)
    request_id: Mapped[str | None] = mapped_column(String(64))
    __table_args__ = (CheckConstraint("kind IN ('ACTIVATE','ROLLBACK')", name="kind"), Index("ix_policy_activations_policy", "policy_id", "activated_at"))


class StrategyDefinition(Base):
    """Catalogue of strategy codes that rules may recommend (vocabulary, not thresholds)."""

    __tablename__ = "strategy_definitions"
    id: Mapped[uuid.UUID] = _id()
    code: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = _ts()


class StrategyDecision(Base):
    """Append-only evaluation record: which policy version produced which decision from which (minimised) input."""

    __tablename__ = "strategy_decisions"
    id: Mapped[uuid.UUID] = _id()
    category: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20))
    policy_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    policy_code: Mapped[str | None] = mapped_column(String(64))
    version_no: Mapped[int | None] = mapped_column(Integer)
    matched_rule: Mapped[str | None] = mapped_column(String(64))
    case_ref: Mapped[str | None] = mapped_column(String(64))
    account_ref: Mapped[str | None] = mapped_column(String(64))
    enforcement: Mapped[str] = mapped_column(String(10), default="ADVISORY")
    business_date: Mapped[date] = mapped_column(Date)
    input_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
    outcome: Mapped[dict[str, Any]] = mapped_column(JSONB)
    reason_codes: Mapped[list[str]] = mapped_column(JSONB)
    explanation: Mapped[str] = mapped_column(Text)
    trace: Mapped[list[Any]] = mapped_column(JSONB)
    caller_ref: Mapped[str] = mapped_column(String(255))
    caller_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    evaluation_key: Mapped[str | None] = mapped_column(String(80))
    request_id: Mapped[str | None] = mapped_column(String(64))
    evaluated_at: Mapped[datetime] = _ts()
    __table_args__ = (
        CheckConstraint("enforcement IN ('ADVISORY','MANDATORY')", name="enforcement"),
        Index("uq_strategy_decisions_key", "caller_ref", "evaluation_key", unique=True, postgresql_where=text("evaluation_key IS NOT NULL")),
        Index("ix_strategy_decisions_case", "case_ref", "evaluated_at"),
        Index("ix_strategy_decisions_version", "version_id", "evaluated_at"),
    )


class SimulationRun(Base):
    __tablename__ = "simulation_runs"
    id: Mapped[uuid.UUID] = _id()
    requested_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    kind: Mapped[str] = mapped_column(String(12))
    category: Mapped[str] = mapped_column(String(40))
    version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    compare_version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    business_date: Mapped[date] = mapped_column(Date)
    case_count: Mapped[int] = mapped_column(Integer)
    cases: Mapped[list[Any]] = mapped_column(JSONB)  # synthetic inputs
    report: Mapped[dict[str, Any]] = mapped_column(JSONB)
    request_id: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = _ts()
    __table_args__ = (CheckConstraint("kind IN ('SINGLE','BATCH','COMPARE')", name="kind"), Index("ix_simulation_runs_requested", "requested_by", "created_at"))


class PolicyAuditLog(Base):
    __tablename__ = "policy_audit_logs"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    occurred_at: Mapped[datetime] = _ts()
    policy_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    actor_type: Mapped[str] = mapped_column(String(8))
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    actor_ref: Mapped[str | None] = mapped_column(String(255))
    action: Mapped[str] = mapped_column(String(60))
    outcome: Mapped[str] = mapped_column(String(10))
    before: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    after: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    request_id: Mapped[str | None] = mapped_column(String(64))
    __table_args__ = (
        CheckConstraint("actor_type IN ('USER','SERVICE','SYSTEM')", name="actor_type"),
        CheckConstraint("outcome IN ('SUCCESS','DENIED','FAILURE')", name="outcome"),
        Index("ix_policy_audit_logs_policy", "policy_id", "occurred_at"),
        Index("ix_policy_audit_logs_action", "action"),
    )


APPEND_ONLY = ("policy_audit_logs", "policy_approval_history", "policy_activations", "strategy_decisions", "simulation_runs")
