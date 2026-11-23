"""Case lifecycle use cases: opening, reconciling with upstream, status changes, closing and reopening.

Principles
* Eligibility, DPD, overdue amounts and payment outcomes come from the banking adapter (authoritative). They are copied into a
  clearly-dated read model on the case (`financial_as_of`, `delinquency_snapshot_date`, `balance_as_of`); nothing is invented.
* Every status change goes through `change_status` (state machine + history + audit).
* One active case per account is guaranteed by a partial unique index; opening is idempotent and serialised per account.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.application import audit, policy_gateway
from app.application.common import AppContext, RequestCtx
from app.application.policy_gateway import LOCAL, Governed
from app.core.exceptions import Conflict, NotFound, Unprocessable
from app.domain.closure import ClosureFacts, ClosureNotPermitted, closure_reason_for, validate_closure
from app.domain.enums import (
    ACTIVE_STATUSES,
    AssignmentType,
    CaseStatus,
    ClosureReason,
    OpeningSource,
    Priority,
    PtpStatus,
    TaskStatus,
)
from app.domain.policy import portfolio_for
from app.domain.routing import RouteRule, match_route
from app.domain.state_machine import InvalidTransition, ensure_transition
from app.infrastructure.banking.base import AccountSnapshot, BankEvent
from app.infrastructure.models import (
    CaseAssignment,
    CaseStatusHistory,
    CaseTask,
    CollectionCase,
    PromiseToPay,
    TeamRoutingRule,
    case_number_seq,
)


class NotEligible(Unprocessable):
    code = "account_not_eligible"


# ---------------------------------------------------------------------------------------------------------- lookups
def get_case(db: Session, case_id: uuid.UUID, *, lock: bool = False) -> CollectionCase:
    stmt = select(CollectionCase).where(CollectionCase.case_id == case_id)
    if lock:
        stmt = stmt.with_for_update()
    case = db.scalar(stmt)
    if case is None:
        raise NotFound("Case not found")
    return case


def active_case_for_account(db: Session, account_id: uuid.UUID, *, lock: bool = False) -> CollectionCase | None:
    stmt = select(CollectionCase).where(CollectionCase.account_id == account_id, CollectionCase.status != "CLOSED")
    if lock:
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def lock_account(db: Session, account_id: uuid.UUID) -> None:
    """Serialise all work on one account for the rest of the transaction (event handlers, manual creation, reopen)."""
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"collections:account:{account_id}"})


def routing_rules(db: Session) -> list[RouteRule]:
    rows = db.scalars(select(TeamRoutingRule).where(TeamRoutingRule.is_active.is_(True)).order_by(TeamRoutingRule.priority))
    return [RouteRule(r.priority, r.team_id, r.branch_id, r.region_id, r.bank_branch_code, r.city, r.product_category, r.dpd_min, r.dpd_max)
            for r in rows]


def audit_view(case: CollectionCase) -> dict[str, Any]:
    return {"status": case.status, "priority": case.priority, "assigned_user_id": case.assigned_user_id,
            "assigned_team_id": case.assigned_team_id, "dpd": case.dpd, "bucket": case.bucket, "overdue_amount": case.overdue_amount}


# ------------------------------------------------------------------------------------------------------ transitions
def change_status(db: Session, case: CollectionCase, new: CaseStatus, ctx: RequestCtx, *, reason: str | None = None,
                  source_event_id: str | None = None, now: datetime | None = None) -> None:
    current = CaseStatus(case.status)
    try:
        ensure_transition(current, new)
    except InvalidTransition as exc:
        raise Conflict(str(exc), code="invalid_status_transition") from None
    case.status = new.value
    db.add(CaseStatusHistory(case_id=case.case_id, from_status=current.value, to_status=new.value, reason=reason,
                             actor_type=ctx.actor_type.value, actor_id=ctx.actor_id, source_event_id=source_event_id,
                             request_id=ctx.request_id))
    if now is not None:
        case.last_activity_at = now
    audit.record(db, ctx, "case.status_changed", case_id=case.case_id, before={"status": current.value},
                 after={"status": new.value}, details={"reason": reason}, source_event_id=source_event_id)


def touch(case: CollectionCase, app: AppContext) -> None:
    case.last_activity_at = app.clock.now()


def record_assignment(db: Session, case: CollectionCase, ctx: RequestCtx, kind: AssignmentType, *, prev_user, prev_team,
                      reason: str | None = None) -> None:
    db.add(CaseAssignment(case_id=case.case_id, assignment_type=kind.value, assigned_user_id=case.assigned_user_id,
                          assigned_team_id=case.assigned_team_id, previous_user_id=prev_user, previous_team_id=prev_team,
                          assigned_by=ctx.actor_id, reason=(reason or None), request_id=ctx.request_id))


# ---------------------------------------------------------------------------------------------------------- opening
def decide_eligibility(app: AppContext, snap: AccountSnapshot, *, case_ref: str | None = None) -> tuple[bool, Governed]:
    """Upstream says eligible AND the applicable policy agrees (the stricter of the two wins). With POLICY_SERVICE_MODE=off the policy is the
    local development-assumption one (unchanged); otherwise see policy_gateway for advisory / enforced semantics."""
    local = snap.account_status == "ACTIVE" and snap.is_collection_eligible and app.policy.is_eligible(
        dpd=snap.dpd, overdue=snap.overdue_amount, bucket=snap.bucket)
    return policy_gateway.eligibility(app, snap, local=local, case_ref=case_ref)


def is_eligible(app: AppContext, snap: AccountSnapshot) -> bool:
    return decide_eligibility(app, snap)[0]


def _should_reopen(db: Session, app: AppContext, prev: CollectionCase | None, as_of: date, snap: AccountSnapshot) -> tuple[bool, Governed]:
    if prev is None or prev.closure_reason not in (ClosureReason.CURED.value, ClosureReason.NO_LONGER_ELIGIBLE.value,
                                                   ClosureReason.RESTRUCTURED.value):
        return False, Governed()
    if prev.closed_business_date is None:
        return False, Governed()
    params = policy_gateway.closure_params(app, db, prev, snap=snap, closed_on=prev.closed_business_date)
    return 0 <= (as_of - prev.closed_business_date).days <= params.reopen_window_days, params.governed


def open_case_from_snapshot(db: Session, app: AppContext, snap: AccountSnapshot, ctx: RequestCtx, *, source: OpeningSource,
                            as_of: date, event: BankEvent | None = None) -> tuple[CollectionCase, str]:
    """Open (or reuse / reopen) the account's collection case. Returns (case, "created" | "existing" | "reopened").
    Idempotent: calling it twice for the same account yields the same single active case."""
    eligible, gov = decide_eligibility(app, snap)
    if not eligible:
        raise NotEligible("The account is not collection-eligible according to the banking system")
    lock_account(db, snap.account_id)
    existing = active_case_for_account(db, snap.account_id, lock=True)
    if existing is not None:
        return existing, "existing"
    prev = db.scalar(select(CollectionCase).where(CollectionCase.account_id == snap.account_id, CollectionCase.status == "CLOSED")
                     .order_by(CollectionCase.closed_at.desc()).limit(1).with_for_update())
    reopen, reopen_gov = _should_reopen(db, app, prev, as_of, snap)
    if reopen:
        assert prev is not None
        reopen_internal(db, app, prev, ctx, snap=snap, as_of=as_of, reason="Account became delinquent again within the reopen window",
                        source_event_id=event.event_id if event else None, reopen_gov=reopen_gov)
        return prev, "reopened"

    target = match_route(routing_rules(db), bank_branch_code=snap.bank_branch_code, city=snap.city,
                         product_category=snap.product_category, dpd=snap.dpd)
    prio, prio_gov = policy_gateway.priority(app, snap)
    gov = Governed(prio_gov.source if prio_gov.source != LOCAL else gov.source, [*gov.refs, *prio_gov.refs], prio_gov.note or gov.note)
    now = app.clock.now()
    number = f"CASE-{db.scalar(select(case_number_seq.next_value())):06d}"
    case = CollectionCase(
        case_number=number, account_id=snap.account_id, account_number=snap.account_number, customer_id=snap.customer_id,
        customer_ref=snap.customer_ref, customer_name=snap.customer_name, source_run_id=snap.run_id, product_code=snap.product_code,
        product_category=snap.product_category, bank_branch_code=snap.bank_branch_code, currency=snap.currency,
        status=CaseStatus.OPEN.value, priority=prio.value,
        opening_source=source.value, opening_event_id=event.event_id if event else None, policy_version=gov.version_label(app.policy.version),
        policy_source=gov.source, policy_decisions=gov.refs or None,
        opened_at=now, dpd=snap.dpd, bucket=snap.bucket, overdue_amount=snap.overdue_amount,
        outstanding_balance=snap.outstanding_balance, balance_as_of=snap.balance_as_of, financial_as_of=as_of,
        delinquency_snapshot_date=snap.delinquency_snapshot_date, financial_synced_at=now,
        last_event_sequence=event.account_sequence if event else None,
        assigned_team_id=target.team_id if target else None, branch_id=target.branch_id if target else None,
        region_id=target.region_id if target else None, portfolio_id=portfolio_for(snap.product_category), last_activity_at=now)
    try:
        with db.begin_nested():
            db.add(case)
            db.flush()
    except IntegrityError:
        other = active_case_for_account(db, snap.account_id)
        if other is not None:  # lost a race with another writer: the database guarantees a single active case
            return other, "existing"
        raise
    db.add(CaseStatusHistory(case_id=case.case_id, from_status=None, to_status="OPEN", reason=f"Opened from {source.value.lower()}",
                             actor_type=ctx.actor_type.value, actor_id=ctx.actor_id,
                             source_event_id=event.event_id if event else None, request_id=ctx.request_id))
    if target:
        record_assignment(db, case, ctx, AssignmentType.AUTO_ROUTE, prev_user=None, prev_team=None, reason="Routed by team routing rule")
        from app.application import assignment_service  # local import: assignment_service uses this module

        assignment_service.auto_assign_case(db, app, case, ctx)
    audit.record(db, ctx, "case.created", case_id=case.case_id, after={**audit_view(case), "account_id": snap.account_id,
                                                                       "source": source.value, "policy_version": case.policy_version,
                                                                       **policy_gateway.audit_details(gov)},
                 source_event_id=event.event_id if event else None)
    return case, "created"


# ------------------------------------------------------------------------------------------------- reconciliation
def closure_facts(snap: AccountSnapshot) -> ClosureFacts:
    return ClosureFacts(is_collection_eligible=snap.is_collection_eligible, bucket=snap.bucket,
                        account_status=snap.account_status, is_restructured=snap.is_restructured)


def refresh_case(db: Session, app: AppContext, case: CollectionCase, ctx: RequestCtx, *, as_of: date,
                 snap: AccountSnapshot | None = None, event: BankEvent | None = None, allow_auto_close: bool = True) -> dict[str, Any]:
    """Re-read authoritative upstream state and apply it. Safe to call repeatedly (idempotent); never moves state backwards
    in business time (an older `as_of` cannot overwrite a newer synchronisation)."""
    from app.application import ptp_service  # local import: ptp_service uses this module's helpers

    result = {"financial_updated": False, "stale": False, "closed": False, "ptps_changed": 0}
    snap = snap or app.banking.get_account_snapshot(case.account_id, as_of)
    if snap is None:
        return result
    if as_of < case.financial_as_of:
        result["stale"] = True
        return result
    before = audit_view(case)
    changed = (case.dpd, case.bucket, case.overdue_amount, case.outstanding_balance) != (snap.dpd, snap.bucket, snap.overdue_amount,
                                                                                         snap.outstanding_balance)
    now = app.clock.now()
    case.dpd, case.bucket, case.overdue_amount = snap.dpd, snap.bucket, snap.overdue_amount
    case.outstanding_balance, case.balance_as_of = snap.outstanding_balance, snap.balance_as_of
    case.delinquency_snapshot_date, case.financial_as_of, case.financial_synced_at = snap.delinquency_snapshot_date, as_of, now
    computed, prio_gov = policy_gateway.priority(app, snap, db=db, case=case)
    if policy_gateway.escalate_only(case.priority, computed) is not None:  # automatic changes only ever escalate priority
        case.priority = computed.value
        policy_gateway.remember(case, prio_gov)
    if event is not None and (case.last_event_sequence is None or event.account_sequence > case.last_event_sequence):
        case.last_event_sequence = event.account_sequence
    if changed:
        result["financial_updated"] = True
        audit.record(db, ctx, "case.financial_synced", case_id=case.case_id, before=before, after=audit_view(case),
                     details={"financial_as_of": as_of, "snapshot_date": snap.delinquency_snapshot_date},
                     source_event_id=event.event_id if event else None)

    result["ptps_changed"] = ptp_service.evaluate_case(db, app, case, as_of, ctx, source_event_id=event.event_id if event else None)

    reason = closure_reason_for(closure_facts(snap))
    if CaseStatus(case.status) in ACTIVE_STATUSES:
        if reason is None:
            case.cure_detected_at = None  # e.g. a reversal re-opened the arrears: no longer a cure
        else:
            case.cure_detected_at = case.cure_detected_at or now
            if allow_auto_close and policy_gateway.closure_params(app, db, case, snap=snap).auto_close_on_cure:
                close_internal(db, app, case, ctx, reason=reason, note="Closed automatically: the bank reports the arrears cleared"
                               if reason is ClosureReason.CURED else "Closed automatically: the account is closed upstream",
                               as_of=as_of, source_event_id=event.event_id if event else None)
                result["closed"] = True
    if not result["closed"] and CaseStatus(case.status) in ACTIVE_STATUSES and case.assigned_user_id is None:
        from app.application import assignment_service  # a case that has just crossed the DPD threshold gets its agent now

        assignment_service.auto_assign_case(db, app, case, ctx)
    return result


def reconcile_case(db: Session, app: AppContext, case: CollectionCase, ctx: RequestCtx, *, as_of: date | None = None) -> dict[str, Any]:
    return refresh_case(db, app, case, ctx, as_of=as_of or app.clock.business_date())


# ------------------------------------------------------------------------------------------------- close / reopen
def close_internal(db: Session, app: AppContext, case: CollectionCase, ctx: RequestCtx, *, reason: ClosureReason, note: str | None,
                   as_of: date, source_event_id: str | None = None) -> None:
    now = app.clock.now()
    # open PTPs / tasks do not outlive the case (outcomes were evaluated by refresh_case before we got here)
    for ptp in db.scalars(select(PromiseToPay).where(PromiseToPay.case_id == case.case_id, PromiseToPay.status == PtpStatus.ACTIVE.value)):
        ptp.status, ptp.status_reason = PtpStatus.CANCELLED.value, "CASE_CLOSED"
    db.execute(update(CaseTask).where(CaseTask.case_id == case.case_id, CaseTask.status == TaskStatus.PENDING.value)
               .values(status=TaskStatus.CANCELLED.value, outcome="Case closed"))
    before = audit_view(case)
    # closed_* fields are set BEFORE the status change: change_status flushes, and the table's CHECK ties them together
    case.closed_at, case.closure_reason, case.closed_by, case.closed_business_date = now, reason.value, ctx.actor_id, as_of
    case.next_followup_at = None
    change_status(db, case, CaseStatus.CLOSED, ctx, reason=f"{reason.value}: {note}" if note else reason.value,
                  source_event_id=source_event_id, now=now)
    audit.record(db, ctx, "case.closed", case_id=case.case_id, before=before, after={**audit_view(case), "closure_reason": reason.value},
                 details={"note": note}, source_event_id=source_event_id)


def close_case(db: Session, app: AppContext, case: CollectionCase, ctx: RequestCtx, *, reason: ClosureReason, note: str | None) -> None:
    """Manual closure. The latest upstream state is re-read first and the closure must be consistent with it."""
    if CaseStatus(case.status) is CaseStatus.CLOSED:
        raise Conflict("The case is already closed", code="invalid_status_transition")
    as_of = app.clock.business_date()
    snap = app.banking.get_account_snapshot(case.account_id, as_of)
    if snap is None:
        raise Unprocessable("The account could not be found upstream", code="upstream_account_missing")
    refresh_case(db, app, case, ctx, as_of=as_of, snap=snap, allow_auto_close=False)
    try:
        validate_closure(reason, closure_facts(snap))
    except ClosureNotPermitted as exc:
        audit.record_independent(ctx, "case.close_rejected", case_id=case.case_id, details={"reason": reason.value, "why": str(exc)})
        raise Conflict(str(exc), code="closure_not_permitted") from None
    close_internal(db, app, case, ctx, reason=reason, note=note, as_of=as_of)


def mode_off(app: AppContext) -> bool:
    return policy_gateway.mode(app) == "off"


def reopen_internal(db: Session, app: AppContext, case: CollectionCase, ctx: RequestCtx, *, snap: AccountSnapshot, as_of: date,
                    reason: str, source_event_id: str | None = None, reopen_gov: Governed | None = None) -> None:
    other = active_case_for_account(db, case.account_id)
    if other is not None and other.case_id != case.case_id:
        raise Conflict("Another active case already exists for this account", code="active_case_exists",
                       details={"case_id": str(other.case_id)})
    before = {**audit_view(case), "closure_reason": case.closure_reason}
    case.closed_at = case.closure_reason = case.closed_by = case.closed_business_date = None  # before the flushing status change
    change_status(db, case, CaseStatus.OPEN, ctx, reason=reason, source_event_id=source_event_id)
    case.reopen_count += 1
    case.cure_detected_at = None
    case.opening_source = OpeningSource.REOPEN.value
    case.policy_version = app.policy.version if mode_off(app) else case.policy_version
    case.financial_as_of = min(case.financial_as_of, as_of)  # allow the refresh below to apply
    try:
        with db.begin_nested():
            db.flush()
    except IntegrityError:
        raise Conflict("Another active case already exists for this account", code="active_case_exists") from None
    refresh_case(db, app, case, ctx, as_of=as_of, snap=snap, allow_auto_close=False)
    prio, prio_gov = policy_gateway.priority(app, snap, db=db, case=case)
    case.priority = prio.value
    gov = Governed(prio_gov.source, [*(reopen_gov.refs if reopen_gov else []), *prio_gov.refs], prio_gov.note)
    policy_gateway.remember(case, gov)
    if not mode_off(app):
        case.policy_version = gov.version_label(app.policy.version)
    touch(case, app)
    audit.record(db, ctx, "case.reopened", case_id=case.case_id, before=before, after=audit_view(case),
                 details={"reason": reason, **policy_gateway.audit_details(gov)},
                 source_event_id=source_event_id)


def reopen_case(db: Session, app: AppContext, case: CollectionCase, ctx: RequestCtx, *, reason: str) -> None:
    """Manual reopen policy: only a CLOSED case; the bank must currently report the account collection-eligible; and the closure
    must be inside the configured reopen window (older closures need a NEW case via POST /cases)."""
    if CaseStatus(case.status) is not CaseStatus.CLOSED:
        raise Conflict("Only a closed case can be reopened", code="invalid_status_transition")
    as_of = app.clock.business_date()
    snap = app.banking.get_account_snapshot(case.account_id, as_of)
    window = policy_gateway.closure_params(app, db, case, snap=snap, closed_on=case.closed_business_date)
    if case.closed_business_date is not None and (as_of - case.closed_business_date).days > window.reopen_window_days:
        raise Conflict(f"The case was closed more than {window.reopen_window_days} days ago; create a new case instead",
                       code="reopen_window_expired")
    if snap is None or not is_eligible(app, snap):
        raise Conflict("The account is not currently collection-eligible, so there is nothing to reopen",
                       code="reopen_not_permitted")
    lock_account(db, case.account_id)
    reopen_internal(db, app, case, ctx, snap=snap, as_of=as_of, reason=reason, reopen_gov=window.governed)


# ------------------------------------------------------------------------------------------------------- updates
def update_case(db: Session, app: AppContext, case: CollectionCase, ctx: RequestCtx, *, status: CaseStatus | None,
                priority: Priority | None, reason: str | None) -> None:
    from app.domain.state_machine import PATCHABLE

    if CaseStatus(case.status) is CaseStatus.CLOSED:
        raise Conflict("A closed case cannot be modified; reopen it first", code="case_closed")
    before = audit_view(case)
    if status is not None and status.value != case.status:
        if (CaseStatus(case.status), status) not in PATCHABLE:
            raise Conflict(f"Cannot move a case from {case.status} to {status} with this operation", code="invalid_status_transition")
        change_status(db, case, status, ctx, reason=reason)
    if priority is not None and priority.value != case.priority:
        case.priority = priority.value
        audit.record(db, ctx, "case.priority_changed", case_id=case.case_id, before={"priority": before["priority"]},
                     after={"priority": priority.value}, details={"reason": reason})
    touch(case, app)


def recompute_next_followup(db: Session, case: CollectionCase) -> None:
    case.next_followup_at = db.scalar(select(func.min(CaseTask.due_at)).where(CaseTask.case_id == case.case_id,
                                                                              CaseTask.status == TaskStatus.PENDING.value))


def decimal_money(v: Decimal | None) -> str | None:
    return None if v is None else f"{v:.2f}"
