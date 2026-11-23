"""Authentication (token -> caller) and shared dependencies."""
from __future__ import annotations

from fastapi import Depends, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.application.authz import Caller
from app.application.common import AppContext, RequestCtx
from app.core.exceptions import AppError, Unauthenticated
from app.core.security import InvalidToken, Principal
from app.domain.enums import ActorType

bearer = HTTPBearer(auto_error=False, description="Access token returned by the Identity & Access Service (POST /api/v1/auth/login)")


class NotConfigured(AppError):
    status_code, code = 503, "authentication_unavailable"


def get_app_ctx(request: Request) -> AppContext:
    return request.app.state.ctx


def pagination(limit: int = Query(25, ge=1, le=200), offset: int = Query(0, ge=0)) -> tuple[int, int]:
    return limit, offset


def get_caller(request: Request, creds: HTTPAuthorizationCredentials | None = Depends(bearer),
               app: AppContext = Depends(get_app_ctx)) -> Caller:
    """1) verify the token locally (signature, issuer, audience, expiry); 2) ask IAM who this is and what they may do.
    If IAM cannot answer, the request fails closed (503)."""
    verifier = request.app.state.tokens
    if creds is None or creds.scheme.lower() != "bearer":
        raise Unauthenticated("Authentication required")
    if verifier is None or app.iam is None:
        raise NotConfigured("Authentication is not configured")
    try:
        claims = verifier.verify(creds.credentials)
    except InvalidToken:
        raise Unauthenticated("Invalid or expired token") from None
    access = app.iam.my_access(creds.credentials)  # raises Unauthenticated / Forbidden / AuthorizationUnavailable
    subject = str(claims["sub"])
    ctx = RequestCtx(ActorType.USER, access.user_id, subject, getattr(request.state, "request_id", None))
    return Caller(Principal(access.user_id, subject, creds.credentials), access, ctx)
