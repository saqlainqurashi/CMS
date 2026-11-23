"""Scenario tests over the SYNTHETIC fixture: one policy, the days-past-due ladder."""
from datetime import date

import pytest

from app import fixtures as fx
from app.domain import conflicts
from app.domain.engine import resolve
from app.domain.enums import DecisionStatus
from app.domain.rules import compile_rules, normalise_facts

BD = date(2026, 11, 6)


def _rules():
    _, category, _, fallback, rules = fx.POLICIES[0]
    return compile_rules(rules, category), fallback


def decide(facts):
    rules, fb = _rules()
    return resolve(rules, normalise_facts(facts), BD, fb)


def test_there_is_exactly_one_policy_and_it_is_conflict_free():
    assert [p[0] for p in fx.POLICIES] == [fx.POLICY_CODE]
    rules, _ = _rules()
    assert conflicts.analyse(rules)["errors"] == []
    assert {s[0] for s in fx.STRATEGIES} >= {r.outcome["strategy_code"] for r in rules}


@pytest.mark.parametrize("dpd,strategy,action,priority", [
    (-3, "SYN_PRE_DUE_REMINDER", "SEND_REMINDER", "LOW"),
    (0, "SYN_DUE_MONITOR", "SCHEDULE_FOLLOW_UP", "LOW"),
    (1, "SYN_EARLY_CONTACT", "SEND_REMINDER", "LOW"),
    (7, "SYN_EARLY_CONTACT", "SEND_REMINDER", "LOW"),
    (8, "SYN_OFFICER_ALLOCATION", "AGENT_CALL", "MEDIUM"),
    (30, "SYN_OFFICER_ALLOCATION", "AGENT_CALL", "MEDIUM"),
    (31, "SYN_ESCALATED_FOLLOW_UP", "ESCALATE", "HIGH"),
    (60, "SYN_ESCALATED_FOLLOW_UP", "ESCALATE", "HIGH"),
    (61, "SYN_SENIOR_RECOVERY", "SUPERVISOR_REVIEW", "HIGH"),
    (90, "SYN_SENIOR_RECOVERY", "SUPERVISOR_REVIEW", "HIGH"),
    (91, "SYN_CLASSIFICATION_SAM", "ESCALATE", "CRITICAL"),
    (400, "SYN_CLASSIFICATION_SAM", "ESCALATE", "CRITICAL"),
])
def test_each_dpd_stage_gets_its_action(dpd, strategy, action, priority):
    r = decide({"dpd": dpd})
    assert r.status is DecisionStatus.DECIDED
    assert (r.outcome["strategy_code"], r.outcome["recommended_action"], r.outcome["recommended_priority"]) == (strategy, action, priority)


def test_no_dpd_is_not_guessed():
    assert decide({}).status is DecisionStatus.INSUFFICIENT_FACTS
