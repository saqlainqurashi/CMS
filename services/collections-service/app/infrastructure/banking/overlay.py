"""Delinquency-Service overlay for the banking adapter.

Collections must not own delinquency. For accounts delivered through the integration pipeline (account-number prefix, default `SIM-`) the
delinquency fields of the snapshot (DPD, bucket, overdue amount, eligibility, onset) are taken from the Delinquency Service, the single owner of
that derived state; everything else (customer, product, balance, payments) still comes from the wrapped banking adapter. Other accounts, and any
account Delinquency has not evaluated yet, fall through to the wrapped adapter unchanged. Read-only.
"""
from __future__ import annotations

import logging
import uuid
from dataclasses import replace
from datetime import date
from decimal import Decimal

import httpx

from app.core.exceptions import UpstreamUnavailable
from app.core.security import TokenService
from app.infrastructure.banking.base import AccountSnapshot, BankEvent, EventCursor, PaymentRecord

log = logging.getLogger("collections.delinquency")


class DelinquencyOverlayAdapter:
    def __init__(self, inner, base_url: str, tokens: TokenService | None, *, prefix: str = "SIM-", timeout: float = 3.0,
                 transport: httpx.BaseTransport | None = None):
        self.inner, self.prefix, self._tokens = inner, prefix, tokens
        self._http = httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout, transport=transport, follow_redirects=False)

    # unchanged pass-throughs ---------------------------------------------------------------------------------------------
    def ping(self) -> bool:
        return self.inner.ping()

    def latest_as_of_date(self) -> date | None:
        return self.inner.latest_as_of_date()

    def list_eligible_accounts(self, as_of, *, after=None, limit=500):
        return self.inner.list_eligible_accounts(as_of, after=after, limit=limit)

    def list_payments(self, account_id: uuid.UUID, as_of: date) -> list[PaymentRecord]:
        return self.inner.list_payments(account_id, as_of)

    def get_event(self, event_id: str) -> BankEvent | None:
        return self.inner.get_event(event_id)

    def fetch_events(self, cursor: EventCursor, as_of: date, limit: int) -> list[BankEvent]:
        return self.inner.fetch_events(cursor, as_of, limit)

    # overlaid ------------------------------------------------------------------------------------------------------------
    def get_account_snapshot(self, account_id: uuid.UUID, as_of: date) -> AccountSnapshot | None:
        snap = self.inner.get_account_snapshot(account_id, as_of)
        if snap is None or not snap.account_number.startswith(self.prefix):
            return snap
        state = self._state(account_id)
        if state is None:
            return snap  # not evaluated yet: the wrapped adapter's (empty/CURRENT) view stands
        d = state["snapshot"]
        return replace(
            snap, dpd=int(d["dpd"]), bucket=d["bucket"], overdue_amount=Decimal(str(d["overdue_amount"])),
            is_collection_eligible=bool(d["is_collection_eligible"]), policy_version=d.get("policy_version"),
            delinquency_snapshot_date=date.fromisoformat(d["effective_date"]),
            oldest_unpaid_due_date=date.fromisoformat(d["oldest_unpaid_due_date"]) if d.get("oldest_unpaid_due_date") else None,
            delinquency_start_date=date.fromisoformat(d["delinquency_start_date"]) if d.get("delinquency_start_date") else None)

    def _state(self, account_id: uuid.UUID) -> dict | None:
        if self._tokens is None:
            raise UpstreamUnavailable("Service identity is not configured for the Delinquency Service")
        try:
            resp = self._http.get(f"/api/v1/internal/delinquency/accounts/{account_id}",
                                  headers={"Authorization": f"Bearer {self._tokens.service_token()}"})
        except httpx.HTTPError as exc:
            log.warning("Delinquency Service unreachable: %s", type(exc).__name__)
            raise UpstreamUnavailable("Delinquency Service is unavailable") from None
        if resp.status_code == 404:
            return None
        if resp.status_code != 200:
            log.warning("Delinquency Service returned %s", resp.status_code)
            raise UpstreamUnavailable("Delinquency Service is unavailable")
        try:
            body = resp.json()
            body["snapshot"]["dpd"]
            return body
        except (ValueError, KeyError, TypeError):
            raise UpstreamUnavailable("Delinquency Service returned an invalid response") from None
