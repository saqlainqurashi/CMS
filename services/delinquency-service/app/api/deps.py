from dataclasses import dataclass

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import false, or_, true

from app.core.exceptions import AuthorizationUnavailable, Forbidden, Unauthenticated
from app.core.security import InvalidToken
from app.infrastructure.iam.client import UserAccess
from app.infrastructure.models import state

bearer = HTTPBearer(auto_error=False)


@dataclass
class Caller:
    subject: str
    access: UserAccess


def claims(request: Request, credential: HTTPAuthorizationCredentials | None = Depends(bearer)):
    if credential is None:
        raise Unauthenticated("Authentication required")
    try:
        return request.app.state.tokens.verify(credential.credentials), credential.credentials
    except InvalidToken:
        raise Unauthenticated("Invalid or expired token") from None


def user(request: Request, identity=Depends(claims)):
    claim, token = identity
    access = request.app.state.iam.my_access(token)
    return Caller(str(claim["sub"]), access)


def internal(action: str):
    def dependency(request: Request, identity=Depends(claims)):
        claim, _ = identity
        subject = str(claim["sub"])
        if action not in request.app.state.settings.internal_identities.get(subject, []):
            raise Forbidden("Service identity is not authorized for this operation")
        return subject

    return dependency


def authorize(request, caller, permission, resource):
    if permission not in caller.access.permissions:
        raise Forbidden("Insufficient permissions")
    if not request.app.state.iam.check(user_id=caller.access.user_id, permission=permission, resource=resource).allowed:
        raise Forbidden("Resource access denied")


def visibility(request, caller):
    # IAM supplies grants and scopes. Each contributing scope is confirmed live with IAM before becoming a SQL predicate.
    clauses = []
    for permission in ("delinquency.read", "delinquency.read_portfolio"):
        types = caller.access.permissions.get(permission, ())
        if types is None:
            raise AuthorizationUnavailable("Delinquency read permission must be resource scoped")
        for scope in caller.access.scopes:
            if scope.scope_type not in types:
                continue
            if scope.scope_type == "GLOBAL":
                authorize(request, caller, permission, {"portfolio_id": "ALL"})
                return true()
            attr = {"BRANCH": "branch_id", "REGION": "region_id", "PORTFOLIO": "portfolio_id"}.get(scope.scope_type)
            if attr and scope.scope_value:
                authorize(request, caller, permission, {attr: scope.scope_value})
                clauses.append(state.c.resource[attr].astext == scope.scope_value)
    if not clauses:
        raise Forbidden("No delinquency portfolio scope granted")
    return or_(*clauses) if clauses else false()
