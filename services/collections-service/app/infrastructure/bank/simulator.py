"""DEMO ONLY: lets a demo payment confirmed in Collections become a real payment in the simulated bank.

Collections never writes banking tables. When DEMO_PAYMENTS is on AND SIMULATOR_SERVICE_BASE_URL is set, the receipt is posted to the
Banking Simulator's internal endpoint with this service's short-lived service token. The bank commits the payment and its PAYMENT_POSTED
event in one transaction, and Delinquency, the case and the monitors then update through the normal pipeline. Seeded accounts are not
simulator accounts: the bank answers 404 and the caller falls back to the synthetic, Collections-only receipt.
"""
from __future__ import annotations

import logging
import uuid
from decimal import Decimal

import httpx

from app.core.exceptions import Conflict, UpstreamUnavailable
from app.core.security import TokenService

log = logging.getLogger("collections.bank")


class SimulatorBankClient:
    def __init__(self, base_url: str, tokens: TokenService | None, timeout: float = 5.0, client: httpx.Client | None = None):
        self._tokens = tokens
        self._http = client or httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout, follow_redirects=False)

    def post_demo_receipt(self, account_id: uuid.UUID, amount: Decimal, idempotency_key: str) -> dict | None:
        """Returns the bank's result, or None when the account is not a simulator account (seeded data is read-only there)."""
        if self._tokens is None:
            raise UpstreamUnavailable("Service identity is not configured for the banking simulator")
        try:
            resp = self._http.post(f"/api/v1/simulator/internal/accounts/{account_id}/demo-receipt",
                                   json={"amount": str(amount), "idempotency_key": idempotency_key},
                                   headers={"Authorization": f"Bearer {self._tokens.service_token()}"})
        except httpx.HTTPError as exc:
            log.warning("banking simulator unreachable: %s", type(exc).__name__)
            raise UpstreamUnavailable("The bank (simulator) is unreachable, so the payment could not be posted") from None
        if resp.status_code == 404:
            return None
        if resp.status_code in (409, 422):
            try:
                message = resp.json().get("message") or "The bank refused the payment"
            except ValueError:
                message = "The bank refused the payment"
            raise Conflict(f"The bank refused the payment: {message}", code="bank_rejected_payment")
        if resp.status_code not in (200, 201):
            log.warning("banking simulator returned %s", resp.status_code)
            raise UpstreamUnavailable("The bank (simulator) could not post the payment")
        try:
            return resp.json()
        except ValueError:
            raise UpstreamUnavailable("The bank (simulator) returned an invalid response") from None
