"""Client for the Policy & Strategy Service's INTERNAL evaluation API.

Collections owns operational state; the Policy service owns policy configuration and decisions. This adapter is the only place that talks to
it. Calls use this service's short-lived service token (sub svc-collections-service, which the Policy service allow-lists), a short timeout,
and a bounded retry of connection-level failures only (evaluations carry an `evaluation_key`, so a retried POST returns the stored decision).
Anything that is not a clear, well-formed answer raises PolicyUnavailable; callers decide whether that means "fail closed" or "degrade".
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import httpx

from app.core.exceptions import UpstreamUnavailable
from app.core.security import TokenService

log = logging.getLogger("collections.policy")


class PolicyUnavailable(UpstreamUnavailable):
    code = "policy_unavailable"


@dataclass(frozen=True)
class PolicyDecision:
    category: str
    status: str                       # DECIDED | MANUAL_REVIEW | INSUFFICIENT_FACTS | AMBIGUOUS | NO_MATCH | NO_ACTIVE_POLICY
    decision_id: str
    policy_code: str | None
    policy_version: int | None
    raw: dict[str, Any] = field(repr=False, default_factory=dict)

    @property
    def decided(self) -> bool:
        return self.status == "DECIDED"

    @property
    def ref(self) -> dict[str, Any]:
        """Compact reference preserved on the Collections operation (audit)."""
        return {"category": self.category, "decision_id": self.decision_id, "policy_code": self.policy_code,
                "policy_version": self.policy_version, "status": self.status}

    @property
    def parameters(self) -> dict[str, Any]:
        return self.raw.get("parameters") or {}


class PolicyStrategyClient:
    def __init__(self, base_url: str, tokens: TokenService | None, *, timeout: float = 1.5, retries: int = 1,
                 transport: httpx.BaseTransport | None = None):
        self._tokens, self._retries = tokens, max(0, retries)
        self._http = httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout, transport=transport, follow_redirects=False)

    def close(self) -> None:
        self._http.close()

    def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        if self._tokens is None:
            raise PolicyUnavailable("Service identity is not configured")
        last: Exception | None = None
        for attempt in range(self._retries + 1):
            try:
                resp = self._http.post(path, json=body, headers={"Authorization": f"Bearer {self._tokens.service_token()}"})
            except httpx.HTTPError as exc:  # connect/read timeouts, resets: nothing was decided, safe to retry with the same key
                last = exc
                log.warning("policy service unreachable (attempt %d): %s", attempt + 1, type(exc).__name__)
                time.sleep(0.05 * (attempt + 1))
                continue
            if resp.status_code >= 500:
                last = RuntimeError(f"status {resp.status_code}")
                log.warning("policy service error status=%s (attempt %d)", resp.status_code, attempt + 1)
                continue
            if resp.status_code != 200:
                log.error("policy service rejected the request status=%s", resp.status_code)
                raise PolicyUnavailable("The policy service rejected the request")  # 4xx = our bug or misconfiguration: never retried
            try:
                body = resp.json()
            except ValueError:
                raise PolicyUnavailable("The policy service returned an invalid response") from None
            if not isinstance(body, dict):
                raise PolicyUnavailable("The policy service returned an invalid response")
            return body
        raise PolicyUnavailable("The policy service is unavailable") from last

    @staticmethod
    def _decision(d: dict[str, Any]) -> PolicyDecision:
        try:
            return PolicyDecision(d["category"], d["status"], str(d["decision_id"]), d.get("policy_code"), d.get("policy_version"), d)
        except (KeyError, TypeError):
            raise PolicyUnavailable("The policy service returned an invalid response") from None

    def evaluate_bundle(self, categories: list[str], facts: dict[str, Any], *, as_of: date, case_ref: str | None, account_ref: str | None,
                        evaluation_key: str | None, enforcement: str) -> dict[str, PolicyDecision]:
        body = {"categories": categories, "facts": facts, "business_date": as_of.isoformat(), "case_ref": case_ref, "account_ref": account_ref,
                "evaluation_key": evaluation_key, "enforcement": enforcement}
        out = self._post("/api/internal/v1/evaluate/bundle", {k: v for k, v in body.items() if v is not None})
        try:
            return {cat: self._decision(d) for cat, d in out["decisions"].items()}
        except (KeyError, AttributeError, TypeError):
            raise PolicyUnavailable("The policy service returned an invalid response") from None
