import uuid
from datetime import datetime
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

Channel = Literal["SMS", "EMAIL"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TemplateInput(Input):
    code: str = Field(pattern=r"^[A-Z][A-Z0-9_]{2,79}$")
    name: str = Field(min_length=1, max_length=160)
    channel: Channel
    purpose: str = Field(min_length=1, max_length=80)
    language: str = Field(default="en", max_length=10)
    subject: str = Field(default="", max_length=300)
    body: str = Field(min_length=1, max_length=5000)
    html_body: str = Field(default="", max_length=10000)
    allowed_variables: list[str] = Field(default=[], max_length=20)


class RevisionInput(Input):
    subject: str = Field(default="", max_length=300)
    body: str = Field(min_length=1, max_length=5000)
    html_body: str = Field(default="", max_length=10000)
    allowed_variables: list[str] = Field(default=[], max_length=20)


class Compose(Input):
    case_id: uuid.UUID
    template_id: uuid.UUID
    template_version: int = Field(ge=1)
    channel: Channel
    idempotency_key: str = Field(min_length=8, max_length=128)
    # Intended notification is shared across cases for the same customer/channel/purpose.
    notification_ref: str = Field(min_length=1, max_length=128)
    scheduled_at: AwareDatetime | None = None
    ptp_id: uuid.UUID | None = None


class PreferenceInput(Input):
    case_id: uuid.UUID
    channel: Channel
    address: str = Field(min_length=5, max_length=254)
    consent: bool = False
    verified: bool = False
    suppressed: bool = True
    restriction: str | None = Field(default=None, max_length=100)
    source: str = Field(min_length=1, max_length=100)


class Trigger(Input):
    schema_version: Literal[1]
    event_id: str = Field(min_length=1, max_length=128)
    event_type: Literal[
        "CASE_OPENED",
        "FOLLOWUP_DUE",
        "PTP_CREATED",
        "PTP_DUE_SOON",
        "PTP_BROKEN",
        "CASE_ESCALATED",
        "CASE_CLOSED",
        "ACCOUNT_DELINQUENT",
        "DELINQUENCY_BUCKET_CHANGED",
        "DELINQUENCY_CURED",
    ]
    occurred_at: AwareDatetime
    request: Compose
    approved_by_user_id: uuid.UUID


class Replay(Input):
    source: str = Field(max_length=100)
    event_id: str = Field(max_length=128)


class Callback(Input):
    event_id: str = Field(min_length=1, max_length=128)
    type: Literal["status", "inbound"]
    provider_id: str | None = Field(default=None, max_length=100)
    status: Literal["SENT", "DELIVERED", "FAILED"] | None = None
    channel: Channel | None = None
    sender: str | None = Field(default=None, max_length=254)
    content: str | None = Field(default=None, max_length=5000)


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    case_id: uuid.UUID
    customer_ref: str
    channel: str
    template_code: str
    status: str
    scheduled_at: datetime
    created_at: datetime
    submitted_at: datetime | None
    delivered_at: datetime | None
    failure_code: str | None
    attempt_count: int
    simulated: bool
    policy_version: str
    provider_id: str | None


class CallReferenceInput(Input):
    interaction_id: uuid.UUID
