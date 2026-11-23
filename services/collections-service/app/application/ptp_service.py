"""Promise to Pay: creation, maintenance and outcome evaluation from authoritative payments.

Outcomes are never set by a user. `evaluate_case` re-reads POSTED, still-standing payments through the banking adapter and applies
the pure rules in `domain.ptp` using the BUSINESS date (never the machine's wall clock), so historical synthetic data replayed on a
later calendar day is not mistakenly "broken".
"""
from __future__ import annotations

import uuid
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.application import audit, policy_gateway
from app.application.common import AppContext, RequestCtx
from app.core.exceptions import Conflict, NotFound, Unprocessable
from app.domain.enums import ACTIVE_STATUSES, CaseStatus, PtpStatus
from app.domain.ptp import PaymentFact, evaluate_ptp
from app.infrastructure.banking.base import PaymentRecord
from app.infrastructure.models import CollectionCase, PromiseToPay


def get_ptp(db: Session, ptp_id: uuid.UUID, *, lock: bool = False) -> PromiseToPay:
    stmt = select(PromiseToPay).where(PromiseToPay.ptp_id == ptp_id)
    ptp = db.scalar(stmt.with_for_update() if lock else stmt)
    if ptp is None:
        raise NotFound("Promise to pay not found")
    return ptp


def _facts(payments: list[PaymentRecord]) -> list[PaymentFact]:
    return [PaymentFact(p.transaction_id, p.amount, p.status, p.effective_date, p.posted_date, p.reversed) for p in payments]


def _view(p: PromiseToPay) -> dict:
    return {"status": p.status, "promised_amount": p.promised_amount, "promise_date": p.promise_date,
            "fulfilled_amount": p.fulfilled_amount}


def evaluate_one(db: Session, app: AppContext, ptp: PromiseToPay, payments: list[PaymentRecord], as_of: date, ctx: RequestCtx,
                 *, case: CollectionCase | None = None, source_event_id: str | None = None,
                 params: policy_gateway.PtpParams | None = None) -> bool:
    """Apply the evaluation to one promise. Returns True if anything changed."""
    if ptp.status == PtpStatus.CANCELLED.value:
        return False
    if ptp.evaluated_as_of is not None and as_of < ptp.evaluated_as_of:
        return False  # never evaluate "backwards" in business time
    pol = params or policy_gateway.ptp_params(app, db, case, creating=False) if case is not None else params
    pol = pol or policy_gateway.PtpParams(app.policy.ptp_max_horizon_days, app.policy.ptp_grace_days, app.policy.ptp_tolerance_amount,
                                          app.policy.ptp_tolerance_pct, True, policy_gateway.Governed())
    facts = _facts(payments)
    if app.settings.demo_payments_available and ptp.demo_received_on and ptp.demo_received_amount:
        facts.append(PaymentFact(f"DEMO-{ptp.ptp_id}", ptp.demo_received_amount, "POSTED",
                                 ptp.demo_received_on, ptp.demo_received_on, False))
    ev = evaluate_ptp(promised_amount=ptp.promised_amount, promise_date=ptp.promise_date, created_date=ptp.created_business_date,
                      payments=facts, as_of=as_of, grace_days=pol.grace_days,
                      tolerance_amount=pol.tolerance_amount, tolerance_pct=pol.tolerance_pct)
    before = _view(ptp)
    changed = (ptp.status, ptp.fulfilled_amount, ptp.fulfillment_date) != (ev.status.value, ev.fulfilled_amount, ev.fulfillment_date)
    now = app.clock.now()
    ptp.status, ptp.fulfilled_amount, ptp.fulfillment_date = ev.status.value, ev.fulfilled_amount, ev.fulfillment_date
    ptp.status_reason, ptp.payment_refs = ev.reason, ev.payment_refs
    ptp.evaluated_at, ptp.evaluated_as_of = now, as_of
    if changed:
        audit.record(db, ctx, "ptp.evaluated", case_id=ptp.case_id, before=before, after=_view(ptp),
                     details={"ptp_id": ptp.ptp_id, "as_of": as_of, "payment_refs": ev.payment_refs, "reason": ev.reason},
                     source_event_id=source_event_id)
    return changed


def evaluate_case(db: Session, app: AppContext, case: CollectionCase, as_of: date, ctx: RequestCtx, *,
                  source_event_id: str | None = None) -> int:
    """Re-evaluate every non-cancelled promise of the case (a reversal can turn KEPT back into ACTIVE/BROKEN)."""
    ptps = list(db.scalars(select(PromiseToPay).where(PromiseToPay.case_id == case.case_id,
                                                      PromiseToPay.status != PtpStatus.CANCELLED.value)
                           .order_by(PromiseToPay.created_at)))
    if not ptps:
        return 0
    payments = app.banking.list_payments(case.account_id, as_of)
    params = policy_gateway.ptp_params(app, db, case)  # one governed lookup per case, not per promise
    return sum(1 for p in ptps if evaluate_one(db, app, p, payments, as_of, ctx, case=case, source_event_id=source_event_id, params=params))


def create_ptp(db: Session, app: AppContext, case: CollectionCase, ctx: RequestCtx, *, amount: Decimal, promise_date: date,
               notes: str | None) -> PromiseToPay:
    from app.application import case_service

    if CaseStatus(case.status) not in ACTIVE_STATUSES:
        raise Conflict("Promises can only be recorded on an active case", code="case_closed")
    today = app.clock.business_date()
    if promise_date < today:
        raise Unprocessable("The promise date cannot be in the past", code="invalid_promise_date")
    params = policy_gateway.ptp_params(app, db, case, creating=True)
    if promise_date > today + timedelta(days=params.max_horizon_days):
        raise Unprocessable(f"The promise date is more than {params.max_horizon_days} days ahead", code="invalid_promise_date")
    if case.outstanding_balance is not None and amount > case.outstanding_balance:
        raise Unprocessable("The promised amount exceeds the outstanding balance", code="invalid_promise_amount")
    # a new promise supersedes the customer's previous open promise (only one ACTIVE at a time)
    for old in db.scalars(select(PromiseToPay).where(PromiseToPay.case_id == case.case_id, PromiseToPay.status == PtpStatus.ACTIVE.value)):
        old.status, old.status_reason = PtpStatus.CANCELLED.value, "SUPERSEDED_BY_NEW_PTP"
        audit.record(db, ctx, "ptp.cancelled", case_id=case.case_id, before={"status": "ACTIVE"}, after={"status": "CANCELLED"},
                     details={"ptp_id": old.ptp_id, "reason": "SUPERSEDED_BY_NEW_PTP"})
    ptp = PromiseToPay(case_id=case.case_id, promised_amount=amount, promise_date=promise_date, created_business_date=today,
                       status=PtpStatus.ACTIVE.value, notes=notes or None, created_by=ctx.actor_id, fulfilled_amount=Decimal("0.00"),
                       created_at=app.clock.now())
    db.add(ptp)
    db.flush()
    audit.record(db, ctx, "ptp.created", case_id=case.case_id, after={**_view(ptp), "ptp_id": ptp.ptp_id})
    if CaseStatus(case.status) is CaseStatus.OPEN:
        case_service.change_status(db, case, CaseStatus.IN_PROGRESS, ctx, reason="Promise to pay recorded")
    case_service.touch(case, app)
    # a payment may already have been posted today: judge the new promise immediately
    evaluate_one(db, app, ptp, app.banking.list_payments(case.account_id, today), today, ctx, case=case, params=params)
    return ptp


def update_ptp(db: Session, app: AppContext, case: CollectionCase, ptp: PromiseToPay, ctx: RequestCtx, *, promised_amount: Decimal | None,
               promise_date: date | None, notes: str | None, cancel_reason: str | None) -> PromiseToPay:
    from app.application import case_service

    if ptp.status != PtpStatus.ACTIVE.value:
        raise Conflict("Only an ACTIVE promise can be changed; outcomes are determined from posted payments", code="ptp_not_active")
    before = _view(ptp)
    if cancel_reason:
        ptp.status, ptp.status_reason = PtpStatus.CANCELLED.value, f"CANCELLED: {cancel_reason}"[:80]
        audit.record(db, ctx, "ptp.cancelled", case_id=case.case_id, before=before, after=_view(ptp),
                     details={"ptp_id": ptp.ptp_id, "reason": cancel_reason})
    else:
        today = app.clock.business_date()
        params = policy_gateway.ptp_params(app, db, case)
        if promise_date is not None:
            if promise_date < today or promise_date > today + timedelta(days=params.max_horizon_days):
                raise Unprocessable("Invalid promise date", code="invalid_promise_date")
            ptp.promise_date = promise_date
        if promised_amount is not None:
            ptp.promised_amount = promised_amount
        if notes is not None:
            ptp.notes = notes or None
        audit.record(db, ctx, "ptp.updated", case_id=case.case_id, before=before, after=_view(ptp), details={"ptp_id": ptp.ptp_id})
        evaluate_one(db, app, ptp, app.banking.list_payments(case.account_id, today), today, ctx, case=case, params=params)
    case_service.touch(case, app)
    return ptp


def confirm_demo_payment(db: Session, app: AppContext, case: CollectionCase, ptp: PromiseToPay, ctx: RequestCtx) -> PromiseToPay:
    """Demo-only receipt for one promise. For simulator accounts (when configured) it is posted to the simulated bank; otherwise it is a
    synthetic Collections-only receipt that never writes to upstream banking or changes balances."""
    if not app.settings.demo_payments_available:
        raise NotFound("Demo payment confirmation is unavailable")
    if ptp.demo_received_amount:
        return ptp  # idempotent retry, protected by the caller's case + promise row locks
    if CaseStatus(case.status) not in ACTIVE_STATUSES or ptp.status != PtpStatus.ACTIVE.value:
        raise Conflict("Only an active promise on an active case can receive a demo payment", code="ptp_not_active")
    today = app.clock.business_date()
    params = policy_gateway.ptp_params(app, db, case)
    if today > ptp.promise_date + timedelta(days=params.grace_days) or today < ptp.created_business_date:
        raise Conflict("This promise is outside its payment window. Create a new promise for the demo.", code="ptp_payment_window")
    payments = app.banking.list_payments(case.account_id, today)
    evaluate_one(db, app, ptp, payments, today, ctx, case=case, params=params)
    remaining = max(Decimal("0.00"), ptp.promised_amount - ptp.fulfilled_amount)
    if not remaining:
        return ptp
    if app.bank_client is not None:
        # The receipt becomes a REAL payment in the simulated bank (idempotent per promise). Everything else (Delinquency, the case,
        # the promise outcome) then follows from the bank's facts, never from a Collections-only flag.
        result = app.bank_client.post_demo_receipt(case.account_id, remaining, f"demo-ptp-{ptp.ptp_id}")
        if result is not None:
            evaluate_one(db, app, ptp, app.banking.list_payments(case.account_id, today), today, ctx, case=case, params=params)
            audit.record(db, ctx, "ptp.demo_payment_posted_to_bank", case_id=case.case_id,
                         details={"ptp_id": ptp.ptp_id, "amount": remaining, "transaction_id": result.get("transaction_id"),
                                  "event_id": result.get("event_id"), "bank": "simulator"})
            from app.application import case_service

            case_service.touch(case, app)
            return ptp
        # not a simulator account (seeded data): fall through to the synthetic, Collections-only receipt
    ptp.demo_received_amount, ptp.demo_received_on = remaining, today
    evaluate_one(db, app, ptp, payments, today, ctx, case=case, params=params)
    audit.record(db, ctx, "ptp.demo_payment_received", case_id=case.case_id,
                 details={"ptp_id": ptp.ptp_id, "amount": remaining, "received_on": today,
                          "synthetic": True, "reference": f"DEMO-{ptp.ptp_id}"})
    from app.application import case_service

    case_service.touch(case, app)
    return ptp
