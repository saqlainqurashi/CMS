"""Assignment and reassignment. Assignees are IAM user UUIDs (NOT the seeder's agent ids). The assignee is validated through IAM:
an authorization check proves the user exists, is active and holds case-handling rights, and (by default) the caller's own IAM
rights are used to confirm the assignee belongs to the case's team."""
from __future__ import annotations

import logging
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.application import audit, case_service
from app.application.authz import Caller, authorize_case
from app.application.common import AppContext, RequestCtx, resource_attrs
from app.core.exceptions import AuthorizationUnavailable, Conflict, Unprocessable
from app.domain.enums import ACTIVE_STATUSES, AssignmentType, CaseStatus, Perm
from app.infrastructure.models import CollectionCase


def validate_assignee(app: AppContext, caller: Caller | None, case: CollectionCase, assignee: uuid.UUID, *, require_perm: str = Perm.READ_ASSIGNED,
                      check_team: bool = True) -> None:
    if app.iam is None:
        raise AuthorizationUnavailable("Authorization service is not configured")
    attrs = {**resource_attrs(case), "assigned_user_id": str(assignee)}
    decision = app.iam.check(user_id=assignee, permission=require_perm, resource=attrs)
    if not decision.allowed:
        raise Unprocessable("The selected user cannot work collection cases", code="invalid_assignee")
    if check_team and case.assigned_team_id and caller is not None and app.settings.require_team_membership_for_assignment:
        members = app.iam.team_member_ids(caller.principal.token, case.assigned_team_id)
        if assignee not in members:
            raise Unprocessable("The selected user is not an active member of the case's team", code="assignee_not_in_team")


def assign_case(db: Session, app: AppContext, caller: Caller, case: CollectionCase, *, user_id: uuid.UUID | None, team_id: str | None,
                reason: str | None) -> CollectionCase:
    if CaseStatus(case.status) not in ACTIVE_STATUSES:
        raise Conflict("A closed case cannot be assigned", code="case_closed")
    ctx: RequestCtx = caller.ctx
    authorize_case(app, caller, case, Perm.ASSIGN)  # authority over the case where it is today
    prev_user, prev_team = case.assigned_user_id, case.assigned_team_id
    if team_id is not None and team_id != case.assigned_team_id:
        # moving a case to another team also requires authority over the destination team
        authorize_case(app, caller, case, Perm.ASSIGN, override={"assigned_team_id": team_id})
        case.assigned_team_id = team_id
    if user_id is not None:
        validate_assignee(app, caller, case, user_id)
    elif user_id is None and prev_user is None and team_id is None:
        raise Unprocessable("Nothing to change", code="no_change")
    if user_id == prev_user and case.assigned_team_id == prev_team:
        raise Unprocessable("The case is already assigned that way", code="no_change")
    case.assigned_user_id = user_id
    kind = (AssignmentType.UNASSIGN if user_id is None else AssignmentType.REASSIGN if prev_user is not None
            else AssignmentType.INITIAL if not _ever_assigned(db, case) else AssignmentType.MANUAL)
    db.flush()
    case_service.record_assignment(db, case, ctx, kind, prev_user=prev_user, prev_team=prev_team, reason=reason)
    if user_id is None and CaseStatus(case.status) is CaseStatus.IN_PROGRESS:
        case_service.change_status(db, case, CaseStatus.OPEN, ctx, reason="Returned to the queue (unassigned)")
    action = {AssignmentType.UNASSIGN: "case.unassigned", AssignmentType.REASSIGN: "case.reassigned"}.get(kind, "case.assigned")
    audit.record(db, ctx, action, case_id=case.case_id,
                 before={"assigned_user_id": prev_user, "assigned_team_id": prev_team},
                 after={"assigned_user_id": user_id, "assigned_team_id": case.assigned_team_id}, details={"reason": reason})
    case_service.touch(case, app)
    return case


def _ever_assigned(db: Session, case: CollectionCase) -> bool:
    from sqlalchemy import select

    from app.infrastructure.models import CaseAssignment

    return db.scalar(select(CaseAssignment.id).where(CaseAssignment.case_id == case.case_id,
                                                     CaseAssignment.assigned_user_id.is_not(None)).limit(1)) is not None


def assignable_users(app: AppContext, caller: Caller, case: CollectionCase) -> list[dict]:
    """Team members who may be given this case: active in the case's team AND holding case-handling rights (verified through IAM)."""
    authorize_case(app, caller, case, Perm.ASSIGN)
    if app.iam is None:
        raise AuthorizationUnavailable("Authorization service is not configured")
    if not case.assigned_team_id:
        return []
    out = []
    for m in app.iam.team_members(caller.principal.token, case.assigned_team_id):
        uid = uuid.UUID(m["user_id"])
        attrs = {**resource_attrs(case), "assigned_user_id": str(uid)}
        if app.iam.check(user_id=uid, permission=Perm.READ_ASSIGNED, resource=attrs).allowed:
            out.append({"user_id": uid, "username": m.get("username"), "display_name": m.get("display_name") or m.get("username"),
                        "member_role": m.get("member_role")})
    return out


log = logging.getLogger("collections.assignment")
AGENT_ROLE = "MEMBER"  # IAM team member_role of working agents; LEAD (supervisors) are never auto-assigned


def auto_assign_case(db: Session, app: AppContext, case: CollectionCase, ctx: RequestCtx) -> uuid.UUID | None:
    """Once a case is at DPD >= AUTO_ASSIGN_MIN_DPD (8), give an unassigned, routed case to the least-loaded agent of its team (fewest active cases; ties broken by user id so the result is
    deterministic). Every candidate is verified through IAM to hold case-handling rights over THIS case. Never raises: any problem (IAM down,
    no agent in the team) leaves the case in the team's Unassigned queue for a supervisor, exactly as before."""
    if not app.settings.auto_assign_enabled or app.iam is None or case.assigned_user_id is not None or not case.assigned_team_id:
        return None
    if CaseStatus(case.status) not in ACTIVE_STATUSES or case.dpd < app.settings.auto_assign_min_dpd:
        return None  # early delinquency (DPD 1-7 by default) is automated follow-up only: no agent yet
    from app.infrastructure.models import CaseAssignment

    if db.scalar(select(CaseAssignment.id).where(CaseAssignment.case_id == case.case_id,
                                                 CaseAssignment.assignment_type == AssignmentType.UNASSIGN.value).limit(1)) is not None:
        return None  # a person deliberately took this case off its owner: do not override that decision automatically
    try:
        candidates: list[uuid.UUID] = []
        for m in app.iam.service_team_members(case.assigned_team_id):
            if m.get("member_role") != AGENT_ROLE:
                continue
            uid = uuid.UUID(m["user_id"])
            if app.iam.check(user_id=uid, permission=Perm.READ_ASSIGNED, resource={**resource_attrs(case), "assigned_user_id": str(uid)}).allowed:
                candidates.append(uid)
        if not candidates:
            log.info("auto-assign: no eligible agent in %s for %s", case.assigned_team_id, case.case_number)
            return None
        load = dict(db.execute(select(CollectionCase.assigned_user_id, func.count()).where(
            CollectionCase.assigned_user_id.in_(candidates), CollectionCase.status.in_([s.value for s in ACTIVE_STATUSES]))
            .group_by(CollectionCase.assigned_user_id)).all())
        chosen = min(candidates, key=lambda u: (load.get(u, 0), str(u)))
    except Exception as exc:  # noqa: BLE001 - assignment is best-effort; the case itself must always be created
        log.warning("auto-assign skipped for %s: %s", case.case_number, type(exc).__name__)
        return None
    prev_team = case.assigned_team_id
    case.assigned_user_id = chosen
    db.flush()
    case_service.record_assignment(db, case, ctx, AssignmentType.INITIAL, prev_user=None, prev_team=prev_team,
                                   reason=f"Auto-assigned to the least-loaded agent ({load.get(chosen, 0)} active case(s) before this one)")
    audit.record(db, ctx, "case.auto_assigned", case_id=case.case_id, before={"assigned_user_id": None, "assigned_team_id": prev_team},
                 after={"assigned_user_id": chosen, "assigned_team_id": prev_team}, details={"strategy": "least_loaded"})
    case_service.touch(case, app)
    return chosen
