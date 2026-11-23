"""PTP outcomes from authoritative payments, partial payments, cure, closure, reopening. The test plays the BANK (the `upstream`
fixture posts payments / reversals / delinquency snapshots into the disposable banking tables) and then reconciles the case."""
from __future__ import annotations

import dataclasses
from datetime import date, datetime
from decimal import Decimal as D
from zoneinfo import ZoneInfo

import pytest

pytestmark = [pytest.mark.db, pytest.mark.iam]
KHI = ZoneInfo("Asia/Karachi")


def at(day: int, h: int = 11) -> datetime:
    return datetime(2026, 11, day, h, 0, tzinfo=KHI)


@pytest.fixture
def owned(client, users, make_case):
    """A TEAM-001 case assigned to agent001."""
    cid, snap = make_case("TEAM-001")
    r = client.post(f"/api/v1/cases/{cid}/assign", headers=users.h("supervisor001"), json={"assigned_user_id": str(users.uid("agent001"))})
    assert r.status_code == 200, r.text
    return str(cid), snap


def promise(client, users, cid, amount="1000.00", due="2026-11-09"):
    r = client.post(f"/api/v1/cases/{cid}/ptps", headers=users.h("agent001"), json={"promised_amount": amount, "promise_date": due})
    assert r.status_code == 201, r.text
    return r.json()["ptp_id"]


def reconcile(client, users, cid, clock, day):
    clock.d = date(2026, 11, day)
    r = client.post(f"/api/v1/cases/{cid}/reconcile", headers=users.h("agent001"))
    assert r.status_code == 200, r.text
    return r.json()


def ptp_of(detail, pid):
    return next(p for p in detail["ptps"] if p["ptp_id"] == pid)


# ------------------------------------------------------------------------------------------------------------- PTP
def test_ptp_becomes_kept_when_a_qualifying_payment_posts(client, users, owned, upstream, clock):
    cid, snap = owned
    pid = promise(client, users, cid)
    tid = upstream.post_payment(snap.account_id, D("1000.00"), effective=date(2026, 11, 7), posted_at=at(7))
    p = ptp_of(reconcile(client, users, cid, clock, 7), pid)
    assert p["status"] == "KEPT" and p["fulfilled_amount"] == "1000.00" and p["fulfillment_date"] == "2026-11-07"
    assert p["payment_refs"] == [str(tid)] and p["evaluated_as_of"] == "2026-11-07"


def test_ptp_becomes_broken_only_after_the_deadline_using_business_time(client, users, owned, clock):
    cid, _ = owned
    pid = promise(client, users, cid, due="2026-11-09")
    assert ptp_of(reconcile(client, users, cid, clock, 8), pid)["status"] == "ACTIVE"
    assert ptp_of(reconcile(client, users, cid, clock, 9), pid)["status"] == "ACTIVE"  # the due date itself is still on time
    p = ptp_of(reconcile(client, users, cid, clock, 10), pid)
    assert p["status"] == "BROKEN" and p["status_reason"] == "NO_QUALIFYING_PAYMENT_BY_DEADLINE" and p["fulfilled_amount"] == "0.00"
    # the machine's real date (years after the synthetic seed) never mattered: only the business date drove the outcome


def test_pending_and_failed_payments_do_not_count(client, users, owned, upstream, clock):
    cid, snap = owned
    pid = promise(client, users, cid)
    upstream.post_payment(snap.account_id, D("1000.00"), effective=date(2026, 11, 7), posted_at=at(7), status="PENDING")
    upstream.post_payment(snap.account_id, D("1000.00"), effective=date(2026, 11, 7), posted_at=at(7, 12), status="FAILED")
    p = ptp_of(reconcile(client, users, cid, clock, 10), pid)
    assert p["status"] == "BROKEN" and p["fulfilled_amount"] == "0.00" and p["payment_refs"] == []


def test_partial_payment_is_recorded_but_does_not_close_the_case(client, users, owned, upstream, clock):
    cid, snap = owned
    pid = promise(client, users, cid, amount="1000.00")
    upstream.post_payment(snap.account_id, D("400.00"), effective=date(2026, 11, 7), posted_at=at(7))
    # the bank re-evaluates: arrears fell but remain (still collection-eligible)
    reduced = max(snap.overdue_amount - D("400.00"), D("600.00"))
    upstream.set_delinquency(snap.account_id, date(2026, 11, 7), dpd=snap.dpd, bucket=snap.bucket, overdue=reduced, eligible=True)
    d = reconcile(client, users, cid, clock, 7)
    assert d["status"] in ("OPEN", "IN_PROGRESS") and d["closed_at"] is None
    assert d["financial"]["overdue_amount"] == f"{reduced:.2f}" and d["financial"]["financial_as_of"] == "2026-11-07"
    p = ptp_of(d, pid)
    assert p["status"] == "ACTIVE" and p["fulfilled_amount"] == "400.00"  # progress shown while the deadline is still ahead
    final = ptp_of(reconcile(client, users, cid, clock, 10), pid)
    assert final["status"] == "PARTIALLY_KEPT" and final["fulfilled_amount"] == "400.00"
    assert client.get(f"/api/v1/cases/{cid}", headers=users.h("agent001")).json()["status"] != "CLOSED"


def test_a_large_payment_does_not_by_itself_mean_the_account_is_current(client, users, owned, upstream, clock):
    cid, snap = owned
    upstream.post_payment(snap.account_id, snap.overdue_amount * 3, effective=date(2026, 11, 7), posted_at=at(7))
    d = reconcile(client, users, cid, clock, 7)  # the bank has NOT reported a cure: we do not invent one
    assert d["status"] != "CLOSED" and d["cure_detected_at"] is None
    assert d["financial"]["overdue_amount"] == f"{snap.overdue_amount:.2f}"


def test_reversed_payment_invalidates_a_previous_kept_outcome(client, users, owned, upstream, clock):
    cid, snap = owned
    pid = promise(client, users, cid, due="2026-11-12")
    tid = upstream.post_payment(snap.account_id, D("1000.00"), effective=date(2026, 11, 7), posted_at=at(7))
    assert ptp_of(reconcile(client, users, cid, clock, 7), pid)["status"] == "KEPT"
    upstream.reverse_payment(tid, snap.account_id, D("1000.00"), posted_at=at(8))  # cheque bounced
    p = ptp_of(reconcile(client, users, cid, clock, 8), pid)
    assert p["status"] == "ACTIVE" and p["fulfilled_amount"] == "0.00" and p["payment_refs"] == []  # deadline still ahead
    assert ptp_of(reconcile(client, users, cid, clock, 13), pid)["status"] == "BROKEN"


def test_late_posted_payment_back_valued_to_the_deadline_is_honoured_once_posted(client, users, owned, upstream, clock):
    cid, snap = owned
    pid = promise(client, users, cid, due="2026-11-09")
    upstream.post_payment(snap.account_id, D("1000.00"), effective=date(2026, 11, 9), posted_at=at(12))  # paid on the 9th, posted on the 12th
    assert ptp_of(reconcile(client, users, cid, clock, 10), pid)["status"] == "BROKEN"  # not known yet on the 10th
    p = ptp_of(reconcile(client, users, cid, clock, 12), pid)
    assert p["status"] == "KEPT" and p["fulfillment_date"] == "2026-11-09"  # re-evaluation follows the latest authoritative state


# ----------------------------------------------------------------------------------------------------------- closure
def test_complete_arrears_cure_permits_closure_and_incomplete_cure_does_not(client, users, owned, upstream, clock, app_ctx):
    app_ctx.policy = dataclasses.replace(app_ctx.policy, auto_close_on_cure=False)  # exercise the manual, controlled closure path
    cid, snap = owned
    h = users.h("agent001")
    refused = client.post(f"/api/v1/cases/{cid}/close", headers=h, json={"reason": "CURED", "note": "customer says paid"})
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "closure_not_permitted"
    for reason in ("ACCOUNT_CLOSED", "RESTRUCTURED", "NO_LONGER_ELIGIBLE"):
        assert client.post(f"/api/v1/cases/{cid}/close", headers=h, json={"reason": reason}).status_code == 409
    pid = promise(client, users, cid, due="2026-11-12")
    upstream.cure(snap.account_id, date(2026, 11, 8))
    clock.d = date(2026, 11, 8)
    d = client.post(f"/api/v1/cases/{cid}/reconcile", headers=h).json()
    assert d["status"] != "CLOSED" and d["cure_detected_at"]  # detected, but closure stays a controlled act
    closed = client.post(f"/api/v1/cases/{cid}/close", headers=h, json={"reason": "CURED", "note": "bank confirms arrears cleared"})
    assert closed.status_code == 200, closed.text
    c = closed.json()
    assert c["status"] == "CLOSED" and c["closure_reason"] == "CURED" and c["closed_at"]
    assert ptp_of(c, pid)["status"] == "CANCELLED"  # open promises do not outlive the case
    hist = client.get(f"/api/v1/cases/{cid}/history", headers=h).json()
    closed_row = next(a for a in hist["audit"] if a["action"] == "case.closed")
    assert closed_row["actor_id"] == str(users.uid("agent001")) and closed_row["after"]["closure_reason"] == "CURED"
    assert hist["status_history"][-1]["to_status"] == "CLOSED"
    # nothing further can be done on a closed case
    assert client.post(f"/api/v1/cases/{cid}/interactions", headers=h, json={"channel": "SMS", "outcome": "LEFT_MESSAGE"}).status_code == 409
    assert client.patch(f"/api/v1/cases/{cid}", headers=h, json={"status": "OPEN"}).status_code == 409
    assert client.post(f"/api/v1/cases/{cid}/close", headers=h, json={"reason": "CURED"}).status_code == 409


def test_cure_is_closed_automatically_when_the_bank_reports_it(client, users, owned, upstream, clock, factory):
    from sqlalchemy import select

    from app.infrastructure.models import CaseAuditLog

    cid, snap = owned
    upstream.cure(snap.account_id, date(2026, 11, 8))
    d = reconcile(client, users, cid, clock, 8)  # default policy: auto close on cure
    assert d["status"] == "CLOSED" and d["closure_reason"] == "CURED"
    with factory() as db:
        row = db.scalar(select(CaseAuditLog).where(CaseAuditLog.case_id == __import__("uuid").UUID(cid), CaseAuditLog.action == "case.closed"))
        assert row.actor_type == "USER"  # triggered through the agent's reconcile; event-driven closures are SYSTEM (see ingestion tests)


def test_cure_event_closes_the_case_as_system(factory, app_ctx, banking, upstream, clock):
    from sqlalchemy import select

    from app.infrastructure.events import ingestor
    from app.infrastructure.models import CaseAuditLog, CollectionCase

    snap = banking.list_eligible_accounts(date(2026, 11, 6), limit=5)[0]
    ev1 = upstream.emit_event(snap.account_id, snap.account_number, snap.customer_id, "ACCOUNT_DELINQUENT", sequence=9001, delivered_at=at(6))
    assert ingestor.process_event(factory, app_ctx, banking.get_event(ev1), as_of=date(2026, 11, 6))[0] == "APPLIED"
    upstream.cure(snap.account_id, date(2026, 11, 8))
    clock.d = date(2026, 11, 8)
    ev2 = upstream.emit_event(snap.account_id, snap.account_number, snap.customer_id, "DELINQUENCY_CURED", sequence=9002, delivered_at=at(8))
    assert ingestor.process_event(factory, app_ctx, banking.get_event(ev2), as_of=date(2026, 11, 8))[0] == "APPLIED"
    with factory() as db:
        case = db.scalar(select(CollectionCase))
        assert case.status == "CLOSED" and case.closure_reason == "CURED" and case.closed_business_date == date(2026, 11, 8)
        row = db.scalar(select(CaseAuditLog).where(CaseAuditLog.action == "case.closed"))
        assert row.actor_type == "SYSTEM" and row.source_event_id == ev2


# ----------------------------------------------------------------------------------------------------------- reopening
def test_reopening_follows_the_configured_policy(client, users, make_case, upstream, clock, factory, app_ctx, banking):
    from sqlalchemy import func, select

    from app.application import case_service
    from app.domain.enums import OpeningSource
    from app.infrastructure.events.ingestor import SYSTEM_CTX
    from app.infrastructure.models import CollectionCase

    cid, snap = make_case("TEAM-001")
    cid = str(cid)
    sup = users.h("supervisor001")
    upstream.cure(snap.account_id, date(2026, 11, 7))
    assert reconcile_as(client, users, cid, clock, 7, "supervisor001")["status"] == "CLOSED"
    # cannot reopen while the bank says the account is current
    r = client.post(f"/api/v1/cases/{cid}/reopen", headers=sup, json={"reason": "customer called"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "reopen_not_permitted"
    # the account becomes overdue again 3 days later (inside the 30-day window): the SAME case is reopened, not a second one
    upstream.set_delinquency(snap.account_id, date(2026, 11, 10), dpd=4, bucket="DPD_1_30", overdue=D("2500.00"), eligible=True)
    clock.d = date(2026, 11, 10)
    snap2 = banking.get_account_snapshot(snap.account_id, clock.d)
    with factory() as db:
        case, how = case_service.open_case_from_snapshot(db, app_ctx, snap2, SYSTEM_CTX, source=OpeningSource.EVENT, as_of=clock.d)
        db.commit()
        assert how == "reopened" and str(case.case_id) == cid and case.reopen_count == 1 and case.status == "OPEN"
        assert case.overdue_amount == D("2500.00") and case.closed_at is None and case.closure_reason is None
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(CollectionCase).where(CollectionCase.account_id == snap.account_id)) == 1
    # close again, then go beyond the window: a NEW case is created and the old one can no longer be reopened
    upstream.cure(snap.account_id, date(2026, 11, 11))
    assert reconcile_as(client, users, cid, clock, 11, "supervisor001")["status"] == "CLOSED"
    upstream.set_delinquency(snap.account_id, date(2026, 12, 20), dpd=6, bucket="DPD_1_30", overdue=D("3100.00"), eligible=True)
    clock.d = date(2026, 12, 20)
    r = client.post(f"/api/v1/cases/{cid}/reopen", headers=sup, json={"reason": "late request"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "reopen_window_expired"
    snap3 = banking.get_account_snapshot(snap.account_id, clock.d)
    with factory() as db:
        new, how = case_service.open_case_from_snapshot(db, app_ctx, snap3, SYSTEM_CTX, source=OpeningSource.EVENT, as_of=clock.d)
        db.commit()
        assert how == "created" and str(new.case_id) != cid and new.reopen_count == 0
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(CollectionCase).where(CollectionCase.account_id == snap.account_id,
                                                                                 CollectionCase.status != "CLOSED")) == 1


def reconcile_as(client, users, cid, clock, day, who):
    clock.d = date(2026, 11, day)
    r = client.post(f"/api/v1/cases/{cid}/reconcile", headers=users.h(who))
    assert r.status_code == 200, r.text
    return r.json()


def test_manual_reopen_by_a_supervisor_when_the_bank_reports_arrears_again(client, users, make_case, upstream, clock):
    cid, snap = make_case("TEAM-001")
    cid = str(cid)
    upstream.cure(snap.account_id, date(2026, 11, 7))
    reconcile_as(client, users, cid, clock, 7, "supervisor001")
    upstream.set_delinquency(snap.account_id, date(2026, 11, 9), dpd=2, bucket="DPD_1_30", overdue=D("900.00"), eligible=True)
    clock.d = date(2026, 11, 9)
    assert client.post(f"/api/v1/cases/{cid}/reopen", headers=users.h("agent001"), json={"reason": "x y z"}).status_code == 403  # agents cannot
    r = client.post(f"/api/v1/cases/{cid}/reopen", headers=users.h("supervisor001"), json={"reason": "customer missed the new instalment"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["status"] == "OPEN" and d["reopen_count"] == 1 and d["opening_source"] == "REOPEN" and d["financial"]["overdue_amount"] == "900.00"
    assert client.post(f"/api/v1/cases/{cid}/reopen", headers=users.h("supervisor001"), json={"reason": "again please"}).status_code == 409  # not closed


def test_closed_status_cannot_coexist_with_another_active_case(client, users, make_case, upstream, clock, factory, app_ctx, banking):
    from app.application import case_service
    from app.domain.enums import OpeningSource
    from app.infrastructure.events.ingestor import SYSTEM_CTX

    cid, snap = make_case("TEAM-001")
    cid = str(cid)
    upstream.cure(snap.account_id, date(2026, 11, 7))
    reconcile_as(client, users, cid, clock, 7, "supervisor001")
    # a NEW case gets opened (outside the window for the old one) while the old one stays closed
    upstream.set_delinquency(snap.account_id, date(2026, 12, 25), dpd=3, bucket="DPD_1_30", overdue=D("800.00"), eligible=True)
    clock.d = date(2026, 12, 25)
    with factory() as db:
        case_service.open_case_from_snapshot(db, app_ctx, banking.get_account_snapshot(snap.account_id, clock.d), SYSTEM_CTX,
                                             source=OpeningSource.EVENT, as_of=clock.d)
        db.commit()
    clock.d = date(2026, 12, 26)
    # reopening the OLD case now is rejected (window) — and even inside a window the one-active rule would refuse it
    r = client.post(f"/api/v1/cases/{cid}/reopen", headers=users.h("supervisor001"), json={"reason": "retry reopen"})
    assert r.status_code == 409


def test_priority_only_ever_escalates_automatically(client, users, owned, upstream, clock):
    cid, snap = owned
    before = client.get(f"/api/v1/cases/{cid}", headers=users.h("agent001")).json()["priority"]
    upstream.set_delinquency(snap.account_id, date(2026, 11, 8), dpd=95, bucket="DPD_90_PLUS", overdue=snap.overdue_amount, eligible=True)
    assert reconcile(client, users, cid, clock, 8)["priority"] == "CRITICAL"
    upstream.set_delinquency(snap.account_id, date(2026, 11, 9), dpd=3, bucket="DPD_1_30", overdue=D("900.00"), eligible=True)
    assert reconcile(client, users, cid, clock, 9)["priority"] == "CRITICAL"  # never lowered automatically
    assert before in ("LOW", "MEDIUM", "HIGH", "CRITICAL")


def test_demo_payment_is_idempotent_audited_and_survives_reconciliation(client, users, owned, clock, app_ctx, factory):
    from sqlalchemy import text

    cid, snap = owned
    app_ctx.settings.demo_payments_enabled = True
    pid = promise(client, users, cid)
    before = app_ctx.banking.list_payments(snap.account_id, clock.business_date())
    path = f"/api/v1/ptps/{pid}/demo-payment"
    for _ in range(2):
        r = client.post(path, headers=users.h("agent001"), json={})
        assert r.status_code == 200, r.text
        p = r.json()
        assert p["status"] == "KEPT" and p["demo_received_amount"] == "1000.00"
        assert p["payment_refs"] == [f"DEMO-{pid}"]
    assert app_ctx.banking.list_payments(snap.account_id, clock.business_date()) == before
    detail = reconcile(client, users, cid, clock, 7)
    assert detail["demo_payments_enabled"] is True
    assert ptp_of(detail, pid)["status"] == "KEPT"
    assert detail["financial"]["overdue_amount"] == f"{snap.overdue_amount:.2f}"
    with factory() as db:
        events = db.scalar(text("SELECT count(*) FROM collections.case_audit_logs WHERE action='ptp.demo_payment_received'"))
        assert events == 1


def test_demo_payment_tops_up_only_the_remaining_amount(client, users, owned, upstream, clock, app_ctx):
    cid, snap = owned
    app_ctx.settings.demo_payments_enabled = True
    pid = promise(client, users, cid)
    upstream.post_payment(snap.account_id, D("400.00"), effective=date(2026, 11, 7), posted_at=at(7))
    clock.d = date(2026, 11, 7)
    r = client.post(f"/api/v1/ptps/{pid}/demo-payment", headers=users.h("agent001"), json={})
    assert r.status_code == 200, r.text
    assert r.json()["demo_received_amount"] == "600.00"
    assert r.json()["fulfilled_amount"] == "1000.00" and r.json()["status"] == "KEPT"


def test_demo_payment_requires_opt_in_and_case_access(client, users, owned, app_ctx):
    cid, _ = owned
    pid = promise(client, users, cid)
    path = f"/api/v1/ptps/{pid}/demo-payment"
    assert client.post(path, headers=users.h("agent001"), json={}).status_code == 404
    app_ctx.settings.demo_payments_enabled = True
    for who in ("agent002", "sysadmin001", "auditor001"):
        assert client.post(path, headers=users.h(who), json={}).status_code == 403, who
    p = ptp_of(client.get(f"/api/v1/cases/{cid}", headers=users.h("agent001")).json(), pid)
    assert p["status"] == "ACTIVE" and p["demo_received_amount"] == "0.00"


def test_demo_payment_refuses_expired_or_cancelled_promises(client, users, owned, app_ctx, clock):
    cid, _ = owned
    app_ctx.settings.demo_payments_enabled = True
    pid = promise(client, users, cid, due="2026-11-09")
    clock.d = date(2026, 11, 10)
    r = client.post(f"/api/v1/ptps/{pid}/demo-payment", headers=users.h("agent001"), json={})
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "ptp_payment_window"
    client.patch(f"/api/v1/ptps/{pid}", headers=users.h("agent001"), json={"cancel_reason": "test cancellation"})
    assert client.post(f"/api/v1/ptps/{pid}/demo-payment", headers=users.h("agent001"), json={}).status_code == 409


class FakeBank:
    """Stands in for the simulated bank: a posted receipt becomes a REAL banking payment the adapter then reads."""

    def __init__(self, upstream, clock, result="posted"):
        self.upstream, self.clock, self.result, self.calls = upstream, clock, result, []

    def post_demo_receipt(self, account_id, amount, idempotency_key):
        self.calls.append((account_id, amount, idempotency_key))
        if self.result == "down":
            from app.core.exceptions import UpstreamUnavailable

            raise UpstreamUnavailable("The bank (simulator) is unreachable, so the payment could not be posted")
        if self.result == "seeded":
            return None
        self.upstream.post_payment(account_id, amount, effective=self.clock.business_date(), posted_at=at(self.clock.business_date().day))
        return {"transaction_id": "txn-1", "event_id": "SIM-EVT-1"}


def test_demo_payment_is_posted_to_the_bank_when_configured(client, users, owned, upstream, clock, app_ctx, factory):
    from sqlalchemy import text

    cid, snap = owned
    app_ctx.settings.demo_payments_enabled = True
    app_ctx.bank_client = FakeBank(upstream, clock)
    pid = promise(client, users, cid)
    r = client.post(f"/api/v1/ptps/{pid}/demo-payment", headers=users.h("agent001"), json={})
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["status"] == "KEPT" and p["fulfilled_amount"] == "1000.00"
    assert p["demo_received_amount"] == "0.00"  # no Collections-only flag: the outcome comes from the bank's own payment
    assert p["payment_refs"] and not any(str(x).startswith("DEMO-") for x in p["payment_refs"])
    assert app_ctx.bank_client.calls == [(snap.account_id, D("1000.00"), f"demo-ptp-{pid}")]
    with factory() as db:
        count = lambda a: db.scalar(text("SELECT count(*) FROM collections.case_audit_logs WHERE action=:a"), {"a": a})
        assert count("ptp.demo_payment_posted_to_bank") == 1 and count("ptp.demo_payment_received") == 0


def test_demo_payment_falls_back_for_seeded_accounts_and_fails_clearly_when_the_bank_is_down(client, users, owned, upstream, clock, app_ctx):
    cid, _ = owned
    app_ctx.settings.demo_payments_enabled = True
    pid = promise(client, users, cid)
    app_ctx.bank_client = FakeBank(upstream, clock, "down")
    r = client.post(f"/api/v1/ptps/{pid}/demo-payment", headers=users.h("agent001"), json={})
    assert r.status_code == 503 and "unreachable" in r.text
    assert ptp_of(client.get(f"/api/v1/cases/{cid}", headers=users.h("agent001")).json(), pid)["status"] == "ACTIVE"
    app_ctx.bank_client = FakeBank(upstream, clock, "seeded")
    r = client.post(f"/api/v1/ptps/{pid}/demo-payment", headers=users.h("agent001"), json={})
    assert r.status_code == 200 and r.json()["demo_received_amount"] == "1000.00" and r.json()["payment_refs"] == [f"DEMO-{pid}"]
