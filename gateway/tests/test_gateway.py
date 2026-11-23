"""Black-box tests of the API gateway against the RUNNING stack (`docker compose up -d --build`).

    GATEWAY_URL=http://localhost:8080 services/collections-service/.venv/bin/pytest gateway/tests -q

Needs: the gateway + IAM + Collections + Delinquency up, the IAM demo users seeded (shared dev password), and the shared JWT secret
(JWT_SECRET_KEY in the environment or in the root .env) for the tests that mint expired / wrong-issuer tokens. Skipped, not faked, otherwise.
The rate-limit test runs last and may leave the login route throttled for up to a minute.
"""
from __future__ import annotations

import os
import re
import time
import uuid
from pathlib import Path

import httpx
import jwt
import pytest

GATEWAY = os.environ.get("GATEWAY_URL", "http://localhost:8080").rstrip("/")
PASSWORD = os.environ.get("DEMO_USER_PASSWORD", "12345678")
ROOT = Path(__file__).resolve().parents[2]


def _secret() -> str | None:
    if os.environ.get("JWT_SECRET_KEY"):
        return os.environ["JWT_SECRET_KEY"]
    env = ROOT / ".env"
    if env.exists():
        m = re.search(r"^JWT_SECRET_KEY=(.+)$", env.read_text(), re.M)
        return m.group(1).strip() if m else None
    return None


def _up() -> bool:
    try:
        return httpx.get(f"{GATEWAY}/healthz", timeout=3).status_code == 200
    except httpx.HTTPError:
        return False


pytestmark = pytest.mark.skipif(not _up(), reason=f"gateway not reachable at {GATEWAY} (docker compose up -d --build)")


@pytest.fixture(scope="module")
def http():
    with httpx.Client(base_url=GATEWAY, timeout=15) as c:
        yield c


def login(http: httpx.Client, username: str) -> str:
    for _ in range(3):
        r = http.post("/v1/iam/auth/login", json={"username": username, "password": PASSWORD})
        if r.status_code == 429:  # the login route is throttled: wait for the window to reset
            time.sleep(int(r.headers.get("retry-after", "30")) + 1)
            continue
        assert r.status_code == 200, f"login {username}: {r.status_code} {r.text}"
        return r.json()["access_token"]
    pytest.fail("login stayed throttled")


@pytest.fixture(scope="module")
def tok(http):
    cache: dict[str, str] = {}
    return lambda u: cache.setdefault(u, login(http, u))


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


PROTECTED = [("GET", "/v1/iam/me"), ("GET", "/v1/iam/users"), ("GET", "/v1/collections/cases"), ("GET", "/v1/collections/dashboard/summary"),
             ("POST", f"/v1/collections/cases/{uuid.uuid4()}/assign"), ("GET", "/v1/delinquency/accounts"), ("GET", "/v1/delinquency/dashboard?from_date=2026-10-01&to_date=2026-11-06"),
             ("GET", "/v1/policy-strategy/policies"), ("GET", "/v1/policy-strategy/reference/product-categories"), ("POST", "/v1/policy-strategy/strategies/evaluate"), ("POST", "/v1/policy-strategy/simulations"),
             ("POST", f"/v1/policy-strategy/policies/{uuid.uuid4()}/approve")]


# -------------------------------------------------------------------------------------------------- gateway basics
def test_gateway_health_and_correlation_id(http):
    r = http.get("/healthz")
    assert r.status_code == 200 and r.json() == {"status": "ok"}
    assert re.fullmatch(r"[A-Za-z0-9._-]{8,64}", r.headers["x-request-id"])  # a format the services accept


def test_client_supplied_request_id_is_echoed_and_reaches_the_service(http, tok):
    rid = "trace-" + uuid.uuid4().hex[:12]
    r = http.get(f"/v1/collections/cases/{uuid.uuid4()}", headers={**auth(tok("supervisor001")), "X-Request-ID": rid})
    assert r.status_code == 404 and r.headers["x-request-id"] == rid
    assert r.json()["error"]["request_id"] == rid  # the Collections error envelope carries the same id: end-to-end tracing


@pytest.mark.parametrize("service,path", [("iam", "/v1/iam/health/ready"), ("collections", "/v1/collections/health/ready"),
                                          ("delinquency", "/v1/delinquency/health/ready"),
                                          ("policy-strategy", "/v1/policy-strategy/health/ready")])
def test_service_readiness_is_public_and_mapped(http, service, path):
    r = http.get(path)
    assert r.status_code == 200 and r.json()["status"] == "ready", (service, r.text)


# ------------------------------------------------------------------------------------------------------ authentication
@pytest.mark.parametrize("method,path", PROTECTED)
def test_protected_routes_reject_missing_tokens(http, method, path):
    r = http.request(method, path, json={} if method == "POST" else None)
    assert r.status_code == 401, (method, path, r.status_code)


def test_forged_expired_and_foreign_tokens_never_pass(http):
    now = int(time.time())
    good = {"sub": "demo-agent001", "iss": "bank-cms-iam", "aud": "bank-cms-iam", "iat": now, "exp": now + 300}
    wrong_key = jwt.encode(good, "a-completely-different-signing-secret-0123456789", "HS256")
    cases = {"wrong secret": wrong_key, "garbage": "not-a-jwt", "tampered": wrong_key.rsplit(".", 1)[0] + ".AAAA"}
    secret = _secret()
    if secret:
        cases["expired"] = jwt.encode({**good, "exp": now - 60}, secret, "HS256")
        cases["wrong issuer"] = jwt.encode({**good, "iss": "evil"}, secret, "HS256")
        cases["alg none"] = jwt.encode(good, None, algorithm="none")
    for name, t in cases.items():
        r = http.get("/v1/collections/cases", headers=auth(t))
        assert r.status_code == 401, f"{name} was not rejected at the gateway ({r.status_code})"
        assert t not in r.text


def test_login_is_public_and_returns_a_token_usable_through_the_gateway(http, tok):
    t = tok("supervisor001")
    assert http.get("/v1/iam/me", headers=auth(t)).json()["username"] == "supervisor001"


def test_wrong_password_is_a_generic_401_from_iam(http):
    r = http.post("/v1/iam/auth/login", json={"username": "supervisor001", "password": "nope-nope"})
    assert r.status_code in (401, 429)  # 429 only if an earlier run already exhausted this minute's budget
    if r.status_code == 401:
        assert r.json()["error"]["code"] == "unauthenticated"


# -------------------------------------------------------------------------------------- path mapping & downstream authz
def test_path_mapping_reaches_each_service(http, tok):
    sup = http.get("/v1/collections/cases?limit=1", headers=auth(tok("supervisor001")))
    assert sup.status_code == 200 and "items" in sup.json() and sup.json()["total"] >= 1
    mgr = http.get("/v1/delinquency/accounts?limit=1", headers=auth(tok("manager001")))
    assert mgr.status_code == 200 and "items" in mgr.json()
    dash = http.get("/v1/delinquency/dashboard?from_date=2026-10-01&to_date=2026-11-06", headers=auth(tok("manager001")))
    assert dash.status_code == 200, dash.text
    assert http.get("/v1/iam/roles", headers=auth(tok("sysadmin001"))).status_code == 200


def test_gateway_does_not_replace_downstream_authorization(http, tok):
    """A valid token is only authentication. IAM-backed permissions are still enforced by each service."""
    assert http.get("/v1/collections/cases", headers=auth(tok("sysadmin001"))).status_code == 403
    assert http.get("/v1/delinquency/accounts", headers=auth(tok("agent001"))).status_code == 403
    assert http.get("/v1/iam/users", headers=auth(tok("agent001"))).status_code == 403


# ------------------------------------------------------------------------------------------------------------ allow-list
BLOCKED = ["/docs", "/openapi.json", "/redoc", "/v1/iam/docs", "/v1/iam/openapi.json", "/v1/iam/authorization/check",
           "/v1/collections/health/ingestion", "/v1/collections/docs", "/v1/delinquency/internal/outbox",
           "/v1/delinquency/internal/reconcile/batch", "/v1/delinquency/internal/audit", "/v1/delinquency/docs", "/v1/nope", "/",
           "/v1/policy-strategy/docs", "/v1/policy-strategy/openapi.json", "/v1/policy-strategy/health/live", "/v1/policy-strategy/internal/v1/evaluate",
           "/v1/policy-strategy/api/internal/v1/evaluate", "/v1/policy-strategy/internal/v1/policies/resolve", "/v1/policy-strategy/metrics"]


@pytest.mark.parametrize("path", BLOCKED)
def test_unlisted_paths_are_not_routed_even_with_a_valid_token(http, tok, path):
    assert http.get(path, headers=auth(tok("exec001"))).status_code == 404
    assert http.get(path).status_code == 404


def test_methods_outside_the_allow_list_are_not_routed(http, tok):
    h = auth(tok("manager001"))
    assert http.post("/v1/delinquency/accounts", headers=h, json={}).status_code == 404  # Delinquency public API is read-only
    assert http.delete(f"/v1/collections/cases/{uuid.uuid4()}", headers=h).status_code == 404
    assert http.put("/v1/iam/users", headers=h, json={}).status_code == 404
    assert http.put("/v1/policy-strategy/policies", headers=h, json={}).status_code == 404
    assert http.post("/v1/policy-strategy/internal/v1/evaluate", headers=h, json={}).status_code == 404  # internal API is never exposed
    assert http.post("/v1/delinquency/internal/events/replay", headers=h, json={}).status_code == 404


def test_policy_strategy_is_reachable_with_downstream_authorization(http, tok):
    """Gateway authenticates; the service still authorizes via IAM (agents hold no policy.* permissions)."""
    assert http.get("/v1/policy-strategy/policies", headers=auth(tok("policyadmin001"))).status_code == 200
    assert http.get("/v1/policy-strategy/policies", headers=auth(tok("agent001"))).status_code == 403
    assert http.post("/v1/policy-strategy/policies/%s/approve" % uuid.uuid4(), headers=auth(tok("policyadmin001")), json={}).status_code == 403


def test_path_traversal_and_odd_encodings_do_not_escape_the_allow_list(http, tok):
    h = auth(tok("exec001"))
    for p in ["/v1/policy-strategy/policies/../../iam/users", "/v1/policy-strategy/policies/%2e%2e/internal/v1/evaluate", "/v1/collections/cases/../../iam/users", "/v1/delinquency/accounts/%2e%2e/internal/outbox", "/v1/iam/me/../authorization/check",
              "/v1/collections//cases", "/v1/delinquency/accounts;x/../../internal/audit"]:
        assert http.get(p, headers=h).status_code in (400, 401, 403, 404), p


# ------------------------------------------------------------------------------------------------------------ hygiene
def test_oversized_bodies_are_rejected_at_the_edge(http):
    r = http.post("/v1/iam/auth/login", content=b"x" * (2 * 1024 * 1024), headers={"Content-Type": "application/json"})
    assert r.status_code in (413, 429)


def test_cors_allows_only_listed_origins(http):
    ok = http.options("/v1/collections/cases", headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "GET",
                                                           "Access-Control-Request-Headers": "authorization"})
    assert ok.status_code in (200, 204) and ok.headers.get("access-control-allow-origin") == "http://localhost:3000"
    bad = http.options("/v1/collections/cases", headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "GET"})
    assert "access-control-allow-origin" not in bad.headers


def test_backends_are_not_exposed_beyond_loopback():
    """Defense in depth: the compose file publishes backend ports on 127.0.0.1 only (SERVICES_BIND)."""
    text = (ROOT / "compose.yml").read_text()
    assert text.count("${SERVICES_BIND:-127.0.0.1}") == 3


# --------------------------------------------------------------------------------------------------- LAST: throttling
def test_login_throttle_is_per_forwarded_client_not_shared_by_all_web_users(http):
    """The web BFF forwards the browser's IP; one noisy client must not lock everyone else out of signing in."""
    attacker = {"X-Forwarded-For": "198.51.100.23"}
    codes = [http.post("/v1/iam/auth/login", json={"username": "probe", "password": "x"}, headers=attacker).status_code for _ in range(14)]
    assert 429 in codes, codes
    bystander = http.post("/v1/iam/auth/login", json={"username": "probe", "password": "x"}, headers={"X-Forwarded-For": "198.51.100.77"})
    assert bystander.status_code == 401, bystander.status_code  # their own bucket: served (wrong password), not throttled


def test_login_is_rate_limited_per_client(http):
    codes = [http.post("/v1/iam/auth/login", json={"username": "ratelimit-probe", "password": "x"}).status_code for _ in range(20)]
    assert 429 in codes, codes  # 10/minute/IP
    assert codes.index(429) >= 1  # the first attempts were served normally (401), then throttled
    throttled = http.post("/v1/iam/auth/login", json={"username": "ratelimit-probe", "password": "x"})
    assert throttled.status_code == 429 and "retry-after" in {k.lower() for k in throttled.headers}
