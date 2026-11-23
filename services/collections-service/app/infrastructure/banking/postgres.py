"""Read-only PostgreSQL adapter over the data_seed banking tables (development / test upstream).

Reads only; every connection is put in READ ONLY mode and the runtime DB role has SELECT-only grants on these tables.
Schema names are validated identifiers (never user input).
"""
from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from sqlalchemy import Engine, text

from app.core.clock import end_of_business_day, local_date
from app.infrastructure.banking.base import (
    RELEVANT_EVENT_TYPES,
    AccountSnapshot,
    BankEvent,
    EventCursor,
    PaymentRecord,
)

_NIL = uuid.UUID(int=0)

_REASON_RANK = "CASE ds.snapshot_reason WHEN 'AS_OF' THEN 0 WHEN 'TRANSITION' THEN 1 ELSE 2 END"


class PostgresBankingAdapter:
    def __init__(self, engine: Engine, *, schema: str = "public", run_id: str | None = None, timezone: str = "Asia/Karachi"):
        self.engine, self.s, self.run_id, self.tz = engine, schema, run_id, timezone

    # ------------------------------------------------------------------ helpers
    def _rows(self, sql: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            conn.execute(text("SET TRANSACTION READ ONLY"))
            return [dict(r) for r in conn.execute(text(sql), params).mappings()]

    _catalog: dict[str, dict[str, Any]] | None = None
    _catalog_at: float = 0.0

    def product_catalog(self, ttl: float = 60.0) -> dict[str, dict[str, Any]]:
        """product_code -> {name, family, business_group} from the bank's product table (cached briefly; the catalogue changes rarely).
        Used only to label cases, so any failure returns what was last known (or nothing) instead of breaking a case read."""
        import time

        if self._catalog is not None and time.monotonic() - self._catalog_at < ttl:
            return self._catalog
        try:
            rows = self._rows(f"SELECT product_code, product_name, category, config FROM {self.s}.products", {})
            self._catalog = {r["product_code"]: {"name": r["product_name"], "family": (r["config"] or {}).get("family"),
                                                 "business_group": (r["config"] or {}).get("business_group")} for r in rows}
            self._catalog_at = time.monotonic()
        except Exception:
            self._catalog = self._catalog or {}
            self._catalog_at = time.monotonic() - ttl + 5  # retry soon, not on every request
        return self._catalog

    def ping(self) -> bool:
        try:
            self._rows(f"SELECT 1 AS ok FROM {self.s}.accounts LIMIT 1", {})
            return True
        except Exception:
            return False

    def latest_as_of_date(self) -> date | None:
        rows = self._rows(
            f"SELECT as_of_date FROM {self.s}.seed_runs WHERE status = 'LOADED' AND (CAST(:run AS text) IS NULL OR run_id = CAST(:run AS text)) "
            "ORDER BY created_at DESC LIMIT 1", {"run": self.run_id})
        return rows[0]["as_of_date"] if rows else None

    # ------------------------------------------------------------------ accounts
    def _snapshot_sql(self, *, single: bool) -> str:
        s = self.s
        scope = (f"AND ds.account_id IN (SELECT account_id FROM {s}.accounts WHERE run_id = :run)" if self.run_id else "")
        bscope = (f"AND b.account_id IN (SELECT account_id FROM {s}.accounts WHERE run_id = :run)" if self.run_id else "")
        id_filter = "AND ds.account_id = :account_id" if single else "AND (CAST(:after AS uuid) IS NULL OR ds.account_id > :after)"
        bid_filter = "AND b.account_id = :account_id" if single else "AND (CAST(:after AS uuid) IS NULL OR b.account_id > :after)"
        outer = ("WHERE a.account_id = :account_id" if single else
                 "WHERE l.is_collection_eligible AND (CAST(:after AS uuid) IS NULL OR a.account_id > :after)")
        run = "AND a.run_id = :run" if self.run_id else ""
        tail = "" if single else "ORDER BY a.account_id LIMIT :limit"
        return f"""
        WITH latest AS (
          SELECT DISTINCT ON (ds.account_id) ds.* FROM {s}.delinquency_snapshots ds
          WHERE ds.snapshot_date <= :as_of {id_filter} {scope}
          ORDER BY ds.account_id, ds.snapshot_date DESC, {_REASON_RANK}
        ), bal AS (
          SELECT DISTINCT ON (b.account_id) b.account_id, b.outstanding_balance, b.snapshot_date
          FROM {s}.account_balance_snapshots b WHERE b.snapshot_date <= :as_of {bid_filter} {bscope}
          ORDER BY b.account_id, b.snapshot_date DESC
        )
        SELECT a.account_id, a.account_number, a.run_id, a.customer_id, a.currency, a.status AS account_status, a.closed_date,
               a.is_restructured, ld.restructured_on,
               c.customer_ref, c.full_name, c.city,
               p.product_code, p.category AS product_category, br.branch_code,
               l.dpd, l.bucket, l.overdue_amount, l.is_collection_eligible, l.policy_version,
               l.snapshot_date AS delinquency_snapshot_date, l.oldest_unpaid_due_date, l.delinquency_start_date,
               bal.outstanding_balance, bal.snapshot_date AS balance_as_of
        FROM {s}.accounts a
        JOIN {s}.customers c ON c.customer_id = a.customer_id
        JOIN {s}.products p ON p.product_id = a.product_id
        JOIN {s}.branches br ON br.branch_id = a.branch_id
        LEFT JOIN {s}.loan_details ld ON ld.account_id = a.account_id
        LEFT JOIN latest l ON l.account_id = a.account_id
        LEFT JOIN bal ON bal.account_id = a.account_id
        {outer} {run} {tail}"""

    def _to_snapshot(self, r: dict[str, Any], as_of: date) -> AccountSnapshot:
        closed = r["closed_date"] is not None and r["closed_date"] <= as_of
        restructured = bool(r["is_restructured"]) and (r["restructured_on"] is None or r["restructured_on"] <= as_of)
        from decimal import Decimal

        return AccountSnapshot(
            account_id=r["account_id"], account_number=r["account_number"], run_id=r["run_id"], customer_id=r["customer_id"],
            customer_ref=r["customer_ref"], customer_name=r["full_name"], city=r["city"], product_code=r["product_code"],
            product_category=r["product_category"], bank_branch_code=r["branch_code"], currency=r["currency"],
            account_status="CLOSED" if closed else "ACTIVE", is_restructured=restructured,
            dpd=r["dpd"] if r["dpd"] is not None else 0, bucket=r["bucket"] or "CURRENT",
            overdue_amount=r["overdue_amount"] if r["overdue_amount"] is not None else Decimal("0.00"),
            is_collection_eligible=bool(r["is_collection_eligible"]), policy_version=r["policy_version"],
            delinquency_snapshot_date=r["delinquency_snapshot_date"], oldest_unpaid_due_date=r["oldest_unpaid_due_date"],
            delinquency_start_date=r["delinquency_start_date"], outstanding_balance=r["outstanding_balance"],
            balance_as_of=r["balance_as_of"])

    def get_account_snapshot(self, account_id: uuid.UUID, as_of: date) -> AccountSnapshot | None:
        rows = self._rows(self._snapshot_sql(single=True), {"account_id": account_id, "as_of": as_of, "run": self.run_id})
        return self._to_snapshot(rows[0], as_of) if rows else None

    def list_eligible_accounts(self, as_of: date, *, after: uuid.UUID | None = None, limit: int = 500) -> list[AccountSnapshot]:
        rows = self._rows(self._snapshot_sql(single=False), {"as_of": as_of, "after": after, "limit": limit, "run": self.run_id})
        return [self._to_snapshot(r, as_of) for r in rows]

    # ------------------------------------------------------------------ payments
    def list_payments(self, account_id: uuid.UUID, as_of: date) -> list[PaymentRecord]:
        cutoff = end_of_business_day(as_of, self.tz)
        rows = self._rows(f"""
            SELECT t.transaction_id, t.amount, t.channel, t.status, t.initiated_at, t.posted_at, t.effective_date, t.payment_context,
                   (SELECT min(r.posted_at) FROM {self.s}.payment_transactions r
                     WHERE r.reverses_transaction_id = t.transaction_id AND r.status = 'POSTED') AS reversal_posted_at
            FROM {self.s}.payment_transactions t
            WHERE t.account_id = :account_id AND t.txn_type = 'PAYMENT' AND t.initiated_at <= :cutoff
            ORDER BY t.initiated_at, t.transaction_id""", {"account_id": account_id, "cutoff": cutoff})
        out = []
        for r in rows:
            posted = r["posted_at"] is not None and r["posted_at"] <= cutoff
            status = r["status"]
            if status == "POSTED" and not posted:
                status = "PENDING"  # posted after as_of: not yet known at that date
            rev = r["reversal_posted_at"]
            out.append(PaymentRecord(
                transaction_id=str(r["transaction_id"]), amount=r["amount"], channel=r["channel"], status=status,
                initiated_at=r["initiated_at"], posted_at=r["posted_at"] if posted else None,
                effective_date=r["effective_date"] if posted else None, payment_context=r["payment_context"],
                posted_date=local_date(r["posted_at"], self.tz) if posted else None,
                reversed=rev is not None and rev <= cutoff, reversal_posted_at=rev if rev is not None and rev <= cutoff else None))
        return out

    # ------------------------------------------------------------------ events
    def get_event(self, event_id: str) -> BankEvent | None:
        rows = self._rows(f"""
            SELECT d.delivery_id, d.delivered_at, d.is_duplicate, e.event_id, e.event_type, e.source_system, e.account_id,
                   e.account_number, e.occurred_at, e.recorded_at, e.account_sequence, e.payload
            FROM {self.s}.banking_events e JOIN {self.s}.event_delivery_status d ON d.event_id = e.event_id
            WHERE e.event_id = :id ORDER BY d.attempt_no LIMIT 1""", {"id": event_id})
        return self._event(rows[0]) if rows else None

    @staticmethod
    def _event(r: dict[str, Any]) -> BankEvent:
        return BankEvent(
            event_id=r["event_id"], event_type=r["event_type"], account_id=r["account_id"], account_number=r["account_number"],
            occurred_at=r["occurred_at"], recorded_at=r["recorded_at"], account_sequence=r["account_sequence"],
            payload=r["payload"], delivery_id=r["delivery_id"], delivered_at=r["delivered_at"], source_system=r["source_system"],
            is_duplicate_delivery=r["is_duplicate"])

    def fetch_events(self, cursor: EventCursor, as_of: date, limit: int) -> list[BankEvent]:
        cutoff = end_of_business_day(as_of, self.tz)
        run = f"JOIN {self.s}.accounts a ON a.account_id = e.account_id AND a.run_id = :run" if self.run_id else ""
        rows = self._rows(f"""
            SELECT d.delivery_id, d.delivered_at, d.is_duplicate, e.event_id, e.event_type, e.source_system, e.account_id,
                   e.account_number, e.occurred_at, e.recorded_at, e.account_sequence, e.payload
            FROM {self.s}.event_delivery_status d
            JOIN {self.s}.banking_events e ON e.event_id = d.event_id
            {run}
            WHERE e.event_type = ANY(:types) AND d.delivered_at <= :cutoff
              AND (d.delivered_at, d.delivery_id) > (CAST(:c_ts AS timestamptz), CAST(:c_id AS uuid))
            ORDER BY d.delivered_at, d.delivery_id LIMIT :limit""",
            {"types": list(RELEVANT_EVENT_TYPES), "cutoff": cutoff, "limit": limit, "run": self.run_id,
             "c_ts": cursor.delivered_at or "-infinity", "c_id": cursor.delivery_id or _NIL})
        return [self._event(r) for r in rows]
