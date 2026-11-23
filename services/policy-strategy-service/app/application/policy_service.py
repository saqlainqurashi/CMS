"""Policy administration use cases: drafts, validation, maker-checker, activation, history.

Invariants enforced here (and, as a backstop, by database triggers/constraints):
  * only a DRAFT version can be edited or deleted; every other state is immutable (content is sealed with a SHA-256 at submission);
  * submit -> approve/reject needs a DIFFERENT person (creator, last editor and submitter are all excluded);
  * activation needs an APPROVED version (or a previously approved RETIRED one = rollback), an unchanged content hash, a clean conflict
    analysis, and IAM's affirmative answer; it is serialised per policy with row locks;
  * identity always comes from the verified token; request bodies never carry actors.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import date
from typing import Any

from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.application import audit
from app.application.authz import Caller, require_permission, require_sensitive
from app.application.common import AppContext, utcnow
from app.core.exceptions import BadRequest, Conflict, Forbidden, NotFound, Unprocessable
from app.domain import conflicts as conflict_analysis
from app.domain import lifecycle
from app.domain.enums import AuditOutcome, Perm, PolicyStatus
from app.domain.rules import RULES_SCHEMA_VERSION, CompiledRule, Outcome, RuleValidationError, compile_rules
from app.infrastructure.models import (
    Policy,
    PolicyActivation,
    PolicyApprovalHistory,
    PolicyApprovalRequest,
    PolicyAuditLog,
    PolicyRule,
    PolicyVersion,
    StrategyDefinition,
)
from app.schemas.policies import DraftUpdate, PolicyCreate

S = PolicyStatus


# ------------------------------------------------------------------------------------------------------------ helpers
def content_hash(policy: Policy, v: PolicyVersion, rules: list[PolicyRule] | None = None) -> str:
    rules = rules if rules is not None else sorted(v.rules, key=lambda r: r.position)
    payload = {
        "policy_code": policy.policy_code, "category": policy.category, "name": v.name, "description": v.description, "scope": v.scope,
        "fallback": v.fallback, "rules_schema_version": v.rules_schema_version, "effective_from": v.effective_from.isoformat(),
        "effective_to": v.effective_to.isoformat() if v.effective_to else None,
        "rules": [{"rule_code": r.rule_code, "position": r.position, "name": r.name, "description": r.description, "priority": r.priority,
                   "condition": r.condition, "outcome": r.outcome, "effective_from": r.effective_from.isoformat() if r.effective_from else None,
                   "effective_to": r.effective_to.isoformat() if r.effective_to else None, "enabled": r.enabled} for r in rules]}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()


def compiled_from_rows(rows: list[PolicyRule]) -> list[CompiledRule]:
    return [CompiledRule(r.rule_code, r.name, r.priority, r.specificity, r.condition, r.outcome, r.effective_from, r.effective_to, r.enabled)
            for r in rows]


def _problems(exc: RuleValidationError) -> Unprocessable:
    return Unprocessable("The rule definitions are invalid", code="rule_validation_failed", details={"problems": exc.problems[:50]})


def _check_fallback(fallback: dict | None) -> dict | None:
    if fallback is None:
        return None
    try:
        return Outcome.model_validate(fallback).canonical()
    except Exception as exc:
        errs = getattr(exc, "errors", None)
        raise Unprocessable("The fallback outcome is invalid", code="rule_validation_failed",
                            details={"problems": [f"fallback.{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in errs()] if errs else [str(exc)]}) from None


def _check_window(start: date, end: date | None) -> None:
    if end is not None and end < start:
        raise Unprocessable("effective_to must not precede effective_from", code="invalid_effective_window")


def _rule_rows(compiled: list[CompiledRule], raws: list[dict]) -> list[PolicyRule]:
    out = []
    for i, (c, raw) in enumerate(zip(compiled, raws, strict=True)):
        out.append(PolicyRule(rule_code=c.rule_code, position=i, name=c.name, description=raw.get("description"), priority=c.priority,
                              specificity=c.specificity, condition=c.condition, outcome=c.outcome, effective_from=c.effective_from,
                              effective_to=c.effective_to, enabled=c.enabled))
    return out


def get_policy(db: Session, policy_id: uuid.UUID) -> Policy:
    p = db.get(Policy, policy_id)
    if p is None:
        raise NotFound("Policy not found")
    return p


def get_version(db: Session, policy_id: uuid.UUID, version_no: int | None = None, *, lock: bool = False,
                statuses: tuple[S, ...] | None = None) -> PolicyVersion:
    q = select(PolicyVersion).where(PolicyVersion.policy_id == policy_id).options(selectinload(PolicyVersion.rules))
    if version_no is not None:
        q = q.where(PolicyVersion.version_no == version_no)
    if statuses:
        q = q.where(PolicyVersion.status.in_([s.value for s in statuses]))
    q = q.order_by(PolicyVersion.version_no.desc()).limit(1)
    if lock:
        q = q.with_for_update(of=PolicyVersion)
    v = db.scalars(q).first()
    if v is None:
        raise NotFound("Policy version not found")
    return v


def lock_policy(db: Session, policy_id: uuid.UUID) -> Policy:
    p = db.scalars(select(Policy).where(Policy.id == policy_id).with_for_update()).first()
    if p is None:
        raise NotFound("Policy not found")
    return p


def _ledger(db: Session, caller: Caller, v: PolicyVersion, event: str, frm: str | None, to: str, comment: str | None = None) -> None:
    db.add(PolicyApprovalHistory(policy_id=v.policy_id, version_id=v.id, event=event, from_status=frm, to_status=to, actor_id=caller.user_id,
                                 comment=comment, content_hash=v.content_hash, request_id=caller.ctx.request_id))


def _audit_view(policy: Policy, v: PolicyVersion) -> dict[str, Any]:
    return {"policy_code": policy.policy_code, "version_no": v.version_no, "status": v.status, "content_hash": v.content_hash}


def _bump(v: PolicyVersion) -> None:
    v.row_version += 1
    v.updated_at = utcnow()


# --------------------------------------------------------------------------------------------------------- validation
def validate_version(db: Session, policy: Policy, v: PolicyVersion) -> dict[str, Any]:
    """Full pre-submission / pre-activation report: schema re-check, strategy catalogue, conflict analysis, completeness."""
    errors: list[dict] = []
    warnings: list[dict] = []
    rows = sorted(v.rules, key=lambda r: r.position)
    try:
        compiled = compile_rules([{"rule_code": r.rule_code, "name": r.name, "description": r.description, "priority": r.priority,
                                   "condition": r.condition, "outcome": r.outcome,
                                   "effective_from": r.effective_from.isoformat() if r.effective_from else None,
                                   "effective_to": r.effective_to.isoformat() if r.effective_to else None, "enabled": r.enabled}
                                  for r in rows], policy.category, limit=10_000)
    except RuleValidationError as exc:
        return {"valid": False, "rule_count": len(rows), "errors": [{"code": "INVALID_RULE", "message": p} for p in exc.problems], "warnings": []}
    if not compiled and not v.fallback:
        errors.append({"code": "EMPTY_POLICY", "message": "A policy needs at least one rule or an explicit fallback"})
    codes = {c.outcome["strategy_code"] for c in compiled if "strategy_code" in c.outcome}
    if v.fallback and v.fallback.get("strategy_code"):
        codes.add(v.fallback["strategy_code"])
    if codes:
        known = set(db.scalars(select(StrategyDefinition.code).where(StrategyDefinition.code.in_(codes), StrategyDefinition.active.is_(True))))
        for missing in sorted(codes - known):
            errors.append({"code": "UNKNOWN_STRATEGY", "message": f"strategy_code {missing} is not in the active strategy catalogue"})
    for c in compiled:
        if c.effective_from and c.effective_from < v.effective_from or (c.effective_to and v.effective_to and c.effective_to > v.effective_to):
            warnings.append({"code": "RULE_WINDOW_OUTSIDE_POLICY", "rules": [c.rule_code],
                             "message": f"{c.rule_code} has an effective window wider than the policy version's"})
    found = conflict_analysis.analyse(compiled)
    errors += found["errors"]
    warnings += found["warnings"]
    return {"valid": not errors, "rule_count": len(compiled), "errors": errors, "warnings": warnings}


# ------------------------------------------------------------------------------------------------------------ drafts
def create_policy(db: Session, app: AppContext, caller: Caller, data: PolicyCreate) -> tuple[Policy, PolicyVersion]:
    require_permission(caller, Perm.CREATE)
    if data.synthetic and app.settings.app_env == "production":
        raise Forbidden("Synthetic policies cannot be created in production", code="synthetic_blocked")
    start = data.effective_from or app.clock.business_date()
    _check_window(start, data.effective_to)
    try:
        compiled = compile_rules(data.rules, data.category.value, limit=app.settings.max_rules_per_version)
    except RuleValidationError as exc:
        raise _problems(exc) from None
    fallback = _check_fallback(data.fallback)
    policy = Policy(policy_code=data.policy_code, category=data.category.value, created_by=caller.user_id)
    version = PolicyVersion(policy=policy, version_no=1, name=data.name, description=data.description, scope=data.scope.canonical(),
                            fallback=fallback, rules_schema_version=RULES_SCHEMA_VERSION, status=S.DRAFT.value, effective_from=start,
                            effective_to=data.effective_to, synthetic=data.synthetic, created_by=caller.user_id,
                            last_modified_by=caller.user_id)
    version.rules = _rule_rows(compiled, data.rules)
    try:
        with db.begin_nested():
            db.add(policy)
            db.flush()
    except IntegrityError:
        raise Conflict("A policy with this code already exists", code="policy_code_exists") from None
    _ledger(db, caller, version, "DRAFT_CREATED", None, S.DRAFT.value)
    audit.record(db, caller.ctx, "policy.created", policy_id=policy.id, version_id=version.id, after=_audit_view(policy, version))
    return policy, version


def update_draft(db: Session, app: AppContext, caller: Caller, policy_id: uuid.UUID, data: DraftUpdate) -> PolicyVersion:
    require_permission(caller, Perm.UPDATE_DRAFT, policy_id=policy_id)
    policy = get_policy(db, policy_id)
    v = get_version(db, policy_id, lock=True, statuses=(S.DRAFT,)) if _has_draft(db, policy_id) else None
    if v is None:
        raise Conflict("There is no editable draft; create a new version first", code="no_draft")
    lifecycle.ensure_editable(v.status)
    if v.row_version != data.expected_row_version:
        raise Conflict("The draft was changed by someone else; reload and retry", code="version_conflict",
                       details={"current_row_version": v.row_version})
    before = _audit_view(policy, v)
    fields = data.model_fields_set
    if "name" in fields and data.name is not None:
        v.name = data.name
    if "description" in fields:
        v.description = data.description
    if "scope" in fields and data.scope is not None:
        v.scope = data.scope.canonical()
    if "effective_from" in fields and data.effective_from is not None:
        v.effective_from = data.effective_from
    if data.clear_effective_to:
        v.effective_to = None
    elif "effective_to" in fields and data.effective_to is not None:
        v.effective_to = data.effective_to
    _check_window(v.effective_from, v.effective_to)
    if data.clear_fallback:
        v.fallback = None
    elif "fallback" in fields and data.fallback is not None:
        v.fallback = _check_fallback(data.fallback)
    if data.rules is not None:
        try:
            compiled = compile_rules(data.rules, policy.category, limit=app.settings.max_rules_per_version)
        except RuleValidationError as exc:
            raise _problems(exc) from None
        db.execute(delete(PolicyRule).where(PolicyRule.version_id == v.id))
        db.flush()
        db.expire(v, ["rules"])
        for row in _rule_rows(compiled, data.rules):
            row.version_id = v.id
            db.add(row)
    v.last_modified_by = caller.user_id
    _bump(v)
    db.flush()
    db.expire(v, ["rules"])
    audit.record(db, caller.ctx, "policy.draft_updated", policy_id=policy_id, version_id=v.id, before=before, after=_audit_view(policy, v),
                 details={"fields": sorted(fields), "rules_replaced": data.rules is not None})
    return get_version(db, policy_id, v.version_no)


def _has_draft(db: Session, policy_id: uuid.UUID) -> bool:
    count = db.scalar(select(func.count()).select_from(PolicyVersion).where(PolicyVersion.policy_id == policy_id,
                                                                            PolicyVersion.status == S.DRAFT.value))
    return bool(count)


def delete_draft(db: Session, app: AppContext, caller: Caller, policy_id: uuid.UUID) -> None:
    require_permission(caller, Perm.DELETE_DRAFT, policy_id=policy_id)
    policy = lock_policy(db, policy_id)
    if not _has_draft(db, policy_id):
        raise Conflict("There is no draft to delete", code="no_draft")
    v = get_version(db, policy_id, lock=True, statuses=(S.DRAFT,))
    total = db.scalar(select(func.count()).select_from(PolicyVersion).where(PolicyVersion.policy_id == policy_id)) or 0
    snapshot = _audit_view(policy, v)
    sole = total <= 1  # the only version is this never-submitted draft: deleting it abandons the whole policy
    _ledger(db, caller, v, "POLICY_DELETED" if sole else "DRAFT_DELETED", S.DRAFT.value, S.DRAFT.value,
            "Abandoned before submission" if sole else None)
    db.delete(v)
    db.flush()
    if sole:
        db.expire_all()
        db.execute(delete(Policy).where(Policy.id == policy_id))  # the DB refuses this while any version remains
        db.flush()
    audit.record(db, caller.ctx, "policy.deleted" if sole else "policy.draft_deleted", policy_id=policy_id, version_id=v.id, before=snapshot)


def create_version(db: Session, app: AppContext, caller: Caller, policy_id: uuid.UUID, from_version_no: int | None,
                   effective_from: date | None) -> PolicyVersion:
    """Copy an existing version into a new editable DRAFT. Approved, active and rejected versions are never edited in place."""
    require_permission(caller, Perm.CREATE, policy_id=policy_id)
    policy = lock_policy(db, policy_id)
    if _has_draft(db, policy_id):
        raise Conflict("A draft already exists for this policy; edit or delete it first", code="draft_exists")
    src = get_version(db, policy_id, from_version_no)
    last = db.scalar(select(func.max(PolicyVersion.version_no)).where(PolicyVersion.policy_id == policy_id)) or 0
    start = effective_from or max(app.clock.business_date(), src.effective_from if src.status == S.DRAFT.value else app.clock.business_date())
    nv = PolicyVersion(policy_id=policy_id, version_no=last + 1, name=src.name, description=src.description, scope=src.scope,
                       fallback=src.fallback, rules_schema_version=src.rules_schema_version, status=S.DRAFT.value, effective_from=start,
                       effective_to=None, synthetic=src.synthetic, derived_from_version_id=src.id, created_by=caller.user_id,
                       last_modified_by=caller.user_id)
    nv.rules = [PolicyRule(rule_code=r.rule_code, position=r.position, name=r.name, description=r.description, priority=r.priority,
                           specificity=r.specificity, condition=r.condition, outcome=r.outcome, effective_from=r.effective_from,
                           effective_to=r.effective_to, enabled=r.enabled) for r in sorted(src.rules, key=lambda r: r.position)]
    db.add(nv)
    db.flush()
    _ledger(db, caller, nv, "DRAFT_CREATED", None, S.DRAFT.value, f"Copied from version {src.version_no}")
    audit.record(db, caller.ctx, "policy.version_created", policy_id=policy_id, version_id=nv.id, after=_audit_view(policy, nv),
                 details={"derived_from_version": src.version_no})
    return get_version(db, policy_id, nv.version_no)


# --------------------------------------------------------------------------------------------------------- lifecycle
def validate_draft(db: Session, caller: Caller, policy_id: uuid.UUID, version_no: int | None = None) -> dict[str, Any]:
    require_permission(caller, Perm.SIMULATE, policy_id=policy_id)
    policy = get_policy(db, policy_id)
    return validate_version(db, policy, get_version(db, policy_id, version_no))


def submit(db: Session, app: AppContext, caller: Caller, policy_id: uuid.UUID, comment: str | None) -> PolicyVersion:
    require_permission(caller, Perm.SUBMIT, policy_id=policy_id)
    policy = lock_policy(db, policy_id)
    if not _has_draft(db, policy_id):
        raise Conflict("There is no draft to submit", code="no_draft")
    v = get_version(db, policy_id, lock=True, statuses=(S.DRAFT,))
    lifecycle.ensure_transition(v.status, S.SUBMITTED)
    report = validate_version(db, policy, v)
    if not report["valid"]:
        raise Unprocessable("The policy cannot be submitted until validation errors are fixed", code="validation_failed",
                            details={"report": report})
    v.content_hash = content_hash(policy, v)
    v.status, v.submitted_by, v.submitted_at = S.SUBMITTED.value, caller.user_id, utcnow()
    _bump(v)
    db.add(PolicyApprovalRequest(version_id=v.id, submitted_by=caller.user_id, submission_comment=comment, validation_report=report))
    db.flush()
    _ledger(db, caller, v, "SUBMITTED", S.DRAFT.value, S.SUBMITTED.value, comment)
    audit.record(db, caller.ctx, "policy.submitted", policy_id=policy_id, version_id=v.id, after=_audit_view(policy, v),
                 details={"warnings": len(report["warnings"])})
    return v


def _decide(db: Session, app: AppContext, caller: Caller, policy_id: uuid.UUID, comment: str | None, *, approve: bool) -> PolicyVersion:
    perm = Perm.APPROVE if approve else Perm.REJECT
    action = "approve" if approve else "reject"
    require_sensitive(app, caller, perm, policy_id=policy_id)
    policy = lock_policy(db, policy_id)
    v = db.scalars(select(PolicyVersion).where(PolicyVersion.policy_id == policy_id, PolicyVersion.status == S.SUBMITTED.value)
                   .options(selectinload(PolicyVersion.rules)).with_for_update(of=PolicyVersion)).first()
    if v is None:
        raise Conflict("There is no submitted version awaiting review", code="invalid_status_transition")
    try:
        lifecycle.ensure_independent(caller.user_id, (v.created_by, v.last_modified_by, v.submitted_by), action)
    except lifecycle.MakerCheckerViolation as exc:
        audit.record_independent(caller.ctx, "policy.maker_checker_violation", policy_id=policy_id, version_id=v.id,
                                 outcome=AuditOutcome.DENIED, details={"attempted": action})
        raise Forbidden(str(exc), code="maker_checker_violation") from None
    target = S.APPROVED if approve else S.REJECTED
    lifecycle.ensure_transition(v.status, target)
    if content_hash(policy, v) != v.content_hash:
        audit.record_independent(caller.ctx, "policy.integrity_failure", policy_id=policy_id, version_id=v.id, outcome=AuditOutcome.FAILURE)
        raise Conflict("The submitted content no longer matches its sealed hash", code="integrity_failure")
    req = db.scalars(select(PolicyApprovalRequest).where(PolicyApprovalRequest.version_id == v.id,
                                                         PolicyApprovalRequest.status == "PENDING").with_for_update()).first()
    if req is None:
        raise Conflict("No pending approval request", code="invalid_status_transition")
    now = utcnow()
    req.status, req.decided_by, req.decided_at, req.decision_comment = ("APPROVED" if approve else "REJECTED"), caller.user_id, now, comment
    v.status = target.value
    v.approval_comments = comment
    if approve:
        v.approved_by, v.approved_at = caller.user_id, now
    else:
        v.rejected_by, v.rejected_at = caller.user_id, now
    _bump(v)
    db.flush()
    _ledger(db, caller, v, "APPROVED" if approve else "REJECTED", S.SUBMITTED.value, target.value, comment)
    audit.record(db, caller.ctx, f"policy.{'approved' if approve else 'rejected'}", policy_id=policy_id, version_id=v.id,
                 after=_audit_view(policy, v), details={"comment_present": bool(comment)})
    return v


def approve(db, app, caller, policy_id, comment):
    return _decide(db, app, caller, policy_id, comment, approve=True)


def reject(db, app, caller, policy_id, comment):
    return _decide(db, app, caller, policy_id, comment, approve=False)


def _scope_key(scope: dict) -> str:
    return json.dumps(scope, sort_keys=True)


def activate(db: Session, app: AppContext, caller: Caller, policy_id: uuid.UUID, version_no: int | None, comment: str | None) -> PolicyVersion:
    require_sensitive(app, caller, Perm.ACTIVATE, policy_id=policy_id)
    policy = lock_policy(db, policy_id)  # serialises concurrent activations of the same policy
    today = app.clock.business_date()
    q = select(PolicyVersion).where(PolicyVersion.policy_id == policy_id).options(selectinload(PolicyVersion.rules))
    if version_no is not None:
        q = q.where(PolicyVersion.version_no == version_no)
    else:
        q = q.where(PolicyVersion.status == S.APPROVED.value)
    v = db.scalars(q.order_by(PolicyVersion.version_no.desc()).limit(1).with_for_update(of=PolicyVersion)).first()
    if v is None:
        raise Conflict("There is no approved version to activate", code="invalid_status_transition")
    rollback = v.status == S.RETIRED.value
    if v.status not in (S.APPROVED.value, S.RETIRED.value) or (rollback and v.approved_at is None):
        raise Conflict(f"A {v.status} version cannot be activated; only an approved version can", code="invalid_status_transition")
    lifecycle.ensure_transition(v.status, S.ACTIVE)
    if v.synthetic and app.settings.app_env == "production":
        raise Forbidden("Synthetic development fixtures can never be activated in production", code="synthetic_blocked")
    try:
        lifecycle.ensure_independent(caller.user_id, (v.created_by, v.last_modified_by, v.submitted_by), "activate")
    except lifecycle.MakerCheckerViolation as exc:
        audit.record_independent(caller.ctx, "policy.maker_checker_violation", policy_id=policy_id, version_id=v.id,
                                 outcome=AuditOutcome.DENIED, details={"attempted": "activate"})
        raise Forbidden(str(exc), code="maker_checker_violation") from None
    if content_hash(policy, v) != v.content_hash:
        audit.record_independent(caller.ctx, "policy.integrity_failure", policy_id=policy_id, version_id=v.id, outcome=AuditOutcome.FAILURE)
        raise Conflict("The approved content no longer matches its sealed hash", code="integrity_failure")
    report = validate_version(db, policy, v)
    if not report["valid"]:
        raise Unprocessable("The version no longer passes validation", code="validation_failed", details={"report": report})
    if rollback:
        if v.effective_to is not None and v.effective_to < today:
            raise Unprocessable("This version's effective window has ended; create a new version instead", code="effective_window_ended")
    elif v.effective_from < today:
        raise Unprocessable("effective_from is already in the past; create a new version with a current or future effective date",
                            code="effective_date_in_past")

    # Scope clash with a DIFFERENT active policy of the same category (equal scope, overlapping window) is ambiguous: refuse.
    others = db.scalars(select(PolicyVersion).join(Policy, Policy.id == PolicyVersion.policy_id)
                        .where(Policy.category == policy.category, PolicyVersion.policy_id != policy_id,
                               PolicyVersion.status == S.ACTIVE.value)).all()
    for o in others:
        starts_before_end = v.effective_to is None or o.effective_from <= v.effective_to
        ends_after_start = o.effective_to is None or o.effective_to >= v.effective_from
        if _scope_key(o.scope) == _scope_key(v.scope) and starts_before_end and ends_after_start:
            raise Unprocessable("Another active policy of this category has the same scope and an overlapping window",
                                code="policy_scope_conflict", details={"policy_version_id": str(o.id)})

    # Retire what this activation replaces. Scheduled (future) activations leave the current version running until their start date.
    replaced: uuid.UUID | None = None
    now = utcnow()
    for old in db.scalars(select(PolicyVersion).where(PolicyVersion.policy_id == policy_id, PolicyVersion.status == S.ACTIVE.value,
                                                      PolicyVersion.id != v.id).with_for_update()).all():
        if rollback or v.effective_from <= today or old.effective_from >= v.effective_from:
            old.status, old.retired_at = S.RETIRED.value, now
            _bump(old)
            replaced = replaced or old.id
            _ledger(db, caller, old, "RETIRED", S.ACTIVE.value, S.RETIRED.value, f"Replaced by version {v.version_no}")
            audit.record(db, caller.ctx, "policy.retired", policy_id=policy_id, version_id=old.id, details={"replaced_by": v.version_no})
    db.flush()
    frm = v.status
    v.status, v.activated_by, v.activated_at, v.retired_at = S.ACTIVE.value, caller.user_id, now, None
    _bump(v)
    try:
        db.flush()
    except IntegrityError:
        raise Conflict("Another version with the same effective date is already active", code="activation_conflict") from None
    db.add(PolicyActivation(policy_id=policy_id, version_id=v.id, kind="ROLLBACK" if rollback else "ACTIVATE", effective_from=max(v.effective_from, today),
                            replaced_version_id=replaced, activated_by=caller.user_id, business_date=today, request_id=caller.ctx.request_id))
    _ledger(db, caller, v, "ROLLED_BACK" if rollback else "ACTIVATED", frm, S.ACTIVE.value, comment)
    audit.record(db, caller.ctx, "policy.rolled_back" if rollback else "policy.activated", policy_id=policy_id, version_id=v.id,
                 after=_audit_view(policy, v), details={"effective_from": v.effective_from.isoformat(), "replaced_version_id": replaced})
    return v


# ------------------------------------------------------------------------------------------------------------ queries
def latest_versions_subquery():
    return (select(PolicyVersion.policy_id.label("pid"), func.max(PolicyVersion.version_no).label("vn")).group_by(PolicyVersion.policy_id)
            .subquery())


def list_policies(db: Session, caller: Caller, *, q: str | None, category: str | None, status: str | None, limit: int, offset: int):
    require_permission(caller, Perm.READ)
    lv = latest_versions_subquery()
    stmt = (select(Policy, PolicyVersion).join(lv, lv.c.pid == Policy.id)
            .join(PolicyVersion, (PolicyVersion.policy_id == Policy.id) & (PolicyVersion.version_no == lv.c.vn)))
    if category:
        stmt = stmt.where(Policy.category == category)
    if status:
        has = select(PolicyVersion.policy_id).where(PolicyVersion.status == status).scalar_subquery()
        stmt = stmt.where(Policy.id.in_(has))
    if q:
        like = f"%{q.strip()[:60].replace('%', '').replace('_', '')}%"
        stmt = stmt.where(or_(Policy.policy_code.ilike(like), PolicyVersion.name.ilike(like)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.execute(stmt.order_by(PolicyVersion.updated_at.desc(), Policy.policy_code).limit(limit).offset(offset)).all()
    ids = [p.id for p, _ in rows]
    counts: dict = {}
    active: dict = {}
    if ids:
        counts = dict(db.execute(select(PolicyVersion.policy_id, func.count()).where(PolicyVersion.policy_id.in_(ids))
                                 .group_by(PolicyVersion.policy_id)).all())
        active = dict(db.execute(select(PolicyVersion.policy_id, func.max(PolicyVersion.version_no))
                                 .where(PolicyVersion.policy_id.in_(ids), PolicyVersion.status == S.ACTIVE.value)
                                 .group_by(PolicyVersion.policy_id)).all())
    return [(p, v, counts.get(p.id, 0), active.get(p.id)) for p, v in rows], total


def policy_summary(db: Session, caller: Caller) -> dict[str, Any]:
    require_permission(caller, Perm.READ)
    by_status = dict(db.execute(select(PolicyVersion.status, func.count()).group_by(PolicyVersion.status)).all())
    total = db.scalar(select(func.count()).select_from(Policy))
    recent = db.execute(select(PolicyActivation, Policy.policy_code, PolicyVersion.version_no, PolicyVersion.name)
                        .join(PolicyVersion, PolicyVersion.id == PolicyActivation.version_id).join(Policy, Policy.id == PolicyActivation.policy_id)
                        .order_by(PolicyActivation.activated_at.desc()).limit(5)).all()
    return {"total_policies": total, "by_status": {s.value: by_status.get(s.value, 0) for s in S},
            "draft": by_status.get("DRAFT", 0), "pending_approval": by_status.get("SUBMITTED", 0), "active": by_status.get("ACTIVE", 0),
            "recently_activated": [{"policy_id": a.policy_id, "policy_code": code, "version_no": vn, "name": name, "kind": a.kind,
                                    "activated_at": a.activated_at, "effective_from": a.effective_from} for a, code, vn, name in recent]}


def list_versions(db: Session, caller: Caller, policy_id: uuid.UUID) -> list[PolicyVersion]:
    require_permission(caller, Perm.READ)
    get_policy(db, policy_id)
    return list(db.scalars(select(PolicyVersion).where(PolicyVersion.policy_id == policy_id).order_by(PolicyVersion.version_no.desc())))


def history(db: Session, caller: Caller, policy_id: uuid.UUID, limit: int, offset: int):
    require_permission(caller, Perm.VIEW_AUDIT)
    get_policy(db, policy_id)
    base = select(PolicyApprovalHistory).where(PolicyApprovalHistory.policy_id == policy_id)
    total = db.scalar(select(func.count()).select_from(base.subquery()))
    return list(db.scalars(base.order_by(PolicyApprovalHistory.id.desc()).limit(limit).offset(offset))), total


def audit_trail(db: Session, caller: Caller, policy_id: uuid.UUID, limit: int, offset: int):
    require_permission(caller, Perm.VIEW_AUDIT)
    get_policy(db, policy_id)
    base = select(PolicyAuditLog).where(PolicyAuditLog.policy_id == policy_id)
    total = db.scalar(select(func.count()).select_from(base.subquery()))
    return list(db.scalars(base.order_by(PolicyAuditLog.id.desc()).limit(limit).offset(offset))), total


def global_history(db: Session, caller: Caller, event: str | None, limit: int, offset: int):
    """Lifecycle events across all policies (audit and history screen)."""
    require_permission(caller, Perm.VIEW_AUDIT)
    base = select(PolicyApprovalHistory, Policy.policy_code).join(Policy, Policy.id == PolicyApprovalHistory.policy_id)
    if event:
        base = base.where(PolicyApprovalHistory.event == event)
    total = db.scalar(select(func.count()).select_from(base.subquery()))
    return db.execute(base.order_by(PolicyApprovalHistory.id.desc()).limit(limit).offset(offset)).all(), total


def validate_input_limit(n: int, limit: int) -> None:
    if n > limit:
        raise BadRequest(f"At most {limit} items are allowed")


def strategy_usage(db: Session, code: str) -> list[str]:
    """Codes of the policies whose live or in-flight versions (DRAFT, SUBMITTED, APPROVED, ACTIVE) still recommend this strategy."""
    live = [S.DRAFT.value, S.SUBMITTED.value, S.APPROVED.value, S.ACTIVE.value]
    in_rules = (select(Policy.policy_code).join(PolicyVersion, PolicyVersion.policy_id == Policy.id)
                .join(PolicyRule, PolicyRule.version_id == PolicyVersion.id)
                .where(PolicyVersion.status.in_(live), PolicyRule.outcome["strategy_code"].astext == code))
    in_fallback = (select(Policy.policy_code).join(PolicyVersion, PolicyVersion.policy_id == Policy.id)
                   .where(PolicyVersion.status.in_(live), PolicyVersion.fallback["strategy_code"].astext == code))
    return sorted(set(db.scalars(in_rules)) | set(db.scalars(in_fallback)))
