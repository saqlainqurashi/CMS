from __future__ import annotations

from typing import Any


def rule(code: str, prio: int, cond: dict, outcome: dict, **kw) -> dict:
    return {"rule_code": code, "name": code, "priority": prio, "condition": cond, "outcome": outcome, **kw}


def leaf(f, op, v) -> dict:
    return {"field": f, "op": op, "value": v}


STRATEGIES = [("TEST_EARLY", "Test early"), ("TEST_LATE", "Test late")]

DEFAULT_RULES = [
    rule("TEST_EARLY_RULE", 10, leaf("dpd", "between", [1, 60]), {"strategy_code": "TEST_EARLY", "recommended_action": "SEND_REMINDER",
                                                                   "reason_codes": ["TEST_EARLY"], "follow_up_min_days": 2, "follow_up_max_days": 3}),
    rule("TEST_LATE_RULE", 20, leaf("dpd", "gte", 61), {"strategy_code": "TEST_LATE", "recommended_action": "SUPERVISOR_REVIEW",
                                                         "escalation": {"required": True, "destination": "COLLECTION_SUPERVISOR"},
                                                         "reason_codes": ["TEST_LATE"]}),
]


def policy_body(code="TEST_STRATEGY", category="STRATEGY_SELECTION", rules: list[dict] | None = None, **kw) -> dict[str, Any]:
    return {"policy_code": code, "name": f"Test policy {code}", "category": category, "rules": DEFAULT_RULES if rules is None else rules,
            "synthetic": True, **kw}


def seed_strategies(client, users, admin="policyadmin001") -> None:
    for code, name in STRATEGIES:
        r = client.post("/api/v1/strategies/definitions", json={"code": code, "name": name}, headers=users.h(admin))
        assert r.status_code in (201, 409), r.text


def make_active(client, users, code="TEST_STRATEGY", **kw) -> dict:
    """Walk the real workflow: create -> submit (admin) -> approve -> activate (approver)."""
    h_admin, h_appr = users.h("policyadmin001"), users.h("policyapprover001")
    seed_strategies(client, users)
    r = client.post("/api/v1/policies", json=policy_body(code, **kw), headers=h_admin)
    assert r.status_code == 201, r.text
    pid = r.json()["policy_id"]
    for path, h in (("submit", h_admin), ("approve", h_appr), ("activate", h_appr)):
        r = client.post(f"/api/v1/policies/{pid}/{path}", json={"comment": "ok"}, headers=h)
        assert r.status_code == 200, (path, r.text)
    return r.json()
