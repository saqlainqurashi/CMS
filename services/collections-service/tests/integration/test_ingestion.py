"""Event ingestion & case creation: eligibility, idempotency, duplicates, concurrency, out-of-order / stale events, replay, failures."""
from __future__ import annotations

import threading
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select

from app.application import case_service
from app.domain.enums import OpeningSource
from app.infrastructure.events import ingestor
from app.infrastructure.models import AccountEventState, CollectionCase, ProcessedEvent

pytestmark = [pytest.mark.db]
AS_OF = date(2026, 11, 6)
KHI = ZoneInfo("Asia/Karachi")


def at(d: int, h: int = 10) -> datetime:
    return datetime(2026, 11, d, h, 0, tzinfo=KHI)


def ineligible_account(banking, factory):
    """A seeded account the bank reports as current (not collection-eligible)."""
    from sqlalchemy import text

    with factory.kw["bind"].connect() as c:
        rows = c.execute(text("""SELECT a.account_id FROM public.accounts a JOIN public.delinquency_snapshots d ON d.account_id = a.account_id
                                 WHERE a.run_id = :r AND d.snapshot_reason = 'AS_OF' AND NOT d.is_collection_eligible AND a.status = 'ACTIVE'
                                 ORDER BY a.account_id LIMIT 1"""), {"r": banking.run_id}).all()
    snap = banking.get_account_snapshot(rows[0][0], AS_OF)
    assert snap and not snap.is_collection_eligible
    return snap


def eligible(banking, n=0):
    return banking.list_eligible_accounts(AS_OF, limit=500)[n]


def event_for(upstream, banking, snap, etype="ACCOUNT_DELINQUENT", seq=9001, day=6, **kw):
    eid = upstream.emit_event(snap.account_id, snap.account_number, snap.customer_id, etype, sequence=seq, delivered_at=at(day), **kw)
    return banking.get_event(eid)


# ------------------------------------------------------------------------------------------------------ eligibility
def test_eligible_account_creates_a_case(factory, app_ctx, banking, upstream):
    snap = eligible(banking)
    ev = event_for(upstream, banking, snap)
    outcome, created = ingestor.process_event(factory, app_ctx, ev, as_of=AS_OF)
    assert (outcome, created) == ("APPLIED", 1)
    with factory() as db:
        case = db.scalar(select(CollectionCase).where(CollectionCase.account_id == snap.account_id))
        assert case.status == "OPEN" and case.opening_event_id == ev.event_id and case.opening_source == "EVENT"
        assert case.policy_version == app_ctx.policy.version and case.dpd == snap.dpd and case.overdue_amount == snap.overdue_amount
        assert case.case_number == "CASE-000001" and case.financial_as_of == AS_OF and case.last_event_sequence == 9001


def test_ineligible_account_does_not_create_a_case(factory, app_ctx, banking, upstream):
    snap = ineligible_account(banking, factory)
    outcome, created = ingestor.process_event(factory, app_ctx, event_for(upstream, banking, snap), as_of=AS_OF)
    assert (outcome, created) == ("NO_ACTION", 0)
    with factory() as db, pytest.raises(case_service.NotEligible):
        case_service.open_case_from_snapshot(db, app_ctx, snap, ingestor.SYSTEM_CTX, source=OpeningSource.MANUAL, as_of=AS_OF)
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(CollectionCase)) == 0


def test_manual_creation_api_checks_eligibility_and_uniqueness(client, users, banking, factory):
    snap = ineligible_account(banking, factory)
    r = client.post("/api/v1/cases", headers=users.h("supervisor001"), json={"account_id": str(snap.account_id)})
    assert r.status_code == 422 and r.json()["error"]["code"] == "account_not_eligible"
    team1 = None
    with factory() as db:
        rules = case_service.routing_rules(db)
    from app.domain.routing import match_route

    for a in banking.list_eligible_accounts(AS_OF, limit=500):
        t = match_route(rules, bank_branch_code=a.bank_branch_code, city=a.city, product_category=a.product_category, dpd=a.dpd)
        if t and t.team_id == "TEAM-001":
            team1 = a
            break
    assert team1
    ok = client.post("/api/v1/cases", headers=users.h("supervisor001"), json={"account_id": str(team1.account_id)})
    assert ok.status_code == 201 and ok.json()["opening_source"] == "MANUAL"
    dup = client.post("/api/v1/cases", headers=users.h("supervisor001"), json={"account_id": str(team1.account_id)})
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "case_exists"
    # a supervisor of another team has no authority for a TEAM-001 account
    assert client.post("/api/v1/cases", headers=users.h("supervisor002"), json={"account_id": str(team1.account_id)}).status_code == 403
    assert client.post("/api/v1/cases", headers=users.h("agent001"), json={"account_id": str(team1.account_id)}).status_code == 403


# --------------------------------------------------------------------------------------------------------- duplicates
def test_duplicate_event_does_not_duplicate_the_case(factory, app_ctx, banking, upstream):
    snap = eligible(banking)
    ev = event_for(upstream, banking, snap, twice=True)  # the broker even delivers it twice
    assert ingestor.process_event(factory, app_ctx, ev, as_of=AS_OF) == ("APPLIED", 1)
    for _ in range(3):
        assert ingestor.process_event(factory, app_ctx, ev, as_of=AS_OF) == ("DUPLICATE", 0)
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(CollectionCase)) == 1
        pe = db.get(ProcessedEvent, ev.event_id)
        assert pe.outcome == "APPLIED" and pe.duplicate_deliveries == 3 and pe.attempts == 1


def test_a_different_event_for_the_same_account_reuses_the_active_case(factory, app_ctx, banking, upstream):
    snap = eligible(banking)
    ingestor.process_event(factory, app_ctx, event_for(upstream, banking, snap, seq=9001), as_of=AS_OF)
    out, created = ingestor.process_event(factory, app_ctx, event_for(upstream, banking, snap, "DELINQUENCY_BUCKET_CHANGED", seq=9002), as_of=AS_OF)
    assert (out, created) == ("APPLIED", 0)
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(CollectionCase)) == 1


def test_concurrent_creation_yields_exactly_one_active_case(factory, app_ctx, banking):
    snap = eligible(banking)
    results, barrier = [], threading.Barrier(8)

    def worker():
        barrier.wait()
        with factory() as db:
            try:
                case, how = case_service.open_case_from_snapshot(db, app_ctx, snap, ingestor.SYSTEM_CTX, source=OpeningSource.SNAPSHOT, as_of=AS_OF)
                db.commit()
                results.append((how, case.case_id))
            except Exception as exc:  # pragma: no cover - would be a test failure below
                results.append(("error", repr(exc)))

    threads = [threading.Thread(target=worker) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert [r[0] for r in results].count("created") == 1 and not [r for r in results if r[0] == "error"], results
    assert len({r[1] for r in results}) == 1
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(CollectionCase).where(CollectionCase.status != "CLOSED")) == 1


def test_database_itself_forbids_two_active_cases_for_one_account(factory, app_ctx, banking):
    from sqlalchemy.exc import IntegrityError

    snap = eligible(banking)
    with factory() as db:
        case, _ = case_service.open_case_from_snapshot(db, app_ctx, snap, ingestor.SYSTEM_CTX, source=OpeningSource.SNAPSHOT, as_of=AS_OF)
        db.commit()
        clone = CollectionCase(**{c.name: getattr(case, c.name) for c in CollectionCase.__table__.columns if c.name not in ("case_id", "case_number")},
                               case_number="CASE-999999")
        db.add(clone)
        with pytest.raises(IntegrityError, match="one_active_per_account"):
            db.flush()


# ------------------------------------------------------------------------------------------------- out-of-order / stale
def test_older_event_cannot_overwrite_newer_state(factory, app_ctx, banking, upstream, clock):
    snap = eligible(banking)
    new = event_for(upstream, banking, snap, seq=9002, day=6)
    old = event_for(upstream, banking, snap, seq=9001, day=6)  # delivered later than seq 9002: out of order
    assert ingestor.process_event(factory, app_ctx, new, as_of=AS_OF)[0] == "APPLIED"
    assert ingestor.process_event(factory, app_ctx, old, as_of=AS_OF)[0] == "SKIPPED_STALE"
    with factory() as db:
        assert db.get(AccountEventState, snap.account_id).last_sequence == 9002
        assert db.get(ProcessedEvent, old.event_id).outcome == "SKIPPED_STALE"
        case = db.scalar(select(CollectionCase))
        assert case.last_event_sequence == 9002


def test_older_business_date_cannot_overwrite_a_newer_synchronisation(factory, app_ctx, banking, upstream, clock):
    snap = eligible(banking)
    with factory() as db:
        case, _ = case_service.open_case_from_snapshot(db, app_ctx, snap, ingestor.SYSTEM_CTX, source=OpeningSource.SNAPSHOT, as_of=AS_OF)
        db.commit()
        cid = case.case_id
    upstream.set_delinquency(snap.account_id, date(2026, 11, 8), dpd=snap.dpd + 2, bucket=snap.bucket, overdue=snap.overdue_amount + 100, eligible=True)
    with factory() as db:
        case = case_service.get_case(db, cid, lock=True)
        r = case_service.refresh_case(db, app_ctx, case, ingestor.SYSTEM_CTX, as_of=date(2026, 11, 8))
        db.commit()
        assert r["financial_updated"] and case.overdue_amount == snap.overdue_amount + 100 and case.financial_as_of == date(2026, 11, 8)
    with factory() as db:  # a replay of the 6th must not roll the case back
        case = case_service.get_case(db, cid, lock=True)
        r = case_service.refresh_case(db, app_ctx, case, ingestor.SYSTEM_CTX, as_of=AS_OF)
        db.commit()
        assert r["stale"] and case.overdue_amount == snap.overdue_amount + 100 and case.financial_as_of == date(2026, 11, 8)


def test_delayed_delinquent_event_after_a_cure_does_not_resurrect_the_case(factory, app_ctx, banking, upstream, clock):
    snap = eligible(banking)
    upstream.cure(snap.account_id, AS_OF)  # the bank already shows the account cured (AS_OF row still ranks first on the same date)
    upstream.set_delinquency(snap.account_id, date(2026, 11, 7), dpd=0, bucket="CURRENT", overdue=0, eligible=False)
    clock.d = date(2026, 11, 7)
    cure_ev = event_for(upstream, banking, snap, "DELINQUENCY_CURED", seq=9005, day=7)
    late_delinquent = event_for(upstream, banking, snap, "ACCOUNT_DELINQUENT", seq=9004, day=7)  # delayed, lower sequence
    assert ingestor.process_event(factory, app_ctx, cure_ev, as_of=date(2026, 11, 7))[0] == "NO_ACTION"
    assert ingestor.process_event(factory, app_ctx, late_delinquent, as_of=date(2026, 11, 7))[0] == "SKIPPED_STALE"
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(CollectionCase)) == 0


# ------------------------------------------------------------------- whole-stream: replay, resume, failure, snapshot scan
def test_full_stream_poll_replay_and_snapshot_scan_are_idempotent(factory, app_ctx, banking):
    eligible_now = banking.list_eligible_accounts(AS_OF, limit=5000)
    first = ingestor.poll(factory, app_ctx, as_of=AS_OF)
    assert first.failed == 0 and first.fetched > 1000
    assert first.duplicates > 0 and first.stale > 0  # the seeder really does produce duplicate and delayed deliveries
    assert first.cases_created == len(eligible_now)
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(CollectionCase)) == len(eligible_now)
        assert db.scalar(select(func.count()).select_from(CollectionCase).where(CollectionCase.status != "CLOSED")) == len(eligible_now)
        # every case mirrors the bank's authoritative state
        for c in db.scalars(select(CollectionCase).limit(10)):
            s = banking.get_account_snapshot(c.account_id, AS_OF)
            assert (c.dpd, c.bucket, c.overdue_amount) == (s.dpd, s.bucket, s.overdue_amount)
    again = ingestor.poll(factory, app_ctx, as_of=AS_OF)
    assert again.fetched == 0  # checkpointed
    ingestor.reset_cursor(factory, app_ctx)
    replay = ingestor.poll(factory, app_ctx, as_of=AS_OF)
    assert replay.fetched == first.fetched and replay.duplicates == replay.fetched and replay.cases_created == 0 and replay.applied == 0
    scan = ingestor.scan_eligible(factory, app_ctx, as_of=AS_OF)
    assert scan.fetched == len(eligible_now) and scan.cases_created == 0 and scan.no_action == len(eligible_now)
    stats = ingestor.stats(factory, app_ctx)
    assert stats["failed_events"] == 0 and stats["events_duplicate"] >= first.duplicates + replay.duplicates


def test_snapshot_scan_alone_discovers_every_eligible_account(factory, app_ctx, banking):
    n = len(banking.list_eligible_accounts(AS_OF, limit=5000))
    res = ingestor.scan_eligible(factory, app_ctx, as_of=AS_OF, page=7)  # small pages exercise keyset pagination
    assert res.cases_created == n and res.failed == 0
    assert ingestor.scan_eligible(factory, app_ctx, as_of=AS_OF).cases_created == 0
    with factory() as db:
        assert db.scalar(select(CollectionCase.opening_source).limit(1)) == "SNAPSHOT"


def test_a_failing_event_is_recorded_retried_and_never_duplicates_work(factory, app_ctx, banking, upstream, monkeypatch):
    snap = eligible(banking)
    ev = event_for(upstream, banking, snap)
    real = app_ctx.banking.get_account_snapshot
    calls = {"n": 0}

    def flaky(account_id, as_of):
        calls["n"] += 1
        raise RuntimeError("upstream timeout")

    monkeypatch.setattr(app_ctx.banking, "get_account_snapshot", flaky)
    assert ingestor.process_event(factory, app_ctx, ev, as_of=AS_OF)[0] == "FAILED"
    with factory() as db:
        pe = db.get(ProcessedEvent, ev.event_id)
        assert pe.outcome == "FAILED" and "upstream timeout" in pe.error and pe.attempts == 1
        assert db.scalar(select(func.count()).select_from(CollectionCase)) == 0  # nothing half-applied
        assert db.get(AccountEventState, snap.account_id) is None
    monkeypatch.setattr(app_ctx.banking, "get_account_snapshot", real)
    res = ingestor.retry_failed(factory, app_ctx, as_of=AS_OF)
    assert res.applied == 1 and res.cases_created == 1
    with factory() as db:
        pe = db.get(ProcessedEvent, ev.event_id)
        assert pe.outcome == "APPLIED" and pe.attempts == 2 and pe.error is None
        assert db.scalar(select(func.count()).select_from(CollectionCase)) == 1
    assert ingestor.retry_failed(factory, app_ctx, as_of=AS_OF).fetched == 0


def test_events_delivered_after_the_business_date_are_not_consumed_yet(factory, app_ctx, banking, upstream):
    snap = eligible(banking)
    upstream.emit_event(snap.account_id, snap.account_number, snap.customer_id, "ACCOUNT_DELINQUENT", sequence=9100, delivered_at=at(20))
    from app.infrastructure.banking.base import EventCursor

    assert all(e.account_sequence != 9100 for e in banking.fetch_events(EventCursor(), AS_OF, 5000))
    assert any(e.account_sequence == 9100 for e in banking.fetch_events(EventCursor(), date(2026, 11, 21), 5000))
