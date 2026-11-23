from datetime import date
from decimal import Decimal

import pytest

from app.domain.rules import FIELDS, RuleValidationError, compile_rule, compile_rules, evaluate_rules, normalise_facts, validate_condition

BD = date(2026, 11, 6)


def rule(code="R_ONE", cond=None, outcome=None, **kw):
    return {"rule_code": code, "name": code, "condition": cond or {"field": "dpd", "op": "gte", "value": 1},
            "outcome": outcome or {"recommended_priority": "LOW"}, **kw}


def ev(r, facts):
    return evaluate_rules([compile_rule(r)], normalise_facts(facts), BD)[0]


@pytest.mark.parametrize("op,value,dpd,expected", [
    ("eq", 10, 10, "MATCHED"), ("eq", 10, 11, "NOT_MATCHED"), ("ne", 10, 11, "MATCHED"), ("gt", 10, 11, "MATCHED"), ("gt", 10, 10, "NOT_MATCHED"),
    ("gte", 10, 10, "MATCHED"), ("lt", 10, 9, "MATCHED"), ("lt", 10, 10, "NOT_MATCHED"), ("lte", 10, 10, "MATCHED"),
    ("in", [1, 2, 3], 2, "MATCHED"), ("not_in", [1, 2, 3], 2, "NOT_MATCHED"), ("between", [10, 20], 10, "MATCHED"),
    ("between", [10, 20], 20, "MATCHED"), ("between", [10, 20], 21, "NOT_MATCHED")])
def test_operators(op, value, dpd, expected):
    assert ev(rule(cond={"field": "dpd", "op": op, "value": value}), {"dpd": dpd}).result == expected


def test_all_any_and_three_valued_logic():
    both = {"all": [{"field": "dpd", "op": "gte", "value": 30}, {"field": "hardship_indicator", "op": "eq", "value": True}]}
    assert ev(rule(cond=both), {"dpd": 10}).result == "NOT_MATCHED"           # a definite False beats an unknown
    assert ev(rule(cond=both), {"dpd": 40}).result == "UNKNOWN"               # unknown fact is never guessed
    assert ev(rule(cond=both), {"dpd": 40, "hardship_indicator": True}).result == "MATCHED"
    either = {"any": [{"field": "dpd", "op": "gte", "value": 30}, {"field": "hardship_indicator", "op": "eq", "value": True}]}
    assert ev(rule(cond=either), {"dpd": 40}).result == "MATCHED"             # a definite True beats an unknown
    assert ev(rule(cond=either), {"dpd": 3}).result == "UNKNOWN"


def test_money_uses_decimal_not_float():
    r = rule(cond={"field": "overdue_amount", "op": "gte", "value": "0.30"})
    assert ev(r, {"overdue_amount": Decimal("0.1") + Decimal("0.2")}).result == "MATCHED"  # float 0.1+0.2 would be 0.30000000000000004
    assert ev(r, {"overdue_amount": Decimal("0.29")}).result == "NOT_MATCHED"
    c = compile_rule(rule(cond={"field": "overdue_amount", "op": "gte", "value": 500000.50}))
    assert c.condition["value"] == "500000.5"                                 # stored as a string, never a float


@pytest.mark.parametrize("bad", [
    {"field": "__import__('os')", "op": "eq", "value": 1},
    {"field": "dpd", "op": "eval", "value": 1},
    {"field": "dpd", "op": "eq", "value": "1; DROP TABLE policies"},
    {"field": "dpd", "op": "eq", "value": True},
    {"field": "dpd", "op": "eq", "value": 1.5},
    {"field": "hardship_indicator", "op": "gt", "value": True},
    {"field": "product_category", "op": "gt", "value": "A"},
    {"field": "dpd", "op": "between", "value": [5, 1]},
    {"field": "dpd", "op": "in", "value": []},
    {"field": "delinquency_bucket", "op": "eq", "value": "NOT_A_BUCKET"},
    {"all": []}, {"all": [{"field": "dpd", "op": "eq", "value": 1}], "any": []},
    {"field": "dpd", "op": "eq", "value": 1, "extra": "x"}, "dpd > 1", ["dpd"], None])
def test_malicious_or_malformed_conditions_rejected(bad):
    problems: list[str] = []
    assert validate_condition(bad, problems) is None
    assert problems


def test_depth_and_size_limits():
    node = {"field": "dpd", "op": "eq", "value": 1}
    for _ in range(6):
        node = {"all": [node]}
    problems: list[str] = []
    assert validate_condition(node, problems) is None and any("deeper" in p for p in problems)
    problems = []
    assert validate_condition({"any": [{"field": "dpd", "op": "eq", "value": i} for i in range(60)]}, problems) is None


def test_rule_schema_rejects_unknown_keys_and_expressions():
    for extra in ({"expression": "dpd > 3"}, {"python": "1"}, {"sql": "select 1"}):
        with pytest.raises(RuleValidationError):
            compile_rule(rule(**extra))
    with pytest.raises(RuleValidationError):
        compile_rule(rule(outcome={"parameters": {"os_command": "x"}}))
    with pytest.raises(RuleValidationError):
        compile_rule(rule(outcome={"recommended_action": "WIRE_MONEY"}))
    with pytest.raises(RuleValidationError):
        compile_rule(rule(outcome={"parameters": {"ptp_grace_days": 99}}))


def test_category_requirements_and_duplicates():
    with pytest.raises(RuleValidationError, match="must state 'eligible'"):
        compile_rule(rule(outcome={"recommended_priority": "LOW"}), "ELIGIBILITY")
    with pytest.raises(RuleValidationError, match="duplicate"):
        compile_rules([rule("R_A"), rule("R_A")])
    with pytest.raises(RuleValidationError):
        compile_rule(rule(outcome={"allowed_actions": ["AGENT_CALL"], "restricted_actions": ["AGENT_CALL"]}))


def test_all_problems_reported_together():
    with pytest.raises(RuleValidationError) as e:
        compile_rules([rule("R_A", cond={"field": "nope", "op": "eq", "value": 1}), rule("r_bad")])
    assert len(e.value.problems) >= 2


def test_effective_dates_make_rule_inactive():
    r = rule(effective_from="2026-12-01")
    assert ev(r, {"dpd": 5}).result == "INACTIVE"
    assert ev(rule(effective_to="2026-11-05"), {"dpd": 5}).result == "INACTIVE"
    assert ev(rule(effective_to="2026-11-06"), {"dpd": 5}).result == "MATCHED"


def test_unknown_fact_names_rejected():
    with pytest.raises(ValueError):
        normalise_facts({"credit_score": 700})


def test_field_allowlist_is_closed():
    assert "customer_name" not in FIELDS and "national_id" not in FIELDS  # no PII can be referenced by a rule
