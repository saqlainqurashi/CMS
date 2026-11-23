"""Only communication-owned tables; upstream IDs have no cross-schema foreign keys."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

SCHEMA = "communication"


def now():
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class Template(Base):
    __tablename__ = "message_templates"
    __table_args__ = {"schema": SCHEMA}
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(80), unique=True)
    name: Mapped[str] = mapped_column(String(160))
    channel: Mapped[str] = mapped_column(String(10))
    purpose: Mapped[str] = mapped_column(String(80))
    language: Mapped[str] = mapped_column(String(10), default="en")
    current_version: Mapped[int] = mapped_column(default=1)


class Version(Base):
    __tablename__ = "template_versions"
    __table_args__ = (UniqueConstraint("template_id", "version"), {"schema": SCHEMA})
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    template_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.message_templates.id"))
    version: Mapped[int]
    subject: Mapped[str] = mapped_column(String(300), default="")
    body: Mapped[str] = mapped_column(Text)
    html_body: Mapped[str] = mapped_column(Text, default="")
    allowed_variables: Mapped[list] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(24), default="DRAFT")
    created_by: Mapped[str] = mapped_column(String(100))
    approved_by: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Preference(Base):
    __tablename__ = "communication_preferences"
    __table_args__ = (UniqueConstraint("customer_ref", "channel"), {"schema": SCHEMA})
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    customer_ref: Mapped[str] = mapped_column(String(100), index=True)
    channel: Mapped[str] = mapped_column(String(10))
    revision: Mapped[int] = mapped_column(default=1)
    address_ciphertext: Mapped[str] = mapped_column(Text)
    consent: Mapped[bool] = mapped_column(Boolean, default=False)
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    suppressed: Mapped[bool] = mapped_column(Boolean, default=True)
    restriction: Mapped[str | None] = mapped_column(String(100))
    source: Mapped[str] = mapped_column(String(100))
    updated_by: Mapped[str] = mapped_column(String(100))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Message(Base):
    __tablename__ = "communication_requests"
    __table_args__ = (
        UniqueConstraint("idempotency_key"),
        UniqueConstraint("notification_key"),
        CheckConstraint("channel IN ('SMS','EMAIL','CALL')"),
        CheckConstraint(
            "status IN ('QUEUED','SCHEDULED','DISPATCHING','ACCEPTED','SENT','DELIVERED','FAILED','RETRY_SCHEDULED',"
            "'CANCELLED','SUPPRESSED','EXPIRED')"
        ),
        Index("ix_dispatch_due", "status", "scheduled_at"),
        {"schema": SCHEMA},
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    case_id: Mapped[uuid.UUID] = mapped_column(index=True)
    account_ref: Mapped[str] = mapped_column(String(100))
    customer_ref: Mapped[str] = mapped_column(String(100), index=True)
    channel: Mapped[str] = mapped_column(String(10))
    template_version_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(f"{SCHEMA}.template_versions.id"))
    template_code: Mapped[str] = mapped_column(String(80))
    recipient_ref: Mapped[uuid.UUID | None]
    rendered_ciphertext: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(80))
    requested_by: Mapped[uuid.UUID]
    correlation_id: Mapped[str] = mapped_column(String(64))
    policy_version: Mapped[str] = mapped_column(String(80))
    idempotency_key: Mapped[str] = mapped_column(String(128))
    notification_key: Mapped[str] = mapped_column(String(64))
    fingerprint: Mapped[str] = mapped_column(String(64))
    context: Mapped[dict] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(24), index=True)
    simulated: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempt_count: Mapped[int] = mapped_column(default=0)
    provider_id: Mapped[str | None] = mapped_column(String(100), unique=True)
    failure_code: Mapped[str | None] = mapped_column(String(80))


class Attempt(Base):
    __tablename__ = "message_dispatch_attempts"
    __table_args__ = (UniqueConstraint("message_id", "number"), {"schema": SCHEMA})
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    message_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.communication_requests.id"), index=True)
    number: Mapped[int]
    outcome: Mapped[str] = mapped_column(String(40))
    reason: Mapped[str | None] = mapped_column(String(80))
    latency_ms: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class History(Base):
    __tablename__ = "message_status_history"
    __table_args__ = {"schema": SCHEMA}
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    message_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.communication_requests.id"), index=True)
    from_status: Mapped[str | None] = mapped_column(String(24))
    to_status: Mapped[str] = mapped_column(String(24))
    reason: Mapped[str | None] = mapped_column(String(80))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Audit(Base):
    __tablename__ = "communication_audit_logs"
    __table_args__ = {"schema": SCHEMA}
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    actor: Mapped[str] = mapped_column(String(100))
    source: Mapped[str] = mapped_column(String(40))
    resource: Mapped[str] = mapped_column(String(100), index=True)
    action: Mapped[str] = mapped_column(String(80))
    outcome: Mapped[str] = mapped_column(String(80), default="SUCCESS")
    correlation_id: Mapped[str] = mapped_column(String(64))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Outbox(Base):
    __tablename__ = "event_outbox"
    __table_args__ = {"schema": SCHEMA}
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    message_id: Mapped[uuid.UUID] = mapped_column(index=True)
    payload: Mapped[dict] = mapped_column(JSONB)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)


class Event(Base):
    __tablename__ = "processed_events"
    __table_args__ = (UniqueConstraint("source", "event_id"), {"schema": SCHEMA})
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    source: Mapped[str] = mapped_column(String(100))
    event_id: Mapped[str] = mapped_column(String(128))
    payload: Mapped[dict] = mapped_column(JSONB)
    outcome: Mapped[str] = mapped_column(String(40))
    message_id: Mapped[uuid.UUID | None]
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Webhook(Base):
    __tablename__ = "provider_webhook_events"
    __table_args__ = (UniqueConstraint("provider", "event_id"), {"schema": SCHEMA})
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    provider: Mapped[str] = mapped_column(String(40))
    event_id: Mapped[str] = mapped_column(String(128))
    provider_id: Mapped[str | None] = mapped_column(String(100))
    outcome: Mapped[str] = mapped_column(String(40))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Inbound(Base):
    __tablename__ = "inbound_messages"
    __table_args__ = {"schema": SCHEMA}
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    webhook_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.provider_webhook_events.id"), unique=True)
    channel: Mapped[str] = mapped_column(String(10))
    content_ciphertext: Mapped[str] = mapped_column(Text)
    customer_ref: Mapped[str | None] = mapped_column(String(100))
    message_id: Mapped[uuid.UUID | None]
    outcome: Mapped[str] = mapped_column(String(40))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class OutboxAck(Base):
    __tablename__ = "outbox_acknowledgements"
    __table_args__ = {"schema": SCHEMA}
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.event_outbox.id"), primary_key=True)
    consumer: Mapped[str] = mapped_column(String(100), primary_key=True)
    acknowledged_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class CallReference(Base):
    """A reference to a Collections-owned interaction; never a second contact log or telephony adapter."""

    __tablename__ = "call_activity_references"
    __table_args__ = (UniqueConstraint("interaction_id"), {"schema": SCHEMA})
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    case_id: Mapped[uuid.UUID] = mapped_column(index=True)
    interaction_id: Mapped[uuid.UUID]
    direction: Mapped[str] = mapped_column(String(20))
    recorded_by: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
