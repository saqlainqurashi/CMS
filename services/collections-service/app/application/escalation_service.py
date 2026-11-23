"""Case escalation. Escalation hands the case to a supervisor / manager / recovery-legal owner and records the move. It never
starts a legal or recovery ACTION: recovery work begins only when an authorised recovery officer acts on the case."""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.application import assignment_service, audit, case_service
from app.application.authz import Caller, authorize_case
from app.application.common import AppContext
from app.core.exceptions import Conflict, Unprocessable
from app.domain.enums import ACTIVE_STATUSES, AssignmentType, CaseStatus, EscalationDestination, Perm, RecoveryDecision
from app.domain.routing import resolve_escalation_target
from app.infrastructure.models import CollectionCase, Escalation


def escalate(db: Session, app: AppContext, caller: Caller, case: CollectionCase, *, destination: EscalationDestination, reason: str,
             to_team_id: str | None, to_user_id: uuid.UUID | None) -> Escalation:
    if CaseStatus(case.status) not in ACTIVE_STATUSES:
        raise Conflict("A closed case cannot be escalated", code="case_closed")
    ctx = caller.ctx
    authorize_case(app, caller, case, Perm.ESCALATE)
    if app.settings.escalation_requires_reason and not reason.strip():
        raise Unprocessable("A reason is required", code="reason_required")
    target = resolve_escalation_target(destination, case_team_id=case.assigned_team_id, requested_team_id=to_team_id,
                                       requested_user_id=str(to_user_id) if to_user_id else None)
    if target.requires_user and to_user_id is None:
        raise Unprocessable("Recovery / legal escalations must name the receiving officer", code="recipient_required")
    if destination is EscalationDestination.OTHER and target.team_id is None and to_user_id is None:
        raise Unprocessable("Escalations to other teams need a destination team or user", code="recipient_required")
    previous_status, prev_user, prev_team = case.status, case.assigned_user_id, case.assigned_team_id
    if to_user_id is not None:
        perm = Perm.READ_ASSIGNED
        if destination is EscalationDestination.RECOVERY_LEGAL:
            perm = "recovery.read"
        assignment_service.validate_assignee(app, caller, case, to_user_id, require_perm=perm,
                                             check_team=destination is not EscalationDestination.RECOVERY_LEGAL
                                             and (target.team_id or "") == (case.assigned_team_id or ""))
    # ESCALATED -> ESCALATED is not a valid transition: re-escalating needs the case to be accepted/returned first
    case_service.change_status(db, case, CaseStatus.ESCALATED, ctx, reason=f"Escalated to {destination.value}: {reason}")
    if target.team_id is not None:
        case.assigned_team_id = target.team_id
    case.assigned_user_id = to_user_id  # supervisor/manager escalations without a named user return the case to the team queue
    esc = Escalation(case_id=case.case_id, destination_type=destination.value, from_team_id=prev_team, to_team_id=case.assigned_team_id,
                     to_user_id=to_user_id, reason=reason.strip(), escalated_by=ctx.actor_id, previous_status=previous_status,
                     resulting_status=CaseStatus.ESCALATED.value)
    db.add(esc)
    db.flush()
    case_service.record_assignment(db, case, ctx, AssignmentType.ESCALATION, prev_user=prev_user, prev_team=prev_team,
                                   reason=f"Escalated to {destination.value}")
    audit.record(db, ctx, "case.escalated", case_id=case.case_id, before={"status": previous_status, "assigned_team_id": prev_team,
                                                                           "assigned_user_id": prev_user},
                 after={"status": CaseStatus.ESCALATED.value, "assigned_team_id": case.assigned_team_id, "assigned_user_id": to_user_id},
                 details={"destination": destination.value, "escalation_id": esc.escalation_id})
    case_service.touch(case, app)
    return esc


def recovery_review(db: Session, app: AppContext, caller: Caller, case: CollectionCase, *, decision: RecoveryDecision, note: str) -> None:
    """The recovery officer's decision on a referral (`recovery.review`, authorised by IAM against THIS case).

    ACCEPT: ESCALATED -> IN_PROGRESS, the case stays with the officer.   RETURN: back to the collections team's queue (OPEN, unassigned).
    This records a decision and its reason; it starts no legal or recovery action and moves no money."""
    ctx = caller.ctx
    authorize_case(app, caller, case, Perm.RECOVERY_REVIEW)
    status = CaseStatus(case.status)
    latest = db.scalars(select(Escalation).where(Escalation.case_id == case.case_id).order_by(Escalation.escalated_at.desc()).limit(1)).first()
    is_referral = latest is not None and latest.destination_type == EscalationDestination.RECOVERY_LEGAL.value
    if latest is None or not is_referral or status not in (CaseStatus.ESCALATED, CaseStatus.IN_PROGRESS):
        raise Conflict("This case is not an open recovery / legal referral", code="not_a_recovery_referral")
    if decision is RecoveryDecision.ACCEPT and status is not CaseStatus.ESCALATED:
        raise Conflict("This referral has already been accepted", code="already_accepted")
    before = {"status": status.value, "assigned_team_id": case.assigned_team_id, "assigned_user_id": case.assigned_user_id}
    if decision is RecoveryDecision.ACCEPT:
        case_service.change_status(db, case, CaseStatus.IN_PROGRESS, ctx, reason=f"Recovery referral accepted: {note}")
        action = "case.recovery_accepted"
    else:
        prev_user, prev_team = case.assigned_user_id, case.assigned_team_id
        case.assigned_user_id = None
        case.assigned_team_id = latest.from_team_id or case.assigned_team_id
        case_service.change_status(db, case, CaseStatus.OPEN, ctx, reason=f"Returned to collections by recovery: {note}")
        case_service.record_assignment(db, case, ctx, AssignmentType.UNASSIGN, prev_user=prev_user, prev_team=prev_team,
                                       reason="Returned to the collections team by the recovery officer")
        action = "case.recovery_returned"
    audit.record(db, ctx, action, case_id=case.case_id, before=before,
                 after={"status": case.status, "assigned_team_id": case.assigned_team_id, "assigned_user_id": case.assigned_user_id},
                 details={"decision": decision.value, "note": note, "escalation_id": latest.escalation_id})
    case_service.touch(case, app)
