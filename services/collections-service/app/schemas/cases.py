from __future__ import annotations

from collections.abc import Callable

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.domain.enums import (
    CaseStatus,
    Channel,
    ClosureReason,
    ContactOutcome,
    EscalationDestination,
    Priority,
    PtpStatus,
    RecoveryDecision,
    TaskStatus,
    TaskType,
)
from app.infrastructure.models import (
    CaseTask,
    CollectionCase,
)
from app.schemas.common import ORMModel

Text500 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
Text2000 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]
Code = Annotated[str, StringConstraints(pattern=r"^[A-Z0-9][A-Z0-9_-]{1,63}$")]
Money = Annotated[Decimal, Field(gt=0, max_digits=16, decimal_places=2)]


# ------------------------------------------------------------------------------------------------------------ outputs
class AccountRef(BaseModel):
    account_id: uuid.UUID
    account_number: str
    product_code: str
    product_category: str
    bank_branch_code: str | None
    currency: str
    # The loan's product type as the bank defines it, fetched automatically with the case (None if the catalogue is unavailable).
    product_name: str | None = None
    product_family: str | None = None
    business_group: str | None = None


class CustomerRef(BaseModel):
    customer_id: uuid.UUID
    customer_ref: str
    display_name: str


class Financial(BaseModel):
    """Read model synchronised from the authoritative banking / delinquency source. The dates say how fresh it is."""

    outstanding_balance: Decimal | None
    balance_as_of: date | None
    overdue_amount: Decimal
    dpd: int
    bucket: str
    financial_as_of: date
    delinquency_snapshot_date: date | None
    synced_at: datetime


class Ownership(BaseModel):
    assigned_user_id: uuid.UUID | None
    assigned_team_id: str | None
    branch_id: str | None
    region_id: str | None
    portfolio_id: str | None
    assigned_user_name: str | None = None  # filled in on work-queue lists so a supervisor sees WHO is handling a case


class CaseOut(BaseModel):
    case_id: uuid.UUID
    case_number: str
    status: CaseStatus
    priority: Priority
    opening_source: str
    opening_event_id: str | None
    policy_version: str
    opened_at: datetime
    closed_at: datetime | None
    closure_reason: str | None
    reopen_count: int
    account: AccountRef
    customer: CustomerRef
    financial: Financial
    ownership: Ownership
    last_activity_at: datetime | None
    next_followup_at: datetime | None
    cure_detected_at: datetime | None


_product_catalog: Callable[[], dict[str, dict]] = lambda: {}


def set_product_catalog(provider: Callable[[], dict[str, dict]]) -> None:
    """Wired once at start-up to the banking adapter, so every case read carries its product type without a per-case query."""
    global _product_catalog
    _product_catalog = provider


def case_out(c: CollectionCase) -> CaseOut:
    meta = _product_catalog().get(c.product_code, {})
    return CaseOut(
        case_id=c.case_id, case_number=c.case_number, status=CaseStatus(c.status), priority=Priority(c.priority),
        opening_source=c.opening_source, opening_event_id=c.opening_event_id, policy_version=c.policy_version, opened_at=c.opened_at,
        closed_at=c.closed_at, closure_reason=c.closure_reason, reopen_count=c.reopen_count,
        account=AccountRef(account_id=c.account_id, account_number=c.account_number, product_code=c.product_code,
                           product_category=c.product_category, bank_branch_code=c.bank_branch_code, currency=c.currency,
                           product_name=meta.get("name"), product_family=meta.get("family"), business_group=meta.get("business_group")),
        customer=CustomerRef(customer_id=c.customer_id, customer_ref=c.customer_ref, display_name=c.customer_name),
        financial=Financial(outstanding_balance=c.outstanding_balance, balance_as_of=c.balance_as_of, overdue_amount=c.overdue_amount,
                            dpd=c.dpd, bucket=c.bucket, financial_as_of=c.financial_as_of,
                            delinquency_snapshot_date=c.delinquency_snapshot_date, synced_at=c.financial_synced_at),
        ownership=Ownership(assigned_user_id=c.assigned_user_id, assigned_team_id=c.assigned_team_id, branch_id=c.branch_id,
                            region_id=c.region_id, portfolio_id=c.portfolio_id),
        last_activity_at=c.last_activity_at, next_followup_at=c.next_followup_at, cure_detected_at=c.cure_detected_at)


class InteractionOut(ORMModel):
    interaction_id: uuid.UUID
    case_id: uuid.UUID
    agent_user_id: uuid.UUID
    channel: Channel
    outcome: ContactOutcome
    notes: str | None
    contacted_at: datetime
    follow_up_action: str | None
    next_follow_up_at: datetime | None
    created_at: datetime


class PtpOut(ORMModel):
    ptp_id: uuid.UUID
    case_id: uuid.UUID
    promised_amount: Decimal
    promise_date: date
    created_business_date: date
    status: PtpStatus
    notes: str | None
    created_by: uuid.UUID
    created_at: datetime
    fulfilled_amount: Decimal
    demo_received_amount: Decimal = Decimal("0.00")
    fulfillment_date: date | None
    evaluated_at: datetime | None
    evaluated_as_of: date | None
    status_reason: str | None
    payment_refs: list[Any]


class TaskOut(BaseModel):
    task_id: uuid.UUID
    case_id: uuid.UUID
    task_type: TaskType
    title: str
    notes: str | None
    assigned_user_id: uuid.UUID | None
    due_at: datetime
    status: TaskStatus
    is_overdue: bool
    completed_at: datetime | None
    outcome: str | None
    created_by: uuid.UUID | None
    created_at: datetime


def task_out(t: CaseTask, now: datetime) -> TaskOut:
    return TaskOut(task_id=t.task_id, case_id=t.case_id, task_type=TaskType(t.task_type), title=t.title, notes=t.notes,
                   assigned_user_id=t.assigned_user_id, due_at=t.due_at, status=TaskStatus(t.status),
                   is_overdue=t.status == "PENDING" and t.due_at < now, completed_at=t.completed_at, outcome=t.outcome,
                   created_by=t.created_by, created_at=t.created_at)


class EscalationOut(ORMModel):
    escalation_id: uuid.UUID
    case_id: uuid.UUID
    destination_type: EscalationDestination
    from_team_id: str | None
    to_team_id: str | None
    to_user_id: uuid.UUID | None
    reason: str
    escalated_by: uuid.UUID
    previous_status: CaseStatus
    resulting_status: CaseStatus
    escalated_at: datetime


class AssignmentOut(ORMModel):
    id: uuid.UUID
    case_id: uuid.UUID
    assignment_type: str
    assigned_user_id: uuid.UUID | None
    assigned_team_id: str | None
    previous_user_id: uuid.UUID | None
    previous_team_id: str | None
    assigned_by: uuid.UUID | None
    reason: str | None
    assigned_at: datetime


class StatusHistoryOut(ORMModel):
    id: uuid.UUID
    from_status: str | None
    to_status: str
    reason: str | None
    actor_type: str
    actor_id: uuid.UUID | None
    source_event_id: str | None
    occurred_at: datetime


class AuditOut(ORMModel):
    id: int
    occurred_at: datetime
    actor_type: str
    actor_id: uuid.UUID | None
    action: str
    outcome: str
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    details: dict[str, Any]
    request_id: str | None
    source_event_id: str | None


class CaseDetail(CaseOut):
    demo_payments_enabled: bool = False
    interactions: list[InteractionOut]
    ptps: list[PtpOut]
    tasks: list[TaskOut]
    escalations: list[EscalationOut]
    assignments: list[AssignmentOut]


class HistoryOut(BaseModel):
    status_history: list[StatusHistoryOut]
    audit: list[AuditOut]
    audit_total: int


# ------------------------------------------------------------------------------------------------------------- inputs
class CaseCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    account_id: uuid.UUID


class CasePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: CaseStatus | None = Field(None, description="OPEN <-> IN_PROGRESS and ESCALATED -> IN_PROGRESS only; others have their own operation")
    priority: Priority | None = None
    reason: Text500 | None = None

    @model_validator(mode="after")
    def _something(self):
        if self.status is None and self.priority is None:
            raise ValueError("provide status and/or priority")
        return self


class AssignRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    assigned_user_id: uuid.UUID | None = Field(None, description="IAM user id of the assignee (null = unassign / return to the team queue)")
    assigned_team_id: Code | None = Field(None, description="Move the case to another IAM team (needs authority over both teams)")
    reason: Text500 | None = None


class InteractionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    channel: Channel
    outcome: ContactOutcome
    notes: Text2000 | None = None
    contacted_at: datetime | None = None
    follow_up_action: Text500 | None = None
    next_follow_up_at: datetime | None = None


class PtpCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    promised_amount: Money
    promise_date: date
    notes: Text500 | None = None


class PtpPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    promised_amount: Money | None = None
    promise_date: date | None = None
    notes: Text500 | None = None
    cancel_reason: Text500 | None = Field(None, description="Cancels an ACTIVE promise. Outcomes (KEPT/BROKEN...) are never set by users.")

    @model_validator(mode="after")
    def _one_kind(self):
        edits = any(v is not None for v in (self.promised_amount, self.promise_date, self.notes))
        if self.cancel_reason and edits:
            raise ValueError("cancel_reason cannot be combined with edits")
        if not self.cancel_reason and not edits:
            raise ValueError("nothing to update")
        return self


class TaskCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_type: TaskType = TaskType.FOLLOW_UP
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    notes: Text500 | None = None
    due_at: datetime
    assigned_user_id: uuid.UUID | None = None


class TaskPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: TaskStatus | None = None
    outcome: Text500 | None = None
    due_at: datetime | None = None
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)] | None = None
    notes: Text500 | None = None
    assigned_user_id: uuid.UUID | None = None


class EscalateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    destination: EscalationDestination
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=1000)]
    to_team_id: Code | None = None
    to_user_id: uuid.UUID | None = None


class RecoveryReviewRequest(BaseModel):
    """The recovery officer's decision on a referral. Recording it starts no legal or recovery action."""

    model_config = ConfigDict(extra="forbid")
    decision: RecoveryDecision
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=400)]


class CloseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: ClosureReason
    note: Text500 | None = None


class ReopenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]


class AssignableUser(BaseModel):
    user_id: uuid.UUID
    username: str | None
    display_name: str | None
    member_role: str | None
