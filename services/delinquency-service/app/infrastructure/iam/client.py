"""Client for the Identity & Access Service.

Delinquency never reads IAM tables. It uses two IAM APIs:
  * GET  /api/v1/me/permissions        (with the CALLER's bearer token)  -> effective permissions + scopes + IAM user id
  * POST /api/v1/authorization/check   (with THIS service's service token) -> authoritative permission + resource-scope decision

Failure policy: anything other than a clear IAM answer (timeout, 5xx, malformed body) raises AuthorizationUnavailable, which
the API maps to 503. The request is therefore denied: the service FAILS CLOSED.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.core.exceptions import AuthorizationUnavailable, Forbidden, Unauthenticated
from app.core.security import TokenService

log = logging.getLogger("delinquency.iam")


@dataclass(frozen=True)
class ScopeGrant:
    scope_type: str
    scope_value: str | None


@dataclass(frozen=True)
class UserAccess:
    user_id: uuid.UUID
    authz_version: int
    permissions: dict[str, tuple[str, ...] | None]  # code -> allowed scope types (None = not resource-scoped)
    scopes: tuple[ScopeGrant, ...] = field(default_factory=tuple)

    def has(self, code: str) -> bool:
        return code in self.permissions


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str
    user_id: uuid.UUID | None = None


class IamClient:
    def __init__(self, base_url: str, tokens: TokenService | None, timeout: float = 3.0, transport: httpx.BaseTransport | None = None):
        self._tokens = tokens
        self._http = httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout, transport=transport, follow_redirects=False)

    def close(self) -> None:
        self._http.close()

    # ------------------------------------------------------------------ plumbing
    def _call(self, method: str, url: str, *, token: str, json: Any = None, params: dict | None = None) -> httpx.Response:
        try:
            return self._http.request(
                method, url, headers={"Authorization": f"Bearer {token}", "Accept": "application/json"}, json=json, params=params
            )
        except httpx.HTTPError as exc:
            log.warning("IAM unreachable: %s", type(exc).__name__)
            raise AuthorizationUnavailable("Authorization service is unavailable") from None

    @staticmethod
    def _json(resp: httpx.Response) -> Any:
        try:
            body = resp.json()
            if not isinstance(body, dict):
                raise ValueError("Expected object")
            return body
        except ValueError:
            raise AuthorizationUnavailable("Authorization service returned an invalid response") from None

    # ------------------------------------------------------------------ APIs
    def my_access(self, user_token: str) -> UserAccess:
        resp = self._call("GET", "/api/v1/me/permissions", token=user_token)
        if resp.status_code == 401:
            raise Unauthenticated("Invalid or expired token")
        if resp.status_code == 403:
            raise Forbidden("Access denied")
        if resp.status_code != 200:
            log.warning("IAM /me/permissions returned %s", resp.status_code)
            raise AuthorizationUnavailable("Authorization service is unavailable")
        body = self._json(resp)
        try:
            return UserAccess(
                user_id=uuid.UUID(body["user_id"]),
                authz_version=int(body["authz_version"]),
                permissions={
                    p["code"]: (tuple(p["allowed_scope_types"]) if p.get("allowed_scope_types") is not None else None)
                    for p in body["permissions"]
                },
                scopes=tuple(ScopeGrant(s["scope_type"], s.get("scope_value")) for s in body["scopes"]),
            )
        except (KeyError, TypeError, ValueError, AttributeError):
            raise AuthorizationUnavailable("Authorization service returned an invalid response") from None

    def check(self, *, user_id: uuid.UUID, permission: str, resource: dict[str, Any] | None) -> Decision:
        if self._tokens is None:
            raise AuthorizationUnavailable("Service identity is not configured")
        resp = self._call(
            "POST",
            "/api/v1/authorization/check",
            token=self._tokens.service_token(),
            json={"user_id": str(user_id), "permission": permission, "resource": resource},
        )
        if resp.status_code != 200:
            log.warning("IAM authorization/check returned %s", resp.status_code)
            raise AuthorizationUnavailable("Authorization service is unavailable")
        body = self._json(resp)
        if not isinstance(body.get("allowed"), bool):
            raise AuthorizationUnavailable("Authorization service returned an invalid response")
        try:
            resolved = uuid.UUID(body["user_id"]) if body.get("user_id") else None
            if body["allowed"] and resolved != user_id:
                raise ValueError("Identity mismatch")
            return Decision(body["allowed"], str(body.get("reason", "")), resolved)
        except (TypeError, ValueError):
            raise AuthorizationUnavailable("Authorization service returned an invalid response") from None
