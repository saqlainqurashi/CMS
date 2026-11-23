"""Authentication, fail-closed authorization and privilege boundaries."""
from __future__ import annotations

import time
import uuid

import httpx
import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.application.common import AppContext
from app.infrastructure.iam.client import IamClient
from app.main import create_app
from tests.conftest import SECRET

pytestmark = [pytest.mark.db, pytest.mark.iam]
ENDPOINTS = [("GET", "/api/v1/cases"), ("GET", "/api/v1/dashboard/summary"), ("GET", f"/api/v1/cases/{uuid.uuid4()}"),
             ("POST", f"/api/v1/cases/{uuid.uuid4()}/assign"), ("PATCH", f"/api/v1/ptps/{uuid.uuid4()}"), ("PATCH", f"/api/v1/tasks/{uuid.uuid4()}"),
             ("POST", "/api/v1/cases")]


def mint(sub="demo-agent001", key=SECRET, exp=300, **kw):
    now = int(time.time())
    return jwt.encode({"sub": sub, "iss": "bank-cms-iam", "aud": "bank-cms-iam", "iat": now, "exp": now + exp, **kw}, key, algorithm="HS256")


@pytest.mark.parametrize("method,path", ENDPOINTS)
def test_every_endpoint_requires_authentication(client, method, path):
    r = client.request(method, path, json={})
    assert r.status_code == 401 and r.json()["error"]["code"] == "unauthenticated"
    assert r.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize("token", [mint(key="a-different-signing-secret-0123456789-abcdef"), mint(exp=-60), mint(iss="evil"),
                                   "garbage", mint(sub="demo-agent001").rsplit(".", 1)[0] + ".AAAA"])
def test_forged_expired_or_malformed_tokens_are_rejected(client, token):
    r = client.get("/api/v1/cases", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401
    assert token not in r.text  # never echoed


def test_a_validly_signed_token_for_an_unknown_user_gets_nothing(client):
    r = client.get("/api/v1/cases", headers={"Authorization": f"Bearer {mint(sub='demo-ghost')}"})
    assert r.status_code == 403
    assert client.get("/api/v1/dashboard/summary", headers={"Authorization": f"Bearer {mint(sub='demo-ghost')}"}).status_code == 403


def test_system_administrator_has_no_access_to_business_data(client, users, make_case):
    cid, _ = make_case("TEAM-001")
    h = users.h("sysadmin001")
    assert client.get("/api/v1/cases", headers=h).status_code == 403
    assert client.get(f"/api/v1/cases/{cid}", headers=h).status_code == 403
    assert client.get("/api/v1/dashboard/summary", headers=h).status_code == 403
    assert client.post(f"/api/v1/cases/{cid}/assign", headers=h, json={"assigned_user_id": str(users.uid("agent001"))}).status_code == 403


@pytest.mark.parametrize("who", ["policyadmin001", "exec001", "auditor001", "legal001"])
def test_roles_without_case_write_permissions_cannot_mutate(client, users, make_case, who):
    cid, _ = make_case("TEAM-001")
    h = users.h(who)
    for method, path, body in [("POST", f"/api/v1/cases/{cid}/interactions", {"channel": "SMS", "outcome": "LEFT_MESSAGE"}),
                               ("POST", f"/api/v1/cases/{cid}/ptps", {"promised_amount": "10", "promise_date": "2026-11-08"}),
                               ("POST", f"/api/v1/cases/{cid}/tasks", {"title": "x", "due_at": "2026-11-08T10:00:00+05:00"}),
                               ("POST", f"/api/v1/cases/{cid}/escalate", {"destination": "COLLECTION_SUPERVISOR", "reason": "why not"}),
                               ("POST", f"/api/v1/cases/{cid}/close", {"reason": "CURED"}), ("POST", f"/api/v1/cases/{cid}/reopen", {"reason": "because"}),
                               ("PATCH", f"/api/v1/cases/{cid}", {"priority": "LOW"})]:
        assert client.request(method, path, headers=h, json=body).status_code == 403, (who, path)


def test_caller_supplied_ownership_fields_are_ignored_or_rejected(client, users, make_case):
    cid, _ = make_case("TEAM-001")
    sup = users.h("supervisor001")
    client.post(f"/api/v1/cases/{cid}/assign", headers=sup, json={"assigned_user_id": str(users.uid("agent001"))})
    h = users.h("agent002")  # tries to claim the case by smuggling ownership attributes into requests
    for body in ({"assigned_user_id": str(users.uid("agent002"))}, {"assigned_team_id": "TEAM-001", "branch_id": "BR-001"}):
        assert client.patch(f"/api/v1/cases/{cid}", headers=h, json={"priority": "LOW", **body}).status_code == 422  # extra fields forbidden
    assert client.get(f"/api/v1/cases/{cid}?assigned_user_id={users.uid('agent002')}", headers=h).status_code == 403
    r = client.get("/api/v1/cases?assigned_team_id=TEAM-001&team_id=TEAM-001&branch_id=BR-001", headers=h)
    assert r.status_code == 200 and r.json()["total"] == 0  # filters only narrow; they can never widen visibility


class FlakyIam(httpx.BaseTransport):
    """Forwards to the real IAM but fails selected calls, to prove the service fails closed."""

    def __init__(self, base, *, fail: str | None = None, status: int = 500, garbage: bool = False):
        self.real, self.fail, self.status, self.garbage = httpx.HTTPTransport(), fail, status, garbage

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        if self.fail and self.fail in request.url.path:
            if self.status == 0:
                raise httpx.ConnectTimeout("timeout", request=request)
            return httpx.Response(self.status, content=b"<html>oops</html>" if self.garbage else b'{"detail":"boom"}', request=request)
        return self.real.handle_request(request)


def app_with(app_ctx, tokens, settings, iam_url, **kw):
    ctx = AppContext(settings=app_ctx.settings, policy=app_ctx.policy, clock=app_ctx.clock, banking=app_ctx.banking,
                     iam=IamClient(iam_url, tokens, timeout=2.0, **kw))
    return TestClient(create_app(settings, ctx=ctx, tokens=tokens), raise_server_exceptions=False)


@pytest.mark.parametrize("fail,status,garbage", [("/me/permissions", 500, False), ("/me/permissions", 0, False), ("/me/permissions", 200, True),
                                                 ("/authorization/check", 500, False), ("/authorization/check", 0, False)])
def test_iam_failure_causes_authorization_to_fail_closed(app_ctx, tokens, settings, iam_url, users, make_case, factory, fail, status, garbage):
    cid, _ = make_case("TEAM-001")
    flaky = app_with(app_ctx, tokens, settings, iam_url, transport=FlakyIam(iam_url, fail=fail, status=status, garbage=garbage))
    h = users.h("supervisor001")
    for method, path, body in [("GET", f"/api/v1/cases/{cid}", None), ("GET", "/api/v1/cases", None),
                               ("POST", f"/api/v1/cases/{cid}/assign", {"assigned_user_id": str(users.uid("agent001"))})]:
        r = flaky.request(method, path, headers=h, json=body)
        if fail == "/authorization/check" and path == "/api/v1/cases":
            assert r.status_code == 200  # list scoping uses /me/permissions only; per-item checks are what must fail
            continue
        assert r.status_code == 503 and r.json()["error"]["code"] == "authorization_unavailable", (path, r.status_code, r.text)
    with factory() as db:  # and nothing was changed by the denied mutation
        assert db.execute(text("SELECT assigned_user_id FROM collections.collection_cases")).scalar() is None


def test_unreachable_iam_means_no_access_at_all(app_ctx, tokens, settings, users, make_case):
    make_case("TEAM-001")
    dead = app_with(app_ctx, tokens, settings, "http://127.0.0.1:1")
    h = users.h("supervisor001")
    assert dead.get("/api/v1/cases", headers=h).status_code == 503
    assert dead.get("/api/v1/dashboard/summary", headers=h).status_code == 503
    assert dead.get("/api/v1/health/live").status_code == 200  # liveness does not depend on IAM
    ready = dead.get("/api/v1/health/ready")
    assert ready.status_code == 503 and ready.json()["checks"]["iam"] == "unavailable"


def test_iam_denial_is_authoritative_even_if_local_permissions_look_sufficient(app_ctx, tokens, settings, iam_url, users, make_case):
    """The service asks IAM about the specific case. A supervisor of another team holds `case.assign` globally but IAM says no."""
    cid, _ = make_case("TEAM-001")
    r = TestClient(create_app(settings, ctx=app_ctx, tokens=tokens)).post(
        f"/api/v1/cases/{cid}/assign", headers=users.h("supervisor002"), json={"assigned_user_id": str(users.uid("agent001"))})
    assert r.status_code == 403 and r.json()["error"]["message"] == "Insufficient permissions"


def test_errors_never_leak_internals_or_submitted_values(client, users):
    r = client.post(f"/api/v1/cases/{uuid.uuid4()}/interactions", headers=users.h("agent001"), json={"channel": "SMS", "outcome": "LEFT_MESSAGE", "notes": "x" * 5000})
    assert r.status_code in (403, 404, 422)
    body = r.text
    assert "x" * 100 not in body and "Traceback" not in body and "password" not in body.lower()
    assert r.headers["x-request-id"] and r.headers["cache-control"] == "no-store" and r.headers["x-content-type-options"] == "nosniff"
    assert client.get("/api/v1/cases", headers={**users.h("agent001"), "X-Request-ID": "trace-0123456789"}).headers["x-request-id"] == "trace-0123456789"


def test_not_found_is_reported_to_authorized_callers_only(client, users):
    assert client.get(f"/api/v1/cases/{uuid.uuid4()}", headers=users.h("supervisor001")).status_code == 404
    assert client.get("/api/v1/cases/not-a-uuid", headers=users.h("supervisor001")).status_code == 422
