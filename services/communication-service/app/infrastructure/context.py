import json
from dataclasses import dataclass

import httpx
from cryptography.fernet import Fernet
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.exceptions import Forbidden, UpstreamUnavailable
from app.core.security import TokenService
from app.infrastructure.iam import IamClient


class CollectionsClient:
    def __init__(self, url, tokens, transport=None):
        self.tokens = tokens
        self.http = httpx.Client(base_url=url, timeout=5, follow_redirects=False, transport=transport)

    def case(self, case_id):
        try:
            response = self.http.get(
                f"/api/v1/internal/communication-context/{case_id}", headers={"Authorization": f"Bearer {self.tokens.service_token()}"}
            )
            if response.status_code != 200:
                raise UpstreamUnavailable("Current collection case context is unavailable")
            body = response.json()
            if body.get("schema_version") != 1 or body.get("case_id") != str(case_id):
                raise ValueError()
            for k in ("case_id", "customer", "account", "ownership", "financial", "status", "business_date"):
                if k not in body:
                    raise ValueError()
            return body
        except (httpx.HTTPError, ValueError, TypeError):
            raise UpstreamUnavailable("Current collection case context is unavailable") from None


@dataclass
class Context:
    settings: object
    sessions: object
    tokens: object
    iam: object
    collections: object
    cipher: object

    def seal(self, value):
        return self.cipher.encrypt(json.dumps(value).encode()).decode()

    def unseal(self, value):
        return json.loads(self.cipher.decrypt(value.encode()))

    def authorize(self, user_id, permission, case=None):
        resource = {**case["ownership"], "case_id": case["case_id"]} if case else None
        if not self.iam.check(user_id=user_id, permission=permission, resource=resource).allowed:
            raise Forbidden("Insufficient permissions")


def build_context(settings):
    engine = create_engine(settings.database_url, pool_pre_ping=True)
    tokens = TokenService(settings.jwt_secret_key, service_subject=settings.service_subject)
    return Context(
        settings,
        sessionmaker(engine, expire_on_commit=False),
        tokens,
        IamClient(settings.iam_base_url, tokens),
        CollectionsClient(settings.collections_base_url, tokens),
        Fernet(settings.content_encryption_key.encode()),
    )
