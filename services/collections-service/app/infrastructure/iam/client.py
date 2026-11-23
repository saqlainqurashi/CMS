"""Client for the Identity & Access Service.

Collections never reads IAM tables. It uses exactly three IAM APIs:
  * GET  /api/v1/me/permissions        (with the CALLER's bearer token)  -> effective permissions + scopes + IAM user id
  * POST /api/v1/authorization/check   (with THIS service's service token) -> authoritative permission + resource-scope decision
  * GET  /api/v1/teams[/{id}/members]  (with the CALLER's bearer token)  -> team membership, to validate assignees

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

log = logging.getLogger("collections.iam")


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
            return self._http.request(method, url, headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
                                      json=json, params=params)
        except httpx.HTTPError as exc:
            log.warning("IAM unreachable: %s", type(exc).__name__)
            raise AuthorizationUnavailable("Authorization service is unavailable") from None

    @staticmethod
    def _json(resp: httpx.Response) -> Any:
        try:
            return resp.json()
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
                user_id=uuid.UUID(body["user_id"]), authz_version=int(body["authz_version"]),
                permissions={p["code"]: (tuple(p["allowed_scope_types"]) if p.get("allowed_scope_types") is not None else None)
                             for p in body["permissions"]},
                scopes=tuple(ScopeGrant(s["scope_type"], s.get("scope_value")) for s in body["scopes"]))
        except (KeyError, TypeError, ValueError):
            raise AuthorizationUnavailable("Authorization service returned an invalid response") from None

    def check(self, *, user_id: uuid.UUID, permission: str, resource: dict[str, Any] | None) -> Decision:
        if self._tokens is None:
            raise AuthorizationUnavailable("Service identity is not configured")
        resp = self._call("POST", "/api/v1/authorization/check", token=self._tokens.service_token(),
                          json={"user_id": str(user_id), "permission": permission, "resource": resource})
        if resp.status_code != 200:
            log.warning("IAM authorization/check returned %s", resp.status_code)
            raise AuthorizationUnavailable("Authorization service is unavailable")
        body = self._json(resp)
        if not isinstance(body.get("allowed"), bool):
            raise AuthorizationUnavailable("Authorization service returned an invalid response")
        return Decision(body["allowed"], str(body.get("reason", "")), uuid.UUID(body["user_id"]) if body.get("user_id") else None)

    def team_members(self, user_token: str, team_code: str) -> list[dict[str, Any]]:
        """Active members (user_id, username, display_name, member_role) of a team, using the caller's own IAM rights (iam.team.read)."""
        resp = self._call("GET", "/api/v1/teams", token=user_token, params={"q": team_code, "limit": 200})
        if resp.status_code == 403:
            raise Forbidden("Team membership cannot be verified with your permissions", code="team_membership_unverifiable")
        if resp.status_code != 200:
            raise AuthorizationUnavailable("Authorization service is unavailable")
        team = next((t for t in self._json(resp).get("items", []) if t.get("code") == team_code), None)
        if team is None:
            return []
        resp = self._call("GET", f"/api/v1/teams/{team['id']}/members", token=user_token)
        if resp.status_code != 200:
            raise AuthorizationUnavailable("Authorization service is unavailable")
        return [m for m in self._json(resp) if m.get("status") == "ACTIVE"]

    def service_team_members(self, team_code: str) -> list[dict[str, Any]]:
        """Active members of a team using THIS service's identity (no signed-in user), for automatic assignment."""
        if self._tokens is None:
            raise AuthorizationUnavailable("Service identity is not configured")
        resp = self._call("GET", f"/api/v1/authorization/teams/{team_code}/members", token=self._tokens.service_token())
        if resp.status_code != 200:
            log.warning("IAM service team lookup returned %s", resp.status_code)
            raise AuthorizationUnavailable("Authorization service is unavailable")
        return [m for m in self._json(resp) if m.get("status") == "ACTIVE"]

    def team_member_ids(self, user_token: str, team_code: str) -> set[uuid.UUID]:
        return {uuid.UUID(m["user_id"]) for m in self.team_members(user_token, team_code)}
