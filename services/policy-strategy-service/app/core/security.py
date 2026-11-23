"""Authenticated principal, IAM access-token verification and this service's own service-identity token.

Same contract as the other CMS services: HS256, issuer/audience "bank-cms-iam", `sub` = the caller's identity. The algorithm is
fixed here (never read from the token header). Internal service callers present a service token whose `sub` is allow-listed.
"""
from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass
from typing import Any

import jwt

log = logging.getLogger("policy.tokens")
ALGORITHM = "HS256"
ISSUER = AUDIENCE = "bank-cms-iam"


class InvalidToken(Exception):
    """Any token problem. The reason is logged, never returned to the caller."""


@dataclass(frozen=True)
class Principal:
    user_id: uuid.UUID
    subject: str
    token: str = ""  # forwarded to IAM only; never logged or persisted


class TokenService:
    def __init__(self, secret: str, leeway: int = 30, service_subject: str = "svc-policy-strategy-service", service_ttl: int = 120):
        self._secret, self._leeway, self._svc, self._svc_ttl = secret, leeway, service_subject, service_ttl

    def verify(self, token: str) -> dict[str, Any]:
        try:
            return jwt.decode(token, self._secret, algorithms=[ALGORITHM], audience=AUDIENCE, issuer=ISSUER, leeway=self._leeway,
                              options={"require": ["exp", "iss", "aud", "sub"]})
        except Exception as exc:
            log.info("token rejected: %s", type(exc).__name__)
            raise InvalidToken(type(exc).__name__) from exc

    def service_token(self) -> str:
        now = int(time.time())
        return jwt.encode({"sub": self._svc, "iss": ISSUER, "aud": AUDIENCE, "iat": now, "exp": now + self._svc_ttl},
                          self._secret, algorithm=ALGORITHM)


def build_token_service(settings) -> TokenService | None:
    if not settings.jwt_secret_key:
        return None
    return TokenService(settings.jwt_secret_key, settings.token_leeway_seconds, settings.service_subject,
                        settings.service_token_ttl_seconds)
