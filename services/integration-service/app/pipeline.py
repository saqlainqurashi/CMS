"""The four hops of the pipeline. Each is idempotent and safe to re-run after a crash (at-least-once; consumers deduplicate):

  BankingRelay      committed banking_events (the transactional outbox)      --publish-->  banking.account-events.v1
  DelinquencyBridge banking.account-events.v1       --POST replay-->           Delinquency Service (derives DPD/bucket/eligibility)
  DelinquencyRelay  Delinquency Service outbox       --publish-->  cms.delinquency-events.v1   (then ack)
  CollectionsBridge cms.delinquency-events.v1       --POST event-->            Collections Service (opens / refreshes / closes cases)
  DateTick          simulated business date moved   --reconcile-->             Delinquency (simulator accounts) + Collections (active cases)
"""
from __future__ import annotations

import json
import logging
from datetime import UTC, datetime

from sqlalchemy import Engine, text

from app.config import Settings
from app.contracts import AccountEventV1, InvalidEvent, encode, normalise
from app.http import Permanent, ServiceClient, Transient
from app.kafka_io import KafkaPublishError, Publisher
from app.store import Store

log = logging.getLogger("integration.pipeline")


def dlq_record(topic: str, key: str, value: bytes, stage: str, error: str) -> bytes:
    return json.dumps({"stage": stage, "original_topic": topic, "key": key, "error": error[:300], "value": value.decode(errors="replace")}).encode()


class BankingRelay:
    def __init__(self, settings: Settings, banking: Engine, store: Store, publisher: Publisher):
        self.s, self.banking, self.store, self.pub = settings, banking, store, publisher

    def _usable_cursor(self) -> tuple[datetime, str]:
        """The newest published event, unless the banking data was reset since (events cleared / reseeded, simulator clock restarted):
        then that event no longer exists and a cursor sitting at its old `recorded_at` would silently skip every new event recorded earlier.
        In that case fall back to the newest published event that still exists, or to the beginning."""
        ts, last_id = self.store.relay_cursor()
        if not last_id:
            return ts, last_id
        recent = self.store.recent_relay_points()
        ids = [i for _, i in recent]
        with self.banking.connect() as c:
            present = set(c.scalars(text(f"SELECT event_id FROM {self.s.banking_schema}.banking_events WHERE event_id = ANY(:ids)"), dict(ids=ids)).all())  # noqa: S608
        if last_id in present:
            return ts, last_id
        for point in recent:
            if point[1] in present:
                return point
        log.warning("banking events were reset: relay cursor rewound to the beginning")
        return datetime(1970, 1, 1, tzinfo=UTC), ""

    def run_once(self) -> int:
        """Publish committed, not-yet-published events in (recorded_at, event_id) order. Stops at the first broker failure so per-account
        order is never violated; the next cycle resumes from the same place."""
        ts, last_id = self._usable_cursor()
        sql = text(f"""SELECT e.* FROM {self.s.banking_schema}.banking_events e JOIN {self.s.banking_schema}.accounts a ON a.account_id = e.account_id
                       WHERE a.run_id = :run AND e.source_system = :src AND (e.recorded_at, e.event_id) > (:ts, :id)
                       ORDER BY e.recorded_at, e.event_id LIMIT :n""")  # noqa: S608 (schema is a validated identifier)
        with self.banking.connect() as c:
            rows = [dict(r) for r in c.execute(sql, dict(run=self.s.run_id, src=self.s.source_system, ts=ts, id=last_id, n=self.s.batch_size)).mappings()]
        sent = 0
        for row in rows:
            try:
                env = normalise(row)
            except InvalidEvent as exc:
                try:
                    self.pub.publish(self.s.topic_dlq, str(row["account_id"]), dlq_record(self.s.topic_banking, str(row["account_id"]), b"", "relay", str(exc)))
                except KafkaPublishError:
                    return sent  # cannot even dead-letter: stop, retry next cycle
                self.store.mark_dead(row, f"invalid event: {exc}")
                continue
            try:
                result = self.pub.publish(self.s.topic_banking, str(env.account_id), encode(env), {"event_type": env.event_type, "schema_version": "1"})
            except KafkaPublishError as exc:
                log.warning("publish failed for %s: %s", env.event_id, exc)
                return sent
            self.store.mark_published(env, result.partition, result.offset, row["account_number"])
            sent += 1
        return sent


class DelinquencyBridge:
    """Consumer handler for the banking topic. Raises Transient (retry, offset not committed) / Permanent (dead-letter)."""

    def __init__(self, settings: Settings, delinquency: ServiceClient, store: Store):
        self.s, self.http, self.store = settings, delinquency, store

    def handle(self, value: bytes) -> None:
        try:
            env = AccountEventV1.model_validate_json(value)
        except Exception as exc:
            raise Permanent(f"invalid event contract: {str(exc)[:150]}") from None
        resp = self.http.request("POST", "/api/v1/internal/delinquency/events/replay",
                                 json={"business_date": env.business_date.isoformat(), "event_ids": [env.event_id]})
        try:
            status = resp.json()["items"][0]["status"]
        except (ValueError, KeyError, IndexError, TypeError):
            raise Transient("unexpected replay response") from None
        if status == "FAILED":
            raise Transient("Delinquency could not process the event yet")
        self.store.delinquency_done(env.event_id, status, resp.headers.get("x-request-id"))


class DelinquencyRelay:
    def __init__(self, settings: Settings, delinquency: ServiceClient, store: Store, publisher: Publisher):
        self.s, self.http, self.store, self.pub = settings, delinquency, store, publisher

    def run_once(self) -> int:
        items = self.http.request("GET", "/api/v1/internal/delinquency/outbox", params={"limit": self.s.batch_size}).json()["items"]
        sent = 0
        for item in items:
            event = item["payload"]
            if str(event.get("event_id")) != str(item["id"]):
                log.error("outbox row %s has a mismatching payload id; skipping", item["id"])
                continue
            try:
                result = self.pub.publish(self.s.topic_delinquency, str(event["account_id"]), json.dumps(event).encode(),
                                          {"event_type": event["event_type"], "schema_version": str(event.get("schema_version", 1))})
            except KafkaPublishError as exc:
                log.warning("delinquency publish failed for %s: %s", item["id"], exc)
                return sent
            self.store.delinquency_relayed(event, result.partition, result.offset)
            self.http.request("POST", f"/api/v1/internal/delinquency/outbox/{item['id']}/ack")
            sent += 1
        return sent


class CollectionsBridge:
    def __init__(self, settings: Settings, collections: ServiceClient, store: Store):
        self.s, self.http, self.store = settings, collections, store

    def handle(self, value: bytes) -> None:
        try:
            event = json.loads(value)
            event_id = str(event["event_id"])
        except (ValueError, KeyError, TypeError):
            raise Permanent("invalid delinquency event") from None
        try:
            resp = self.http.request("POST", "/api/v1/internal/delinquency-events", json=event)
        except (Transient, Permanent) as exc:
            self.store.relay_failure(event_id, str(exc))
            raise
        body = resp.json()
        self.store.collections_done(event_id, body["outcome"], body.get("case_id"))


class DateTick:
    """Scheduled evaluation: when the business date moves, re-evaluate simulator accounts (DPD grows daily with no new bank event) and
    refresh Collections' active cases (promise-to-pay outcomes, cures). This is the same routine for scheduled and manual advancement."""

    def __init__(self, settings: Settings, banking: Engine, store: Store, delinquency: ServiceClient, collections: ServiceClient):
        self.s, self.banking, self.store, self.delinq, self.coll = settings, banking, store, delinquency, collections

    def run_once(self) -> bool:
        with self.banking.connect() as c:
            current = c.scalar(text(f"SELECT as_of_date FROM {self.s.banking_schema}.seed_runs WHERE run_id=:r AND status='LOADED'"), dict(r=self.s.run_id))  # noqa: S608
        if current is None:
            return False
        known = self.store.date_cursor(self.s.run_id)
        if known is None:
            self.store.set_date_cursor(self.s.run_id, current)
            return False
        if current <= known:
            return False
        with self.banking.connect() as c:
            accounts = c.scalars(text(f"SELECT account_id FROM {self.s.banking_schema}.accounts WHERE run_id=:r AND account_number LIKE 'SIM-A-%' AND opened_date<=:d"),  # noqa: S608
                                 dict(r=self.s.run_id, d=current)).all()
        for account_id in accounts:
            self.delinq.request("POST", f"/api/v1/internal/delinquency/reconcile/{account_id}", json={"business_date": current.isoformat()})
        self.coll.request("POST", "/api/v1/internal/reconcile", json={"as_of": current.isoformat()})
        self.store.set_date_cursor(self.s.run_id, current)
        log.info("business date %s -> %s evaluated (%d accounts)", known, current, len(accounts))
        return True
