"""Item-level endpoints addressed by their own id: /ptps/{id}, /tasks/{id}, /dashboard/summary."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_app_ctx, get_caller
from app.application import assignment_service, case_service, ptp_service, queries, task_service
from app.application.authz import Caller, authorize_case, require_permission
from app.application.common import AppContext
from app.core.database import get_db
from app.domain.enums import Perm
from app.schemas.cases import PtpOut, PtpPatch, TaskOut, TaskPatch, task_out
from app.schemas.common import ERROR_RESPONSES

ptps = APIRouter(prefix="/ptps", tags=["Promises to Pay"], responses=ERROR_RESPONSES)
tasks = APIRouter(prefix="/tasks", tags=["Tasks"], responses=ERROR_RESPONSES)
dashboard = APIRouter(prefix="/dashboard", tags=["Dashboard"], responses=ERROR_RESPONSES)


@ptps.patch("/{ptp_id}", response_model=PtpOut, summary="Update or cancel an ACTIVE promise to pay")
def patch_ptp(ptp_id: uuid.UUID, body: PtpPatch, caller: Caller = Depends(get_caller), app: AppContext = Depends(get_app_ctx),
              db: Session = Depends(get_db)):
    ptp = ptp_service.get_ptp(db, ptp_id)
    case = case_service.get_case(db, ptp.case_id, lock=True)
    authorize_case(app, caller, case, Perm.PTP_UPDATE)
    ptp = ptp_service.get_ptp(db, ptp_id, lock=True)
    return ptp_service.update_ptp(db, app, case, ptp, caller.ctx, promised_amount=body.promised_amount, promise_date=body.promise_date,
                                  notes=body.notes, cancel_reason=body.cancel_reason)


@ptps.post("/{ptp_id}/demo-payment", response_model=PtpOut, summary="Demo only: confirm a synthetic payment for an active promise")
def confirm_demo_payment(ptp_id: uuid.UUID, caller: Caller = Depends(get_caller), app: AppContext = Depends(get_app_ctx),
                         db: Session = Depends(get_db)):
    from app.core.exceptions import NotFound

    if not app.settings.demo_payments_available:
        raise NotFound("Demo payment confirmation is unavailable")
    ptp = ptp_service.get_ptp(db, ptp_id)
    case = case_service.get_case(db, ptp.case_id, lock=True)
    authorize_case(app, caller, case, Perm.PTP_UPDATE)
    ptp = ptp_service.get_ptp(db, ptp_id, lock=True)
    return ptp_service.confirm_demo_payment(db, app, case, ptp, caller.ctx)


@tasks.patch("/{task_id}", response_model=TaskOut, summary="Complete, cancel or edit a follow-up task")
def patch_task(task_id: uuid.UUID, body: TaskPatch, caller: Caller = Depends(get_caller), app: AppContext = Depends(get_app_ctx),
               db: Session = Depends(get_db)):
    task = task_service.get_task(db, task_id)
    case = case_service.get_case(db, task.case_id, lock=True)
    authorize_case(app, caller, case, Perm.TASK_MANAGE)
    task = task_service.get_task(db, task_id, lock=True)
    task = task_service.update_task(
        db, app, case, task, caller.ctx, status=body.status, outcome=body.outcome, due_at=body.due_at, title=body.title, notes=body.notes,
        assigned_user_id=body.assigned_user_id, set_assignee="assigned_user_id" in body.model_fields_set,
        validate_assignee_fn=lambda uid: assignment_service.validate_assignee(app, caller, case, uid))
    return task_out(task, app.clock.now())


@dashboard.get("/summary", summary="Operational summary for the cases the caller may read")
def summary(caller: Caller = Depends(get_caller), app: AppContext = Depends(get_app_ctx), db: Session = Depends(get_db)):
    if not any(caller.access.has(p) for p in Perm.READ_ANY):
        require_permission(caller, Perm.READ_ASSIGNED)
    return queries.summary(db, app, caller)
