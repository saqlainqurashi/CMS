"""Promise-to-Pay outcome evaluation (pure).

A promise is judged only from authoritative POSTED payments that are still standing (not reversed) at the business
`as_of` date. A payment counts when
  * its effective date is within [promise created date, promise date + grace days]            (matching window)
  * it was posted (posted date) on or before `as_of`                                           (late-posted payments appear
                                                                                               only once posted)
  * it has not been reversed by a reversal posted on or before `as_of`.
Pending / failed attempts never count.

Outcome
  fulfilled >= promised - tolerance                       -> KEPT
  deadline passed and 0 < fulfilled < promised - tolerance -> PARTIALLY_KEPT
  deadline passed and fulfilled == 0                       -> BROKEN
  otherwise                                                -> ACTIVE (progress recorded)
The deadline is `promise_date + grace_days`; "passed" means as_of is strictly after it (business timezone dates).
Re-evaluating after a reversal can move KEPT back to ACTIVE/BROKEN: outcomes always follow the latest authoritative state.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from app.domain.enums import PtpStatus

ZERO = Decimal("0.00")


@dataclass(frozen=True)
class PaymentFact:
    transaction_id: str
    amount: Decimal
    status: str  # PENDING | POSTED | FAILED  (as at the evaluation date)
    effective_date: date | None
    posted_date: date | None
    reversed: bool = False  # a reversal was posted on/before as_of


@dataclass(frozen=True)
class PtpEvaluation:
    status: PtpStatus
    fulfilled_amount: Decimal
    fulfillment_date: date | None
    reason: str | None
    payment_refs: list[str] = field(default_factory=list)


def tolerance(promised: Decimal, *, amount: Decimal, pct: Decimal) -> Decimal:
    return max(amount, (promised * pct / Decimal(100)).quantize(Decimal("0.01")))


def evaluate_ptp(*, promised_amount: Decimal, promise_date: date, created_date: date, payments: list[PaymentFact],
                 as_of: date, grace_days: int = 0, tolerance_amount: Decimal = Decimal("1.00"),
                 tolerance_pct: Decimal = Decimal("0")) -> PtpEvaluation:
    from datetime import timedelta

    deadline = promise_date + timedelta(days=grace_days)
    qualifying = [
        p for p in payments
        if p.status == "POSTED" and not p.reversed and p.effective_date is not None and p.posted_date is not None
        and created_date <= p.effective_date <= deadline and p.posted_date <= as_of
    ]
    qualifying.sort(key=lambda p: (p.effective_date, p.transaction_id))
    fulfilled = sum((p.amount for p in qualifying), ZERO)
    refs = [p.transaction_id for p in qualifying]
    tol = tolerance(promised_amount, amount=tolerance_amount, pct=tolerance_pct)
    last = qualifying[-1].effective_date if qualifying else None
    if fulfilled >= promised_amount - tol:
        # the fulfilment date is when the cumulative total first reached the promise
        running, when = ZERO, last
        for p in qualifying:
            running += p.amount
            if running >= promised_amount - tol:
                when = p.effective_date
                break
        return PtpEvaluation(PtpStatus.KEPT, fulfilled, when, None, refs)
    if as_of > deadline:
        if fulfilled > ZERO:
            return PtpEvaluation(PtpStatus.PARTIALLY_KEPT, fulfilled, last, "PARTIAL_PAYMENT_AFTER_DEADLINE", refs)
        return PtpEvaluation(PtpStatus.BROKEN, ZERO, None, "NO_QUALIFYING_PAYMENT_BY_DEADLINE", refs)
    return PtpEvaluation(PtpStatus.ACTIVE, fulfilled, last if fulfilled > ZERO else None, None, refs)
