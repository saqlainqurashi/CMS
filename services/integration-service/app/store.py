"""Flow-tracking store (schema `integration`). Every state change is a single idempotent statement."""
from __future__ import annotations

import json
from datetime import UTC, date, datetime

from sqlalchemy import Engine, text


def _j(value):
    return json.loads(json.dumps(value, default=str))


class Store:
    def __init__(self, engine: Engine):
        self.engine = engine

    # ---- banking relay -------------------------------------------------------------------------------------------------
    def relay_cursor(self) -> tuple[datetime, str]:
        with self.engine.connect() as c:
            row = c.execute(text("SELECT recorded_at, event_id FROM integration.event_flow ORDER BY recorded_at DESC, event_id DESC LIMIT 1")).first()
        return (row[0], row[1]) if row else (datetime(1970, 1, 1, tzinfo=UTC), "")

    def recent_relay_points(self, limit: int = 200) -> list[tuple[datetime, str]]:
        with self.engine.connect() as c:
            rows = c.execute(text("SELECT recorded_at, event_id FROM integration.event_flow ORDER BY recorded_at DESC, event_id DESC LIMIT :n"), dict(n=limit)).all()
        return [(r[0], r[1]) for r in rows]

    def mark_published(self, env, partition: int, offset: int, account_number: str) -> None:
        with self.engine.begin() as c:
            c.execute(text("""INSERT INTO integration.event_flow(event_id,account_id,account_number,event_type,account_sequence,correlation_id,business_date,
                              occurred_at,recorded_at,status,published_at,kafka_partition,kafka_offset)
                              VALUES (:e,:a,:n,:t,:s,:c,:b,:o,:r,'PUBLISHED',now(),:p,:k)
                              ON CONFLICT (event_id) DO UPDATE SET kafka_partition=:p, kafka_offset=:k, published_at=now(), status='PUBLISHED', last_error=NULL, updated_at=now()"""),
                      dict(e=env.event_id, a=env.account_id, n=account_number, t=env.event_type, s=env.account_sequence, c=env.correlation_id,
                           b=env.business_date, o=env.occurred_at, r=env.recorded_at, p=partition, k=offset))

    def mark_dead(self, row: dict, error: str) -> None:
        with self.engine.begin() as c:
            c.execute(text("""INSERT INTO integration.event_flow(event_id,account_id,account_number,event_type,account_sequence,correlation_id,occurred_at,
                              recorded_at,status,last_error)
                              VALUES (:e,:a,:n,:t,:s,:e,:o,:r,'DEAD_LETTERED',:err)
                              ON CONFLICT (event_id) DO UPDATE SET status='DEAD_LETTERED', last_error=:err, updated_at=now()"""),
                      dict(e=row["event_id"], a=row["account_id"], n=row["account_number"], t=row["event_type"], s=row["account_sequence"],
                           o=row["occurred_at"], r=row["recorded_at"], err=error[:300]))

    # ---- delinquency stage ---------------------------------------------------------------------------------------------
    def delinquency_done(self, event_id: str, result: str, dcorr: str | None) -> None:
        with self.engine.begin() as c:
            c.execute(text("""UPDATE integration.event_flow SET delinquency_result=:r, delinquency_processed_at=now(), delinquency_correlation_id=:d,
                              status=CASE WHEN status='COLLECTIONS_PROCESSED' THEN status ELSE 'DELINQUENCY_PROCESSED' END,
                              last_error=NULL, updated_at=now() WHERE event_id=:e"""), dict(r=result, d=dcorr, e=event_id))
            if dcorr:  # outbox events relayed BEFORE this link existed are attached now (either order converges)
                c.execute(text("""UPDATE integration.event_flow f SET delinquency_event_ids=COALESCE((SELECT jsonb_agg(event_id::text ORDER BY published_at)
                                  FROM integration.delinquency_relay WHERE correlation_id=:d),'[]'::jsonb), updated_at=now() WHERE f.event_id=:e"""),
                          dict(d=dcorr, e=event_id))
                self._propagate(c, dcorr)

    def record_failure(self, event_id: str, error: str, *, dead: bool = False) -> None:
        with self.engine.begin() as c:
            c.execute(text("""UPDATE integration.event_flow SET attempts=attempts+1, last_error=:err,
                              status=CASE WHEN :dead THEN 'DEAD_LETTERED' WHEN status='PUBLISHED' THEN 'FAILED' ELSE status END, updated_at=now()
                              WHERE event_id=:e"""), dict(e=event_id, err=error[:300], dead=dead))

    # ---- delinquency outbox relay / collections stage ---------------------------------------------------------------------
    def delinquency_relayed(self, event: dict, partition: int, offset: int) -> None:
        with self.engine.begin() as c:
            c.execute(text("""INSERT INTO integration.delinquency_relay(event_id,account_id,event_type,correlation_id,published_at,kafka_partition,kafka_offset)
                              VALUES (:e,:a,:t,:c,now(),:p,:k) ON CONFLICT (event_id) DO UPDATE SET kafka_partition=:p, kafka_offset=:k"""),
                      dict(e=event["event_id"], a=event["account_id"], t=event["event_type"], c=event["correlation_id"], p=partition, k=offset))
            c.execute(text("""UPDATE integration.event_flow SET updated_at=now(), delinquency_event_ids=COALESCE((SELECT jsonb_agg(event_id::text ORDER BY published_at)
                              FROM integration.delinquency_relay WHERE correlation_id=:c),'[]'::jsonb) WHERE delinquency_correlation_id=:c"""),
                      dict(c=event["correlation_id"]))

    def collections_done(self, delinquency_event_id: str, outcome: str, case_id: str | None) -> None:
        with self.engine.begin() as c:
            row = c.execute(text("""UPDATE integration.delinquency_relay SET collections_outcome=:o, collections_processed_at=now(), case_id=:k, last_error=NULL
                                    WHERE event_id=:e RETURNING correlation_id"""), dict(o=outcome, k=case_id, e=delinquency_event_id)).first()
            if row:
                self._propagate(c, row[0])

    def _propagate(self, c, dcorr: str) -> None:
        """Copy the latest Collections result of this correlation's Delinquency events onto the originating banking-event row."""
        c.execute(text("""UPDATE integration.event_flow f SET collections_outcome=r.collections_outcome, collections_processed_at=r.collections_processed_at,
                          case_id=r.case_id, status='COLLECTIONS_PROCESSED', last_error=NULL, updated_at=now()
                          FROM (SELECT DISTINCT ON (correlation_id) collections_outcome, collections_processed_at, case_id, correlation_id
                                FROM integration.delinquency_relay WHERE correlation_id=:d AND collections_processed_at IS NOT NULL
                                ORDER BY correlation_id, collections_processed_at DESC) r
                          WHERE f.delinquency_correlation_id=r.correlation_id"""), dict(d=dcorr))

    def relay_failure(self, delinquency_event_id: str, error: str) -> None:
        with self.engine.begin() as c:
            c.execute(text("UPDATE integration.delinquency_relay SET attempts=attempts+1,last_error=:e WHERE event_id=:i"), dict(e=error[:300], i=delinquency_event_id))

    # ---- business-date cursor ------------------------------------------------------------------------------------------------
    def date_cursor(self, run_id: str) -> date | None:
        with self.engine.connect() as c:
            return c.scalar(text("SELECT business_date FROM integration.date_cursor WHERE run_id=:r"), dict(r=run_id))

    def set_date_cursor(self, run_id: str, d: date) -> None:
        with self.engine.begin() as c:
            c.execute(text("""INSERT INTO integration.date_cursor(run_id,business_date) VALUES (:r,:d)
                              ON CONFLICT (run_id) DO UPDATE SET business_date=:d, updated_at=now()"""), dict(r=run_id, d=d))

    # ---- monitor reads ---------------------------------------------------------------------------------------------------
    def flows(self, *, status: str | None, account_id: str | None, limit: int, offset: int) -> dict:
        where, params = ["1=1"], dict(n=limit, o=offset)
        if status:
            where.append("status=:s")
            params["s"] = status
        if account_id:
            where.append("account_id=CAST(:a AS uuid)")
            params["a"] = account_id
        clause = " AND ".join(where)
        with self.engine.connect() as c:
            total = c.scalar(text(f"SELECT count(*) FROM integration.event_flow WHERE {clause}"), params)  # noqa: S608 (clause is static text)
            rows = c.execute(text(f"SELECT * FROM integration.event_flow WHERE {clause} ORDER BY recorded_at DESC, event_id DESC LIMIT :n OFFSET :o"), params).mappings().all()  # noqa: S608
        return dict(items=[_j(dict(r)) for r in rows], total=total, limit=limit, offset=offset)

    def flow(self, event_id: str) -> dict | None:
        with self.engine.connect() as c:
            row = c.execute(text("SELECT * FROM integration.event_flow WHERE event_id=:e"), dict(e=event_id)).mappings().first()
        return _j(dict(row)) if row else None

    def delinquency_events(self, limit: int) -> list[dict]:
        with self.engine.connect() as c:
            rows = c.execute(text("SELECT * FROM integration.delinquency_relay ORDER BY published_at DESC LIMIT :n"), dict(n=limit)).mappings().all()
        return [_j(dict(r)) for r in rows]

    def summary(self) -> dict:
        with self.engine.connect() as c:
            counts = dict(c.execute(text("SELECT status, count(*) FROM integration.event_flow GROUP BY status")).all())
            relays = c.execute(text("SELECT count(*), count(collections_processed_at) FROM integration.delinquency_relay")).one()
        return dict(by_status=counts, delinquency_events=relays[0], delinquency_events_processed_by_collections=relays[1])

    def retryable(self, event_id: str) -> bool:
        with self.engine.connect() as c:
            return bool(c.scalar(text("SELECT 1 FROM integration.event_flow WHERE event_id=:e AND status IN ('FAILED','DEAD_LETTERED')"), dict(e=event_id)))
