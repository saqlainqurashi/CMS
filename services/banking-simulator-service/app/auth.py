"""Authentication: verify the IAM access token locally, then ask IAM for the caller's permissions (fail closed)."""
from __future__ import annotations

import httpx
import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

bearer = HTTPBearer(auto_error=False)
ISSUER = AUDIENCE = "bank-cms-iam"


def verify(token: str, secret: str) -> dict:
    return jwt.decode(token, secret, algorithms=["HS256"], audience=AUDIENCE, issuer=ISSUER, leeway=30,
                      options={"require": ["exp", "iss", "aud", "sub"]})


def service_token(subject: str, secret: str, ttl: int = 120) -> str:
    import time

    now = int(time.time())
    return jwt.encode({"sub": subject, "iss": ISSUER, "aud": AUDIENCE, "iat": now, "exp": now + ttl}, secret, algorithm="HS256")


def caller(request: Request, credential: HTTPAuthorizationCredentials | None = Depends(bearer)) -> str:
    """Returns the acting user's subject. Requires the simulator permission; 401/403/503 otherwise."""
    if credential is None:
        raise HTTPException(401, "Authentication required")
    settings = request.app.state.settings
    try:
        claims = verify(credential.credentials, settings.jwt_secret_key)
    except jwt.PyJWTError:
        raise HTTPException(401, "Invalid or expired token") from None
    try:
        resp = request.app.state.iam.get(
            f"{settings.iam_base_url.rstrip('/')}/api/v1/me/permissions", headers={"Authorization": f"Bearer {credential.credentials}"}
        )
    except httpx.HTTPError:
        raise HTTPException(503, "Authorization service is unavailable") from None
    if resp.status_code in (401, 403):
        raise HTTPException(resp.status_code, "Access denied")
    if resp.status_code != 200:
        raise HTTPException(503, "Authorization service is unavailable")
    try:
        codes = {p["code"] for p in resp.json()["permissions"]}
    except (KeyError, TypeError, ValueError):
        raise HTTPException(503, "Authorization service returned an invalid response") from None
    if settings.permission not in codes:
        raise HTTPException(403, "Insufficient permissions")
    return str(claims["sub"])


def service_caller(request: Request, credential: HTTPAuthorizationCredentials | None = Depends(bearer)) -> str:
    """A trusted SERVICE identity (not a user): only subjects listed in SIMULATOR_INTERNAL_SUBJECTS, and only on the routes that use this."""
    settings = request.app.state.settings
    if credential is None:
        raise HTTPException(401, "Authentication required")
    try:
        claims = verify(credential.credentials, settings.jwt_secret_key)
    except jwt.PyJWTError:
        raise HTTPException(401, "Invalid or expired token") from None
    if str(claims["sub"]) not in settings.internal_subjects:
        raise HTTPException(403, "Insufficient permissions")
    return str(claims["sub"])
