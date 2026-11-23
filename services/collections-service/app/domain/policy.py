"""Collection policy inputs (configurable development assumptions) and the rules that use them."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from app.domain.enums import Priority

PORTFOLIO_BY_CATEGORY = {"PERSONAL_LOAN": "PF-PERSONAL-LOAN", "CREDIT_CARD": "PF-CARDS", "ASSET_FINANCING": "PF-SCOOTY"}


@dataclass(frozen=True)
class CollectionPolicy:
    version: str
    min_dpd: int = 1
    min_overdue: Decimal = Decimal("500.00")
    priority_critical_dpd: int = 91
    priority_high_dpd: int = 61
    priority_medium_dpd: int = 31
    priority_critical_overdue: Decimal = Decimal("500000.00")
    ptp_grace_days: int = 0
    ptp_tolerance_amount: Decimal = Decimal("1.00")
    ptp_tolerance_pct: Decimal = Decimal("0")
    ptp_max_horizon_days: int = 60
    reopen_window_days: int = 30
    auto_close_on_cure: bool = True

    @classmethod
    def from_settings(cls, s) -> CollectionPolicy:
        return cls(version=s.policy_version, min_dpd=s.collection_min_dpd, min_overdue=s.collection_min_overdue,
                   priority_critical_dpd=s.priority_critical_dpd, priority_high_dpd=s.priority_high_dpd,
                   priority_medium_dpd=s.priority_medium_dpd, priority_critical_overdue=s.priority_critical_overdue,
                   ptp_grace_days=s.ptp_grace_days, ptp_tolerance_amount=s.ptp_tolerance_amount,
                   ptp_tolerance_pct=s.ptp_tolerance_pct, ptp_max_horizon_days=s.ptp_max_horizon_days,
                   reopen_window_days=s.reopen_window_days, auto_close_on_cure=s.auto_close_on_cure)

    def is_eligible(self, *, dpd: int, overdue: Decimal, bucket: str) -> bool:
        """Local re-check of an upstream eligibility claim (the upstream flag is authoritative, this guards bad input)."""
        return dpd >= self.min_dpd and bucket != "CURRENT" and overdue >= self.min_overdue

    def priority(self, *, dpd: int, overdue: Decimal) -> Priority:
        if dpd >= self.priority_critical_dpd or overdue >= self.priority_critical_overdue:
            return Priority.CRITICAL
        if dpd >= self.priority_high_dpd:
            return Priority.HIGH
        if dpd >= self.priority_medium_dpd:
            return Priority.MEDIUM
        return Priority.LOW


def portfolio_for(category: str) -> str | None:
    return PORTFOLIO_BY_CATEGORY.get(category)
