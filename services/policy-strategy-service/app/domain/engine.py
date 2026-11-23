"""Deterministic strategy resolution over an immutable rule set.

Resolution order for rules that MATCH (documented in README "Rule precedence"):
    1. higher `priority` wins;  2. then higher `specificity` (more narrowly targeted facts);  3. then rule_code (stable tie-break only
    when the tied rules recommend the SAME outcome).
Equally ranked matching rules that disagree => AMBIGUOUS (manual review), never an arbitrary pick.
A rule that could not be evaluated for lack of a supplied fact and that would rank at or above the best match => INSUFFICIENT_FACTS
(manual review): the engine does not silently fall through to a lower-ranked or permissive answer.
No match: the version's explicit `fallback` outcome, else NO_MATCH (manual review).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from app.domain.enums import Action, DecisionStatus
from app.domain.rules import CompiledRule, RuleEvaluation, evaluate_rules


@dataclass
class Resolution:
    status: DecisionStatus
    outcome: dict[str, Any]
    matched_rule: str | None
    reason_codes: list[str]
    explanation: str
    evaluations: list[RuleEvaluation] = field(default_factory=list)
    missing_fields: list[str] = field(default_factory=list)
    used_fallback: bool = False


def _key(e: RuleEvaluation) -> tuple[int, int]:
    return (e.priority, e.specificity)


def _same(a: dict, b: dict) -> bool:
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def _manual(status: DecisionStatus, code: str, text: str, evals, missing=None) -> Resolution:
    return Resolution(status, {"recommended_action": Action.MANUAL_REVIEW.value, "manual_review": True}, None, [code], text, evals,
                      sorted(missing or []))


def resolve(rules: list[CompiledRule], facts: dict[str, Any], business_date: date, fallback: dict | None = None) -> Resolution:
    evals = evaluate_rules(rules, facts, business_date)
    by_code = {r.rule_code: r for r in rules}
    matched = [e for e in evals if e.result == "MATCHED"]
    unknown = [e for e in evals if e.result == "UNKNOWN"]

    if matched:
        best = matched[0]  # evaluate_rules returns rules sorted by (-priority, -specificity, code)
        blocking = [u for u in unknown if _key(u) >= _key(best)]
        if blocking:
            miss = {m for u in blocking for m in u.missing_fields}
            return _manual(DecisionStatus.INSUFFICIENT_FACTS, "INSUFFICIENT_FACTS",
                           f"Rule(s) {', '.join(u.rule_code for u in blocking)} could change the outcome but need: {', '.join(sorted(miss))}",
                           evals, miss)
        tied = [e for e in matched if _key(e) == _key(best)]
        if len(tied) > 1 and not all(_same(by_code[t.rule_code].outcome, by_code[best.rule_code].outcome) for t in tied):
            return _manual(DecisionStatus.AMBIGUOUS, "AMBIGUOUS_RULES",
                           f"Rules {', '.join(t.rule_code for t in tied)} match with equal precedence but recommend different outcomes", evals)
        outcome = dict(by_code[best.rule_code].outcome)
        status = DecisionStatus.MANUAL_REVIEW if outcome.get("manual_review") else DecisionStatus.DECIDED
        codes = list(outcome.get("reason_codes") or []) or [f"RULE_{best.rule_code}"]
        text = outcome.get("explanation") or f"Rule {best.rule_code} ({best.name}) matched with priority {best.priority}"
        return Resolution(status, outcome, best.rule_code, codes, text, evals)

    if unknown:
        miss = {m for u in unknown for m in u.missing_fields}
        return _manual(DecisionStatus.INSUFFICIENT_FACTS, "INSUFFICIENT_FACTS",
                       f"No rule matched and rule(s) {', '.join(u.rule_code for u in unknown)} need: {', '.join(sorted(miss))}", evals, miss)

    if fallback:
        status = DecisionStatus.MANUAL_REVIEW if fallback.get("manual_review") else DecisionStatus.DECIDED
        return Resolution(status, dict(fallback), None, list(fallback.get("reason_codes") or ["POLICY_FALLBACK"]),
                          fallback.get("explanation") or "No rule matched; the policy's explicit fallback applies", evals, used_fallback=True)
    return _manual(DecisionStatus.NO_MATCH, "NO_MATCHING_RULE", "No rule matched and the policy declares no fallback", evals)
