import time

import jwt
import pytest

from app.core.config import Settings
from app.core.security import InvalidToken, TokenService

SECRET = "unit-test-secret-0123456789-abcdefghijklmnopqrstuv"
svc = TokenService(SECRET, leeway=0)


def mint(**over):
    now = int(time.time())
    claims = {"sub": "demo-agent001", "iss": "bank-cms-iam", "aud": "bank-cms-iam", "iat": now, "exp": now + 60, **over}
    return jwt.encode(claims, over.pop("_key", SECRET), algorithm="HS256")


def test_valid_token():
    assert svc.verify(mint())["sub"] == "demo-agent001"


@pytest.mark.parametrize("token", [
    jwt.encode({"sub": "x", "iss": "bank-cms-iam", "aud": "bank-cms-iam", "exp": int(time.time()) + 60}, "wrong-secret-0123456789-abcdefghijkl", "HS256"),
    jwt.encode({"sub": "x", "iss": "bank-cms-iam", "aud": "bank-cms-iam", "exp": int(time.time()) - 5}, SECRET, "HS256"),
    jwt.encode({"sub": "x", "iss": "other", "aud": "bank-cms-iam", "exp": int(time.time()) + 60}, SECRET, "HS256"),
    jwt.encode({"sub": "x", "iss": "bank-cms-iam", "aud": "other", "exp": int(time.time()) + 60}, SECRET, "HS256"),
    jwt.encode({"iss": "bank-cms-iam", "aud": "bank-cms-iam", "exp": int(time.time()) + 60}, SECRET, "HS256"),
    jwt.encode({"sub": "x", "iss": "bank-cms-iam", "aud": "bank-cms-iam", "exp": int(time.time()) + 60}, SECRET, "HS512"),
    "not-a-jwt",
])
def test_bad_tokens_are_rejected(token):
    with pytest.raises(InvalidToken):
        svc.verify(token)


def test_unsigned_alg_none_is_rejected():
    token = jwt.encode({"sub": "x", "iss": "bank-cms-iam", "aud": "bank-cms-iam", "exp": int(time.time()) + 60}, None, algorithm="none")
    with pytest.raises(InvalidToken):
        svc.verify(token)


def test_service_token_carries_the_configured_service_subject():
    claims = jwt.decode(svc.service_token(), SECRET, algorithms=["HS256"], audience="bank-cms-iam", issuer="bank-cms-iam")
    assert claims["sub"] == "svc-collections-service"


def test_production_requires_a_strong_secret_and_system_clock():
    base = dict(database_url="postgresql+psycopg://x@h/d", app_env="production", business_date_mode="system")
    with pytest.raises(ValueError):
        Settings(**base, jwt_secret_key="short")
    with pytest.raises(ValueError):
        Settings(**base, jwt_secret_key="x" * 40, cors_allowed_origins="*")
    with pytest.raises(ValueError):
        Settings(**{**base, "business_date_mode": "seed_run"}, jwt_secret_key="x" * 40)
    Settings(**base, jwt_secret_key="x" * 40)


def test_schema_names_must_be_plain_identifiers():
    with pytest.raises(ValueError):
        Settings(database_url="postgresql+psycopg://x@h/d", banking_schema="public; drop table x")


def test_demo_payments_cannot_be_enabled_in_production():
    with pytest.raises(ValueError, match="DEMO_PAYMENTS_ENABLED"):
        Settings(database_url="postgresql+psycopg://x@h/d", app_env="production", business_date_mode="system",
                 jwt_secret_key="x" * 40, demo_payments_enabled=True)
    s = Settings(database_url="postgresql+psycopg://x@h/d", app_env="test", demo_payments_enabled=True)
    assert s.demo_payments_available
    s.app_env = "production"
    assert not s.demo_payments_available
