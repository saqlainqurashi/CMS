"""Team routing and escalation target resolution (pure)."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from app.domain.enums import EscalationDestination


@dataclass(frozen=True)
class RouteRule:
    priority: int
    team_id: str
    branch_id: str | None = None
    region_id: str | None = None
    bank_branch_code: str | None = None
    city: str | None = None
    product_category: str | None = None
    dpd_min: int | None = None
    dpd_max: int | None = None


@dataclass(frozen=True)
class RouteTarget:
    team_id: str
    branch_id: str | None
    region_id: str | None


def match_route(rules: Iterable[RouteRule], *, bank_branch_code: str | None, city: str | None, product_category: str,
                dpd: int) -> RouteTarget | None:
    """First rule (lowest priority number) whose non-null conditions all match."""
    for r in sorted(rules, key=lambda x: x.priority):
        if r.bank_branch_code and r.bank_branch_code != bank_branch_code:
            continue
        if r.city and (city is None or r.city.lower() != city.lower()):
            continue
        if r.product_category and r.product_category != product_category:
            continue
        if r.dpd_min is not None and dpd < r.dpd_min:
            continue
        if r.dpd_max is not None and dpd > r.dpd_max:
            continue
        return RouteTarget(r.team_id, r.branch_id, r.region_id)
    return None


@dataclass(frozen=True)
class EscalationTarget:
    team_id: str | None
    user_id: str | None
    requires_user: bool


def resolve_escalation_target(destination: EscalationDestination, *, case_team_id: str | None, requested_team_id: str | None,
                              requested_user_id: str | None) -> EscalationTarget:
    """Supervisor / manager escalations stay inside the case's team (their IAM scopes are team scopes). Recovery/legal
    escalations must name the receiving officer (verified against IAM); OTHER requires an explicit team or user."""
    if destination in (EscalationDestination.COLLECTION_SUPERVISOR, EscalationDestination.COLLECTION_MANAGER):
        return EscalationTarget(case_team_id, requested_user_id, False)
    if destination is EscalationDestination.RECOVERY_LEGAL:
        return EscalationTarget(requested_team_id or case_team_id, requested_user_id, True)
    return EscalationTarget(requested_team_id or case_team_id, requested_user_id, False)
