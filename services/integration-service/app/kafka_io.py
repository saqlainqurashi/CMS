"""Thin confluent-kafka wrappers: idempotent producer (acks=all, keyed by account id => per-account ordering), manual-commit consumers."""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass

from confluent_kafka import Consumer, KafkaException, Producer
from confluent_kafka.admin import AdminClient, NewTopic

log = logging.getLogger("integration.kafka")


@dataclass(frozen=True)
class Published:
    partition: int
    offset: int


class KafkaPublishError(Exception):
    pass


class Publisher:
    def __init__(self, bootstrap: str):
        self._p = Producer({"bootstrap.servers": bootstrap, "enable.idempotence": True, "acks": "all", "linger.ms": 5,
                            "message.timeout.ms": 15000, "client.id": "integration-publisher"})

    def publish(self, topic: str, key: str, value: bytes, headers: dict[str, str] | None = None) -> Published:
        """Blocks until the broker acknowledges (all in-sync replicas). Raises KafkaPublishError otherwise: caller must NOT record success."""
        result: dict = {}

        def done(err, msg):
            result["err"], result["msg"] = err, msg

        try:
            self._p.produce(topic, value=value, key=key.encode(), headers=[(k, v.encode()) for k, v in (headers or {}).items()], on_delivery=done)
            self._p.flush(20)
        except (KafkaException, BufferError) as exc:
            raise KafkaPublishError(str(exc)[:200]) from None
        if "err" not in result:
            raise KafkaPublishError("broker did not acknowledge in time")
        if result["err"] is not None:
            raise KafkaPublishError(str(result["err"])[:200])
        return Published(result["msg"].partition(), result["msg"].offset())


def make_consumer(bootstrap: str, group: str, topic: str) -> Consumer:
    c = Consumer({"bootstrap.servers": bootstrap, "group.id": group, "enable.auto.commit": False, "auto.offset.reset": "earliest",
                  "session.timeout.ms": 15000, "max.poll.interval.ms": 300000, "client.id": f"{group}-consumer"})
    c.subscribe([topic])
    return c


def ensure_topics(bootstrap: str, topics: list[str], partitions: int) -> None:
    admin = AdminClient({"bootstrap.servers": bootstrap})
    existing = set(admin.list_topics(timeout=10).topics)
    missing = [NewTopic(t, num_partitions=partitions, replication_factor=1) for t in topics if t not in existing]
    for name, future in admin.create_topics(missing).items() if missing else []:
        try:
            future.result()
        except KafkaException as exc:
            if "TOPIC_ALREADY_EXISTS" not in str(exc):
                raise
        log.info("created topic %s", name)


def broker_reachable(bootstrap: str) -> bool:
    try:
        AdminClient({"bootstrap.servers": bootstrap}).list_topics(timeout=3)
        return True
    except Exception:  # noqa: BLE001
        return False


def loads(raw: bytes) -> dict:
    return json.loads(raw.decode())
