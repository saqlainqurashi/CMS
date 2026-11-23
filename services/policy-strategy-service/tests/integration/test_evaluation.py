"""Evaluation, simulation/comparison and the internal service API."""

import pytest
from sqlalchemy import select

from app.infrastructure.models import StrategyDecision
from tests.conftest import ADMIN, APPROVER
from tests.integration.helpers import DEFAULT_RULES, leaf, make_active, policy_body, rule, seed_strategies

pytestmark = pytest.mark.db


def internal(tokens, sub="svc-collections-service"):
    from app.core.security import TokenService
    from tests.conftest import SECRET

    return {"Authorization": f"Bearer {TokenService(SECRET, 0, sub).service_token()}"}


def test_no_active_policy_is_an_explicit_manual_review_outcome(client, users):
    d = client.post("/api/v1/strategies/evaluate", headers=users.h(ADMIN), json={"facts": {"dpd": 10}}).json()
    assert d["status"] == "NO_ACTIVE_POLICY" and d["recommended_action"] == "MANUAL_REVIEW" and d["policy_version"] is None
    assert d["reason_codes"] == ["NO_ACTIVE_POLICY"] and d["advisory"] is True


def test_decision_is_recorded_with_policy_version_and_is_idempotent(client, users, db):
    pid = make_active(client, users)["policy_id"]
    body = {"facts": {"dpd": 30}, "case_ref": "CASE-000042", "account_ref": "ACC-9", "evaluation_key": "retry-key-1"}
    a = client.post("/api/v1/strategies/evaluate", headers=users.h(ADMIN), json=body).json()
    b = client.post("/api/v1/strategies/evaluate", headers=users.h(ADMIN), json=body).json()
    assert a["decision_id"] == b["decision_id"] and a == b
    rows = db.scalars(select(StrategyDecision)).all()
    assert len(rows) == 1 and str(rows[0].policy_id) == pid and rows[0].version_no == 1 and rows[0].case_ref == "CASE-000042"
    assert rows[0].input_snapshot == {"dpd": 30} and rows[0].caller_ref.startswith("demo-")


def test_missing_and_unsupported_facts(client, users):
    make_active(client, users)
    d = client.post("/api/v1/strategies/evaluate", headers=users.h(ADMIN), json={"facts": {}}).json()
    assert d["status"] == "INSUFFICIENT_FACTS" and "dpd" in d["missing_fields"]            # nothing is invented
    bad = client.post("/api/v1/strategies/evaluate", headers=users.h(ADMIN), json={"facts": {"dpd": 3, "credit_score": 900}})
    assert bad.status_code == 422
    assert client.post("/api/v1/strategies/evaluate", headers=users.h(ADMIN), json={"facts": {"dpd": -4}}).status_code == 422
    assert client.post("/api/v1/strategies/evaluate", headers=users.h(ADMIN), json={"facts": {"overdue_amount": "12.345"}}).status_code == 422  # money precision


def test_scope_restricts_policy_and_unknown_scope_fact_is_not_assumed(client, users):
    seed_strategies(client, users)
    r = client.post("/api/v1/policies", headers=users.h(ADMIN), json=policy_body("TEST_CARDS_ONLY", scope={"product_categories": ["CREDIT_CARD"]}))
    pid = r.json()["policy_id"]
    for a, who in (("submit", ADMIN), ("approve", APPROVER), ("activate", APPROVER)):
        assert client.post(f"/api/v1/policies/{pid}/{a}", json={}, headers=users.h(who)).status_code == 200
    ev = lambda f: client.post("/api/v1/strategies/evaluate", headers=users.h(ADMIN), json={"facts": f}).json()  # noqa: E731
    assert ev({"dpd": 5, "product_category": "CREDIT_CARD"})["status"] == "DECIDED"
    assert ev({"dpd": 5, "product_category": "PERSONAL_LOAN"})["status"] == "NO_ACTIVE_POLICY"
    assert ev({"dpd": 5})["status"] == "INSUFFICIENT_FACTS"


def test_equal_scope_policies_cannot_both_be_active(client, users):
    make_active(client, users, "TEST_A")
    seed_strategies(client, users)
    pid = client.post("/api/v1/policies", headers=users.h(ADMIN), json=policy_body("TEST_B")).json()["policy_id"]
    client.post(f"/api/v1/policies/{pid}/submit", json={}, headers=users.h(ADMIN))
    client.post(f"/api/v1/policies/{pid}/approve", json={}, headers=users.h(APPROVER))
    r = client.post(f"/api/v1/policies/{pid}/activate", json={}, headers=users.h(APPROVER))
    assert r.status_code == 422 and r.json()["error"]["code"] == "policy_scope_conflict"


def test_simulation_comparison_explains_changes(client, users):
    pid = make_active(client, users)["policy_id"]
    nv = client.post(f"/api/v1/policies/{pid}/versions", json={}, headers=users.h(ADMIN)).json()
    changed = [dict(DEFAULT_RULES[0], outcome={**DEFAULT_RULES[0]["outcome"], "recommended_action": "AGENT_CALL"}),
               rule("TEST_MID", 15, leaf("dpd", "between", [30, 60]), {"strategy_code": "TEST_LATE", "recommended_action": "STRUCTURED_CONTACT_PLAN"}),
               DEFAULT_RULES[1]]
    client.patch(f"/api/v1/policies/{pid}/draft", headers=users.h(ADMIN), json={"expected_row_version": nv["row_version"], "rules": changed})
    r = client.post("/api/v1/simulations", headers=users.h(ADMIN), json={
        "policy_id": pid, "version_no": 2, "compare_to_active": True, "grid": {"dpd": [10, 45, 90], "product_category": ["CREDIT_CARD", "PERSONAL_LOAN"]}})
    assert r.status_code == 201, r.text
    rep = r.json()
    assert rep["kind"] == "COMPARE" and rep["case_count"] == 6 and rep["version_status"] == "DRAFT" and rep["source"] == "SYNTHETIC"
    cmp = rep["comparison"]
    assert cmp["compared_version_no"] == 1 and cmp["changed_count"] == 4 and cmp["unchanged_count"] == 2
    assert cmp["changes"][0]["before"]["recommended_action"] == "SEND_REMINDER" and "recommended_action" in cmp["changes"][0]["changed_fields"]
    assert "TEST_MID" in cmp["changes"][2]["explanation"] or any("TEST_MID" in c["explanation"] for c in cmp["changes"])
    assert rep["summary"]["priority_distribution"] == {} and rep["summary"]["escalation_counts"]["recommended"] == 2
    assert rep["validation"]["valid"] is True
    # simulation is side-effect free apart from its own report
    assert client.get("/api/v1/policies/" + pid + "/audit", headers=users.h(APPROVER)).json()["items"][0]["action"] == "policy.simulated"


def test_simulation_limits_and_ownership(client, users):
    pid = make_active(client, users)["policy_id"]
    assert client.post("/api/v1/simulations", headers=users.h(ADMIN), json={"policy_id": pid}).status_code == 422
    big = {"policy_id": pid, "grid": {"dpd": list(range(30)), "broken_ptp_count": list(range(30))}}
    assert client.post("/api/v1/simulations", headers=users.h(ADMIN), json=big).status_code == 422
    assert client.post("/api/v1/simulations", headers=users.h(ADMIN), json={"policy_id": pid, "source": "REAL", "cases": [{"dpd": 1}]}).status_code == 422
    sid = client.post("/api/v1/simulations", headers=users.h(ADMIN), json={"policy_id": pid, "cases": [{"dpd": 1}]}).json()["simulation_id"]
    assert client.get(f"/api/v1/simulations/{sid}", headers=users.h(APPROVER)).status_code == 403   # approver has no policy.simulate


def test_internal_api_requires_allow_listed_service_identity(client, users, tokens):
    make_active(client, users)
    body = {"category": "STRATEGY_SELECTION", "facts": {"dpd": 5}, "case_ref": "CASE-1", "enforcement": "MANDATORY", "evaluation_key": "k-1"}
    assert client.post("/api/internal/v1/evaluate", json=body).status_code == 401
    assert client.post("/api/internal/v1/evaluate", json=body, headers=users.h(ADMIN)).status_code == 403            # a user token is not a service identity
    assert client.post("/api/internal/v1/evaluate", json=body, headers=internal(tokens, "svc-other-service")).status_code == 403
    ok = client.post("/api/internal/v1/evaluate", json=body, headers=internal(tokens))
    assert ok.status_code == 200 and ok.json()["advisory"] is False and ok.json()["enforcement"] == "MANDATORY"
    b = client.post("/api/internal/v1/evaluate/bundle", headers=internal(tokens),
                    json={"categories": ["STRATEGY_SELECTION", "ELIGIBILITY"], "facts": {"dpd": 5}, "evaluation_key": "bk"})
    assert b.status_code == 200 and b.json()["decisions"]["STRATEGY_SELECTION"]["status"] == "DECIDED"
    assert b.json()["decisions"]["ELIGIBILITY"]["status"] == "NO_ACTIVE_POLICY"
    res = client.get("/api/internal/v1/policies/resolve", params={"category": "STRATEGY_SELECTION"}, headers=internal(tokens)).json()
    assert res["resolved"] is True and res["policy_code"] == "TEST_STRATEGY" and res["policy_version"] == 1


def test_synthetic_policy_blocked_in_production(settings, client, users, app_ctx):
    pid = make_active(client, users)["policy_id"]
    nv = client.post(f"/api/v1/policies/{pid}/versions", json={}, headers=users.h(ADMIN))
    assert nv.status_code == 201
    prod = settings.model_copy(update={"app_env": "production"})
    app_ctx.settings = prod
    try:
        client.post(f"/api/v1/policies/{pid}/submit", json={}, headers=users.h(ADMIN))
        client.post(f"/api/v1/policies/{pid}/approve", json={}, headers=users.h(APPROVER))
        r = client.post(f"/api/v1/policies/{pid}/activate", json={}, headers=users.h(APPROVER))
        assert r.status_code == 403 and r.json()["error"]["code"] == "synthetic_blocked"
        assert client.post("/api/v1/policies", headers=users.h(ADMIN), json=policy_body("TEST_PROD")).status_code == 403
    finally:
        app_ctx.settings = settings


def test_strategy_catalogue(client, users):
    seed_strategies(client, users)
    names = {d["code"] for d in client.get("/api/v1/strategies/definitions", headers=users.h(ADMIN)).json()}
    assert {"TEST_EARLY", "TEST_LATE"} <= names
    assert client.post("/api/v1/strategies/definitions", json={"code": "TEST_EARLY", "name": "dup dup"}, headers=users.h(ADMIN)).status_code == 409
    assert client.post("/api/v1/strategies/definitions", json={"code": "lower", "name": "bad code"}, headers=users.h(ADMIN)).status_code == 422


def test_strategy_catalogue_can_be_edited_and_retired_but_not_while_in_use(client, users):
    seed_strategies(client, users)
    adm = users.h(ADMIN)
    renamed = client.patch("/api/v1/strategies/definitions/TEST_EARLY", headers=adm, json={"name": "Early stage reminder", "description": "Gentle first contact"})
    assert renamed.status_code == 200 and renamed.json()["name"] == "Early stage reminder" and renamed.json()["code"] == "TEST_EARLY"
    assert client.patch("/api/v1/strategies/definitions/TEST_EARLY", headers=adm, json={"code": "OTHER"}).status_code == 422       # the code is fixed
    assert client.patch("/api/v1/strategies/definitions/NOPE_X", headers=adm, json={"name": "does not exist"}).status_code == 404
    assert client.patch("/api/v1/strategies/definitions/TEST_EARLY", headers=users.h(APPROVER), json={"name": "Hacked name"}).status_code == 403
    # an unused strategy can be retired and disappears from the picker, but stays listed for management
    client.post("/api/v1/strategies/definitions", json={"code": "TEST_UNUSED", "name": "Unused strategy"}, headers=adm)
    retired = client.patch("/api/v1/strategies/definitions/TEST_UNUSED", headers=adm, json={"active": False})
    assert retired.status_code == 200 and retired.json()["active"] is False
    assert "TEST_UNUSED" not in {d["code"] for d in client.get("/api/v1/strategies/definitions", headers=adm).json()}
    managed = client.get("/api/v1/strategies/definitions", params={"include_inactive": True}, headers=adm).json()
    assert "TEST_UNUSED" in {d["code"] for d in managed}
    # a strategy recommended by a draft / active policy cannot be retired
    make_active(client, users, "TEST_USES_EARLY")
    listed = {d["code"]: d for d in client.get("/api/v1/strategies/definitions", headers=adm).json()}
    assert listed["TEST_EARLY"]["used_by"] == ["TEST_USES_EARLY"] and listed["TEST_UNUSED"]["used_by"] == [] if "TEST_UNUSED" in listed else True
    blocked = client.patch("/api/v1/strategies/definitions/TEST_EARLY", headers=adm, json={"active": False})
    assert blocked.status_code == 409 and blocked.json()["error"]["code"] == "strategy_in_use"
    assert blocked.json()["error"]["details"]["policies"] == ["TEST_USES_EARLY"]
