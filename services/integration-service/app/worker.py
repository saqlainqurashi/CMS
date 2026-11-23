"""Long-running pipeline workers:  python -m app.worker   (INTEGRATION_ROLES=all | relay,delinquency-bridge,collections-bridge)

Each role is its own thread with its own restart-on-error loop. Consumers use manual commits AFTER the handler succeeds (or the message is
dead-lettered), so a crash or broker restart re-delivers at most the uncommitted message; every downstream step is idempotent.
"""
from __future__ import annotations

import logging
import signal
import threading
import time

from sqlalchemy import create_engine

from app.config import Settings, get_settings
from app.http import Permanent, ServiceClient, Transient
from app.kafka_io import KafkaPublishError, Publisher, ensure_topics, make_consumer
from app.pipeline import BankingRelay, CollectionsBridge, DateTick, DelinquencyBridge, DelinquencyRelay, dlq_record
from app.store import Store

log = logging.getLogger("integration.worker")


def consume_loop(stop: threading.Event, settings: Settings, topic: str, group: str, handler, publisher: Publisher, stage: str, on_fail) -> None:
    consumer = make_consumer(settings.kafka_bootstrap, group, topic)
    try:
        while not stop.is_set():
            msg = consumer.poll(1.0)
            if msg is None:
                continue
            if msg.error():
                log.warning("%s consumer error: %s", stage, msg.error())
                continue
            value, key = msg.value(), (msg.key() or b"").decode()
            attempts = 0
            while not stop.is_set():
                try:
                    handler(value)
                    break
                except Permanent as exc:
                    dead_letter(settings, publisher, topic, key, value, stage, str(exc), on_fail)
                    break
                except Transient as exc:
                    attempts += 1
                    on_fail(value, str(exc), False)
                    if attempts >= settings.max_attempts:
                        dead_letter(settings, publisher, topic, key, value, stage, f"gave up after {attempts} attempts: {exc}", on_fail)
                        break
                    stop.wait(min(2 ** attempts, 15))
            else:
                return  # shutting down mid-retry: do NOT commit, the message is redelivered next start
            consumer.commit(message=msg, asynchronous=False)
    finally:
        consumer.close()


def dead_letter(settings, publisher, topic, key, value, stage, error, on_fail) -> None:
    log.error("dead-lettering (%s): %s", stage, error)
    while True:
        try:
            publisher.publish(settings.topic_dlq, key or "unknown", dlq_record(topic, key, value, stage, error))
            break
        except KafkaPublishError:
            time.sleep(2)
    on_fail(value, error, True)


def poll_loop(stop: threading.Event, interval: float, name: str, fn) -> None:
    while not stop.is_set():
        try:
            fn()
        except Exception as exc:  # noqa: BLE001  the loop must survive anything (broker down, service restarting ...)
            log.warning("%s cycle failed: %s", name, f"{type(exc).__name__}: {str(exc)[:120]}")
            stop.wait(min(interval * 5, 10))
            continue
        stop.wait(interval)


def run(settings: Settings | None = None, stop: threading.Event | None = None) -> None:
    settings = settings or get_settings()
    stop = stop or threading.Event()
    store = Store(create_engine(settings.database_url, pool_pre_ping=True))
    banking = create_engine(settings.banking_database_url, pool_pre_ping=True)
    while not stop.is_set():
        try:
            ensure_topics(settings.kafka_bootstrap, [settings.topic_banking, settings.topic_delinquency, settings.topic_dlq], settings.topic_partitions)
            break
        except Exception as exc:  # noqa: BLE001
            log.warning("waiting for Kafka: %s", type(exc).__name__)
            stop.wait(3)
    publisher = Publisher(settings.kafka_bootstrap)
    delinq = ServiceClient(settings.delinquency_base_url, settings.jwt_secret_key, settings.service_subject, settings.http_timeout_seconds)
    coll = ServiceClient(settings.collections_base_url, settings.jwt_secret_key, settings.service_subject, settings.http_timeout_seconds)
    roles = set(settings.roles)
    everything = "all" in roles
    threads: list[threading.Thread] = []

    def spawn(name, target, *args):
        thread = threading.Thread(target=target, args=args, name=name, daemon=True)
        thread.start()
        threads.append(thread)

    if everything or "relay" in roles:
        relay, drelay, tick = BankingRelay(settings, banking, store, publisher), DelinquencyRelay(settings, delinq, store, publisher), DateTick(settings, banking, store, delinq, coll)
        spawn("banking-relay", poll_loop, stop, settings.poll_interval_seconds, "banking-relay", relay.run_once)
        spawn("delinquency-relay", poll_loop, stop, settings.poll_interval_seconds, "delinquency-relay", drelay.run_once)
        spawn("date-tick", poll_loop, stop, settings.poll_interval_seconds * 2, "date-tick", tick.run_once)
    if everything or "delinquency-bridge" in roles:
        bridge = DelinquencyBridge(settings, delinq, store)

        def failed_banking(value: bytes, error: str, dead: bool) -> None:
            try:
                import json

                store.record_failure(json.loads(value)["event_id"], error, dead=dead)
            except Exception:  # noqa: BLE001
                pass

        spawn("delinquency-bridge", consume_loop, stop, settings, settings.topic_banking, settings.group_delinquency, bridge.handle, publisher, "delinquency", failed_banking)
    if everything or "collections-bridge" in roles:
        cbridge = CollectionsBridge(settings, coll, store)

        def failed_collections(value: bytes, error: str, dead: bool) -> None:
            try:
                import json

                store.relay_failure(str(json.loads(value)["event_id"]), error)
            except Exception:  # noqa: BLE001
                pass

        spawn("collections-bridge", consume_loop, stop, settings, settings.topic_delinquency, settings.group_collections, cbridge.handle, publisher, "collections", failed_collections)
    log.info("workers started: %s", [t.name for t in threads])
    while not stop.is_set():
        if not all(t.is_alive() for t in threads):
            log.error("a worker thread died; exiting so the container restarts")
            stop.set()
            raise SystemExit(1)
        stop.wait(2)
    for t in threads:
        t.join(timeout=10)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    run(stop=stop)


if __name__ == "__main__":
    main()
