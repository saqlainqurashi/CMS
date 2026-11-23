"""Event contract v1 (account events) and the normaliser from a committed banking_events row.

The envelope deliberately carries NO personal data: only ids, types, sequence, timestamps and business facts that the downstream services
re-read authoritatively anyway. Delinquency-derived transition events keep their own owner-defined contract (not redefined here).
"""
from __future__ import annotations

import uuid
from datetime import date
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

ACCOUNT_EVENT_TYPES = ("ACCOUNT_CREATED", "INSTALLMENT_DUE", "PAYMENT_POSTED", "PAYMENT_REVERSED", "REPAYMENT_SCHEDULE_CHANGED",
                       "ACCOUNT_RESTRUCTURED", "ACCOUNT_CLOSED", "CARD_STATEMENT_GENERATED")
# Delinquency transitions are derived state owned by the Delinquency Service. The upstream bank must not publish them.
FORBIDDEN_UPSTREAM = ("ACCOUNT_DELINQUENT", "DELINQUENCY_BUCKET_CHANGED", "DELINQUENCY_CURED", "DELINQUENCY_UPDATED")


class AccountEventV1(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal[1] = 1
    event_id: str = Field(min_length=8, max_length=80)
    event_type: Literal[ACCOUNT_EVENT_TYPES]  # type: ignore[valid-type]
    source_system: str = Field(min_length=1, max_length=30)
    account_id: uuid.UUID
    account_sequence: int = Field(ge=1)
    occurred_at: AwareDatetime
    recorded_at: AwareDatetime
    business_date: date
    correlation_id: str = Field(min_length=8, max_length=100)
    payload: dict[str, Any]


class InvalidEvent(ValueError):
    pass


def normalise(row: dict[str, Any]) -> AccountEventV1:
    """banking_events row -> contract envelope. Raises InvalidEvent (-> dead-letter) for anything that must not be published."""
    if row["event_type"] in FORBIDDEN_UPSTREAM:
        raise InvalidEvent(f"{row['event_type']} is Delinquency-owned and cannot originate upstream")
    payload = dict(row["payload"] or {})
    business_date = payload.pop("business_date", None)
    if not business_date:
        raise InvalidEvent("event has no business_date")
    try:
        return AccountEventV1(
            event_id=row["event_id"], event_type=row["event_type"], source_system=row["source_system"], account_id=row["account_id"],
            account_sequence=row["account_sequence"], occurred_at=row["occurred_at"], recorded_at=row["recorded_at"],
            business_date=business_date, correlation_id=row["event_id"], payload=payload)
    except Exception as exc:
        raise InvalidEvent(str(exc)[:250]) from None


def encode(event: AccountEventV1) -> bytes:
    return event.model_dump_json().encode()
