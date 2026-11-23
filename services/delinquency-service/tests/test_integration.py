from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal as D
from uuid import uuid4

import pytest
from alembic import command
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import DBAPIError

from app.application.reconciliation import Reconciler
from app.infrastructure import models as m
from app.schemas.contracts import DelinquencyEvent, Evaluation

pytestmark = pytest.mark.db
ON = Evaluation(business_date=date(2026, 11, 6))


def test_migration_and_immutable_owned_records(database):
    engine, _, cfg = database
    command.upgrade(cfg, "head")
    with engine.connect() as c:
        names = c.scalars(text("SELECT tablename FROM pg_tables WHERE schemaname='delinquency'")).all()
        assert set(["account_delinquency_state", "delinquency_history", "event_outbox", "processed_events"]) <= set(names)
        cross = c.scalar(
            text(
                "SELECT count(*) FROM pg_constraint WHERE contype='f' AND connamespace='delinquency'::regnamespace AND confrelid::regclass::text NOT LIKE 'delinquency.%'"
            )
        )
        assert cross == 0


def test_adapter_matches_all_seed_point_in_time_snapshots(database, banking):
    engine, _, _ = database
    with engine.connect() as c:
        before = c.scalar(text("SELECT md5(string_agg(t::text,'' ORDER BY snapshot_id)) FROM public.delinquency_snapshots t"))
        rows = c.execute(text("SELECT * FROM public.delinquency_snapshots ORDER BY account_id,snapshot_date")).mappings().all()
    assert len(rows) > 300
    for expected in rows:
        actual = banking.snapshot(expected["account_id"], Evaluation(business_date=expected["snapshot_date"]))
        assert (actual.dpd, actual.bucket, actual.overdue_amount, actual.overdue_obligation_count) == (
            expected["dpd"],
            expected["bucket"],
            expected["overdue_amount"],
            expected["overdue_obligation_count"],
        ), str(expected["account_id"]) + str(expected["snapshot_date"])
    with engine.connect() as c:
        assert c.scalar(text("SELECT md5(string_agg(t::text,'' ORDER BY snapshot_id)) FROM public.delinquency_snapshots t")) == before


def test_read_only_banking_connection(banking):
    with banking._connect() as c:
        with pytest.raises(DBAPIError):
            c.execute(text("UPDATE public.accounts SET status=status"))


def pick(banking):
    return next(a for a in banking.accounts(ON, None, 200) if banking.snapshot(a, ON).dpd > 1)


def test_concurrency_and_contracts(reconciler, banking, factory):
    account_id = pick(banking)
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda _: reconciler.reconcile(account_id, ON, str(uuid4())), range(12)))
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(m.state)) == 1
        assert db.scalar(select(func.count()).select_from(m.history)) == 1
        events = db.scalars(select(m.outbox.c.payload)).all()
        assert len(events) == 1
        event = DelinquencyEvent.model_validate(events[0])
        assert event.event_type == "ACCOUNT_DELINQUENT" and event.account_sequence == 1
        with pytest.raises(DBAPIError):
            db.execute(update(m.history).values(event_type="CORRUPT"))
            db.commit()


def test_event_duplicate_ordering_retry_checkpoint(reconciler, banking, factory):
    with factory() as db:
        events = (
            db.execute(
                text(
                    "SELECT * FROM public.banking_events WHERE account_id = (SELECT account_id FROM public.banking_events GROUP BY account_id HAVING count(*)>5 ORDER BY count(*) DESC LIMIT 1) ORDER BY account_id,account_sequence LIMIT 20"
                )
            )
            .mappings()
            .all()
        )
    newer, older = events[-1], events[0]
    assert newer["account_id"] == older["account_id"]
    assert reconciler.process(newer["event_id"], ON, "test") == "PROCESSED"
    assert reconciler.process(newer["event_id"], ON, "test") == "DUPLICATE"
    assert reconciler.process(older["event_id"], ON, "test") == "STALE"
    original = banking.snapshot

    def fail(*args):
        raise RuntimeError("temporary upstream outage")

    banking.snapshot = fail
    # Different account so its first event is not stale.
    with factory() as db:
        eid = db.scalar(text("SELECT event_id FROM public.banking_events WHERE account_id<>:id LIMIT 1"), {"id": newer["account_id"]})
    assert reconciler.process(eid, ON, "test") == "FAILED"
    banking.snapshot = original
    assert reconciler.process(eid, ON, "test") == "PROCESSED"
    first = reconciler.ingest(ON, 50, "poll")
    second = reconciler.ingest(ON, 50, "poll")
    assert first["deliveries"] == second["deliveries"] == 50
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(m.checkpoint)) == 1
        assert db.scalar(select(m.processed.c.attempts).where(m.processed.c.event_id == eid)) == 2


def test_old_evaluation_is_append_only(reconciler, banking, factory):
    account_id = pick(banking)
    reconciler.reconcile(account_id, ON, "current")
    earlier = Evaluation(business_date=date(2026, 10, 31))
    reconciler.reconcile(account_id, earlier, "historical")
    with factory() as db:
        current = db.execute(select(m.state)).mappings().one()
        assert current["effective_date"] == ON.business_date
        assert db.scalar(select(func.count()).select_from(m.history)) == 2
        assert db.scalar(select(func.count()).select_from(m.outbox)) == 1


def test_authoritative_mode_never_recalculates(database, settings, factory):
    from app.infrastructure.banking.postgres import PostgresBankingAdapter

    settings = settings.model_copy(update={"mode": "authoritative", "collection_min_overdue": D("99999999")})
    bank = PostgresBankingAdapter(database[0], settings)
    account_id = pick(bank)
    expected = bank.snapshot(account_id, ON)
    Reconciler(factory, bank, settings).reconcile(account_id, ON, "authoritative")
    with factory() as db:
        state = db.execute(select(m.state)).mappings().one()
        assert state["source_context"].startswith("authoritative:")
        assert state["snapshot"]["is_collection_eligible"] == expected.is_collection_eligible
        assert state["snapshot"]["overdue_amount"] == str(expected.overdue_amount)
