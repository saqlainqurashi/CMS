from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from typing import cast
from uuid import UUID, uuid4

from sqlalchemy import insert, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.core.exceptions import Unprocessable
from app.infrastructure import models as m
from app.infrastructure.banking.base import BankingAdapter
from app.schemas.contracts import Bucket, DelinquencyEvent, Evaluation, EventType


def now():
    return datetime.now(UTC)


def lock(db, key: str):
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"), {"key": key})


class Reconciler:
    def __init__(self, factory: sessionmaker, banking: BankingAdapter, settings: Settings):
        self.factory, self.banking, self.cfg = factory, banking, settings

    def state_filter(self, account_id):
        return (m.state.c.account_id == account_id) & (m.state.c.source_context == self.cfg.context)

    def _apply(self, db, account_id: UUID, evaluation: Evaluation, correlation_id: str, event: dict | None = None):
        lock(db, self.cfg.context + str(account_id))
        previous = db.execute(select(m.state).where(self.state_filter(account_id)).with_for_update()).mappings().first()
        if event and previous and event["account_sequence"] <= previous["source_sequence"]:
            return "STALE"
        snap = self.banking.snapshot(account_id, evaluation)
        cutoff = evaluation.cutoff
        applied = previous is None or (snap.effective_date, cutoff) >= (previous["effective_date"], previous["posting_cutoff"])
        old = previous["snapshot"] if previous else None
        # Calculated onset for a first observation is bounded by available banking evidence.
        if self.cfg.mode == "calculated" and snap.bucket != "CURRENT":
            if old and old["bucket"] != "CURRENT" and applied:
                snap.delinquency_start_date = snap.delinquency_start_date or old.get("delinquency_start_date")
            if not snap.delinquency_start_date:
                if old and old["bucket"] == "CURRENT" and applied:
                    snap.delinquency_start_date = evaluation.business_date
                else:
                    from datetime import timedelta

                    if snap.oldest_unpaid_due_date is None:
                        raise Unprocessable("Calculated delinquency requires an oldest unpaid due date")
                    snap.delinquency_start_date = snap.oldest_unpaid_due_date + timedelta(days=self.cfg.grace_days + 1)
        current = snap.model_dump(mode="json")
        previous_bucket = old["bucket"] if old else "CURRENT"
        changed = old != current
        if not changed and previous and previous["posting_cutoff"] == cutoff:
            if event:
                db.execute(update(m.state).where(self.state_filter(account_id)).values(source_sequence=event["account_sequence"]))
            return "PROCESSED"
        kind = "SNAPSHOT"
        if applied and changed:
            if previous_bucket == "CURRENT" and snap.bucket != "CURRENT":
                kind = "ACCOUNT_DELINQUENT"
            elif previous_bucket != "CURRENT" and snap.bucket == "CURRENT":
                kind = "DELINQUENCY_CURED"
            elif previous_bucket != snap.bucket:
                kind = "DELINQUENCY_BUCKET_CHANGED"
            elif old:
                # Date-only progression is history; a change in DPD, amount, risk or eligibility is useful to Collections.
                significant = (
                    "dpd",
                    "overdue_amount",
                    "is_collection_eligible",
                    "overdue_obligation_count",
                    "risk_band",
                    "policy_version",
                    "resource",
                )
                if any(old.get(k) != current.get(k) for k in significant):
                    kind = "DELINQUENCY_UPDATED"
        fingerprint = hashlib.sha256(
            json.dumps(
                dict(snapshot=current, cutoff=cutoff.isoformat(), predecessor=previous["version"] if previous and applied else None),
                sort_keys=True,
            ).encode()
        ).hexdigest()
        version = previous["version"] + 1 if previous else 1
        ts = now()
        result = db.execute(
            pg_insert(m.history)
            .values(
                id=uuid4(),
                account_id=account_id,
                source_context=self.cfg.context,
                version=version,
                effective_date=snap.effective_date,
                posting_cutoff=cutoff,
                processed_at=ts,
                event_id=event["event_id"] if event else None,
                event_type=kind if applied else "HISTORICAL_RECONCILIATION",
                occurred_at=event["occurred_at"] if event else None,
                recorded_at=event["recorded_at"] if event else None,
                applied_to_current=applied,
                previous=old if applied else None,
                snapshot=current,
                fingerprint=fingerprint,
                correlation_id=correlation_id,
            )
            .on_conflict_do_nothing()
            .returning(m.history.c.id)
        ).scalar()
        if not result:
            return "PROCESSED"  # Identical historical evaluation is already recorded.
        if applied:
            values = dict(
                version=version,
                source_sequence=max(previous["source_sequence"] if previous else 0, event["account_sequence"] if event else 0),
                effective_date=snap.effective_date,
                posting_cutoff=cutoff,
                dpd=snap.dpd,
                bucket=snap.bucket,
                overdue_amount=snap.overdue_amount,
                eligible=snap.is_collection_eligible,
                product=snap.product,
                branch=snap.branch,
                risk_band=snap.risk_band,
                resource=snap.resource,
                snapshot=current,
                updated_at=ts,
            )
            db.execute(
                pg_insert(m.state)
                .values(account_id=account_id, source_context=self.cfg.context, **values)
                .on_conflict_do_update(index_elements=[m.state.c.account_id, m.state.c.source_context], set_=values)
            )
            if kind != "SNAPSHOT":
                outgoing = DelinquencyEvent(
                    event_id=uuid4(),
                    event_type=cast(EventType, kind),
                    account_id=account_id,
                    source_context=self.cfg.context,
                    account_sequence=version,
                    effective_at=cutoff,
                    recorded_at=ts,
                    correlation_id=correlation_id,
                    previous_dpd=old["dpd"] if old else 0,
                    previous_bucket=cast(Bucket, previous_bucket),
                    current=snap,
                )
                db.execute(
                    insert(m.outbox).values(
                        id=outgoing.event_id,
                        account_id=account_id,
                        source_context=self.cfg.context,
                        account_sequence=version,
                        payload=outgoing.model_dump(mode="json"),
                        created_at=ts,
                    )
                )
        db.execute(
            insert(m.audit).values(
                id=uuid4(),
                actor="reconciler",
                action=kind,
                account_id=account_id,
                recorded_at=ts,
                correlation_id=correlation_id,
                details={"applied_to_current": applied, "version": version},
            )
        )
        return "PROCESSED"

    def reconcile(self, account_id, evaluation, correlation_id):
        started = now()
        try:
            with self.factory.begin() as db:
                result = self._apply(db, account_id, evaluation, correlation_id)
                self._run(db, account_id, evaluation, correlation_id, started, "COMPLETED")
            return result
        except Exception as exc:
            with self.factory.begin() as db:
                self._run(db, account_id, evaluation, correlation_id, started, "FAILED", type(exc).__name__)
            raise

    def _run(self, db, account_id, evaluation, correlation_id, started, status, error=None):
        db.execute(
            insert(m.runs).values(
                id=uuid4(),
                source_context=self.cfg.context,
                account_id=account_id,
                business_date=evaluation.business_date,
                started_at=started,
                finished_at=now(),
                status=status,
                error_code=error,
                correlation_id=correlation_id,
            )
        )

    def process(self, event_id, evaluation, correlation_id):
        # Resolve immutable upstream record ourselves. Never trust caller-supplied financial/event attributes.
        event = self.banking.event(event_id)
        if event["recorded_at"] > evaluation.cutoff or event["occurred_at"] > evaluation.cutoff:
            raise Unprocessable("Event is not available at the evaluation cutoff")
        where = (m.processed.c.event_id == event_id) & (m.processed.c.source_context == self.cfg.context)
        with self.factory.begin() as db:
            lock(db, self.cfg.context + event_id)
            existing = db.execute(select(m.processed).where(where)).mappings().first()
            if existing and existing["status"] != "FAILED":
                return "DUPLICATE"
            attempt = existing["attempts"] + 1 if existing else 1
            error = None
            try:
                with db.begin_nested():
                    result = self._apply(db, event["account_id"], evaluation, correlation_id, event)
            except Exception as exc:
                result, error = "FAILED", type(exc).__name__
            values = dict(
                account_id=event["account_id"],
                status=result,
                attempts=attempt,
                error_code=error,
                next_retry_at=now() + timedelta(seconds=min(3600, 2 ** min(attempt, 12))) if error else None,
                evaluation=evaluation.model_dump(mode="json"),
                processed_at=now(),
            )
            db.execute(
                pg_insert(m.processed)
                .values(event_id=event_id, source_context=self.cfg.context, **values)
                .on_conflict_do_update(index_elements=[m.processed.c.event_id, m.processed.c.source_context], set_=values)
            )
            return result

    def ingest(self, evaluation, limit, correlation_id):
        counts: dict[str, int] = {}
        # Single poller per source, checkpoint only after inbox/state commits. Crash before checkpoint => harmless duplicates.
        with self.factory.begin() as control:
            lock(control, "poll:" + self.cfg.context)
            retry = (
                control.execute(
                    select(m.processed)
                    .where(
                        m.processed.c.source_context == self.cfg.context,
                        m.processed.c.status == "FAILED",
                        m.processed.c.next_retry_at <= now(),
                    )
                    .limit(limit)
                )
                .mappings()
                .all()
            )
            for r in retry:
                result = self.process(r["event_id"], Evaluation.model_validate(r["evaluation"]), correlation_id)
                counts[result] = counts.get(result, 0) + 1
            cursor_row = (
                control.execute(select(m.checkpoint).where(m.checkpoint.c.source_context == self.cfg.context)).mappings().first()
            )
            cursor = (
                (cursor_row["delivered_at"], cursor_row["delivery_id"])
                if cursor_row
                else (datetime(1970, 1, 1, tzinfo=UTC), UUID(int=0))
            )
            events = self.banking.events(evaluation, cursor, limit)
            for e in events:
                result = self.process(e["event_id"], evaluation, correlation_id)
                counts[result] = counts.get(result, 0) + 1
            if events:
                last = events[-1]
                values = dict(delivered_at=last["delivered_at"], delivery_id=last["delivery_id"])
                control.execute(
                    pg_insert(m.checkpoint)
                    .values(source_context=self.cfg.context, **values)
                    .on_conflict_do_update(index_elements=[m.checkpoint.c.source_context], set_=values)
                )
        return dict(counts=counts, deliveries=len(events), has_more=len(events) == limit)
