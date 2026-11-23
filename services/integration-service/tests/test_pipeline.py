from __future__ import annotations

import json
import threading
import time
import uuid

import httpx
import pytest
from confluent_kafka import Consumer
from sqlalchemy import text

from app.contracts import FORBIDDEN_UPSTREAM, InvalidEvent, normalise
from app.http import Permanent, ServiceClient, Transient
from app.kafka_io import Publisher, ensure_topics
from app.pipeline import BankingRelay, CollectionsBridge, DelinquencyBridge, DelinquencyRelay
from app.store import Store
from app.worker import consume_loop
from tests.conftest import add_event

pytestmark = [pytest.mark.db, pytest.mark.kafka]


def read_all(bootstrap, topic, want, timeout=15):
    c = Consumer({"bootstrap.servers": bootstrap, "group.id": "reader-" + uuid.uuid4().hex, "auto.offset.reset": "earliest", "enable.auto.commit": False})
    c.subscribe([topic])
    out, end = [], time.time() + timeout
    while len(out) < want and time.time() < end:
        m = c.poll(0.5)
        if m is not None and not m.error():
            out.append(m)
    c.close()
    return out


def row(**kw):
    base = dict(event_id="SIM-EVT-x", event_type="PAYMENT_POSTED", source_system="BANKING_SIMULATOR", account_id=uuid.uuid4(), account_sequence=1,
                occurred_at=__import__("datetime").datetime.now(__import__("datetime").UTC), recorded_at=__import__("datetime").datetime.now(__import__("datetime").UTC),
                payload={"business_date": "2026-11-06"})
    return {**base, **kw}


def test_contract_blocks_delinquency_owned_types_and_missing_business_date():
    for kind in FORBIDDEN_UPSTREAM:
        with pytest.raises(InvalidEvent):
            normalise(row(event_type=kind))
    with pytest.raises(InvalidEvent):
        normalise(row(payload={}))
    env = normalise(row(payload={"business_date": "2026-11-06", "amount": "10"}))
    assert env.schema_version == 1 and "business_date" not in env.payload and env.correlation_id == env.event_id
    assert not {"full_name", "phone", "email", "national_id"} & set(json.loads(env.model_dump_json()))


def test_relay_publishes_in_order_once_and_is_idempotent(settings, engine, account, bootstrap):
    ensure_topics(bootstrap, [settings.topic_banking, settings.topic_dlq], 2)
    ids = [add_event(engine, account, n, minute=n) for n in range(1, 6)]
    relay = BankingRelay(settings, engine, Store(engine), Publisher(bootstrap))
    assert relay.run_once() == 5
    assert relay.run_once() == 0  # nothing new: no duplicate publication
    msgs = read_all(bootstrap, settings.topic_banking, 5)
    assert [json.loads(m.value())["event_id"] for m in msgs] == ids  # one account => one partition => strict order
    assert {m.key() for m in msgs} == {str(account["account_id"]).encode()}
    flows = Store(engine).flows(status=None, account_id=None, limit=10, offset=0)
    assert flows["total"] == 5 and {f["status"] for f in flows["items"]} == {"PUBLISHED"}
    assert all(f["kafka_offset"] is not None for f in flows["items"])


def test_relay_ignores_other_sources_and_dead_letters_invalid_events(settings, engine, account, bootstrap):
    ensure_topics(bootstrap, [settings.topic_banking, settings.topic_dlq], 2)
    add_event(engine, account, 1, source="MOCK_CORE_BANKING")
    bad = add_event(engine, account, 2, "PAYMENT_POSTED", payload={}, minute=1)
    good = add_event(engine, account, 3, minute=2)
    relay = BankingRelay(settings, engine, Store(engine), Publisher(bootstrap))
    assert relay.run_once() == 1
    store = Store(engine)
    assert store.flow(bad)["status"] == "DEAD_LETTERED" and store.flow(good)["status"] == "PUBLISHED"
    dlq = read_all(bootstrap, settings.topic_dlq, 1)
    assert dlq and json.loads(dlq[0].value())["stage"] == "relay"


def test_broker_outage_loses_nothing(settings, engine, account, bootstrap, monkeypatch):
    ensure_topics(bootstrap, [settings.topic_banking, settings.topic_dlq], 2)
    ids = [add_event(engine, account, n, minute=n) for n in range(1, 4)]
    pub = Publisher(bootstrap)
    real, calls = pub.publish, {"n": 0}

    def flaky(topic, key, value, headers=None):
        calls["n"] += 1
        if calls["n"] == 2:
            from app.kafka_io import KafkaPublishError

            raise KafkaPublishError("broker down")
        return real(topic, key, value, headers)

    monkeypatch.setattr(pub, "publish", flaky)
    relay = BankingRelay(settings, engine, Store(engine), pub)
    assert relay.run_once() == 1  # stops at the failure: order preserved, event 2 NOT recorded as sent
    assert Store(engine).flow(ids[1]) is None
    monkeypatch.setattr(pub, "publish", real)
    assert relay.run_once() == 2
    assert [json.loads(m.value())["event_id"] for m in read_all(bootstrap, settings.topic_banking, 3)] == ids


def service(handler, settings, sub="svc-integration-service"):
    return ServiceClient("http://svc.test", settings.jwt_secret_key, sub, 5, transport=httpx.MockTransport(handler))


def envelope(settings, engine, account, bootstrap, seq=1):
    ensure_topics(bootstrap, [settings.topic_banking, settings.topic_delinquency, settings.topic_dlq], 2)
    eid = add_event(engine, account, seq)
    BankingRelay(settings, engine, Store(engine), Publisher(bootstrap)).run_once()
    return eid


def test_full_chain_links_banking_event_to_delinquency_event_to_case(settings, engine, account, bootstrap):
    store, pub = Store(engine), Publisher(bootstrap)
    ensure_topics(bootstrap, [settings.topic_banking, settings.topic_delinquency, settings.topic_dlq], 2)
    eid = add_event(engine, account, 1, "INSTALLMENT_DUE")
    case_id, d_event = str(uuid.uuid4()), str(uuid.uuid4())
    sent = {}

    def delinquency(request: httpx.Request):
        if request.url.path.endswith("/events/replay"):
            sent["replay"] = json.loads(request.content)
            return httpx.Response(200, json={"items": [{"event_id": eid, "status": "PROCESSED"}]}, headers={"x-request-id": "dcorr-0001"})
        if request.url.path.endswith("/outbox"):
            ev = {"schema_version": 1, "event_id": d_event, "event_type": "ACCOUNT_DELINQUENT", "account_id": str(account["account_id"]), "account_sequence": 1,
                  "correlation_id": "dcorr-0001", "effective_at": "2026-11-07T23:59:59+05:00", "recorded_at": "2026-11-07T10:00:00+05:00", "current": {}}
            return httpx.Response(200, json={"items": [{"id": d_event, "payload": ev}]})
        sent["acked"] = request.url.path
        return httpx.Response(204)

    def collections(request: httpx.Request):
        sent["collections"] = json.loads(request.content)["event_id"]
        return httpx.Response(200, json={"outcome": "APPLIED", "case_id": case_id, "cases_created": 1})

    stop = threading.Event()
    BankingRelay(settings, engine, store, pub).run_once()
    bridge = DelinquencyBridge(settings, service(delinquency, settings), store)
    t1 = threading.Thread(target=consume_loop, args=(stop, settings, settings.topic_banking, settings.group_delinquency, bridge.handle, pub, "delinquency", lambda *a: None))
    t1.start()
    deadline = time.time() + 20
    while time.time() < deadline and (store.flow(eid) or {}).get("status") != "DELINQUENCY_PROCESSED":
        time.sleep(0.2)
    assert store.flow(eid)["status"] == "DELINQUENCY_PROCESSED" and sent["replay"] == {"business_date": "2026-11-06", "event_ids": [eid]}
    assert DelinquencyRelay(settings, service(delinquency, settings), store, pub).run_once() == 1 and sent["acked"].endswith(f"/outbox/{d_event}/ack")
    cbridge = CollectionsBridge(settings, service(collections, settings), store)
    t2 = threading.Thread(target=consume_loop, args=(stop, settings, settings.topic_delinquency, settings.group_collections, cbridge.handle, pub, "collections", lambda *a: None))
    t2.start()
    while time.time() < deadline and (store.flow(eid) or {}).get("status") != "COLLECTIONS_PROCESSED":
        time.sleep(0.2)
    stop.set()
    t1.join(10)
    t2.join(10)
    final = store.flow(eid)
    assert final["status"] == "COLLECTIONS_PROCESSED" and final["case_id"] == case_id and final["delinquency_event_ids"] == [d_event]
    assert final["collections_outcome"] == "APPLIED" and sent["collections"] == d_event


def test_transient_failures_retry_then_dead_letter_and_permanent_goes_straight_to_dlq(settings, engine, account, bootstrap):
    store, pub = Store(engine), Publisher(bootstrap)
    eid = envelope(settings, engine, account, bootstrap)
    stop, failures = threading.Event(), []
    bridge = DelinquencyBridge(settings, service(lambda r: httpx.Response(503), settings), store)
    t = threading.Thread(target=consume_loop, args=(stop, settings, settings.topic_banking, settings.group_delinquency, bridge.handle, pub, "delinquency",
                                                    lambda v, e, dead: (failures.append((e, dead)), store.record_failure(json.loads(v)["event_id"], e, dead=dead))))
    t.start()
    deadline = time.time() + 25
    while time.time() < deadline and (store.flow(eid) or {}).get("status") != "DEAD_LETTERED":
        time.sleep(0.2)
    stop.set()
    t.join(10)
    assert store.flow(eid)["status"] == "DEAD_LETTERED" and "gave up after 2 attempts" in store.flow(eid)["last_error"]
    assert read_all(bootstrap, settings.topic_dlq, 1)
    assert [d for _, d in failures][-1] is True
    with pytest.raises(Permanent):
        DelinquencyBridge(settings, service(lambda r: httpx.Response(422, json={"message": "no"}), settings), store).handle(b'{"schema_version": 1}')
    with pytest.raises(Transient):
        DelinquencyBridge(settings, service(lambda r: httpx.Response(200, json={"items": [{"event_id": "x", "status": "FAILED"}]}), settings), store).handle(
            __import__("app.contracts", fromlist=["x"]).normalise(row()).model_dump_json().encode())


def test_unacknowledged_message_is_redelivered_after_consumer_restart(settings, engine, account, bootstrap):
    pub = Publisher(bootstrap)
    eid = envelope(settings, engine, account, bootstrap)
    seen = []

    def crashy(value):
        seen.append(json.loads(value)["event_id"])
        raise Transient("simulated crash before commit")

    stop = threading.Event()
    t = threading.Thread(target=consume_loop, args=(stop, settings, settings.topic_banking, settings.group_delinquency, crashy, pub, "delinquency", lambda *a: None))
    t.start()
    while not seen:
        time.sleep(0.1)
    stop.set()  # shut down mid-retry: the offset must NOT be committed
    t.join(10)
    ok = []
    stop2 = threading.Event()
    t2 = threading.Thread(target=consume_loop, args=(stop2, settings, settings.topic_banking, settings.group_delinquency, lambda v: ok.append(json.loads(v)["event_id"]), pub, "delinquency", lambda *a: None))
    t2.start()
    deadline = time.time() + 20
    while not ok and time.time() < deadline:
        time.sleep(0.2)
    stop2.set()
    t2.join(10)
    assert ok == [eid]


def test_date_tick_reconciles_once_per_move(settings, engine, account):
    from app.pipeline import DateTick

    store, calls = Store(engine), []

    def handler(request: httpx.Request):
        calls.append(request.url.path)
        return httpx.Response(200, json={})

    tick = DateTick(settings, engine, store, service(handler, settings), service(handler, settings))
    assert tick.run_once() is False and calls == []  # first sight just records the date
    from sqlalchemy import text

    with engine.begin() as c:
        c.execute(text("UPDATE seed_runs SET as_of_date='2026-11-09' WHERE run_id=:r"), {"r": "int-test-run"})
    assert tick.run_once() is True
    assert calls == [f"/api/v1/internal/delinquency/reconcile/{account['account_id']}", "/api/v1/internal/reconcile"]
    assert tick.run_once() is False and len(calls) == 2


def test_relay_recovers_when_banking_data_was_reset_and_the_clock_restarted(settings, engine, account, bootstrap):
    """Clear database / reseed removes the banking events and restarts the simulator clock, while the integration flow history stays.
    New events recorded EARLIER than the old cursor must still be published (they used to be skipped forever)."""
    ensure_topics(bootstrap, [settings.topic_banking, settings.topic_dlq], 2)
    for n in range(1, 4):
        add_event(engine, account, n, minute=10 + n)
    relay = BankingRelay(settings, engine, Store(engine), Publisher(bootstrap))
    assert relay.run_once() == 3
    with engine.begin() as c:  # the reset: banking events gone, flow history kept
        c.execute(text("DELETE FROM banking_events"))
    fresh = [add_event(engine, account, n, minute=n) for n in (1, 2)]  # clock restarted: earlier than every published event
    assert relay.run_once() == 2
    assert relay.run_once() == 0
    published = [json.loads(m.value())["event_id"] for m in read_all(bootstrap, settings.topic_banking, 5)]
    assert published[-2:] == fresh
