from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.domain.enums import BUCKETS, Action, ContactOutcome, DecisionStatus, PolicyCategory, Priority, PtpStatus

Token = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_.\-]{1,64}$")]
Ref = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_.:\-]{1,64}$")]


class Facts(BaseModel):
    """Facts supplied by AUTHORITATIVE sources. Anything omitted is UNKNOWN: it is never defaulted, guessed or fabricated."""

    model_config = ConfigDict(extra="forbid")
    dpd: int | None = Field(None, ge=0, le=36500)
    delinquency_bucket: str | None = None
    overdue_amount: Decimal | None = Field(None, ge=0, max_digits=18, decimal_places=2)
    outstanding_balance: Decimal | None = Field(None, ge=0, max_digits=18, decimal_places=2)
    product_category: Token | None = None
    product_code: Token | None = None
    account_status: Token | None = None
    is_collection_eligible: bool | None = None
    risk_class: Token | None = None
    contact_attempts: int | None = Field(None, ge=0, le=1000)
    failed_contact_attempts: int | None = Field(None, ge=0, le=1000)
    last_contact_outcome: ContactOutcome | None = None
    has_active_ptp: bool | None = None
    latest_ptp_status: PtpStatus | None = None
    broken_ptp_count: int | None = Field(None, ge=0, le=1000)
    days_to_ptp_due: int | None = Field(None, ge=-3650, le=3650)
    hardship_indicator: bool | None = None
    escalation_status: Token | None = None
    case_priority: Priority | None = None
    days_since_closure: int | None = Field(None, ge=0, le=36500)
    region_id: Token | None = None
    branch_id: Token | None = None
    portfolio_id: Token | None = None

    def supplied(self) -> dict[str, Any]:
        d = self.model_dump(mode="python", exclude_none=True)
        for k, v in list(d.items()):
            if hasattr(v, "value"):
                d[k] = v.value
        if d.get("delinquency_bucket") and d["delinquency_bucket"] not in BUCKETS:
            raise ValueError("delinquency_bucket is not a known bucket")
        return d


class EvaluateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: PolicyCategory = PolicyCategory.STRATEGY_SELECTION
    facts: Facts
    business_date: date | None = Field(None, description="Defaults to the current business date")
    case_ref: Ref | None = None
    account_ref: Ref | None = None
    evaluation_key: Ref | None = Field(None, description="Idempotency key: a retry with the same key returns the stored decision")
    enforcement: str = Field("ADVISORY", pattern="^(ADVISORY|MANDATORY)$")
    include_trace: bool = False


class BundleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    categories: list[PolicyCategory] = Field(min_length=1, max_length=len(PolicyCategory))
    facts: Facts
    business_date: date | None = None
    case_ref: Ref | None = None
    account_ref: Ref | None = None
    evaluation_key: Ref | None = None
    enforcement: str = Field("ADVISORY", pattern="^(ADVISORY|MANDATORY)$")


class Window(BaseModel):
    min_days: int | None = None
    max_days: int | None = None


class DecisionOut(BaseModel):
    decision_id: uuid.UUID
    category: PolicyCategory
    status: DecisionStatus
    advisory: bool
    enforcement: str
    case_ref: str | None
    account_ref: str | None
    policy_id: uuid.UUID | None
    policy_code: str | None
    policy_version: int | None
    version_id: uuid.UUID | None
    matched_rule: str | None
    eligible: bool | None = None
    strategy_code: str | None = None
    strategy_name: str | None = None
    recommended_action: Action | None = None
    recommended_priority: Priority | None = None
    follow_up_window: Window | None = None
    escalation: dict[str, Any] | None = None
    allowed_actions: list[str] = []
    restricted_actions: list[str] = []
    parameters: dict[str, Any] = {}
    reason_codes: list[str]
    explanation: str
    missing_fields: list[str] = []
    effective_business_date: date
    evaluated_at: datetime
    input_snapshot: dict[str, Any]
    trace: list[dict[str, Any]] | None = None


class BundleOut(BaseModel):
    business_date: date
    decisions: dict[str, DecisionOut]
