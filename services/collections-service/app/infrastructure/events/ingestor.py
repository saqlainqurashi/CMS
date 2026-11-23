"""Reliable banking-event ingestion (development: polling the seeder's delivery log; production: swap the adapter).

Kafka is NOT operational in this repository, so this is a polling consumer over `event_delivery_status` (the seeder's simulated
broker). It is built for at-least-once delivery:

* Idempotent: `processed_events.event_id` is a primary key, so redelivered / replayed events are counted as duplicates and do
  nothing. Business effects (case creation) are additionally protected by a unique index and per-account advisory locks.
* Ordering: deliveries are consumed in delivery order (which can be out of business order: delayed events). Each event carries
  a per-account `account_sequence`; an event older than the account's high-water mark is SKIPPED_STALE instead of overwriting
  newer state. Handlers always re-read authoritative state from the banking adapter, so an older event can never write
  older data over a newer sync.
* Recovery: the cursor (delivered_at, delivery_id) is checkpointed after each batch; a crash re-reads at most one batch and the
  dedupe makes that harmless. `replay` rewinds the cursor. Failures are recorded (FAILED, attempts, sanitized error) and retried
  with `retry_failed` up to INGESTION_MAX_ATTEMPTS.
* Business date: events delivered after the business `as_of` are not consumed yet; the as-of is explicit, never the wall clock.
"""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.application import case_service
from app.application.common import AppContext, RequestCtx
from app.domain.enums import ActorType, EventOutcome, OpeningSource
from app.infrastructure.banking.base import BankEvent, EventCursor
from app.infrastructure.models import AccountEventState, EventConsumerState, ProcessedEvent

log = logging.getLogger("collections.ingestion")
SYSTEM_CTX = RequestCtx(ActorType.SYSTEM, None, "event-ingestion", None)


@dataclass
class IngestionResult:
    fetched: int = 0
    applied: int = 0
    no_action: int = 0
    stale: int = 0
    duplicates: int = 0
    failed: int = 0
    cases_created: int = 0

    def as_dict(self) -> dict[str, int]:
        return self.__dict__.copy()


def handle_event(db: Session, app: AppContext, event: BankEvent, ctx: RequestCtx, *, as_of: date) -> tuple[EventOutcome, uuid.UUID | None]:
    """Apply one event inside the caller's transaction. Reads authoritative state; never trusts the payload for money."""
    case_service.lock_account(db, event.account_id)
    state = db.get(AccountEventState, event.account_id, with_for_update=True)
    if state is not None and event.account_sequence <= state.last_sequence:
        return EventOutcome.SKIPPED_STALE, None
    snap = app.banking.get_account_snapshot(event.account_id, as_of)
    outcome, case_id = EventOutcome.NO_ACTION, None
    if snap is not None:
        active = case_service.active_case_for_account(db, event.account_id, lock=True)
        if active is not None:
            case_service.refresh_case(db, app, active, ctx, as_of=as_of, snap=snap, event=event)
            outcome, case_id = EventOutcome.APPLIED, active.case_id
        elif case_service.is_eligible(app, snap):
            case, how = case_service.open_case_from_snapshot(db, app, snap, ctx, source=OpeningSource.EVENT, as_of=as_of, event=event)
            outcome, case_id = EventOutcome.APPLIED, case.case_id
            if how == "created":
                db.info["cases_created"] = db.info.get("cases_created", 0) + 1
    if state is None:
        db.add(AccountEventState(account_id=event.account_id, last_sequence=event.account_sequence, last_event_id=event.event_id))
    else:
        state.last_sequence, state.last_event_id = event.account_sequence, event.event_id
    return outcome, case_id


def process_event(factory: sessionmaker[Session], app: AppContext, event: BankEvent, *, as_of: date) -> tuple[str, int]:
    """Process one delivery in its own transaction. Returns (outcome-or-"DUPLICATE", cases_created)."""
    with factory() as db:
        existing = db.get(ProcessedEvent, event.event_id, with_for_update=True)
        if existing is not None and existing.outcome != EventOutcome.FAILED.value:
            existing.duplicate_deliveries += 1
            db.commit()
            return "DUPLICATE", 0
        try:
            outcome, case_id = handle_event(db, app, event, SYSTEM_CTX, as_of=as_of)
            if existing is None:
                db.add(ProcessedEvent(event_id=event.event_id, event_type=event.event_type, account_id=event.account_id,
                                      account_sequence=event.account_sequence, occurred_at=event.occurred_at, outcome=outcome.value,
                                      case_id=case_id))
            else:
                existing.outcome, existing.case_id, existing.error = outcome.value, case_id, None
                existing.attempts += 1
                existing.processed_at = func.now()
            created = db.info.get("cases_created", 0)
            db.commit()
            return outcome.value, created
        except IntegrityError:
            db.rollback()  # a concurrent consumer processed the same event first: that is a duplicate, not a failure
            with factory() as d2:
                if d2.get(ProcessedEvent, event.event_id) is not None:
                    return "DUPLICATE", 0
            return _record_failure(factory, event, "integrity_error"), 0
        except Exception as exc:
            db.rollback()
            log.warning("event %s failed: %s", event.event_id, type(exc).__name__)
            return _record_failure(factory, event, f"{type(exc).__name__}: {str(exc)[:200]}"), 0


def _record_failure(factory: sessionmaker[Session], event: BankEvent, error: str) -> str:
    with factory() as db:
        row = db.get(ProcessedEvent, event.event_id, with_for_update=True)
        if row is None:
            db.add(ProcessedEvent(event_id=event.event_id, event_type=event.event_type, account_id=event.account_id,
                                  account_sequence=event.account_sequence, occurred_at=event.occurred_at,
                                  outcome=EventOutcome.FAILED.value, error=error[:500]))
        else:
            row.outcome, row.error, row.attempts = EventOutcome.FAILED.value, error[:500], row.attempts + 1
        db.commit()
    return EventOutcome.FAILED.value


def _consumer(db: Session, name: str) -> EventConsumerState:
    row = db.get(EventConsumerState, name, with_for_update=True)
    if row is None:
        row = EventConsumerState(consumer=name)
        db.add(row)
        db.flush()
    return row


def poll(factory: sessionmaker[Session], app: AppContext, *, as_of: date | None = None, max_batches: int | None = None) -> IngestionResult:
    """Consume available deliveries up to the business as-of date, checkpointing after each batch."""
    as_of = as_of or app.clock.business_date()
    name, size = app.settings.ingestion_consumer_name, app.settings.ingestion_batch_size
    total, batches = IngestionResult(), 0
    while max_batches is None or batches < max_batches:
        with factory() as db:
            c = _consumer(db, name)
            cursor = EventCursor(c.cursor_delivered_at, c.cursor_delivery_id)
            db.commit()
        events = app.banking.fetch_events(cursor, as_of, size)
        if not events:
            break
        batch = IngestionResult(fetched=len(events))
        for ev in events:
            outcome, created = process_event(factory, app, ev, as_of=as_of)
            batch.cases_created += created
            if outcome == "DUPLICATE":
                batch.duplicates += 1
            elif outcome == EventOutcome.APPLIED.value:
                batch.applied += 1
            elif outcome == EventOutcome.NO_ACTION.value:
                batch.no_action += 1
            elif outcome == EventOutcome.SKIPPED_STALE.value:
                batch.stale += 1
            else:
                batch.failed += 1
        last = events[-1]
        with factory() as db:  # checkpoint AFTER the batch: a crash replays at most one batch, which dedupe absorbs
            c = _consumer(db, name)
            c.cursor_delivered_at, c.cursor_delivery_id = last.delivered_at, last.delivery_id
            c.events_applied += batch.applied
            c.events_duplicate += batch.duplicates
            c.events_failed += batch.failed
            c.events_stale += batch.stale
            c.events_no_action += batch.no_action
            db.commit()
        for k, v in batch.as_dict().items():
            setattr(total, k, getattr(total, k) + v)
        batches += 1
    return total


def reset_cursor(factory: sessionmaker[Session], app: AppContext) -> None:
    """Replay: rewind the consumer to the beginning. Already-processed events are deduplicated, so this is safe."""
    with factory() as db:
        c = _consumer(db, app.settings.ingestion_consumer_name)
        c.cursor_delivered_at = c.cursor_delivery_id = None
        db.commit()


def retry_failed(factory: sessionmaker[Session], app: AppContext, *, as_of: date | None = None) -> IngestionResult:
    as_of = as_of or app.clock.business_date()
    res = IngestionResult()
    with factory() as db:
        ids = list(db.scalars(select(ProcessedEvent.event_id).where(ProcessedEvent.outcome == EventOutcome.FAILED.value,
                                                                    ProcessedEvent.attempts < app.settings.ingestion_max_attempts)
                              .order_by(ProcessedEvent.first_seen_at)))
    for eid in ids:
        ev = app.banking.get_event(eid)
        if ev is None:
            continue
        res.fetched += 1
        out, created = process_event(factory, app, ev, as_of=as_of)
        res.cases_created += created
        res.failed += out == EventOutcome.FAILED.value
        res.applied += out == EventOutcome.APPLIED.value
        res.no_action += out == EventOutcome.NO_ACTION.value
        res.stale += out == EventOutcome.SKIPPED_STALE.value
    return res


def scan_eligible(factory: sessionmaker[Session], app: AppContext, *, as_of: date | None = None, page: int = 500) -> IngestionResult:
    """Snapshot-based discovery: open a case for every account whose latest delinquency snapshot is collection-eligible and that has
    no active case (covers accounts whose events were never delivered). Idempotent."""
    as_of = as_of or app.clock.business_date()
    res, after = IngestionResult(), None
    while True:
        accounts = app.banking.list_eligible_accounts(as_of, after=after, limit=page)
        if not accounts:
            break
        for snap in accounts:
            res.fetched += 1
            try:
                with factory() as db:
                    if case_service.active_case_for_account(db, snap.account_id) is not None:
                        res.no_action += 1
                        continue
                    _, how = case_service.open_case_from_snapshot(db, app, snap, SYSTEM_CTX, source=OpeningSource.SNAPSHOT, as_of=as_of)
                    db.commit()
                    res.applied += 1
                    res.cases_created += how in ("created", "reopened")
            except case_service.NotEligible:
                res.no_action += 1
            except Exception as exc:
                log.warning("snapshot scan failed for account %s: %s", snap.account_id, type(exc).__name__)
                res.failed += 1
        after = accounts[-1].account_id
        if len(accounts) < page:
            break
    return res


def stats(factory: sessionmaker[Session], app: AppContext) -> dict:
    with factory() as db:
        c = db.get(EventConsumerState, app.settings.ingestion_consumer_name)
        failed = db.scalar(select(func.count()).select_from(ProcessedEvent).where(ProcessedEvent.outcome == "FAILED")) or 0
        processed = db.scalar(select(func.count()).select_from(ProcessedEvent)) or 0
        return {"consumer": app.settings.ingestion_consumer_name, "processed_events": processed, "failed_events": failed,
                "events_applied": c.events_applied if c else 0, "events_duplicate": c.events_duplicate if c else 0,
                "events_stale": c.events_stale if c else 0, "events_no_action": c.events_no_action if c else 0,
                "cursor_delivered_at": c.cursor_delivered_at.isoformat() if c and c.cursor_delivered_at else None}


