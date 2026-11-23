from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

Bucket = Literal["CURRENT", "DPD_1_30", "DPD_31_60", "DPD_61_90", "DPD_90_PLUS"]
EventType = Literal["ACCOUNT_DELINQUENT", "DELINQUENCY_BUCKET_CHANGED", "DELINQUENCY_CURED", "DELINQUENCY_UPDATED"]


class Evaluation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    business_date: date
    posting_cutoff: AwareDatetime | None = None

    @model_validator(mode="after")
    def valid_cutoff(self):
        if self.posting_cutoff and self.posting_cutoff.astimezone(ZoneInfo("Asia/Karachi")).date() != self.business_date:
            raise ValueError("posting_cutoff must fall on business_date in Asia/Karachi")
        return self

    @property
    def cutoff(self) -> datetime:
        return self.posting_cutoff or (
            datetime.combine(self.business_date + timedelta(days=1), time.min, ZoneInfo("Asia/Karachi")) - timedelta(microseconds=1)
        )


class IngestRequest(Evaluation):
    limit: int = Field(200, ge=1, le=1000)


class BatchRequest(Evaluation):
    after: UUID | None = None
    limit: int = Field(200, ge=1, le=1000)


class ReplayRequest(Evaluation):
    event_ids: list[str] = Field(min_length=1, max_length=1000)


class Snapshot(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)
    account_id: UUID
    customer_id: UUID
    customer_ref: str
    product: str
    branch: str
    risk_band: str | None
    currency: str = "PKR"
    resource: dict[str, str]
    dpd: int = Field(ge=0)
    bucket: Bucket
    overdue_amount: Decimal = Field(ge=0, max_digits=16, decimal_places=2)
    overdue_obligation_count: int = Field(ge=0)
    oldest_unpaid_due_date: date | None
    delinquency_start_date: date | None = None
    effective_date: date
    source_system: str
    policy_version: str
    is_collection_eligible: bool
    upstream_overdue_amount: Decimal | None = None
    overdue_difference: Decimal | None = None

    @model_validator(mode="after")
    def validate_financial_state(self):
        if self.bucket != "CURRENT" and (self.dpd == 0 or self.overdue_amount == 0):
            raise ValueError("Delinquent state requires positive DPD and overdue amount")
        if self.oldest_unpaid_due_date and self.oldest_unpaid_due_date >= self.effective_date:
            raise ValueError("Oldest overdue due date must precede effective date")
        if self.is_collection_eligible and self.bucket == "CURRENT":
            raise ValueError("Current accounts cannot be eligible")
        return self


class DelinquencyEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal[1] = 1
    event_id: UUID
    event_type: EventType
    account_id: UUID
    source_context: str
    source_system: Literal["DELINQUENCY_SERVICE"] = "DELINQUENCY_SERVICE"
    account_sequence: int = Field(ge=1)
    effective_at: AwareDatetime
    recorded_at: AwareDatetime
    correlation_id: str
    previous_dpd: int = Field(ge=0)
    previous_bucket: Bucket
    current: Snapshot

    @field_validator("correlation_id")
    @classmethod
    def correlation_length(cls, value):
        if len(value) > 100:
            raise ValueError("Correlation id too long")
        return value
