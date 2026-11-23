"""Closure / cure rules (pure). The bank's delinquency state is authoritative; this module never recomputes DPD."""
from __future__ import annotations

from dataclasses import dataclass

from app.domain.enums import ClosureReason


@dataclass(frozen=True)
class ClosureFacts:
    """Authoritative facts about the account at the business as-of date (from the banking adapter)."""

    is_collection_eligible: bool
    bucket: str
    account_status: str  # ACTIVE | CLOSED
    is_restructured: bool


class ClosureNotPermitted(Exception):
    pass


def is_cured(f: ClosureFacts) -> bool:
    """Arrears cleared: the bank reports the account CURRENT / no longer collection-eligible.
    This is NOT the same as settling the whole loan: outstanding principal may remain."""
    return f.bucket == "CURRENT" and not f.is_collection_eligible


def closure_reason_for(f: ClosureFacts) -> ClosureReason | None:
    """The reason an automatic closure would use, or None when the case must stay open."""
    if f.account_status == "CLOSED":
        return ClosureReason.ACCOUNT_CLOSED
    if is_cured(f):
        return ClosureReason.CURED
    return None


def validate_closure(reason: ClosureReason, f: ClosureFacts) -> None:
    if reason is ClosureReason.CURED and not is_cured(f):
        raise ClosureNotPermitted("The bank still reports overdue obligations; the case cannot be closed as CURED")
    if reason is ClosureReason.NO_LONGER_ELIGIBLE and f.is_collection_eligible:
        raise ClosureNotPermitted("The account is still collection-eligible")
    if reason is ClosureReason.ACCOUNT_CLOSED and f.account_status != "CLOSED":
        raise ClosureNotPermitted("The account is not closed upstream")
    if reason is ClosureReason.RESTRUCTURED and not (f.is_restructured and not f.is_collection_eligible):
        raise ClosureNotPermitted("The account is not restructured with the arrears cleared")
