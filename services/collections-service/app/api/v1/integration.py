"""Service-to-service contract for the Integration Service (Kafka bridge). Authenticated by service token + allow-listed subject.

* POST /internal/delinquency-events : one Delinquency Service event (already validated upstream). It is applied through the SAME event
  handler the banking-event poller uses (dedupe by event id, per-account sequence, advisory locks, authoritative re-read), so nothing about
  case creation, eligibility policy, auto-close or reopening is duplicated here.
* POST /internal/reconcile : refresh every active case for a business date (also re-evaluates promises to pay). The Integration Service calls it
  after the simulated business date moves; it is the same routine as `python -m app.cli reconcile`.
"""
from __future__ import annotations

import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Request
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.api.deps import bearer, get_app_ctx
from app.application import case_service
from app.application.common import AppContext
from app.core.database import get_sessionmaker
from app.core.exceptions import Forbidden, Unauthenticated
from app.core.security import InvalidToken
from app.domain.enums import CaseStatus
from app.infrastructure.banking.base import BankEvent
from app.infrastructure.events import ingestor
from app.infrastructure.models import (CaseAssignment, CaseAuditLog, CaseStatusHistory, CollectionCase, CollectionInteraction, ProcessedEvent,
                                       PromiseToPay)

router = APIRouter(tags=["Internal integration contract"])
DELINQUENCY_TYPES = ("ACCOUNT_DELINQUENT", "DELINQUENCY_BUCKET_CHANGED", "DELINQUENCY_CURED", "DELINQUENCY_UPDATED")


def service(request: Request, creds: HTTPAuthorizationCredentials | None = Depends(bearer), app: AppContext = Depends(get_app_ctx)) -> str:
    if creds is None or request.app.state.tokens is None:
        raise Unauthenticated("Service authentication required")
    try:
        claims = request.app.state.tokens.verify(creds.credentials)
    except InvalidToken:
        raise Unauthenticated("Invalid service token") from None
    if claims["sub"] not in app.settings.integration_service_subjects:
        raise Forbidden("Integration service identity required")
    return str(claims["sub"])


class DelinquencyEventIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    schema_version: Literal[1]
    event_id: uuid.UUID
    event_type: Literal["ACCOUNT_DELINQUENT", "DELINQUENCY_BUCKET_CHANGED", "DELINQUENCY_CURED", "DELINQUENCY_UPDATED"]
    account_id: uuid.UUID
    account_sequence: int = Field(ge=1)
    effective_at: AwareDatetime
    recorded_at: AwareDatetime
    correlation_id: str = Field(max_length=100)
    current: dict


@router.post("/internal/delinquency-events")
def delinquency_event(body: DelinquencyEventIn, app: AppContext = Depends(get_app_ctx), _: str = Depends(service)):
    tz = app.clock.tz if hasattr(app.clock, "tz") else "Asia/Karachi"
    from zoneinfo import ZoneInfo

    as_of = body.effective_at.astimezone(ZoneInfo(tz)).date()
    event = BankEvent(event_id=str(body.event_id), event_type=body.event_type, account_id=body.account_id,
                      account_number=str(body.current.get("customer_ref", "")), occurred_at=body.effective_at, recorded_at=body.recorded_at,
                      account_sequence=body.account_sequence, payload={"correlation_id": body.correlation_id},
                      delivery_id=uuid.uuid4(), delivered_at=body.recorded_at, source_system="DELINQUENCY_SERVICE")
    outcome, created = ingestor.process_event(get_sessionmaker(), app, event, as_of=as_of)
    with get_sessionmaker()() as db:
        row = db.get(ProcessedEvent, str(body.event_id))
        case_id = str(row.case_id) if row is not None and row.case_id else None
        if case_id is None:  # a duplicate delivery / no-action: report the account's case so the monitor can still link it
            active = case_service.active_case_for_account(db, body.account_id)
            case_id = str(active.case_id) if active else None
    if outcome == "FAILED":
        from app.core.exceptions import UpstreamUnavailable

        raise UpstreamUnavailable("Event processing failed; it will be retried")
    return {"outcome": outcome, "case_id": case_id, "cases_created": created}


class ReconcileIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    as_of: date | None = None


@router.post("/internal/reconcile")
def reconcile(body: ReconcileIn, app: AppContext = Depends(get_app_ctx), _: str = Depends(service)):
    factory, n, closed = get_sessionmaker(), 0, 0
    with factory() as db:
        ids = list(db.scalars(select(CollectionCase.case_id).where(CollectionCase.status != "CLOSED")))
    for cid in ids:
        with factory() as db:
            case = case_service.get_case(db, cid, lock=True)
            result = case_service.reconcile_case(db, app, case, ingestor.SYSTEM_CTX, as_of=body.as_of)
            db.commit()
            n += 1
            closed += bool(result["closed"])
    return {"reconciled": n, "closed": closed}


PTP_TITLE = {"KEPT": "Promise kept", "PARTIALLY_KEPT": "Promise partly kept", "BROKEN": "Promise broken", "CANCELLED": "Promise cancelled"}
ASSIGN_TITLE = {"AUTO_ROUTE": "Routed to team", "INITIAL": "Assigned to an agent", "MANUAL": "Assigned to an agent", "REASSIGN": "Reassigned",
                "UNASSIGN": "Unassigned", "ESCALATION": "Escalated"}


def _case_summary(c: CollectionCase, app: AppContext) -> dict:
    """Where one case stands and what happens next, in words the bank-side demo UI can show as-is (best-effort name lookup through IAM)."""
    team, min_dpd = c.assigned_team_id, app.settings.auto_assign_min_dpd
    assignee: str | None = None
    supervisor: str | None = None
    if team and app.iam is not None:
        try:
            for m in app.iam.service_team_members(team):
                name = m.get("display_name") or m.get("username")
                if c.assigned_user_id is not None and m.get("user_id") == str(c.assigned_user_id):
                    assignee = name
                if m.get("member_role") == "LEAD" and supervisor is None:
                    supervisor = name  # the team's supervisor, who receives every case that is not given straight to an agent
        except Exception:  # noqa: BLE001 - names are a nicety; never fail the activity view over them
            assignee = supervisor = None
    sup = supervisor or f"the {team or 'team'} supervisor"
    if c.status == CaseStatus.CLOSED.value:
        next_step = "The case is closed. Nothing more is needed unless the customer falls behind again."
    elif c.assigned_user_id is not None:
        next_step = f"{assignee or 'The agent'} will contact the customer, record any promise to pay, and escalate if there is no response."
    elif app.settings.auto_assign_enabled and c.dpd < min_dpd:
        next_step = (f"This is still an early reminder stage ({c.dpd} day{'s' if c.dpd != 1 else ''} overdue). It passes to an agent automatically "
                     f"at {min_dpd} days overdue, or {sup} can give it to an agent now.")
    else:
        next_step = f"{sup[:1].upper() + sup[1:]} reviews the case and gives it to an agent."
    return dict(case_number=c.case_number, status=c.status, dpd=c.dpd, priority=c.priority, assigned_team_id=team,
                assigned_user_id=str(c.assigned_user_id) if c.assigned_user_id else None, assigned_to=assignee, supervisor=supervisor,
                next_step=next_step)


@router.get("/internal/accounts/{account_id}/activity")
def account_activity(account_id: uuid.UUID, app: AppContext = Depends(get_app_ctx), _: str = Depends(service)):
    """Everything the CMS did or learned about ONE account, as timestamped facts (read-only; the simulator UI merges it with the bank's own
    trail): case opened, team routing / agent assignment, status changes, contact attempts, promises to pay and how each ended, and every
    balance refresh that changed the case. Covers all of the account's cases, closed ones included."""
    items: list[dict] = []
    with get_sessionmaker()() as db:
        cases = db.scalars(select(CollectionCase).where(CollectionCase.account_id == account_id).order_by(CollectionCase.opened_at)).all()
        for c in cases:
            n = c.case_number
            items.append(dict(at=c.opened_at, kind="CASE_OPENED", title=f"Case {n} opened", case_number=n,
                              detail=f"{c.opening_source.lower()} · team {c.assigned_team_id or '—'} · {c.priority.lower()} priority"))
            for a in db.scalars(select(CaseAssignment).where(CaseAssignment.case_id == c.case_id)):
                items.append(dict(at=a.assigned_at, kind="ASSIGNMENT", title=ASSIGN_TITLE.get(a.assignment_type, a.assignment_type.title()),
                                  case_number=n, detail=a.reason or (f"team {a.assigned_team_id}" if a.assigned_team_id else None)))
            for h in db.scalars(select(CaseStatusHistory).where(CaseStatusHistory.case_id == c.case_id, CaseStatusHistory.from_status.is_not(None))):
                items.append(dict(at=h.occurred_at, kind="STATUS", title=f"Case {h.from_status.replace('_', ' ').title()} → {h.to_status.replace('_', ' ').title()}", case_number=n,
                                  detail=h.reason))
            for i in db.scalars(select(CollectionInteraction).where(CollectionInteraction.case_id == c.case_id)):
                items.append(dict(at=i.contacted_at, kind="CONTACT", title=f"{i.channel.replace('_', ' ').title()} · {i.outcome.replace('_', ' ').lower()}",
                                  case_number=n, detail=(i.notes or i.follow_up_action or None)))
            for p in db.scalars(select(PromiseToPay).where(PromiseToPay.case_id == c.case_id)):
                items.append(dict(at=p.created_at, kind="PROMISE_MADE", title="Promise to pay made", case_number=n, amount=p.promised_amount,
                                  detail=f"Promised by {p.promise_date.isoformat()}" + (f" · {p.notes}" if p.notes else "")))
                if p.status != "ACTIVE":
                    items.append(dict(at=p.evaluated_at or p.updated_at, kind=f"PROMISE_{p.status}", title=PTP_TITLE.get(p.status, p.status.title()),
                                      case_number=n, amount=p.fulfilled_amount,
                                      detail=f"Promised {p.promised_amount} by {p.promise_date.isoformat()}; received {p.fulfilled_amount}"
                                             + (f" · {p.status_reason.replace('_', ' ').lower()}" if p.status_reason else "")))
            for log in db.scalars(select(CaseAuditLog).where(CaseAuditLog.case_id == c.case_id, CaseAuditLog.action == "case.financial_synced",
                                                             CaseAuditLog.outcome == "SUCCESS")):
                b, a = log.before or {}, log.after or {}
                items.append(dict(at=log.occurred_at, kind="REFRESH", title="Balances refreshed", case_number=n,
                                  detail=f"DPD {b.get('dpd', '—')} → {a.get('dpd', '—')} · overdue {b.get('overdue_amount', '—')} → {a.get('overdue_amount', '—')}"))
    items.sort(key=lambda x: (x["at"], x["kind"] != "CASE_OPENED"))  # a case opens before its own routing/assignment rows
    return {"account_id": str(account_id), "cases": [_case_summary(c, app) for c in cases], "items": items}
