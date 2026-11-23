from datetime import date

from app.domain import conflicts
from app.domain.engine import resolve
from app.domain.enums import DecisionStatus
from app.domain.rules import compile_rule, compile_rules, normalise_facts

BD = date(2026, 11, 6)


def r(code, prio, cond, outcome, **kw):
    return {"rule_code": code, "name": code, "priority": prio, "condition": cond, "outcome": outcome, **kw}


def leaf(f, op, v):
    return {"field": f, "op": op, "value": v}


def run(rules, facts, fallback=None):
    return resolve(compile_rules(rules), normalise_facts(facts), BD, fallback)


def test_priority_then_specificity_then_stable_order():
    rules = [r("R_LOW", 10, leaf("dpd", "gte", 1), {"strategy_code": "A_LOW"}),
             r("R_HIGH", 20, leaf("dpd", "gte", 1), {"strategy_code": "A_HIGH"}),
             r("R_SPECIFIC", 10, {"all": [leaf("dpd", "gte", 1), leaf("product_category", "eq", "CARD")]}, {"strategy_code": "A_SPEC"})]
    assert run(rules, {"dpd": 5, "product_category": "CARD"}).matched_rule == "R_HIGH"          # priority beats specificity
    assert run(rules[:1] + rules[2:], {"dpd": 5, "product_category": "CARD"}).matched_rule == "R_SPECIFIC"  # same priority: more specific wins
    assert run(rules[:1] + rules[2:], {"dpd": 5, "product_category": "LOAN"}).matched_rule == "R_LOW"


def test_equal_precedence_disagreement_is_ambiguous_not_arbitrary():
    rules = [r("R_A", 10, leaf("dpd", "gte", 1), {"strategy_code": "A_ONE"}), r("R_B", 10, leaf("dpd", "gte", 5), {"strategy_code": "A_TWO"})]
    res = run(rules, {"dpd": 9})
    assert res.status is DecisionStatus.AMBIGUOUS and res.outcome["manual_review"] is True
    same = [r("R_A", 10, leaf("dpd", "gte", 1), {"strategy_code": "A_ONE"}), r("R_B", 10, leaf("dpd", "gte", 5), {"strategy_code": "A_ONE"})]
    assert run(same, {"dpd": 9}).status is DecisionStatus.DECIDED                                 # agreeing ties are harmless


def test_missing_fact_for_higher_ranked_rule_blocks_decision():
    rules = [r("R_HARDSHIP", 90, leaf("hardship_indicator", "eq", True), {"strategy_code": "A_HARD"}),
             r("R_DPD", 10, leaf("dpd", "gte", 1), {"strategy_code": "A_DPD"})]
    res = run(rules, {"dpd": 40})
    assert res.status is DecisionStatus.INSUFFICIENT_FACTS and res.missing_fields == ["hardship_indicator"]
    assert run(rules, {"dpd": 40, "hardship_indicator": False}).matched_rule == "R_DPD"
    low_unknown = [r("R_X", 5, leaf("hardship_indicator", "eq", True), {"strategy_code": "A_HARD"}), rules[1]]
    assert run(low_unknown, {"dpd": 40}).matched_rule == "R_DPD"                                  # a LOWER-ranked unknown cannot change the answer


def test_no_match_uses_explicit_fallback_or_manual_review():
    rules = [r("R_DPD", 10, leaf("dpd", "gte", 100), {"strategy_code": "A_DPD"})]
    assert run(rules, {"dpd": 5}).status is DecisionStatus.NO_MATCH
    fb = run(rules, {"dpd": 5}, {"eligible": False, "reason_codes": ["NOT_ELIGIBLE"]})
    assert fb.status is DecisionStatus.DECIDED and fb.used_fallback and fb.reason_codes == ["NOT_ELIGIBLE"]


def test_manual_review_outcome_and_determinism():
    rules = [r("R_RESTRICT", 10, leaf("dpd", "gte", 1), {"manual_review": True, "restricted_actions": ["ESCALATE"], "reason_codes": ["RESTRICTED"]})]
    a, b = run(rules, {"dpd": 3}), run(rules, {"dpd": 3})
    assert a.status is DecisionStatus.MANUAL_REVIEW and a.outcome == b.outcome and [e.as_dict() for e in a.evaluations] == [e.as_dict() for e in b.evaluations]


def test_conflict_detection():
    a = compile_rule(r("R_A", 10, leaf("dpd", "between", [1, 30]), {"strategy_code": "A_ONE"}))
    b = compile_rule(r("R_B", 10, leaf("dpd", "between", [20, 60]), {"strategy_code": "A_TWO"}))
    c = compile_rule(r("R_C", 10, leaf("dpd", "between", [31, 60]), {"strategy_code": "A_TWO"}))
    d = compile_rule(r("R_D", 20, leaf("dpd", "between", [1, 60]), {"strategy_code": "A_THREE"}))
    assert [e["rules"] for e in conflicts.analyse([a, b])["errors"]] == [["R_A", "R_B"]]
    assert conflicts.analyse([a, c])["errors"] == []                  # adjacent integer bands do not overlap
    assert conflicts.analyse([a, b, d])["errors"][0]["rules"] == ["R_A", "R_B"]  # different priority is resolved, not a conflict


def test_conflict_detection_categorical_and_dates():
    a = compile_rule(r("R_A", 10, {"all": [leaf("dpd", "gte", 1), leaf("product_category", "eq", "CARD")]}, {"strategy_code": "A_ONE"}))
    b = compile_rule(r("R_B", 10, {"all": [leaf("dpd", "gte", 5), leaf("product_category", "eq", "LOAN")]}, {"strategy_code": "A_TWO"}))
    assert conflicts.analyse([a, b])["errors"] == []                  # disjoint products
    e = compile_rule(r("R_E", 10, leaf("dpd", "gte", 1), {"strategy_code": "A_ONE"}, effective_to="2026-12-31"))
    f = compile_rule(r("R_F", 10, leaf("dpd", "gte", 1), {"strategy_code": "A_TWO"}, effective_from="2027-01-01"))
    assert conflicts.analyse([e, f])["errors"] == []                  # disjoint effective windows
    g = compile_rule(r("R_G", 10, {"any": [leaf("dpd", "lt", 5), leaf("product_category", "eq", "CARD")]}, {"strategy_code": "A_TWO"}))
    assert conflicts.analyse([e, g])["errors"] and g.specificity == 1


def test_unsatisfiable_rule_is_warned():
    x = compile_rule(r("R_X", 10, {"all": [leaf("dpd", "gt", 50), leaf("dpd", "lt", 10)]}, {"strategy_code": "A_ONE"}))
    assert conflicts.analyse([x])["warnings"][0]["code"] == "UNSATISFIABLE_RULE"
