"""SYNTHETIC development fixtures. These are NOT Allied Bank policies and carry no approved thresholds: they exist so that the
workflow (simulate -> submit -> approve -> activate) and the Collections integration can be exercised locally and in tests.

Loading is refused unless ALLOW_SYNTHETIC_FIXTURES=true and APP_ENV != production. Policies are created as DRAFT (owned by a sentinel
actor), flagged `synthetic`, and the application plus a configuration check refuse to activate them in production. Nothing is auto-activated.
"""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.domain.rules import RULES_SCHEMA_VERSION, compile_rules
from app.infrastructure.models import Policy, PolicyApprovalHistory, PolicyRule, PolicyVersion, StrategyDefinition

SYNTHETIC_ACTOR = uuid.UUID(int=0)
TAG = "SYNTHETIC DEMO - not an approved Allied Bank policy"

STRATEGIES = [
    ("SYN_PRE_DUE_REMINDER", "Payment reminder before the due date"), ("SYN_DUE_MONITOR", "Monitor payment on the due date"),
    ("SYN_EARLY_CONTACT", "Early delinquency: SMS, calls and reminders"), ("SYN_OFFICER_ALLOCATION", "Overdue: collection officer allocation"),
    ("SYN_ESCALATED_FOLLOW_UP", "Persistent overdue: escalated follow-up"), ("SYN_SENIOR_RECOVERY", "Serious delinquency: senior recovery review"),
    ("SYN_CLASSIFICATION_SAM", "Potential classified account: classification and SAM escalation"),
]


def _leaf(f, op, v):
    return {"field": f, "op": op, "value": v}


def _rule(code, name, prio, cond, outcome):
    return {"rule_code": code, "name": name, "priority": prio, "condition": cond, "outcome": outcome}


def _stage(code, name, cond, strategy, action, reason, priority=None, escalate_to=None, follow_up=None):
    out = {"strategy_code": strategy, "recommended_action": action, "reason_codes": [reason]}
    if priority:
        out["recommended_priority"] = priority
    if escalate_to:
        out["escalation"] = {"required": True, "destination": escalate_to}
    if follow_up:
        out["follow_up_min_days"], out["follow_up_max_days"] = follow_up
    return _rule(code, name, 10, cond, out)


# ONE policy: the days-past-due ladder. Stages never overlap, so the rules are conflict-free whatever the facts.
# Scope is empty (every product, region, branch and portfolio); narrow it in the UI when copying this into a real policy.
POLICY_CODE = "SYN_DPD_COLLECTION"
POLICIES = [
    (POLICY_CODE, "STRATEGY_SELECTION", "Synthetic days-past-due collection ladder", None, [
        _stage("SYN_STAGE_BEFORE_DUE", "Before due date: payment reminder", _leaf("dpd", "lt", 0),
               "SYN_PRE_DUE_REMINDER", "SEND_REMINDER", "SYN_BEFORE_DUE", "LOW"),
        _stage("SYN_STAGE_DUE_DATE", "Due date: monitor payment", _leaf("dpd", "eq", 0),
               "SYN_DUE_MONITOR", "SCHEDULE_FOLLOW_UP", "SYN_DUE_DATE", "LOW", follow_up=(1, 1)),
        _stage("SYN_STAGE_1_7", "1-7 DPD: SMS, calls, reminders", _leaf("dpd", "between", [1, 7]),
               "SYN_EARLY_CONTACT", "SEND_REMINDER", "SYN_DPD_1_7", "LOW", follow_up=(1, 2)),
        _stage("SYN_STAGE_8_30", "8-30 DPD: collection officer allocation", _leaf("dpd", "between", [8, 30]),
               "SYN_OFFICER_ALLOCATION", "AGENT_CALL", "SYN_DPD_8_30", "MEDIUM", follow_up=(2, 3)),
        _stage("SYN_STAGE_31_60", "31-60 DPD: escalated follow-up", _leaf("dpd", "between", [31, 60]),
               "SYN_ESCALATED_FOLLOW_UP", "ESCALATE", "SYN_DPD_31_60", "HIGH", "COLLECTION_SUPERVISOR", (1, 2)),
        _stage("SYN_STAGE_61_90", "61-90 DPD: senior recovery review", _leaf("dpd", "between", [61, 90]),
               "SYN_SENIOR_RECOVERY", "SUPERVISOR_REVIEW", "SYN_DPD_61_90", "HIGH", "COLLECTION_MANAGER", (1, 2)),
        _stage("SYN_STAGE_90_PLUS", "90+ DPD: classification and SAM escalation", _leaf("dpd", "gte", 91),
               "SYN_CLASSIFICATION_SAM", "ESCALATE", "SYN_DPD_90_PLUS", "CRITICAL", "RECOVERY_LEGAL", (1, 1)),
    ]),
]


def load(db: Session, settings: Settings) -> dict[str, int]:
    if settings.app_env == "production" or not settings.allow_synthetic_fixtures:
        raise PermissionError("Synthetic fixtures need ALLOW_SYNTHETIC_FIXTURES=true and a non-production APP_ENV")
    made = {"strategies": 0, "policies": 0}
    for code, name in STRATEGIES:
        if db.scalar(select(StrategyDefinition.id).where(StrategyDefinition.code == code)) is None:
            db.add(StrategyDefinition(code=code, name=f"{name} [SYNTHETIC]", description=TAG, synthetic=True))
            made["strategies"] += 1
    db.flush()
    for code, category, name, fallback, rules in POLICIES:
        if db.scalar(select(Policy.id).where(Policy.policy_code == code)) is not None:
            continue
        compiled = compile_rules(rules, category)
        p = Policy(policy_code=code, category=category, created_by=SYNTHETIC_ACTOR)
        fb = {"explanation": TAG, **fallback["outcome"]} if fallback else None
        v = PolicyVersion(policy=p, version_no=1, name=f"{name} [SYNTHETIC]", description=TAG, scope={}, fallback=fb,
                          rules_schema_version=RULES_SCHEMA_VERSION, status="DRAFT", effective_from=settings.business_as_of_date or _today(settings),
                          synthetic=True, created_by=SYNTHETIC_ACTOR, last_modified_by=SYNTHETIC_ACTOR)
        v.rules = [PolicyRule(rule_code=c.rule_code, position=i, name=c.name, priority=c.priority, specificity=c.specificity, condition=c.condition,
                              outcome=c.outcome, enabled=True) for i, c in enumerate(compiled)]
        db.add(p)
        db.flush()
        db.add(PolicyApprovalHistory(policy_id=p.id, version_id=v.id, event="DRAFT_CREATED", from_status=None, to_status="DRAFT",
                                     actor_id=SYNTHETIC_ACTOR, comment=TAG))
        made["policies"] += 1
    return made


def _today(settings: Settings):
    from app.core.clock import BusinessClock
    return BusinessClock(settings.business_timezone).business_date()
