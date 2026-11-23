"""Banking-data adapter contract.

Collections never owns balances, payments or DPD. Everything financial is read through this boundary, so the synthetic
PostgreSQL source (data_seed) can later be replaced by a real core-banking API or a Delinquency Service without touching the
case logic. Implementations MUST be read-only.

`as_of` is always an explicit business date: the adapter returns the state of the world as known at the end of that business
day, never "now".
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Protocol

# Event types that can change a case's financial / eligibility picture.
RELEVANT_EVENT_TYPES = (
    "ACCOUNT_DELINQUENT", "DELINQUENCY_BUCKET_CHANGED", "DELINQUENCY_CURED", "PAYMENT_POSTED", "PAYMENT_REVERSED",
    "ACCOUNT_CLOSED", "ACCOUNT_RESTRUCTURED",
)


@dataclass(frozen=True)
class AccountSnapshot:
    account_id: uuid.UUID
    account_number: str
    run_id: str | None
    customer_id: uuid.UUID
    customer_ref: str
    customer_name: str
    city: str | None
    product_code: str
    product_category: str
    bank_branch_code: str | None
    currency: str
    account_status: str  # ACTIVE | CLOSED  (as at as_of)
    is_restructured: bool
    # authoritative delinquency state (latest snapshot on/before as_of)
    dpd: int
    bucket: str
    overdue_amount: Decimal
    is_collection_eligible: bool
    policy_version: str | None
    delinquency_snapshot_date: date | None
    oldest_unpaid_due_date: date | None
    delinquency_start_date: date | None
    # latest balance snapshot on/before as_of (may be older than as_of; the date is returned so it is never presented as fresher)
    outstanding_balance: Decimal | None
    balance_as_of: date | None


@dataclass(frozen=True)
class PaymentRecord:
    transaction_id: str
    amount: Decimal
    channel: str
    status: str  # PENDING | POSTED | FAILED as at as_of (a payment posted after as_of is still PENDING)
    initiated_at: datetime
    posted_at: datetime | None
    effective_date: date | None
    payment_context: str
    posted_date: date | None = None  # business-timezone date of posted_at
    reversed: bool = False  # a reversal was posted on or before as_of
    reversal_posted_at: datetime | None = None


@dataclass(frozen=True)
class BankEvent:
    event_id: str
    event_type: str
    account_id: uuid.UUID
    account_number: str
    occurred_at: datetime
    recorded_at: datetime
    account_sequence: int
    payload: dict[str, Any]
    delivery_id: uuid.UUID
    delivered_at: datetime
    source_system: str = ""
    is_duplicate_delivery: bool = False


@dataclass(frozen=True)
class EventCursor:
    delivered_at: datetime | None = None
    delivery_id: uuid.UUID | None = None


@dataclass
class EventBatch:
    events: list[BankEvent] = field(default_factory=list)


class BankingDataAdapter(Protocol):
    def ping(self) -> bool: ...

    def latest_as_of_date(self) -> date | None:
        """The most recent business date the (synthetic) source covers; None when unknown."""

    def get_account_snapshot(self, account_id: uuid.UUID, as_of: date) -> AccountSnapshot | None: ...

    def list_eligible_accounts(self, as_of: date, *, after: uuid.UUID | None = None, limit: int = 500) -> list[AccountSnapshot]:
        """Accounts whose latest delinquency snapshot on/before as_of is collection-eligible (keyset pagination by account id)."""

    def list_payments(self, account_id: uuid.UUID, as_of: date) -> list[PaymentRecord]: ...

    def get_event(self, event_id: str) -> BankEvent | None:
        """One event by id (first delivery), used to retry failed processing."""

    def fetch_events(self, cursor: EventCursor, as_of: date, limit: int) -> list[BankEvent]:
        """Deliveries after `cursor` in delivery order, only those delivered on/before the end of `as_of`."""
