from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_app_ctx, get_caller, pagination
from app.application import (
    assignment_service,
    case_service,
    escalation_service,
    interaction_service,
    ptp_service,
    queries,
    task_service,
)
from app.application.authz import Caller, authorize_attrs, authorize_case, require_permission
from app.application.common import AppContext
from app.core.database import get_db
from app.core.exceptions import Conflict, Unprocessable
from app.domain.enums import CaseStatus, OpeningSource, Perm, Priority
from app.domain.policy import portfolio_for
from app.domain.routing import match_route
from app.schemas.cases import (
    AssignableUser,
    AssignmentOut,
    AssignRequest,
    CaseCreate,
    CaseDetail,
    CaseOut,
    CasePatch,
    CloseRequest,
    EscalateRequest,
    EscalationOut,
    HistoryOut,
    InteractionCreate,
    InteractionOut,
    PtpCreate,
    PtpOut,
    RecoveryReviewRequest,
    ReopenRequest,
    TaskCreate,
    TaskOut,
    case_out,
    task_out,
)
from app.schemas.common import ERROR_RESPONSES, Page

router = APIRouter(prefix="/cases", tags=["Cases"], responses=ERROR_RESPONSES)


def _detail(db: Session, app: AppContext, case) -> CaseDetail:
    parts = queries.detail_parts(db, case)
    now = app.clock.now()
    return CaseDetail(**case_out(case).model_dump(), interactions=parts["interactions"], ptps=parts["ptps"],
                      tasks=[task_out(t, now) for t in parts["tasks"]], escalations=parts["escalations"],
                      assignments=parts["assignments"], demo_payments_enabled=app.settings.demo_payments_available)


def _load(db: Session, app: AppContext, caller: Caller, case_id: uuid.UUID, perms, *, lock: bool = False):
    case = case_service.get_case(db, case_id, lock=lock)
    authorize_case(app, caller, case, perms)
    return case


# ----------------------------------------------------------------------------------------------------------- queries
@router.get("", response_model=Page[CaseOut], summary="List / search cases (work queues)")
def list_cases(
    view: Literal["all", "my", "team", "unassigned", "escalated", "closed", "followup_due"] = Query("all", description="Work-queue preset"),
    status: list[CaseStatus] | None = Query(None),
    bucket: list[str] | None = Query(None, description="CURRENT, DPD_1_30, DPD_31_60, DPD_61_90, DPD_90_PLUS"),
    product_category: list[str] | None = Query(None, description="PERSONAL_LOAN, CREDIT_CARD, ASSET_FINANCING"),
    priority: list[Priority] | None = Query(None), branch_id: str | None = Query(None, max_length=64),
    team_id: str | None = Query(None, max_length=64), assigned_user_id: uuid.UUID | None = None,
    dpd_min: int | None = Query(None, ge=0), dpd_max: int | None = Query(None, ge=0), followup_before: datetime | None = None,
    q: str | None = Query(None, max_length=80, description="Case number, account number, customer ref or name"),
    sort: Literal["priority", "opened_at", "dpd", "overdue_amount", "outstanding_balance", "next_followup_at", "last_activity_at",
                  "case_number", "customer_name"] = "priority",
    direction: Literal["asc", "desc"] = "desc", page: tuple[int, int] = Depends(pagination),
    caller: Caller = Depends(get_caller), app: AppContext = Depends(get_app_ctx), db: Session = Depends(get_db),
):
    if not any(caller.access.has(p) for p in Perm.READ_ANY):
        require_permission(caller, Perm.READ_ASSIGNED)  # records the denial and raises 403
    f = queries.CaseFilters(view=view, status=[s.value for s in status] if status else None, bucket=bucket, product_category=product_category,
                            priority=[p.value for p in priority] if priority else None, branch_id=branch_id, team_id=team_id,
                            assigned_user_id=assigned_user_id, dpd_min=dpd_min, dpd_max=dpd_max, q=q, followup_before=followup_before,
                            sort=sort, direction=direction, limit=page[0], offset=page[1])
    items, total = queries.list_cases(db, app, caller, f)
    out = [case_out(c) for c in items]
    _name_assignees(app, caller, out)
    return Page(items=out, total=total, limit=page[0], offset=page[1])


def _name_assignees(app: AppContext, caller: Caller, cases: list[CaseOut]) -> None:
    """Best effort: put the assignee's display name on each assigned case (looked up once per team through IAM, with the caller's own rights).
    A supervisor keeps seeing a case after handing it to an agent; this tells them who has it. Never fails the list."""
    names: dict[uuid.UUID, str] = {}
    for team in {c.ownership.assigned_team_id for c in cases if c.ownership.assigned_user_id and c.ownership.assigned_team_id}:
        try:
            for m in app.iam.team_members(caller.principal.token, team):
                names[uuid.UUID(m["user_id"])] = m.get("display_name") or m.get("username") or ""
        except Exception:  # noqa: BLE001  names are a convenience; the list must still load
            continue
    for c in cases:
        if c.ownership.assigned_user_id:
            c.ownership.assigned_user_name = names.get(c.ownership.assigned_user_id) or None


@router.get("/{case_id}", response_model=CaseDetail, summary="Case details")
def get_case(case_id: uuid.UUID, caller: Caller = Depends(get_caller), app: AppContext = Depends(get_app_ctx), db: Session = Depends(get_db)):
    case = _load(db, app, caller, case_id, Perm.READ_ANY)
    return _detail(db, app, case)


@router.get("/{case_id}/policy-recommendation", summary="Advisory strategy / escalation / follow-up recommendation from the governed policy")
def policy_recommendation(case_id: uuid.UUID, caller: Caller = Depends(get_caller), app: AppContext = Depends(get_app_ctx),
                          db: Session = Depends(get_db)):
    """Advisory only: nothing is executed and no case state changes. When the Policy & Strategy service is off or unavailable the response says
    `available: false` with the reason, so the UI can state that no recommendation is available instead of guessing."""
    from app.application import policy_gateway

    case = _load(db, app, caller, case_id, Perm.READ_ANY)
    return policy_gateway.recommendation(app, db, case)


@router.get("/{case_id}/history", response_model=HistoryOut, summary="Lifecycle and audit history")
def get_history(case_id: uuid.UUID, page: tuple[int, int] = Depends(pagination), caller: Caller = Depends(get_caller),
                app: AppContext = Depends(get_app_ctx), db: Session = Depends(get_db)):
    _load(db, app, caller, case_id, Perm.READ_ANY)
    return queries.history(db, case_id, page[0], page[1])


@router.get("/{case_id}/assignable-users", response_model=list[AssignableUser], summary="Team members the case can be assigned to")
def assignable(case_id: uuid.UUID, caller: Caller = Depends(get_caller), app: AppContext = Depends(get_app_ctx), db: Session = Depends(get_db)):
    return assignment_service.assignable_users(app, caller, case_service.get_case(db, case_id))


@router.get("/{case_id}/assignments", response_model=list[AssignmentOut], summary="Assignment history")
def get_assignments(case_id: uuid.UUID, caller: Caller = Depends(get_caller), app: AppContext = Depends(get_app_ctx), db: Session = Depends(get_db)):
    _load(db, app, caller, case_id, Perm.READ_ANY)
    return queries.detail_parts(db, case_service.get_case(db, case_id))["assignments"]


# ---------------------------------------------------------------------------------------------------------- commands
@router.post("", response_model=CaseDetail, status_code=201, summary="Create a case for an eligible account")
def create_case(body: CaseCreate, caller: Caller = Depends(get_caller), app: AppContext = Depends(get_app_ctx), db: Session = Depends(get_db)):
    """Verifies eligibility against the authoritative banking source first. If the account already has an active case the
    request is rejected with 409 (one active case per account)."""
    as_of = app.clock.business_date()
    snap = app.banking.get_account_snapshot(body.account_id, as_of)
    if snap is None:
        raise Unprocessable("Account not found upstream", code="account_not_found")
    existing = case_service.active_case_for_account(db, body.account_id)
    if existing is not None:
        authorize_case(app, caller, existing, Perm.CREATE)
        raise Conflict("The account already has an active collection case", code="case_exists", details={"case_id": str(existing.case_id)})
    if not case_service.is_eligible(app, snap):
        raise case_service.NotEligible("The account is not collection-eligible according to the banking system")
    target = match_route(case_service.routing_rules(db), bank_branch_code=snap.bank_branch_code, city=snap.city,
                         product_category=snap.product_category, dpd=snap.dpd)
    authorize_attrs(app, caller, Perm.CREATE, {"assigned_user_id": None, "assigned_team_id": target.team_id if target else None,
                                               "branch_id": target.branch_id if target else None, "region_id": target.region_id if target else None,
                                               "portfolio_id": portfolio_for(snap.product_category)})
    case, how = case_service.open_case_from_snapshot(db, app, snap, caller.ctx, source=OpeningSource.MANUAL, as_of=as_of)
    if how == "existing":
        raise Conflict("The account already has an active collection case", code="case_exists", details={"case_id": str(case.case_id)})
    return _detail(db, app, case)


@router.patch("/{case_id}", response_model=CaseDetail, summary="Update permitted case fields (priority; OPEN <-> IN_PROGRESS)")
def patch_case(case_id: uuid.UUID, body: CasePatch, caller: Caller = Depends(get_caller), app: AppContext = Depends(get_app_ctx),
               db: Session = Depends(get_db)):
    case = _load(db, app, caller, case_id, Perm.UPDATE, lock=True)
    case_service.update_case(db, app, case, caller.ctx, status=body.status, priority=body.priority, reason=body.reason)
    return _detail(db, app, case)


@router.post("/{case_id}/assign", response_model=CaseDetail, summary="Assign, reassign or unassign a case")
def assign(case_id: uuid.UUID, body: AssignRequest, caller: Caller = Depends(get_caller), app: AppContext = Depends(get_app_ctx),
           db: Session = Depends(get_db)):
    case = case_service.get_case(db, case_id, lock=True)
    assignment_service.assign_case(db, app, caller, case, user_id=body.assigned_user_id, team_id=body.assigned_team_id, reason=body.reason)
    return _detail(db, app, case)


@router.get("/{case_id}/interactions", response_model=list[InteractionOut], summary="Interaction history")
def list_interactions(case_id: uuid.UUID, caller: Caller = Depends(get_caller), app: AppContext = Depends(get_app_ctx),
                      db: Session = Depends(get_db)):
    _load(db, app, caller, case_id, Perm.READ_ANY)
    return queries.detail_parts(db, case_service.get_case(db, case_id))["interactions"]


@router.post("/{case_id}/interactions", response_model=InteractionOut, status_code=201, summary="Record a customer interaction")
def create_interaction(case_id: uuid.UUID, body: InteractionCreate, caller: Caller = Depends(get_caller), app: AppContext = Depends(get_app_ctx),
                       db: Session = Depends(get_db)):
    case = _load(db, app, caller, case_id, Perm.INTERACTION_CREATE, lock=True)
    return interaction_service.record_interaction(db, app, case, caller.ctx, channel=body.channel, outcome=body.outcome, notes=body.notes,
                                                  contacted_at=body.contacted_at, follow_up_action=body.follow_up_action,
                                                  next_follow_up_at=body.next_follow_up_at)


@router.get("/{case_id}/ptps", response_model=list[PtpOut], summary="Promise-to-pay records")
def list_ptps(case_id: uuid.UUID, caller: Caller = Depends(get_caller), app: AppContext = Depends(get_app_ctx), db: Session = Depends(get_db)):
    _load(db, app, caller, case_id, (Perm.PTP_READ,))
    return queries.detail_parts(db, case_service.get_case(db, case_id))["ptps"]


@router.post("/{case_id}/ptps", response_model=PtpOut, status_code=201, summary="Create a promise to pay")
def create_ptp(case_id: uuid.UUID, body: PtpCreate, caller: Caller = Depends(get_caller), app: AppContext = Depends(get_app_ctx),
               db: Session = Depends(get_db)):
    case = _load(db, app, caller, case_id, Perm.PTP_CREATE, lock=True)
    return ptp_service.create_ptp(db, app, case, caller.ctx, amount=body.promised_amount, promise_date=body.promise_date, notes=body.notes)


@router.get("/{case_id}/tasks", response_model=list[TaskOut], summary="Follow-up tasks")
def list_tasks(case_id: uuid.UUID, caller: Caller = Depends(get_caller), app: AppContext = Depends(get_app_ctx), db: Session = Depends(get_db)):
    _load(db, app, caller, case_id, Perm.READ_ANY)
    now = app.clock.now()
    return [task_out(t, now) for t in queries.detail_parts(db, case_service.get_case(db, case_id))["tasks"]]


@router.post("/{case_id}/tasks", response_model=TaskOut, status_code=201, summary="Schedule a follow-up task")
def create_task(case_id: uuid.UUID, body: TaskCreate, caller: Caller = Depends(get_caller), app: AppContext = Depends(get_app_ctx),
                db: Session = Depends(get_db)):
    case = _load(db, app, caller, case_id, Perm.TASK_MANAGE, lock=True)
    assignee = body.assigned_user_id or caller.user_id
    task = task_service.create_task(
        db, app, case, caller.ctx, task_type=body.task_type, title=body.title, notes=body.notes, due_at=body.due_at, assigned_user_id=assignee,
        validate_assignee_fn=(None if assignee == caller.user_id else
                              lambda uid: assignment_service.validate_assignee(app, caller, case, uid)))
    return task_out(task, app.clock.now())


@router.post("/{case_id}/escalate", response_model=CaseDetail, summary="Escalate a case")
def escalate(case_id: uuid.UUID, body: EscalateRequest, caller: Caller = Depends(get_caller), app: AppContext = Depends(get_app_ctx),
             db: Session = Depends(get_db)):
    case = case_service.get_case(db, case_id, lock=True)
    escalation_service.escalate(db, app, caller, case, destination=body.destination, reason=body.reason, to_team_id=body.to_team_id,
                                to_user_id=body.to_user_id)
    return _detail(db, app, case)


@router.get("/{case_id}/escalations", response_model=list[EscalationOut], summary="Escalation history")
def list_escalations(case_id: uuid.UUID, caller: Caller = Depends(get_caller), app: AppContext = Depends(get_app_ctx), db: Session = Depends(get_db)):
    _load(db, app, caller, case_id, Perm.READ_ANY)
    return queries.detail_parts(db, case_service.get_case(db, case_id))["escalations"]


@router.post("/{case_id}/recovery-review", response_model=CaseDetail, summary="Recovery officer: accept or return a recovery / legal referral")
def recovery_review(case_id: uuid.UUID, body: RecoveryReviewRequest, caller: Caller = Depends(get_caller), app: AppContext = Depends(get_app_ctx),
                    db: Session = Depends(get_db)):
    case = case_service.get_case(db, case_id, lock=True)
    escalation_service.recovery_review(db, app, caller, case, decision=body.decision, note=body.note)
    return _detail(db, app, case)


@router.post("/{case_id}/close", response_model=CaseDetail, summary="Close a case (validated against the bank's current state)")
def close(case_id: uuid.UUID, body: CloseRequest, caller: Caller = Depends(get_caller), app: AppContext = Depends(get_app_ctx),
          db: Session = Depends(get_db)):
    case = _load(db, app, caller, case_id, Perm.CLOSE, lock=True)
    case_service.close_case(db, app, case, caller.ctx, reason=body.reason, note=body.note)
    return _detail(db, app, case)


@router.post("/{case_id}/reopen", response_model=CaseDetail, summary="Reopen a closed case (policy-controlled)")
def reopen(case_id: uuid.UUID, body: ReopenRequest, caller: Caller = Depends(get_caller), app: AppContext = Depends(get_app_ctx),
           db: Session = Depends(get_db)):
    case = _load(db, app, caller, case_id, Perm.REOPEN, lock=True)
    case_service.reopen_case(db, app, case, caller.ctx, reason=body.reason)
    return _detail(db, app, case)


@router.post("/{case_id}/reconcile", response_model=CaseDetail, summary="Refresh the case from the authoritative banking state")
def reconcile(case_id: uuid.UUID, caller: Caller = Depends(get_caller), app: AppContext = Depends(get_app_ctx), db: Session = Depends(get_db)):
    case = _load(db, app, caller, case_id, Perm.UPDATE, lock=True)
    case_service.reconcile_case(db, app, case, caller.ctx)
    return _detail(db, app, case)
