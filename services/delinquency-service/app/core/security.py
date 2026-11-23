"""Authenticated principal, IAM access-token verification and this service's own service-identity token.

The token contract is IAM's: HS256, issuer/audience "bank-cms-iam", `sub` = the user's external identity id. The
algorithm is fixed here (never read from the token header). The shared secret also lets this service sign a short-lived
service token (`sub` must be listed in IAM's SERVICE_SUBJECTS) for the authorization-check API.
"""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass
from typing import Any

import jwt

log = logging.getLogger("delinquency.tokens")
ALGORITHM = "HS256"
ISSUER = AUDIENCE = "bank-cms-iam"


class InvalidToken(Exception):
    """Any token problem. The reason is logged, never returned to the caller."""


@dataclass(frozen=True)
class Principal:
    user_id: uuid.UUID
    subject: str  # token `sub`
    token: str = ""  # the caller's bearer token (forwarded to IAM only; never logged or persisted)


class TokenService:
    def __init__(self, secret: str, leeway: int = 30, service_subject: str = "svc-delinquency-service", service_ttl: int = 120):
        self._secret, self._leeway, self._svc, self._svc_ttl = secret, leeway, service_subject, service_ttl

    def verify(self, token: str) -> dict[str, Any]:
        try:
            return jwt.decode(
                token,
                self._secret,
                algorithms=[ALGORITHM],
                audience=AUDIENCE,
                issuer=ISSUER,
                leeway=self._leeway,
                options={"require": ["exp", "iss", "aud", "sub"]},
            )
        except Exception as exc:  # jwt.PyJWTError, malformed headers ...
            log.info("token rejected: %s", type(exc).__name__)
            raise InvalidToken(type(exc).__name__) from exc

    def service_token(self) -> str:
        now = int(time.time())
        return jwt.encode(
            {"sub": self._svc, "iss": ISSUER, "aud": AUDIENCE, "iat": now, "exp": now + self._svc_ttl},
            self._secret,
            algorithm=ALGORITHM,
        )


def build_token_service(settings) -> TokenService | None:
    if not settings.jwt_secret_key:
        return None
    return TokenService(
        settings.jwt_secret_key, settings.token_leeway_seconds, settings.service_subject, settings.service_token_ttl_seconds
    )
