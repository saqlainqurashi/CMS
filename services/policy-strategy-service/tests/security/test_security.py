"""Authentication, authorization, fail-closed behaviour, hostile input and audit integrity."""
import time

import jwt
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.config import Settings
from app.infrastructure.iam.client import IamClient
from tests.conftest import ADMIN, APPROVER, SECRET
from tests.integration.helpers import leaf, make_active, policy_body, rule, seed_strategies

pytestmark = pytest.mark.db


def forged(**over):
    now = int(time.time())
    claims = {"sub": "demo-policyadmin001", "iss": "bank-cms-iam", "aud": "bank-cms-iam", "iat": now, "exp": now + 600, **over}
    return jwt.encode(claims, over.pop("_key", SECRET), algorithm="HS256")


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer"}, {"Authorization": "Basic abc"}, {"Authorization": "Bearer not.a.jwt"},
                                      {"Authorization": f"Bearer {jwt.encode({'sub': 'x', 'iss': 'bank-cms-iam', 'aud': 'bank-cms-iam', 'exp': int(time.time()) + 99}, 'wrong-key-wrong-key-wrong-key-wrong', algorithm='HS256')}"}])
def test_bad_tokens_are_401(client, headers):
    for method, path in (("GET", "/api/v1/policies"), ("POST", "/api/v1/strategies/evaluate"), ("GET", "/api/v1/policies/summary")):
        r = client.request(method, path, headers=headers, json={"facts": {}} if method == "POST" else None)
        assert r.status_code == 401 and r.headers["www-authenticate"] == "Bearer"
        assert "error" in r.json() and r.json()["error"]["request_id"]


def test_expired_wrong_issuer_audience_and_alg_none_rejected(client):
    now = int(time.time())
    base = {"sub": "demo-policyadmin001", "iss": "bank-cms-iam", "aud": "bank-cms-iam", "exp": now + 600}
    cases = [jwt.encode({**base, "exp": now - 3600}, SECRET, algorithm="HS256"), jwt.encode({**base, "iss": "evil"}, SECRET, algorithm="HS256"),
             jwt.encode({**base, "aud": "other"}, SECRET, algorithm="HS256"), jwt.encode(base, "", algorithm="none"),
             jwt.encode({k: v for k, v in base.items() if k != "exp"}, SECRET, algorithm="HS256")]
    for tok in cases:
        assert client.get("/api/v1/policies", headers={"Authorization": f"Bearer {tok}"}).status_code == 401


def test_validly_signed_token_for_unknown_user_is_not_authorised(client):
    r = client.get("/api/v1/policies", headers={"Authorization": f"Bearer {forged(sub='ghost-user')}"})
    assert r.status_code in (401, 403)


def test_permissions_are_enforced_per_operation(client, users):
    seed_strategies(client, users)
    pid = client.post("/api/v1/policies", headers=users.h(ADMIN), json=policy_body()).json()["policy_id"]
    appr, adm = users.h(APPROVER), users.h(ADMIN)
    denied = [
        client.post("/api/v1/policies", headers=appr, json=policy_body("TEST_X")),                                   # approver cannot create
        client.patch(f"/api/v1/policies/{pid}/draft", headers=appr, json={"expected_row_version": 1, "name": "hack hack"}),
        client.delete(f"/api/v1/policies/{pid}/draft", headers=appr),
        client.post(f"/api/v1/policies/{pid}/submit", headers=appr, json={}),
        client.post(f"/api/v1/policies/{pid}/approve", headers=adm, json={}),
        client.post(f"/api/v1/policies/{pid}/reject", headers=adm, json={"comment": "no no"}),
        client.post(f"/api/v1/policies/{pid}/activate", headers=adm, json={}),
        client.post("/api/v1/simulations", headers=appr, json={"policy_id": pid, "cases": [{"dpd": 1}]}),
        client.post("/api/v1/strategies/definitions", headers=appr, json={"code": "TEST_NEW", "name": "new one"}),
    ]
    assert [r.status_code for r in denied] == [403] * len(denied)
    assert all(r.json()["error"]["code"] == "forbidden" for r in denied)


def test_denials_are_audited_and_do_not_leak(client, users, db):
    pid = client.post("/api/v1/policies", headers=users.h(ADMIN), json=policy_body("TEST_AUD", rules=[])).json()
    pid = pid.get("policy_id")
    r = client.post(f"/api/v1/policies/{pid}/activate", headers=users.h(ADMIN), json={})
    assert r.status_code == 403 and "policy.activate" not in r.text
    n = db.execute(text("SELECT count(*) FROM policy_strategy.policy_audit_logs WHERE action='authz.denied' AND outcome='DENIED'")).scalar()
    assert n >= 1


def test_identity_comes_from_the_token_never_the_body(client, users):
    seed_strategies(client, users)
    body = policy_body("TEST_SPOOF") | {"created_by": str(users.uid(APPROVER)), "approved_by": str(users.uid(APPROVER)), "status": "ACTIVE"}
    assert client.post("/api/v1/policies", headers=users.h(ADMIN), json=body).status_code == 422                # unknown fields are refused
    v = client.post("/api/v1/policies", headers=users.h(ADMIN), json=policy_body("TEST_SPOOF")).json()
    assert v["created_by"] == str(users.uid(ADMIN)) and v["status"] == "DRAFT"
    s = client.post(f"/api/v1/policies/{v['policy_id']}/submit", headers=users.h(ADMIN), json={"submitted_by": str(users.uid(APPROVER))})
    assert s.status_code == 422


@pytest.mark.parametrize("hostile", [
    {"field": "dpd", "op": "eq", "value": "__import__('os').system('id')"},
    {"field": "dpd; DROP TABLE x", "op": "eq", "value": 1},
    {"expression": "dpd > 3"}, {"field": "dpd", "op": "matches", "value": ".*"},
    {"field": "product_category", "op": "eq", "value": "' OR 1=1 --"},
    {"field": "product_category", "op": "eq", "value": "<script>alert(1)</script>"},
    {"all": [{"field": "dpd", "op": "eq", "value": {"$gt": 1}}]}])
def test_malicious_rules_rejected_by_api(client, users, hostile):
    seed_strategies(client, users)
    r = client.post("/api/v1/policies", headers=users.h(ADMIN),
                    json=policy_body("TEST_HOSTILE", rules=[rule("R_H", 1, hostile, {"strategy_code": "TEST_EARLY", "recommended_action": "AGENT_CALL"})]))
    assert r.status_code == 422 and r.json()["error"]["code"] == "rule_validation_failed"


def test_hostile_outcome_and_oversized_payloads(client, users):
    seed_strategies(client, users)
    for outcome in ({"strategy_code": "x; drop"}, {"recommended_action": "rm -rf /"}, {"explanation": "x" * 501}, {"parameters": {"__class__": 1}}):
        r = client.post("/api/v1/policies", headers=users.h(ADMIN), json=policy_body("TEST_HOSTILE2", rules=[rule("R_H", 1, leaf("dpd", "gte", 1), outcome)]))
        assert r.status_code == 422
    huge = client.post("/api/v1/policies", headers={**users.h(ADMIN), "content-length": "99999999"}, content=b"{}")
    assert huge.status_code == 413
    many = [rule(f"R_{i:03d}", i, leaf("dpd", "gte", i), {"recommended_priority": "LOW"}) for i in range(260)]
    assert client.post("/api/v1/policies", headers=users.h(ADMIN), json=policy_body("TEST_MANY", category="CASE_PRIORITY", rules=many)).status_code == 422


def test_cross_policy_ids_and_garbage_ids(client, users):
    assert client.get("/api/v1/policies/not-a-uuid", headers=users.h(ADMIN)).status_code == 422
    assert client.get("/api/v1/policies/00000000-0000-0000-0000-000000000000", headers=users.h(ADMIN)).status_code == 404
    assert client.get("/api/v1/simulations/00000000-0000-0000-0000-000000000000", headers=users.h(ADMIN)).status_code == 404


def test_iam_unavailable_fails_closed(settings, app_ctx, tokens, users, factory):
    from fastapi.testclient import TestClient

    from app.main import create_app

    token = users.h(ADMIN)  # obtained while IAM was up
    dead = IamClient("http://127.0.0.1:1", tokens, timeout=0.5)
    app_ctx.iam = dead
    c = TestClient(create_app(settings, ctx=app_ctx, tokens=tokens), raise_server_exceptions=False)
    r = c.get("/api/v1/policies", headers=token)
    assert r.status_code == 503 and r.json()["error"]["code"] == "authorization_unavailable"
    assert c.post("/api/v1/strategies/evaluate", headers=token, json={"facts": {"dpd": 1}}).status_code == 503


def test_iam_denial_on_sensitive_transition_is_respected(client, users, app_ctx):
    class DenyAll:
        def check(self, **kw):
            from app.infrastructure.iam.client import Decision
            return Decision(False, "policy_override")

        def my_access(self, token):
            return real.my_access(token)

    real = app_ctx.iam
    seed_strategies(client, users)
    pid = client.post("/api/v1/policies", headers=users.h(ADMIN), json=policy_body("TEST_IAMDENY")).json()["policy_id"]
    client.post(f"/api/v1/policies/{pid}/submit", headers=users.h(ADMIN), json={})
    app_ctx.iam = DenyAll()
    try:
        assert client.post(f"/api/v1/policies/{pid}/approve", headers=users.h(APPROVER), json={}).status_code == 403
    finally:
        app_ctx.iam = real
    assert client.post(f"/api/v1/policies/{pid}/approve", headers=users.h(APPROVER), json={}).status_code == 200


def test_tampering_with_sealed_content_is_detected_before_activation_and_evaluation(client, users, factory):
    make_active(client, users)
    with factory() as s:  # a privileged insider bypasses triggers and edits a rule
        s.execute(text("ALTER TABLE policy_strategy.policy_rules DISABLE TRIGGER policy_rules_guard"))
        s.execute(text("UPDATE policy_strategy.policy_rules SET outcome = '{\"strategy_code\":\"TEST_EARLY\",\"recommended_action\":\"NO_ACTION\"}'"))
        s.execute(text("ALTER TABLE policy_strategy.policy_rules ENABLE TRIGGER policy_rules_guard"))
        s.commit()
    r = client.post("/api/v1/strategies/evaluate", headers=users.h(ADMIN), json={"facts": {"dpd": 5}})
    assert r.status_code == 503 and r.json()["error"]["code"] == "policy_integrity_failure"                       # fail closed


def test_audit_log_tampering_is_impossible(client, users, factory):
    make_active(client, users)
    assert client.post("/api/v1/strategies/evaluate", headers=users.h(ADMIN), json={"facts": {"dpd": 5}}).status_code == 200
    with factory() as s:
        for sql in ("UPDATE policy_strategy.policy_audit_logs SET outcome='SUCCESS'", "DELETE FROM policy_strategy.policy_audit_logs",
                    "UPDATE policy_strategy.policy_approval_history SET actor_id = gen_random_uuid()", "DELETE FROM policy_strategy.strategy_decisions"):
            with pytest.raises(DBAPIError, match="append-only"):
                s.execute(text(sql))
            s.rollback()


def test_production_refuses_unsafe_configuration(monkeypatch):
    base = {"database_url": "postgresql+psycopg://u@h/d", "app_env": "production", "jwt_secret_key": "k" * 40, "business_date_mode": "system", "business_as_of_date": None, "allow_synthetic_fixtures": False, "internal_service_subjects": []}
    Settings(**base)  # a safe production configuration is accepted
    for bad in ({"jwt_secret_key": "short"}, {"jwt_secret_key": None}, {"allow_synthetic_fixtures": True}, {"business_date_mode": "fixed", "business_as_of_date": "2026-01-01"},
                {"cors_allowed_origins": "*"}, {"enable_api_docs": True}, {"internal_service_subjects": "collections"}):
        with pytest.raises(ValueError):
            Settings(**{**base, **bad})


def test_docs_disabled_in_production_and_security_headers(settings, app_ctx, tokens):
    from fastapi.testclient import TestClient

    from app.main import create_app

    prod = Settings(**{**{"database_url": "postgresql+psycopg://u@h/d", "app_env": "production", "jwt_secret_key": "k" * 40, "business_date_mode": "system", "business_as_of_date": None, "allow_synthetic_fixtures": False, "internal_service_subjects": []}, "internal_service_subjects": []})
    c = TestClient(create_app(prod, ctx=app_ctx, tokens=tokens))
    assert c.get("/docs").status_code == 404 and c.get("/openapi.json").status_code == 404
    live = c.get("/api/v1/health/live")
    assert live.status_code == 200 and live.headers["cache-control"] == "no-store" and live.headers["x-content-type-options"] == "nosniff"
    assert live.headers["x-request-id"] and c.get("/api/internal/v1/policies/resolve?category=ELIGIBILITY").status_code == 404   # no internal API mounted


def test_request_id_is_propagated_and_sanitised(client):
    ok = client.get("/api/v1/health/live", headers={"X-Request-ID": "trace-12345678"})
    assert ok.headers["x-request-id"] == "trace-12345678"
    bad = client.get("/api/v1/health/live", headers={"X-Request-ID": "bad id\r\n<script>"})
    assert bad.headers["x-request-id"] != "bad id\r\n<script>" and len(bad.headers["x-request-id"]) == 32
    assert client.get("/api/v1/health/ready").json() == {"status": "ready"}
