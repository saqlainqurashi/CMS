from decimal import Decimal as D

import pytest

from app.domain.closure import ClosureFacts, ClosureNotPermitted, closure_reason_for, is_cured, validate_closure
from app.domain.enums import ClosureReason, EscalationDestination, Priority
from app.domain.policy import CollectionPolicy
from app.domain.routing import RouteRule, match_route, resolve_escalation_target

OVERDUE = ClosureFacts(is_collection_eligible=True, bucket="DPD_31_60", account_status="ACTIVE", is_restructured=False)
CURED = ClosureFacts(is_collection_eligible=False, bucket="CURRENT", account_status="ACTIVE", is_restructured=False)


def test_cure_means_arrears_cleared_not_loan_settled():
    assert is_cured(CURED) and not is_cured(OVERDUE)
    assert closure_reason_for(CURED) is ClosureReason.CURED
    assert closure_reason_for(OVERDUE) is None


def test_closed_account_closes_the_case():
    assert closure_reason_for(ClosureFacts(False, "CURRENT", "CLOSED", False)) is ClosureReason.ACCOUNT_CLOSED


def test_cured_closure_is_refused_while_overdue_remains():
    with pytest.raises(ClosureNotPermitted):
        validate_closure(ClosureReason.CURED, OVERDUE)
    validate_closure(ClosureReason.CURED, CURED)


def test_other_closure_reasons_are_verified_upstream_too():
    with pytest.raises(ClosureNotPermitted):
        validate_closure(ClosureReason.ACCOUNT_CLOSED, OVERDUE)
    with pytest.raises(ClosureNotPermitted):
        validate_closure(ClosureReason.RESTRUCTURED, CURED)  # not restructured
    validate_closure(ClosureReason.RESTRUCTURED, ClosureFacts(False, "CURRENT", "ACTIVE", True))
    with pytest.raises(ClosureNotPermitted):
        validate_closure(ClosureReason.NO_LONGER_ELIGIBLE, OVERDUE)


POLICY = CollectionPolicy(version="T")


@pytest.mark.parametrize("dpd,overdue,expected", [(1, "100", Priority.LOW), (31, "100", Priority.MEDIUM), (61, "100", Priority.HIGH),
                                                  (91, "100", Priority.CRITICAL), (5, "600000", Priority.CRITICAL)])
def test_priority_bands_are_configurable_assumptions(dpd, overdue, expected):
    assert POLICY.priority(dpd=dpd, overdue=D(overdue)) is expected


def test_local_eligibility_guard_uses_configurable_thresholds():
    assert POLICY.is_eligible(dpd=1, overdue=D("500.00"), bucket="DPD_1_30")
    assert not POLICY.is_eligible(dpd=1, overdue=D("499.99"), bucket="DPD_1_30")
    assert not POLICY.is_eligible(dpd=0, overdue=D("900"), bucket="CURRENT")
    strict = CollectionPolicy(version="T", min_dpd=5, min_overdue=D("1000"))
    assert not strict.is_eligible(dpd=4, overdue=D("5000"), bucket="DPD_1_30")


RULES = [RouteRule(10, "TEAM-KHI", city="Karachi"), RouteRule(20, "TEAM-CARDS", product_category="CREDIT_CARD"),
         RouteRule(1000, "TEAM-DEFAULT")]


def test_routing_first_matching_rule_wins():
    t = match_route(RULES, bank_branch_code="SYN-001", city="Karachi", product_category="CREDIT_CARD", dpd=10)
    assert t and t.team_id == "TEAM-KHI"
    assert match_route(RULES, bank_branch_code=None, city="Lahore", product_category="CREDIT_CARD", dpd=10).team_id == "TEAM-CARDS"
    assert match_route(RULES, bank_branch_code=None, city="Lahore", product_category="PERSONAL_LOAN", dpd=10).team_id == "TEAM-DEFAULT"
    assert match_route([RouteRule(1, "X", city="Quetta")], bank_branch_code=None, city="Lahore", product_category="X", dpd=1) is None


def test_escalation_target_rules():
    sup = resolve_escalation_target(EscalationDestination.COLLECTION_SUPERVISOR, case_team_id="TEAM-001", requested_team_id="TEAM-002",
                                    requested_user_id=None)
    assert sup.team_id == "TEAM-001" and not sup.requires_user  # supervisors/managers are reached inside the case's team
    legal = resolve_escalation_target(EscalationDestination.RECOVERY_LEGAL, case_team_id="TEAM-001", requested_team_id=None,
                                      requested_user_id=None)
    assert legal.requires_user
