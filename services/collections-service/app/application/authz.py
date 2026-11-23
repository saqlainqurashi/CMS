"""Authorization for case operations.

IAM decides who may act. Per-case actions are checked with IAM's authoritative /authorization/check, passing resource attributes
(`assigned_user_id`, `assigned_team_id`, `branch_id`, `region_id`, `portfolio_id`) read from OUR database for that case — never
from the request. For list queries (where one check per row is impractical) the caller's effective permissions and scopes are
fetched from IAM and translated into a SQL predicate, so unauthorized rows are never returned (see `visibility_filter`).
"""
from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import ColumnElement, and_, false, or_, true

from app.application import audit
from app.application.common import AppContext, RequestCtx, resource_attrs
from app.core.exceptions import AuthorizationUnavailable, Forbidden
from app.core.security import Principal
from app.domain.enums import AuditOutcome, Perm
from app.infrastructure.iam.client import UserAccess
from app.infrastructure.models import CollectionCase

# IAM scope type -> the case column it is matched against (mirrors IAM's SCOPE_RESOURCE_ATTRIBUTE)
_SCOPE_COLUMN = {"TEAM": CollectionCase.assigned_team_id, "BRANCH": CollectionCase.branch_id, "REGION": CollectionCase.region_id,
                 "PORTFOLIO": CollectionCase.portfolio_id}


@dataclass
class Caller:
    principal: Principal
    access: UserAccess
    ctx: RequestCtx

    @property
    def user_id(self) -> uuid.UUID:
        return self.access.user_id


def _deny(caller: Caller, permission: str, case: CollectionCase | None, reason: str) -> None:
    audit.record_independent(caller.ctx, "authz.denied", case_id=case.case_id if case else None, outcome=AuditOutcome.DENIED,
                             details={"permission": permission, "reason": reason})
    raise Forbidden("Insufficient permissions")


def require_permission(caller: Caller, code: str) -> None:
    """Permission that is not tied to a particular case."""
    if not caller.access.has(code):
        _deny(caller, code, None, "permission_not_granted")


def authorize_case(app: AppContext, caller: Caller, case: CollectionCase, permissions: Sequence[str] | str, *,
                   override: dict[str, Any] | None = None) -> str:
    """Allow if IAM allows ANY of `permissions` on this case. Returns the permission that matched. Fails closed.
    `override` replaces resource attributes with values computed by US (e.g. the destination team of a transfer)."""
    return authorize_attrs(app, caller, permissions, {**resource_attrs(case), **(override or {})}, case)


def authorize_attrs(app: AppContext, caller: Caller, permissions: Sequence[str] | str, resource: dict[str, Any],
                    case: CollectionCase | None = None) -> str:
    """Same as `authorize_case` for a resource that does not exist yet (e.g. creating a case): attributes are computed by the service."""
    perms = (permissions,) if isinstance(permissions, str) else tuple(permissions)
    held = [p for p in perms if caller.access.has(p)]
    if not held:
        _deny(caller, "|".join(perms), case, "permission_not_granted")
    if app.iam is None:
        raise AuthorizationUnavailable("Authorization service is not configured")
    last = "scope_mismatch"
    for p in held:
        decision = app.iam.check(user_id=caller.user_id, permission=p, resource=resource)  # raises AuthorizationUnavailable -> 503
        if decision.allowed:
            return p
        last = decision.reason
    _deny(caller, "|".join(held), case, last)
    raise AssertionError("unreachable")


def visibility_filter(access: UserAccess, read_permissions: Sequence[str] = Perm.READ_ANY) -> ColumnElement[bool]:
    """SQL predicate for the cases this user may READ, built from IAM-supplied permissions and scopes.

    A case is visible when, for some read permission the user holds, one of the user's scopes (of a type that permission
    accepts) covers it: OWN -> assigned to the user; TEAM / BRANCH / REGION / PORTFOLIO -> matching attribute; GLOBAL -> all.
    This is the same rule IAM applies in /authorization/check, applied to many rows at once."""
    clauses: list[ColumnElement[bool]] = []
    for perm in read_permissions:
        if perm not in access.permissions:
            continue
        allowed_types = access.permissions[perm]
        for sc in access.scopes:
            if allowed_types is not None and sc.scope_type not in allowed_types:
                continue
            if sc.scope_type == "GLOBAL":
                return true()
            if sc.scope_type == "OWN":
                clauses.append(CollectionCase.assigned_user_id == access.user_id)
            elif sc.scope_type in _SCOPE_COLUMN and sc.scope_value:
                clauses.append(and_(_SCOPE_COLUMN[sc.scope_type] == sc.scope_value))
    return or_(*clauses) if clauses else false()
