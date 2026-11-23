from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Caller, get_caller, require_user
from app.application import authorization_service as authz
from app.core.config import get_settings
from app.core.database import get_db
from app.core.exceptions import BadRequest, Forbidden
from app.application import team_service
from app.core.passwords import check_strength, hash_password, verify_password
from app.domain.enums import AuditOutcome
from app.domain.models import Team
from app.schemas.teams import MemberOut
from app.infrastructure import audit_repository as audit
from app.schemas.authorization import (
    AuthorizationCheck,
    AuthorizationDecision,
    MeOut,
    MyPermissionsOut,
    PermissionInfo,
    ScopeRef,
)
from app.schemas.common import ERROR_RESPONSES

router = APIRouter(tags=["Authorization"], responses=ERROR_RESPONSES)


@router.get("/me", response_model=MeOut, summary="The authenticated caller's identity, roles and scopes")
def me(c: Caller = Depends(require_user), db: Session = Depends(get_db)):
    eff = authz.effective_access(db, c.user)
    return MeOut(user_id=c.user.id, username=c.user.username, display_name=c.user.display_name, status=c.user.status,
                 roles=eff.roles, scopes=[ScopeRef(scope_type=s.scope_type, scope_value=s.scope_value) for s in eff.scopes],
                 authz_version=c.user.authz_version)


@router.get("/me/permissions", response_model=MyPermissionsOut, summary="Effective permissions for the caller")
def my_permissions(c: Caller = Depends(require_user), db: Session = Depends(get_db)):
    eff = authz.effective_access(db, c.user)
    return MyPermissionsOut(
        user_id=c.user.id, authz_version=c.user.authz_version, evaluated_at=authz.utcnow(),
        cache_ttl_seconds=get_settings().authz_cache_ttl_seconds,
        permissions=[PermissionInfo(code=g.code, is_sensitive=g.is_sensitive,
                                    allowed_scope_types=list(g.allowed_scope_types) if g.allowed_scope_types is not None else None)
                     for g in sorted(eff.grants.values(), key=lambda g: g.code)],
        scopes=[ScopeRef(scope_type=s.scope_type, scope_value=s.scope_value) for s in eff.scopes])


@router.post("/authorization/check", response_model=AuthorizationDecision,
             summary="Evaluate one permission (+ resource scope) for a user")
def check(body: AuthorizationCheck, c: Caller = Depends(get_caller), db: Session = Depends(get_db)):
    """Service identities may evaluate any user, with trusted resource attributes from the owning service.
    End users may only evaluate themselves and may not supply resource attributes."""
    if c.principal.is_service:
        if body.user_id is None and body.subject is None:
            raise BadRequest("user_id or subject is required")
        result = authz.check(db, user_id=body.user_id, subject=body.subject, permission=body.permission,
                             resource=body.resource)
    else:
        if body.resource is not None:
            raise Forbidden("Resource-scoped checks require a service identity", code="service_identity_required")
        if (body.user_id and body.user_id != c.user.id) or (body.subject and body.subject != c.user.external_identity_id):
            raise Forbidden("You may only check your own permissions")
        result = authz.check(db, user_id=c.user.id, subject=None, permission=body.permission, resource=None)
    if not result["allowed"]:
        audit.record(db, c.ctx, "authz.check", target_type="permission", target_id=body.permission,
                     outcome=AuditOutcome.DENIED, details={"reason": result["reason"], "subject_user": result["user_id"]})
    sc = result["matched_scope"]
    return AuthorizationDecision(**{**result, "matched_scope": ScopeRef(**sc) if sc else None})


@router.get("/authorization/teams/{team_code}/members", response_model=list[MemberOut],
            summary="Active members of a team by code (service identities only)")
def service_team_members(team_code: str, c: Caller = Depends(get_caller), db: Session = Depends(get_db)):
    """Lets an owning service (e.g. Collections) auto-assign work with no signed-in user present. Read-only, display data only; end
    users keep using /teams/{id}/members with `iam.team.read`."""
    if not c.principal.is_service:
        raise Forbidden("Service identity required", code="service_identity_required")
    team = db.scalar(select(Team).where(Team.code == team_code, Team.status == "ACTIVE"))
    if team is None:
        return []
    return [MemberOut.model_validate(m).model_copy(update={"username": u.username, "display_name": u.display_name})
            for m, u in team_service.list_members(db, team.id)]


class PasswordChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: Annotated[str, Field(min_length=1, max_length=128)]
    new_password: Annotated[str, Field(min_length=1, max_length=128)]


@router.post("/me/password", status_code=204, response_class=Response,
             summary="Change the caller's own password (requires the current password)")
def change_password(body: PasswordChange, request: Request, c: Caller = Depends(require_user), db: Session = Depends(get_db)):
    """Users change only their own password. The current password is always verified, so a stolen access token alone cannot
    take over an account. Existing access tokens stay valid until they expire (they are stateless)."""
    if not verify_password(body.current_password, c.user.password_hash):
        audit.record_independent(c.ctx, "auth.password_change_failed", target_type="user", target_id=c.user.id,
                                 outcome=AuditOutcome.DENIED, details={"reason": "wrong_current_password"})
        raise Forbidden("The current password is incorrect")
    if body.new_password == body.current_password:
        raise BadRequest("The new password must be different from the current one")
    try:
        check_strength(body.new_password)
    except ValueError as exc:
        raise BadRequest(str(exc)) from None
    c.user.password_hash = hash_password(body.new_password)
    audit.record(db, c.ctx, "auth.password_changed", target_type="user", target_id=c.user.id)
    db.commit()
    return Response(status_code=204)
