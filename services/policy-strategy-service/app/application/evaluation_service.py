"""Strategy evaluation against the ACTIVE policy version, and persistence of the resulting decision record.

The decision is advisory unless the caller states `enforcement=MANDATORY` (an integration contract); either way a non-DECIDED status means
"a human must decide" and callers that enforce must fail closed. Nothing here contacts customers, closes cases, posts payments or reassigns.
"""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.application import audit
from app.application.common import AppContext, RequestCtx, utcnow
from app.application.policy_service import compiled_from_rows, content_hash
from app.core.exceptions import UpstreamUnavailable
from app.domain.engine import Resolution, resolve
from app.domain.enums import Action, AuditOutcome, DecisionStatus, PolicyCategory, PolicyStatus
from app.domain.rules import CompiledRule, normalise_facts
from app.infrastructure.models import Policy, PolicyVersion, StrategyDecision, StrategyDefinition
from app.schemas.evaluation import DecisionOut, Facts, Window

log = logging.getLogger("policy.evaluation")
_SCOPE_FACT = {"product_categories": "product_category", "region_ids": "region_id", "branch_ids": "branch_id", "portfolio_ids": "portfolio_id"}
_COMPILED: dict[tuple[uuid.UUID, str], list[CompiledRule]] = {}  # versions are immutable, so (id, hash) fully identifies the compiled form


@dataclass
class Resolved:
    policy: Policy | None = None
    version: PolicyVersion | None = None
    status: DecisionStatus | None = None
    code: str = ""
    text: str = ""
    missing: list[str] | None = None


def _scope_match(scope: dict, facts: dict[str, Any]) -> tuple[bool, list[str]]:
    """(matches, unknown_dimensions). A restricted dimension whose fact was not supplied is UNKNOWN, never assumed to match."""
    unknown: list[str] = []
    for key, fact in _SCOPE_FACT.items():
        allowed = scope.get(key)
        if not allowed:
            continue
        if fact not in facts:
            unknown.append(fact)
        elif facts[fact] not in allowed:
            return False, []
    return not unknown, unknown


def resolve_active(db: Session, category: str, facts: dict[str, Any], business_date: date) -> Resolved:
    rows = db.execute(select(PolicyVersion, Policy).join(Policy, Policy.id == PolicyVersion.policy_id)
                      .where(Policy.category == category, PolicyVersion.status == PolicyStatus.ACTIVE.value,
                             PolicyVersion.effective_from <= business_date)
                      .options(selectinload(PolicyVersion.rules))).all()
    per_policy: dict[uuid.UUID, tuple[PolicyVersion, Policy]] = {}
    for v, p in rows:
        if v.effective_to is not None and v.effective_to < business_date:
            continue
        cur = per_policy.get(p.id)
        if cur is None or (v.effective_from, v.version_no) > (cur[0].effective_from, cur[0].version_no):
            per_policy[p.id] = (v, p)  # a later start supersedes an earlier version of the same policy
    matches: list[tuple[PolicyVersion, Policy]] = []
    unknown_dims: set[str] = set()
    for v, p in per_policy.values():
        ok, unknown = _scope_match(v.scope, facts)
        if ok:
            matches.append((v, p))
        unknown_dims.update(unknown)
    if not matches:
        if unknown_dims:
            return Resolved(status=DecisionStatus.INSUFFICIENT_FACTS, code="INSUFFICIENT_FACTS", missing=sorted(unknown_dims),
                            text=f"An active policy's scope depends on facts that were not supplied: {', '.join(sorted(unknown_dims))}")
        return Resolved(status=DecisionStatus.NO_ACTIVE_POLICY, code="NO_ACTIVE_POLICY",
                        text=f"No active {category} policy applies on {business_date.isoformat()}")
    best = max(len(v.scope and [k for k, x in v.scope.items() if x]) for v, _ in matches)
    top = sorted(((v, p) for v, p in matches if len([k for k, x in v.scope.items() if x]) == best), key=lambda t: t[1].policy_code)
    if len(top) > 1:
        return Resolved(status=DecisionStatus.AMBIGUOUS, code="AMBIGUOUS_POLICIES",
                        text=f"Several active policies apply with equal scope specificity: {', '.join(p.policy_code for _, p in top)}")
    return Resolved(policy=top[0][1], version=top[0][0])


def _compiled(p: Policy, v: PolicyVersion) -> list[CompiledRule]:
    h = content_hash(p, v)
    if h != v.content_hash:
        raise UpstreamUnavailable("The active policy failed its integrity check; decisions are suspended", code="policy_integrity_failure")
    key = (v.id, h)
    if key not in _COMPILED:
        if len(_COMPILED) > 256:
            _COMPILED.clear()
        _COMPILED[key] = compiled_from_rows(sorted(v.rules, key=lambda r: r.position))
    return _COMPILED[key]


def _strategy_name(db: Session, code: str | None, outcome: dict) -> str | None:
    if outcome.get("strategy_name"):
        return outcome["strategy_name"]
    if not code:
        return None
    return db.scalar(select(StrategyDefinition.name).where(StrategyDefinition.code == code))


def build_decision(db: Session, *, decision_id: uuid.UUID, category: str, res: Resolution, resolved: Resolved | None, business_date: date,
                   facts: dict[str, Any], enforcement: str, case_ref: str | None, account_ref: str | None, include_trace: bool,
                   evaluated_at) -> DecisionOut:
    o = res.outcome
    esc = o.get("escalation")
    lo, hi = o.get("follow_up_min_days"), o.get("follow_up_max_days")
    p, v = (resolved.policy, resolved.version) if resolved else (None, None)
    return DecisionOut(
        decision_id=decision_id, category=PolicyCategory(category), status=res.status, advisory=enforcement != "MANDATORY", enforcement=enforcement,
        case_ref=case_ref, account_ref=account_ref, policy_id=p.id if p else None, policy_code=p.policy_code if p else None,
        policy_version=v.version_no if v else None, version_id=v.id if v else None, matched_rule=res.matched_rule, eligible=o.get("eligible"),
        strategy_code=o.get("strategy_code"), strategy_name=_strategy_name(db, o.get("strategy_code"), o),
        recommended_action=Action(o["recommended_action"]) if o.get("recommended_action") else None,
        recommended_priority=o.get("recommended_priority"), follow_up_window=Window(min_days=lo, max_days=hi) if lo is not None or hi is not None else None,
        escalation=esc, allowed_actions=o.get("allowed_actions", []), restricted_actions=o.get("restricted_actions", []),
        parameters=o.get("parameters", {}), reason_codes=res.reason_codes, explanation=res.explanation, missing_fields=res.missing_fields,
        effective_business_date=business_date, evaluated_at=evaluated_at, input_snapshot=facts,
        trace=[e.as_dict() for e in res.evaluations if e.result != "INACTIVE"] if include_trace else None)


def evaluate(db: Session, app: AppContext, ctx: RequestCtx, *, category: PolicyCategory, facts: Facts, business_date: date | None,
             case_ref: str | None, account_ref: str | None, evaluation_key: str | None, enforcement: str, include_trace: bool = False,
             caller_user_id: uuid.UUID | None = None) -> DecisionOut:
    caller_ref = ctx.actor_ref or "unknown"
    if evaluation_key:
        prior = db.scalars(select(StrategyDecision).where(StrategyDecision.caller_ref == caller_ref,
                                                          StrategyDecision.evaluation_key == evaluation_key)).first()
        if prior is not None:
            return DecisionOut.model_validate(prior.outcome["response"])  # idempotent replay: the stored decision, byte for byte
    bd = business_date or app.clock.business_date()
    supplied = normalise_facts(facts.supplied())
    resolved = resolve_active(db, category.value, supplied, bd)
    if resolved.status is not None:
        res = Resolution(resolved.status, {"recommended_action": Action.MANUAL_REVIEW.value, "manual_review": True}, None, [resolved.code],
                         resolved.text, [], resolved.missing or [])
    else:
        assert resolved.policy and resolved.version
        res = resolve(_compiled(resolved.policy, resolved.version), supplied, bd, resolved.version.fallback)
    decision_id, now = uuid.uuid4(), utcnow()
    snapshot = {k: (str(v) if not isinstance(v, (int, bool, str)) else v) for k, v in supplied.items()}
    out = build_decision(db, decision_id=decision_id, category=category.value, res=res, resolved=resolved, business_date=bd, facts=snapshot,
                         enforcement=enforcement, case_ref=case_ref, account_ref=account_ref, include_trace=include_trace, evaluated_at=now)
    stored = out.model_copy(update={"trace": [e.as_dict() for e in res.evaluations if e.result != "INACTIVE"]})
    stored_outcome = {"resolved": res.outcome, "response": out.model_copy(update={"trace": None}).model_dump(mode="json")}
    row = StrategyDecision(
        id=decision_id, category=category.value, status=res.status.value, policy_id=out.policy_id, version_id=out.version_id,
        policy_code=out.policy_code, version_no=out.policy_version, matched_rule=res.matched_rule, case_ref=case_ref, account_ref=account_ref,
        enforcement=enforcement, business_date=bd, input_snapshot=snapshot, outcome=stored_outcome,
        reason_codes=res.reason_codes, explanation=res.explanation, trace=stored.trace or [], caller_ref=caller_ref,
        caller_user_id=caller_user_id, evaluation_key=evaluation_key, request_id=ctx.request_id, evaluated_at=now)
    try:
        with db.begin_nested():
            db.add(row)
            db.flush()
    except IntegrityError:  # concurrent retry with the same key
        prior = db.scalars(select(StrategyDecision).where(StrategyDecision.caller_ref == caller_ref,
                                                          StrategyDecision.evaluation_key == evaluation_key)).first()
        if prior is not None:
            return DecisionOut.model_validate(prior.outcome["response"])
        raise
    if res.status is not DecisionStatus.DECIDED:
        log.info("decision not DECIDED category=%s status=%s decision_id=%s", category.value, res.status.value, decision_id)
    audit.record(db, ctx, "strategy.evaluated", policy_id=out.policy_id, version_id=out.version_id, outcome=AuditOutcome.SUCCESS,
                 details={"decision_id": decision_id, "category": category.value, "status": res.status.value, "case_ref": case_ref})
    return out
