"""Read side: case work queues, details, history and the operational summary. Authorization is applied IN SQL (visibility_filter),
so rows the caller may not read never leave the database."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from sqlalchemy import ColumnElement, Select, false, func, or_, select
from sqlalchemy import case as sa_case
from sqlalchemy.orm import Session

from app.application.authz import Caller, visibility_filter
from app.application.common import AppContext
from app.domain.enums import PRIORITY_RANK
from app.infrastructure.models import (
    CaseAssignment,
    CaseAuditLog,
    CaseStatusHistory,
    CaseTask,
    CollectionCase,
    CollectionInteraction,
    Escalation,
    PromiseToPay,
)

View = Literal["all", "my", "team", "unassigned", "escalated", "closed", "followup_due"]
SORTS = {
    "opened_at": CollectionCase.opened_at, "dpd": CollectionCase.dpd, "overdue_amount": CollectionCase.overdue_amount,
    "outstanding_balance": CollectionCase.outstanding_balance, "next_followup_at": CollectionCase.next_followup_at,
    "last_activity_at": CollectionCase.last_activity_at, "case_number": CollectionCase.case_number,
    "customer_name": CollectionCase.customer_name,
    "priority": sa_case(*[(CollectionCase.priority == p.value, r) for p, r in PRIORITY_RANK.items()], else_=0),
}


@dataclass
class CaseFilters:
    view: View = "all"
    status: list[str] | None = None
    bucket: list[str] | None = None
    product_category: list[str] | None = None
    branch_id: str | None = None
    team_id: str | None = None
    priority: list[str] | None = None
    assigned_user_id: uuid.UUID | None = None
    dpd_min: int | None = None
    dpd_max: int | None = None
    q: str | None = None
    followup_before: datetime | None = None
    sort: str = "priority"
    direction: Literal["asc", "desc"] = "desc"
    limit: int = 25
    offset: int = 0


def _where(app: AppContext, caller: Caller, f: CaseFilters) -> list[ColumnElement[bool]]:
    w: list[ColumnElement[bool]] = [visibility_filter(caller.access)]
    now = app.clock.now()
    if f.view == "my":
        w += [CollectionCase.assigned_user_id == caller.user_id, CollectionCase.status != "CLOSED"]
    elif f.view == "team":
        teams = [s.scope_value for s in caller.access.scopes if s.scope_type == "TEAM" and s.scope_value]
        w += [CollectionCase.assigned_team_id.in_(teams) if teams else false(),
              CollectionCase.status != "CLOSED"]
    elif f.view == "unassigned":
        w += [CollectionCase.assigned_user_id.is_(None), CollectionCase.status != "CLOSED"]
    elif f.view == "escalated":
        w.append(CollectionCase.status == "ESCALATED")
    elif f.view == "closed":
        w.append(CollectionCase.status == "CLOSED")
    elif f.view == "followup_due":
        w += [CollectionCase.status != "CLOSED", CollectionCase.next_followup_at.is_not(None), CollectionCase.next_followup_at <= now]
    if f.status:
        w.append(CollectionCase.status.in_(f.status))
    if f.bucket:
        w.append(CollectionCase.bucket.in_(f.bucket))
    if f.product_category:
        w.append(CollectionCase.product_category.in_(f.product_category))
    if f.priority:
        w.append(CollectionCase.priority.in_(f.priority))
    if f.branch_id:
        w.append(CollectionCase.branch_id == f.branch_id)
    if f.team_id:
        w.append(CollectionCase.assigned_team_id == f.team_id)
    if f.assigned_user_id:
        w.append(CollectionCase.assigned_user_id == f.assigned_user_id)
    if f.dpd_min is not None:
        w.append(CollectionCase.dpd >= f.dpd_min)
    if f.dpd_max is not None:
        w.append(CollectionCase.dpd <= f.dpd_max)
    if f.followup_before is not None:
        w.append(CollectionCase.next_followup_at <= f.followup_before)
    if f.q:
        like = f"%{f.q.strip()}%"
        w.append(or_(CollectionCase.case_number.ilike(like), CollectionCase.account_number.ilike(like),
                     CollectionCase.customer_ref.ilike(like), CollectionCase.customer_name.ilike(like)))
    return w


def list_cases(db: Session, app: AppContext, caller: Caller, f: CaseFilters) -> tuple[list[CollectionCase], int]:
    where = _where(app, caller, f)
    total = db.scalar(select(func.count()).select_from(CollectionCase).where(*where)) or 0
    key = SORTS.get(f.sort, SORTS["priority"])
    order = key.desc().nulls_last() if f.direction == "desc" else key.asc().nulls_last()
    stmt: Select = (select(CollectionCase).where(*where).order_by(order, CollectionCase.case_id).limit(f.limit).offset(f.offset))
    return list(db.scalars(stmt)), total


def detail_parts(db: Session, case: CollectionCase) -> dict:
    cid = case.case_id
    return {
        "interactions": list(db.scalars(select(CollectionInteraction).where(CollectionInteraction.case_id == cid)
                                        .order_by(CollectionInteraction.contacted_at.desc()).limit(100))),
        "ptps": list(db.scalars(select(PromiseToPay).where(PromiseToPay.case_id == cid).order_by(PromiseToPay.created_at.desc()))),
        "tasks": list(db.scalars(select(CaseTask).where(CaseTask.case_id == cid).order_by(CaseTask.due_at))),
        "escalations": list(db.scalars(select(Escalation).where(Escalation.case_id == cid).order_by(Escalation.escalated_at.desc()))),
        "assignments": list(db.scalars(select(CaseAssignment).where(CaseAssignment.case_id == cid)
                                       .order_by(CaseAssignment.assigned_at.desc()))),
    }


def history(db: Session, case_id: uuid.UUID, limit: int, offset: int) -> dict:
    statuses = list(db.scalars(select(CaseStatusHistory).where(CaseStatusHistory.case_id == case_id)
                               .order_by(CaseStatusHistory.occurred_at, CaseStatusHistory.id)))
    base = select(CaseAuditLog).where(CaseAuditLog.case_id == case_id)
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    audit_rows = list(db.scalars(base.order_by(CaseAuditLog.id.desc()).limit(limit).offset(offset)))
    return {"status_history": statuses, "audit": audit_rows, "audit_total": total}


def summary(db: Session, app: AppContext, caller: Caller) -> dict:
    vis = visibility_filter(caller.access)
    now = app.clock.now()
    active = CollectionCase.status != "CLOSED"

    def group(col):
        rows = db.execute(select(col, func.count(), func.coalesce(func.sum(CollectionCase.overdue_amount), 0))
                          .where(vis, active).group_by(col)).all()
        return {str(k): {"cases": c, "overdue_amount": str(o)} for k, c, o in rows}

    totals = db.execute(select(func.count(), func.coalesce(func.sum(CollectionCase.overdue_amount), 0),
                               func.coalesce(func.sum(CollectionCase.outstanding_balance), 0)).where(vis, active)).one()
    closed = db.scalar(select(func.count()).where(vis, CollectionCase.status == "CLOSED")) or 0
    unassigned = db.scalar(select(func.count()).where(vis, active, CollectionCase.assigned_user_id.is_(None))) or 0
    mine = db.scalar(select(func.count()).where(vis, active, CollectionCase.assigned_user_id == caller.user_id)) or 0
    followups_due = db.scalar(select(func.count()).where(vis, active, CollectionCase.next_followup_at <= now)) or 0
    visible_ids = select(CollectionCase.case_id).where(vis)
    tasks_overdue = db.scalar(select(func.count()).select_from(CaseTask).where(
        CaseTask.case_id.in_(visible_ids), CaseTask.status == "PENDING", CaseTask.due_at < now)) or 0
    ptp_rows = db.execute(select(PromiseToPay.status, func.count()).where(PromiseToPay.case_id.in_(visible_ids))
                          .group_by(PromiseToPay.status)).all()
    return {
        "as_of": app.clock.business_date(), "active_cases": totals[0], "overdue_amount": str(totals[1]), "outstanding_balance": str(totals[2]),
        "closed_cases": closed, "unassigned_cases": unassigned, "my_cases": mine, "escalated_cases": db.scalar(
            select(func.count()).where(vis, CollectionCase.status == "ESCALATED")) or 0,
        "followups_due": followups_due, "overdue_tasks": tasks_overdue,
        "by_status": group(CollectionCase.status), "by_bucket": group(CollectionCase.bucket),
        "by_priority": group(CollectionCase.priority), "by_product": group(CollectionCase.product_category),
        "ptp_by_status": {k: c for k, c in ptp_rows},
    }
