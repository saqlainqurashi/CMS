"""Faithful implementation of seed.simulation.financial_rules.compute_dpd/bucket_for.

Money and allocation totals are supplied by the banking adapter. No payment posting or FIFO reallocation occurs here.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

BUCKETS = ("CURRENT", "DPD_1_30", "DPD_31_60", "DPD_61_90", "DPD_90_PLUS")
ZERO = Decimal("0.00")


def bucket_for(dpd: int, grace_days: int = 0) -> str:
    if dpd <= grace_days:
        return "CURRENT"
    return "DPD_1_30" if dpd <= 30 else "DPD_31_60" if dpd <= 60 else "DPD_61_90" if dpd <= 90 else "DPD_90_PLUS"


@dataclass(frozen=True)
class Obligation:
    obligation_id: str
    effective_due_date: date
    due: Decimal
    paid: Decimal = ZERO
    active: bool = True

    def __post_init__(self):
        if not isinstance(self.due, Decimal) or not isinstance(self.paid, Decimal):
            raise TypeError("Money must be Decimal")
        if self.due < ZERO or self.paid < ZERO or self.paid > self.due:
            raise ValueError("Allocation totals do not reconcile with obligation")


def calculate(
    obligations: list[Obligation],
    on: date,
    *,
    tolerance: Decimal = Decimal("1.00"),
    grace_days: int = 0,
    min_dpd: int = 1,
    min_overdue: Decimal = Decimal("500.00"),
) -> dict:
    overdue = sorted(
        (o for o in obligations if o.active and o.effective_due_date < on and o.due - o.paid > tolerance),
        key=lambda o: (o.effective_due_date, o.obligation_id),
    )
    oldest = overdue[0].effective_due_date if overdue else None
    dpd = (on - oldest).days if oldest else 0
    amount = sum((o.due - o.paid for o in overdue), ZERO)
    bucket = bucket_for(dpd, grace_days)
    return dict(
        dpd=dpd,
        bucket=bucket,
        overdue_amount=amount,
        overdue_obligation_count=len(overdue),
        oldest_unpaid_due_date=oldest,
        is_collection_eligible=(bucket != "CURRENT" and dpd >= min_dpd and amount >= min_overdue),
    )
