"""Collections <-> Policy & Strategy adapter: modes, fail-closed behaviour, dev-only fallback, retries. No database or network."""
import json
import uuid
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import httpx
import pytest

from app.application import policy_gateway as gw
from app.core.clock import FixedClock
from app.core.config import Settings
from app.core.security import TokenService
from app.domain.enums import Priority
from app.domain.policy import CollectionPolicy
from app.infrastructure.banking.base import AccountSnapshot
from app.infrastructure.policy.client import PolicyStrategyClient, PolicyUnavailable

SECRET = "unit-test-secret-0123456789-abcdefghijklmnopqrstuv"
TODAY = date(2026, 11, 6)
BASE = {"database_url": "postgresql+psycopg://u@h/d", "jwt_secret_key": SECRET}


def snap(**kw) -> AccountSnapshot:
    d = dict(account_id=uuid.uuid4(), account_number="A1", run_id=None, customer_id=uuid.uuid4(), customer_ref="C1", customer_name="N", city="Karachi",
             product_code="PL1", product_category="PERSONAL_LOAN", bank_branch_code="B1", currency="PKR", account_status="ACTIVE", is_restructured=False,
             dpd=45, bucket="DPD_31_60", overdue_amount=Decimal("1200.50"), is_collection_eligible=True, policy_version=None,
             delinquency_snapshot_date=TODAY, oldest_unpaid_due_date=None, delinquency_start_date=None, outstanding_balance=Decimal("50000"),
             balance_as_of=TODAY)
    return AccountSnapshot(**{**d, **kw})


def decision(cat, status="DECIDED", **extra):
    return {"category": cat, "status": status, "decision_id": str(uuid.uuid4()), "policy_code": f"P_{cat}", "policy_version": 3,
            "reason_codes": [], **extra}


class Fake:
    """A stand-in Policy service: records requests, answers from `responder(body)`."""

    def __init__(self, responder=None, status=200):
        self.calls: list[dict] = []
        self.responder, self.status = responder, status

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.calls.append({"path": request.url.path, "body": body, "auth": request.headers.get("authorization", "")})
        if self.status != 200:
            return httpx.Response(self.status, json={"error": {"code": "x"}})
        return httpx.Response(200, json={"business_date": TODAY.isoformat(), "decisions": self.responder(body)})


def app_with(mode="enforced", fake=None, **settings):
    s = Settings(**BASE, policy_service_mode=mode, **settings)
    client = None
    if mode != "off":
        client = PolicyStrategyClient("http://policy", TokenService(SECRET, 0, "svc-collections-service"), retries=1,
                                      transport=httpx.MockTransport(fake.handler))
    return SimpleNamespace(settings=s, clock=FixedClock(TODAY), policy=CollectionPolicy.from_settings(s), policy_client=client)


def answer(**per_category):
    def respond(body):
        return {c: decision(c, **per_category.get(c, {})) for c in body["categories"]}
    return respond


# ------------------------------------------------------------------------------------------------------------- off
def test_mode_off_never_calls_policy_service_and_keeps_legacy_behaviour():
    app = app_with("off")
    assert gw.mode(app) == "off"
    elig, g = gw.eligibility(app, snap(), local=True)
    assert elig is True and g.source == gw.LOCAL and g.refs == []
    prio, g = gw.priority(app, snap(dpd=95))
    assert prio is Priority.CRITICAL and g.refs == []
    assert gw.ptp_params(app, None, None).max_horizon_days == 60                       # the local development assumption, unchanged
    assert gw.closure_params(app, None, None).reopen_window_days == 30
    assert gw.recommendation(app, None, None) == {"available": False, "mode": "off", "reason": "POLICY_SERVICE_MODE is off"}


# --------------------------------------------------------------------------------------------------------- enforced
def test_enforced_uses_governed_eligibility_and_priority_and_records_refs():
    fake = Fake(answer(ELIGIBILITY={"eligible": True}, CASE_PRIORITY={"recommended_priority": "HIGH"}))
    app = app_with(fake=fake)
    elig, g = gw.eligibility(app, snap(), local=False)           # the LOCAL verdict is overridden by the governed policy
    assert elig is True and g.source == gw.REMOTE and g.refs[0]["policy_version"] == 3 and g.refs[0]["category"] == "ELIGIBILITY"
    prio, g2 = gw.priority(app, snap(dpd=1))
    assert prio is Priority.HIGH and g2.version_label("LOCAL-1") == "PSS:P_CASE_PRIORITY:v3"
    first = fake.calls[0]
    assert first["path"] == "/api/internal/v1/evaluate/bundle" and first["auth"].startswith("Bearer ")
    assert first["body"]["enforcement"] == "MANDATORY" and first["body"]["business_date"] == "2026-11-06"
    assert first["body"]["facts"]["overdue_amount"] == "1200.50" and "customer_name" not in json.dumps(first["body"])   # decimals as strings, no PII
    assert first["body"]["evaluation_key"] and first["body"]["facts"]["dpd"] == 45


def test_enforced_upstream_ineligibility_wins_without_asking_policy():
    fake = Fake(answer(ELIGIBILITY={"eligible": True}))
    app = app_with(fake=fake)
    assert gw.eligibility(app, snap(is_collection_eligible=False), local=False)[0] is False
    assert gw.eligibility(app, snap(account_status="CLOSED"), local=False)[0] is False
    assert fake.calls == []


@pytest.mark.parametrize("status", ["MANUAL_REVIEW", "INSUFFICIENT_FACTS", "AMBIGUOUS", "NO_MATCH", "NO_ACTIVE_POLICY"])
def test_enforced_without_a_clear_decision_fails_closed(status):
    app = app_with(fake=Fake(lambda b: {c: decision(c, status, eligible=True, recommended_priority="LOW") for c in b["categories"]}))
    with pytest.raises(gw.PolicyDecisionRequired) as e:
        gw.eligibility(app, snap(), local=True)
    assert e.value.status_code == 422 and e.value.details["status"] == status          # never "eligible=True" from a non-DECIDED answer
    with pytest.raises(gw.PolicyDecisionRequired):
        gw.priority(app, snap())


@pytest.mark.parametrize("status", [500, 502, 503, 404, 403, 401])
def test_enforced_outage_or_rejection_fails_closed_with_503(status):
    app = app_with(fake=Fake(answer(), status=status))
    with pytest.raises(PolicyUnavailable) as e:
        gw.eligibility(app, snap(), local=True)
    assert e.value.status_code == 503 and e.value.code == "policy_unavailable"


def test_legacy_fallback_is_dev_only_visible_and_counted():
    gw.FALLBACK_USES.clear()
    app = app_with(fake=Fake(answer(), status=503), policy_legacy_fallback=True)
    elig, g = gw.eligibility(app, snap(), local=True)
    assert elig is True and g.source == gw.FALLBACK and gw.FALLBACK_USES["eligibility"] == 1
    assert g.version_label("LOCAL-1") == "LOCAL-1"
    with pytest.raises(ValueError, match="development-only"):
        Settings(**BASE, app_env="production", business_date_mode="system", policy_service_mode="enforced", policy_legacy_fallback=True)
    with pytest.raises(ValueError, match="enforced"):
        Settings(**BASE, policy_service_mode="advisory", policy_legacy_fallback=True)
    assert Settings(**BASE).policy_service_mode == "off" and Settings(**BASE).policy_legacy_fallback is False   # safe defaults


# ------------------------------------------------------------------------------------------------------- advisory
def test_advisory_never_blocks_and_degrades_explicitly():
    ok = app_with("advisory", Fake(answer(ELIGIBILITY={"eligible": False})))
    elig, g = gw.eligibility(ok, snap(), local=True)
    assert elig is True and g.source == gw.LOCAL and g.refs[0]["category"] == "ELIGIBILITY"   # the local verdict still decides
    down = app_with("advisory", Fake(answer(), status=503))
    elig, g = gw.eligibility(down, snap(), local=True)
    assert elig is True and g.note == "policy:UNAVAILABLE" and g.refs == []
    assert gw.priority(down, snap(dpd=95))[0] is Priority.CRITICAL


# ------------------------------------------------------------------------------------------ parameters (no DB needed)
def test_priority_only_escalates_automatically():
    assert gw.escalate_only("MEDIUM", Priority.HIGH) is Priority.HIGH
    assert gw.escalate_only("HIGH", Priority.LOW) is None and gw.escalate_only("HIGH", Priority.HIGH) is None


# ------------------------------------------------------------------------------------------------------------ client
def test_client_retries_connection_and_5xx_but_not_4xx():
    attempts = {"n": 0}

    def flaky(request):
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise httpx.ConnectError("boom")
        body = json.loads(request.content)
        return httpx.Response(200, json={"decisions": {"ELIGIBILITY": decision("ELIGIBILITY", eligible=True)}, "echo": body["evaluation_key"]})

    c = PolicyStrategyClient("http://policy", TokenService(SECRET, 0, "svc-collections-service"), retries=2, transport=httpx.MockTransport(flaky))
    out = c.evaluate_bundle(["ELIGIBILITY"], {"dpd": 1}, as_of=TODAY, case_ref=None, account_ref=None, evaluation_key="k1", enforcement="ADVISORY")
    assert attempts["n"] == 2 and out["ELIGIBILITY"].decided
    attempts["n"] = 0
    c4 = PolicyStrategyClient("http://policy", TokenService(SECRET, 0, "svc"), retries=3,
                              transport=httpx.MockTransport(lambda r: (attempts.__setitem__("n", attempts["n"] + 1), httpx.Response(403))[1]))
    with pytest.raises(PolicyUnavailable):
        c4.evaluate_bundle(["ELIGIBILITY"], {}, as_of=TODAY, case_ref=None, account_ref=None, evaluation_key=None, enforcement="ADVISORY")
    assert attempts["n"] == 1                                                              # a rejected request is never retried


@pytest.mark.parametrize("payload", [b"not json", b"[]", b'{"decisions": {"ELIGIBILITY": {"status": "DECIDED"}}}', b'{"nope": 1}'])
def test_client_rejects_malformed_responses(payload):
    c = PolicyStrategyClient("http://policy", TokenService(SECRET, 0, "svc"), transport=httpx.MockTransport(lambda r: httpx.Response(200, content=payload)))
    with pytest.raises(PolicyUnavailable):
        c.evaluate_bundle(["ELIGIBILITY"], {}, as_of=TODAY, case_ref=None, account_ref=None, evaluation_key=None, enforcement="ADVISORY")


def test_client_without_service_identity_refuses():
    c = PolicyStrategyClient("http://policy", None, transport=httpx.MockTransport(lambda r: httpx.Response(200, json={})))
    with pytest.raises(PolicyUnavailable):
        c.evaluate_bundle(["ELIGIBILITY"], {}, as_of=TODAY, case_ref=None, account_ref=None, evaluation_key=None, enforcement="ADVISORY")
