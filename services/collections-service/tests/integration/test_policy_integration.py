"""Collections <-> a REAL Policy & Strategy service process (its own disposable database, the real IAM, the real maker-checker workflow).

Definition of Done: a policy administrator drafts and simulates, an independent approver approves, activation follows, and Collections
evaluates a case against the resolved active version, gets an explainable decision and keeps the decision reference on the case.
"""
from __future__ import annotations

import os
import subprocess
import time

import httpx
import pytest
from sqlalchemy import create_engine, text

from app.application import case_service, policy_gateway
from app.infrastructure.policy.client import PolicyStrategyClient, PolicyUnavailable
from tests.conftest import ADMIN_URL, ROOT, SECRET, SUFFIX, TEST_URL, _free_port, _plain  # noqa: F401

PS_DIR = ROOT / "services" / "policy-strategy-service"
PS_PY = PS_DIR / ".venv" / "bin" / "python"
pytestmark = pytest.mark.db


def leaf(f, op, v):
    return {"field": f, "op": op, "value": v}


def rule(code, prio, cond, outcome):
    return {"rule_code": code, "name": code, "priority": prio, "condition": cond, "outcome": outcome}


POLICIES = {
    "IT_ELIGIBILITY": ("ELIGIBILITY", [rule("IT_ELIG", 10, leaf("dpd", "gte", 1), {"eligible": True, "reason_codes": ["IT_ELIGIBLE"]})],
                       {"eligible": False, "reason_codes": ["IT_NOT_ELIGIBLE"]}),
    "IT_PRIORITY": ("CASE_PRIORITY", [rule("IT_PRIO_CRIT", 20, leaf("dpd", "gte", 61), {"recommended_priority": "CRITICAL"}),
                                      rule("IT_PRIO_LOW", 10, leaf("dpd", "between", [0, 60]), {"recommended_priority": "LOW"})], None),
    "IT_PTP": ("PTP_RULES", [rule("IT_PTP_BASE", 10, leaf("dpd", "gte", 0), {"parameters": {"ptp_max_horizon_days": 5, "ptp_grace_days": 2,
                                                                                         "ptp_tolerance_amount": "1.00"}})], None),
    "IT_CLOSURE": ("CLOSURE_REOPEN", [rule("IT_CLOSE_BASE", 10, leaf("dpd", "gte", 0), {"parameters": {"reopen_window_days": 7, "auto_close_on_cure": True}})], None),
    "IT_STRATEGY": ("STRATEGY_SELECTION", [rule("IT_STRAT", 10, leaf("dpd", "gte", 0),
                                                {"strategy_code": "IT_PLAN", "recommended_action": "STRUCTURED_CONTACT_PLAN", "follow_up_min_days": 2,
                                                 "follow_up_max_days": 4, "reason_codes": ["IT_STRATEGY"]})], None),
}


@pytest.fixture(scope="module")
def policy_service(iam_url, users):
    if not ADMIN_URL:
        pytest.skip("TEST_DATABASE_URL not set")
    if not PS_PY.exists():
        pytest.skip(f"policy-strategy-service virtualenv not found at {PS_PY}")
    name = f"policy_it_{SUFFIX}"
    admin = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    from sqlalchemy.engine import make_url

    url = make_url(ADMIN_URL).set(database=name).render_as_string(hide_password=False)
    env = {**os.environ, "APP_ENV": "development", "DATABASE_URL": url, "DATABASE_SCHEMA": "policy_strategy", "JWT_SECRET_KEY": SECRET, "IAM_BASE_URL": iam_url,
           "INTERNAL_SERVICE_SUBJECTS": "svc-collections-service", "BUSINESS_DATE_MODE": "fixed", "BUSINESS_AS_OF_DATE": "2026-11-06",
           # a developer's own services/policy-strategy-service/.env must never redirect this test's migrations to a real database
           "MIGRATION_DATABASE_URL": ""}
    for k in ("BANKING_RUN_ID", "BUSINESS_AS_OF_DATE_"):
        env.pop(k, None)
    r = subprocess.run([str(PS_PY), "-m", "alembic", "upgrade", "head"], cwd=PS_DIR, env=env, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-800:]
    port = _free_port()
    proc = subprocess.Popen([str(PS_PY), "-m", "uvicorn", "app.main:factory", "--factory", "--host", "127.0.0.1", "--port", str(port)], cwd=PS_DIR,
                            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    for _ in range(80):
        try:
            if httpx.get(f"{base}/api/v1/health/ready", timeout=1).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.25)
    else:
        proc.kill()
        pytest.fail("policy service did not become ready")

    def call(who, method, path, **kw):
        r = httpx.request(method, f"{base}/api/v1{path}", headers=users.h(who), timeout=20, **kw)
        return r

    for code, nm in (("IT_PLAN", "Integration plan"),):
        assert call("policyadmin001", "POST", "/strategies/definitions", json={"code": code, "name": nm}).status_code == 201
    ids = {}
    for code, (cat, rules, fallback) in POLICIES.items():
        body = {"policy_code": code, "name": f"Integration {code}", "category": cat, "rules": rules, "effective_from": "2026-11-06", "synthetic": True}
        if fallback:
            body["fallback"] = fallback
        r = call("policyadmin001", "POST", "/policies", json=body)
        assert r.status_code == 201, r.text
        pid = r.json()["policy_id"]
        ids[code] = pid
        sim = call("policyadmin001", "POST", "/simulations", json={"policy_id": pid, "cases": [{"dpd": 30}, {"dpd": 90}]})
        assert sim.status_code == 201, sim.text
        for who, action in (("policyadmin001", "submit"), ("policyapprover001", "approve"), ("policyapprover001", "activate")):
            r = call(who, "POST", f"/policies/{pid}/{action}", json={"comment": "integration"})
            assert r.status_code == 200, (code, action, r.text)
    yield {"base": base, "call": call, "ids": ids, "proc": proc}
    proc.terminate()
    proc.wait(timeout=10)
    with admin.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    admin.dispose()


def governed(app_ctx, tokens, base, mode="enforced", **kw):
    app_ctx.settings = app_ctx.settings.model_copy(update={"policy_service_mode": mode, **kw})
    app_ctx.policy_client = PolicyStrategyClient(base, tokens, timeout=5.0, retries=1)
    return app_ctx


@pytest.fixture
def restore(app_ctx):
    settings, client = app_ctx.settings, app_ctx.policy_client
    yield
    app_ctx.settings, app_ctx.policy_client = settings, client


def test_case_opens_under_the_active_governed_policy_and_keeps_decision_refs(policy_service, app_ctx, tokens, factory, make_case, restore):
    governed(app_ctx, tokens, policy_service["base"])
    case_id, snap = make_case("TEAM-001")
    with factory() as db:
        c = case_service.get_case(db, case_id)
        assert c.policy_source == "POLICY_SERVICE"
        cats = {d["category"]: d for d in c.policy_decisions}
        assert set(cats) == {"ELIGIBILITY", "CASE_PRIORITY"}
        assert cats["ELIGIBILITY"]["policy_code"] == "IT_ELIGIBILITY" and cats["ELIGIBILITY"]["policy_version"] == 1 and cats["ELIGIBILITY"]["status"] == "DECIDED"
        assert c.policy_version == "PSS:IT_ELIGIBILITY:v1,IT_PRIORITY:v1"
        assert c.priority == ("CRITICAL" if snap.dpd >= 61 else "LOW")         # the GOVERNED bands, not the local development ones (31/61/91)
        audit_row = db.execute(text("SELECT after, details FROM collections.case_audit_logs WHERE action='case.created' AND case_id=:c"), {"c": case_id}).one()
        assert audit_row.after["policy_decisions"][0]["decision_id"] and audit_row.after["policy_source"] == "POLICY_SERVICE"
    # the very same decision is retrievable from the Policy service: the reference is end-to-end traceable
    ref = cats["ELIGIBILITY"]["decision_id"]
    stored = policy_service["call"]("policyadmin001", "GET", f"/policies/{policy_service['ids']['IT_ELIGIBILITY']}/audit", params={"limit": 50}).json()
    assert any(a["action"] == "strategy.evaluated" and a["details"]["decision_id"] == ref for a in stored["items"])


def test_governed_ptp_and_closure_parameters_are_applied(policy_service, app_ctx, tokens, factory, make_case, restore, clock, users):
    from datetime import timedelta
    from decimal import Decimal

    from app.application import ptp_service
    from app.application.common import RequestCtx
    from app.core.exceptions import Unprocessable
    from app.domain.enums import ActorType

    governed(app_ctx, tokens, policy_service["base"])
    case_id, _ = make_case("TEAM-001", index=1)
    ctx = RequestCtx(ActorType.USER, users.uid("agent001"), "demo-agent001")
    with factory() as db:
        case = case_service.get_case(db, case_id)
        with pytest.raises(Unprocessable) as e:
            ptp_service.create_ptp(db, app_ctx, case, ctx, amount=Decimal("100"), promise_date=clock.business_date() + timedelta(days=30), notes=None)
        assert e.value.code == "invalid_promise_date" and "5 days" in e.value.message           # governed horizon 5, not the local 60
        ok = ptp_service.create_ptp(db, app_ctx, case, ctx, amount=Decimal("100"), promise_date=clock.business_date() + timedelta(days=3), notes=None)
        assert ok.status == "ACTIVE"
        assert policy_gateway.closure_params(app_ctx, db, case).reopen_window_days == 7
        db.rollback()


def test_recommendation_endpoint_is_explainable_and_degrades_explicitly(policy_service, client, app_ctx, tokens, users, make_case, restore):
    governed(app_ctx, tokens, policy_service["base"])
    case_id, _ = make_case("TEAM-001", index=2)
    r = client.get(f"/api/v1/cases/{case_id}/policy-recommendation", headers=users.h("supervisor001"))
    assert r.status_code == 200, r.text
    body = r.json()
    strat = body["decisions"]["STRATEGY_SELECTION"]
    assert body["available"] is True and strat["strategy_code"] == "IT_PLAN" and strat["recommended_action"] == "STRUCTURED_CONTACT_PLAN"
    assert strat["policy_code"] == "IT_STRATEGY" and strat["explanation"] and strat["reason_codes"] == ["IT_STRATEGY"] and strat["advisory"] is True
    assert body["decisions"]["ESCALATION"]["status"] == "NO_ACTIVE_POLICY"                       # stated, not invented
    assert client.get(f"/api/v1/cases/{case_id}/policy-recommendation", headers=users.h("agent003")).status_code in (403, 404)   # case scope still enforced
    governed(app_ctx, tokens, "http://127.0.0.1:1")                                             # Policy service unreachable
    down = client.get(f"/api/v1/cases/{case_id}/policy-recommendation", headers=users.h("supervisor001")).json()
    assert down["available"] is False and "unavailable" in down["reason"]
    app_ctx.settings = app_ctx.settings.model_copy(update={"policy_service_mode": "off"})
    assert client.get(f"/api/v1/cases/{case_id}/policy-recommendation", headers=users.h("supervisor001")).json()["available"] is False


def test_enforced_mode_fails_closed_when_policy_service_is_down_and_never_opens_a_case(app_ctx, tokens, factory, make_case, restore, upstream):
    governed(app_ctx, tokens, "http://127.0.0.1:1")
    with pytest.raises(PolicyUnavailable):
        make_case("TEAM-001", index=3)
    with factory() as db:
        assert db.execute(text("SELECT count(*) FROM collections.collection_cases")).scalar() == 0


def test_dev_fallback_is_explicit_observable_and_recorded(app_ctx, tokens, factory, make_case, restore):
    policy_gateway.FALLBACK_USES.clear()
    governed(app_ctx, tokens, "http://127.0.0.1:1", policy_legacy_fallback=True)
    case_id, _ = make_case("TEAM-001", index=4)
    with factory() as db:
        c = case_service.get_case(db, case_id)
        assert c.policy_source == "LEGACY_FALLBACK" and c.policy_version == app_ctx.policy.version and not c.policy_decisions
    assert policy_gateway.FALLBACK_USES["eligibility"] >= 1 and policy_gateway.FALLBACK_USES["priority"] >= 1


def test_governed_manual_review_blocks_instead_of_defaulting(policy_service, app_ctx, tokens, make_case, restore):
    """Retire the eligibility policy: the governed answer becomes NO_ACTIVE_POLICY and Collections must not open a case on a guess."""
    call = policy_service["call"]
    pid = policy_service["ids"]["IT_ELIGIBILITY"]
    nv = call("policyadmin001", "POST", f"/policies/{pid}/versions", json={}).json()
    call("policyadmin001", "PATCH", f"/policies/{pid}/draft", json={"expected_row_version": nv["row_version"], "rules": [
        rule("IT_ELIG_NEVER", 10, leaf("dpd", "gte", 100000), {"eligible": True})], "clear_fallback": True, "fallback": None})
    # v2 has no fallback and only an unreachable rule => NO_MATCH (manual review) once active
    for who, action in (("policyadmin001", "submit"), ("policyapprover001", "approve"), ("policyapprover001", "activate")):
        assert call(who, "POST", f"/policies/{pid}/{action}", json={"comment": "x"}).status_code == 200, action
    governed(app_ctx, tokens, policy_service["base"])
    with pytest.raises(policy_gateway.PolicyDecisionRequired) as e:
        make_case("TEAM-001", index=5)
    assert e.value.details["status"] == "NO_MATCH" and e.value.details["decision_id"]
    # roll back to the approved historical version and the same call succeeds again
    assert call("policyapprover001", "POST", f"/policies/{pid}/activate", params={"version_no": 1}, json={}).status_code == 200
    case_id, _ = make_case("TEAM-001", index=5)
    assert case_id


def test_advisory_mode_keeps_local_policy_in_charge(policy_service, app_ctx, tokens, factory, make_case, restore):
    governed(app_ctx, tokens, policy_service["base"], mode="advisory")
    case_id, snap = make_case("TEAM-001", index=6)
    with factory() as db:
        c = case_service.get_case(db, case_id)
        assert c.policy_source == "LOCAL" and c.policy_version == app_ctx.policy.version
        assert c.priority == app_ctx.policy.priority(dpd=snap.dpd, overdue=snap.overdue_amount).value      # local decides
        assert {d["category"] for d in c.policy_decisions or []} == {"ELIGIBILITY", "CASE_PRIORITY"}          # refs are still recorded, for audit
