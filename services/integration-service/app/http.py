"""Service-to-service HTTP with the integration service identity. Classifies failures: Transient (retry) vs Permanent (dead-letter)."""
from __future__ import annotations

import time

import httpx
import jwt

ISSUER = AUDIENCE = "bank-cms-iam"


class Transient(Exception):
    pass


class Permanent(Exception):
    pass


class ServiceClient:
    def __init__(self, base_url: str, secret: str, subject: str, timeout: float, transport: httpx.BaseTransport | None = None):
        self._http = httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout, transport=transport, follow_redirects=False)
        self._secret, self._subject = secret, subject

    def _headers(self) -> dict[str, str]:
        now = int(time.time())
        token = jwt.encode({"sub": self._subject, "iss": ISSUER, "aud": AUDIENCE, "iat": now, "exp": now + 120}, self._secret, algorithm="HS256")
        return {"Authorization": f"Bearer {token}"}

    def request(self, method: str, path: str, *, json=None, params=None) -> httpx.Response:
        try:
            resp = self._http.request(method, path, headers=self._headers(), json=json, params=params)
        except httpx.HTTPError as exc:
            raise Transient(f"{type(exc).__name__} calling {path}") from None
        if resp.status_code >= 500 or resp.status_code in (401, 408, 429):
            raise Transient(f"{path} returned {resp.status_code}")
        if resp.status_code >= 400:
            raise Permanent(f"{path} returned {resp.status_code}: {resp.text[:150]}")
        return resp
