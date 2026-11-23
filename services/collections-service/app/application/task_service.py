"""Follow-up tasks."""
from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.application import audit, case_service
from app.application.common import AppContext, RequestCtx
from app.core.exceptions import Conflict, NotFound, Unprocessable
from app.domain.enums import ACTIVE_STATUSES, CaseStatus, TaskStatus, TaskType
from app.infrastructure.models import CaseTask, CollectionCase


def get_task(db: Session, task_id: uuid.UUID, *, lock: bool = False) -> CaseTask:
    stmt = select(CaseTask).where(CaseTask.task_id == task_id)
    task = db.scalar(stmt.with_for_update() if lock else stmt)
    if task is None:
        raise NotFound("Task not found")
    return task


def is_overdue(task: CaseTask, now: datetime) -> bool:
    return task.status == TaskStatus.PENDING.value and task.due_at < now


def create_task(db: Session, app: AppContext, case: CollectionCase, ctx: RequestCtx, *, task_type: TaskType, title: str, notes: str | None,
                due_at: datetime, assigned_user_id: uuid.UUID | None, validate_assignee_fn: Callable[[uuid.UUID], None] | None) -> CaseTask:
    if CaseStatus(case.status) not in ACTIVE_STATUSES:
        raise Conflict("Tasks can only be scheduled on an active case", code="case_closed")
    if assigned_user_id is not None and validate_assignee_fn is not None:
        validate_assignee_fn(assigned_user_id)
    task = CaseTask(case_id=case.case_id, task_type=task_type.value, title=title, notes=notes or None, assigned_user_id=assigned_user_id,
                    due_at=due_at, status=TaskStatus.PENDING.value, created_by=ctx.actor_id)
    db.add(task)
    db.flush()
    case_service.recompute_next_followup(db, case)
    audit.record(db, ctx, "task.created", case_id=case.case_id,
                 after={"task_id": task.task_id, "type": task_type.value, "due_at": due_at, "assigned_user_id": assigned_user_id})
    case_service.touch(case, app)
    return task


def update_task(db: Session, app: AppContext, case: CollectionCase, task: CaseTask, ctx: RequestCtx, *, status: TaskStatus | None,
                outcome: str | None, due_at: datetime | None, title: str | None, notes: str | None, assigned_user_id: uuid.UUID | None,
                set_assignee: bool, validate_assignee_fn: Callable[[uuid.UUID], None] | None) -> CaseTask:
    if task.status != TaskStatus.PENDING.value:
        raise Conflict("Only a pending task can be changed", code="task_not_pending")
    before = {"status": task.status, "due_at": task.due_at, "assigned_user_id": task.assigned_user_id}
    now = app.clock.now()
    if status is TaskStatus.COMPLETED:
        task.status, task.completed_at, task.outcome = TaskStatus.COMPLETED.value, now, outcome or None
    elif status is TaskStatus.CANCELLED:
        task.status, task.outcome = TaskStatus.CANCELLED.value, outcome or None
    elif status is TaskStatus.PENDING:
        pass
    if status in (None, TaskStatus.PENDING):
        if due_at is not None:
            task.due_at = due_at
        if title is not None:
            task.title = title
        if notes is not None:
            task.notes = notes or None
        if set_assignee:
            if assigned_user_id is not None and validate_assignee_fn is not None:
                validate_assignee_fn(assigned_user_id)
            task.assigned_user_id = assigned_user_id
    elif due_at is not None or title is not None or set_assignee:
        raise Unprocessable("Completing or cancelling a task cannot be combined with other edits", code="invalid_task_update")
    db.flush()
    case_service.recompute_next_followup(db, case)
    audit.record(db, ctx, "task.updated", case_id=case.case_id, before=before,
                 after={"status": task.status, "due_at": task.due_at, "assigned_user_id": task.assigned_user_id, "task_id": task.task_id})
    case_service.touch(case, app)
    return task
