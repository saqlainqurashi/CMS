from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.schemas.contracts import Evaluation, Snapshot

INCOMING_TYPES = (
    "PAYMENT_POSTED",
    "PAYMENT_REVERSED",
    "ACCOUNT_RESTRUCTURED",
    "REPAYMENT_SCHEDULE_CHANGED",
    "INSTALLMENT_DUE",
    "CARD_STATEMENT_GENERATED",
    "ACCOUNT_DELINQUENT",
    "DELINQUENCY_BUCKET_CHANGED",
    "DELINQUENCY_CURED",
    "RISK_PROFILE_UPDATED",
    "ACCOUNT_CLOSED",
    "ACCOUNT_CREATED",
)


class BankingAdapter(Protocol):
    def snapshot(self, account_id: UUID, evaluation: Evaluation) -> Snapshot: ...
    def accounts(self, evaluation: Evaluation, after: UUID | None, limit: int) -> list[UUID]: ...
    def events(self, evaluation: Evaluation, cursor: tuple[datetime, UUID], limit: int) -> list[dict]: ...
    def event(self, event_id: str) -> dict: ...
    def ping(self) -> None: ...
