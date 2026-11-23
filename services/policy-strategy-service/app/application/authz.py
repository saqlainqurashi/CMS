"""Authorization. IAM decides who may act.

* Every operation requires the caller to hold the IAM permission (fetched live from IAM with the caller's token).
* Sensitive transitions (approve / reject / activate) are additionally confirmed through IAM's authoritative /authorization/check.
* Maker-checker (reviewer != maker) is enforced by the lifecycle code on top of IAM, because IAM cannot know who authored a draft.
If IAM cannot answer, the request is denied (503, fail closed).
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass

from app.application import audit
from app.application.common import AppContext, RequestCtx
from app.core.exceptions import AuthorizationUnavailable, Forbidden
from app.core.security import Principal
from app.domain.enums import AuditOutcome
from app.infrastructure.iam.client import UserAccess


@dataclass
class Caller:
    principal: Principal
    access: UserAccess
    ctx: RequestCtx

    @property
    def user_id(self) -> uuid.UUID:
        return self.access.user_id


def _deny(caller: Caller, permission: str, reason: str, **ids) -> None:
    audit.record_independent(caller.ctx, "authz.denied", outcome=AuditOutcome.DENIED, details={"permission": permission, "reason": reason},
                             **ids)
    raise Forbidden("Insufficient permissions")


def require_permission(caller: Caller, code: str, **ids) -> None:
    if not caller.access.has(code):
        _deny(caller, code, "permission_not_granted", **ids)


def require_sensitive(app: AppContext, caller: Caller, code: str, **ids) -> None:
    """Held permission AND an affirmative answer from IAM's authorization check (fails closed)."""
    require_permission(caller, code, **ids)
    if app.iam is None:
        raise AuthorizationUnavailable("Authorization service is not configured")
    decision = app.iam.check(user_id=caller.user_id, permission=code, resource=None)
    if not decision.allowed:
        _deny(caller, code, decision.reason or "iam_denied", **ids)
