"""Policy lifecycle end to end against PostgreSQL and a real IAM: the Definition of Done path plus immutability and concurrency."""
import threading
from datetime import timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.conftest import ADMIN, APPROVER, TODAY
from tests.integration.helpers import DEFAULT_RULES, leaf, make_active, policy_body, rule, seed_strategies

pytestmark = pytest.mark.db


def create(client, users, code="TEST_STRATEGY", **kw):
    seed_strategies(client, users)
    r = client.post("/api/v1/policies", json=policy_body(code, **kw), headers=users.h(ADMIN))
    assert r.status_code == 201, r.text
    return r.json()


def post(client, users, who, pid, action, body=None, **params):
    return client.post(f"/api/v1/policies/{pid}/{action}", json=body or {"comment": "reviewed"}, headers=users.h(who), params=params)


def test_definition_of_done_flow(client, users):
    v = create(client, users)
    pid = v["policy_id"]
    assert v["status"] == "DRAFT" and v["version_no"] == 1 and v["created_by"] == str(users.uid(ADMIN)) and v["content_hash"] is None
    # simulate the draft, then submit
    r = client.post("/api/v1/simulations", headers=users.h(ADMIN),
                    json={"policy_id": pid, "cases": [{"dpd": 10}, {"dpd": 90}, {"dpd": 0}]})
    assert r.status_code == 201, r.text
    summary = r.json()["summary"]
    assert summary["strategy_distribution"] == {"TEST_EARLY": 1, "TEST_LATE": 1} and summary["status_counts"]["NO_MATCH"] == 1
    assert client.get(f"/api/v1/simulations/{r.json()['simulation_id']}", headers=users.h(ADMIN)).status_code == 200
    s = post(client, users, ADMIN, pid, "submit")
    assert s.status_code == 200 and s.json()["status"] == "SUBMITTED" and len(s.json()["content_hash"]) == 64
    a = post(client, users, APPROVER, pid, "approve")
    assert a.status_code == 200 and a.json()["approved_by"] == str(users.uid(APPROVER))
    ac = post(client, users, APPROVER, pid, "activate")
    assert ac.status_code == 200 and ac.json()["status"] == "ACTIVE"

    d = client.post("/api/v1/strategies/evaluate", headers=users.h(APPROVER),
                    json={"facts": {"dpd": 75}, "case_ref": "CASE-000001", "include_trace": True})
    assert d.status_code == 200, d.text
    body = d.json()
    assert body["status"] == "DECIDED" and body["strategy_code"] == "TEST_LATE" and body["policy_version"] == 1
    assert body["escalation"]["required"] is True and body["matched_rule"] == "TEST_LATE_RULE" and body["advisory"] is True
    assert body["trace"] and body["input_snapshot"] == {"dpd": 75}
    # ledger shows the whole story, in order
    h = client.get(f"/api/v1/policies/{pid}/history", headers=users.h(APPROVER)).json()["items"]
    assert [e["event"] for e in reversed(h)] == ["DRAFT_CREATED", "SUBMITTED", "APPROVED", "ACTIVATED"]


def test_maker_checker_cannot_be_bypassed(client, users, factory):
    v = create(client, users)
    pid = v["policy_id"]
    assert post(client, users, ADMIN, pid, "submit").status_code == 200
    assert post(client, users, ADMIN, pid, "approve").status_code == 403           # admin lacks policy.approve
    assert post(client, users, ADMIN, pid, "activate").status_code == 403
    assert post(client, users, APPROVER, pid, "activate").status_code == 409        # not approved yet: no shortcut
    # make the approver the maker (creator/submitter) of a new submission: they must not be able to review it themselves
    with factory() as s:  # test setup only: the immutability trigger would (rightly) refuse this, so it is switched off for one statement
        s.execute(text("ALTER TABLE policy_strategy.policy_versions DISABLE TRIGGER policy_versions_guard"))
        s.execute(text("UPDATE policy_strategy.policy_versions SET created_by=:u, last_modified_by=:u, submitted_by=:u WHERE policy_id=:p"),
                  {"u": users.uid(APPROVER), "p": pid})
        s.execute(text("ALTER TABLE policy_strategy.policy_versions ENABLE TRIGGER policy_versions_guard"))
        s.commit()
    r = post(client, users, APPROVER, pid, "approve")
    assert r.status_code == 403 and r.json()["error"]["code"] == "maker_checker_violation"
    assert post(client, users, APPROVER, pid, "reject", {"comment": "no way"}).status_code == 403


def test_database_blocks_self_approval_even_if_application_is_bypassed(db, client, users):
    v = create(client, users)
    pid = v["policy_id"]
    post(client, users, ADMIN, pid, "submit")
    with pytest.raises(DBAPIError, match="maker_checker"):
        db.execute(text("UPDATE policy_strategy.policy_approval_requests SET status='APPROVED', decided_by=submitted_by, decided_at=now()"))


def test_reject_requires_comment_and_rejected_cannot_be_activated_or_edited(client, users):
    pid = create(client, users)["policy_id"]
    post(client, users, ADMIN, pid, "submit")
    assert client.post(f"/api/v1/policies/{pid}/reject", json={}, headers=users.h(APPROVER)).status_code == 422
    r = post(client, users, APPROVER, pid, "reject", {"comment": "thresholds unclear"})
    assert r.status_code == 200 and r.json()["status"] == "REJECTED" and r.json()["approval_comments"] == "thresholds unclear"
    assert post(client, users, APPROVER, pid, "activate").status_code == 409
    assert client.patch(f"/api/v1/policies/{pid}/draft", json={"expected_row_version": 1, "name": "sneaky"}, headers=users.h(ADMIN)).status_code == 409
    # a rejected policy is copied into a NEW draft, never mutated
    n = client.post(f"/api/v1/policies/{pid}/versions", json={}, headers=users.h(ADMIN))
    assert n.status_code == 201 and n.json()["version_no"] == 2 and n.json()["status"] == "DRAFT" and len(n.json()["rules"]) == 2
    old = client.get(f"/api/v1/policies/{pid}/versions/1", headers=users.h(ADMIN)).json()
    assert old["status"] == "REJECTED"


def test_edit_draft_with_optimistic_concurrency(client, users):
    v = create(client, users)
    pid = v["policy_id"]
    r = client.patch(f"/api/v1/policies/{pid}/draft", headers=users.h(ADMIN),
                     json={"expected_row_version": 1, "name": "Renamed policy", "rules": [DEFAULT_RULES[0]]})
    assert r.status_code == 200 and r.json()["row_version"] == 2 and len(r.json()["rules"]) == 1
    stale = client.patch(f"/api/v1/policies/{pid}/draft", json={"expected_row_version": 1, "name": "Other"}, headers=users.h(ADMIN))
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "version_conflict"
    bad = client.patch(f"/api/v1/policies/{pid}/draft", headers=users.h(ADMIN),
                       json={"expected_row_version": 2, "rules": [rule("BAD", 1, leaf("nope", "eq", 1), {"recommended_priority": "LOW"})]})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "rule_validation_failed"


def test_submitted_active_versions_are_immutable_in_api_and_database(client, users, factory):
    pid = make_active(client, users)["policy_id"]
    assert client.patch(f"/api/v1/policies/{pid}/draft", json={"expected_row_version": 1, "name": "sneaky rename"}, headers=users.h(ADMIN)).status_code == 409
    assert client.delete(f"/api/v1/policies/{pid}/draft", headers=users.h(ADMIN)).status_code == 409
    with factory() as s:
        for sql in ("UPDATE policy_strategy.policy_versions SET name='tampered'",
                    "UPDATE policy_strategy.policy_versions SET effective_from = effective_from + 1",
                    "UPDATE policy_strategy.policy_versions SET content_hash = repeat('0',64)",
                    "UPDATE policy_strategy.policy_versions SET status='DRAFT'",
                    "UPDATE policy_strategy.policy_rules SET priority = 9999",
                    "DELETE FROM policy_strategy.policy_rules", "DELETE FROM policy_strategy.policy_versions",
                    "DELETE FROM policy_strategy.policies",
                    "INSERT INTO policy_strategy.policy_rules (id, version_id, rule_code, position, name, priority, specificity, condition, outcome, enabled)"
                    " SELECT gen_random_uuid(), id, 'SNEAKY', 9, 'x', 1, 1, '{}', '{}', true FROM policy_strategy.policy_versions"):
            with pytest.raises(DBAPIError):
                s.execute(text(sql))
            s.rollback()


def test_ledgers_are_append_only(client, users, factory):
    make_active(client, users)
    with factory() as s:
        for t in ("policy_audit_logs", "policy_approval_history", "policy_activations"):
            n = s.execute(text(f"SELECT count(*) FROM policy_strategy.{t}")).scalar()
            assert n > 0
            for sql in (f"UPDATE policy_strategy.{t} SET id = id", f"DELETE FROM policy_strategy.{t}"):
                with pytest.raises(DBAPIError, match="append-only"):
                    s.execute(text(sql))
                s.rollback()


def test_validation_blocks_submission(client, users):
    r = client.post("/api/v1/policies", headers=users.h(ADMIN),
                    json=policy_body("TEST_UNKNOWN_STRAT", rules=[rule("R_X", 1, leaf("dpd", "gte", 1), {"strategy_code": "NOT_IN_CATALOGUE", "recommended_action": "AGENT_CALL"})]))
    pid = r.json()["policy_id"]
    s = post(client, users, ADMIN, pid, "submit")
    assert s.status_code == 422 and s.json()["error"]["details"]["report"]["errors"][0]["code"] == "UNKNOWN_STRATEGY"
    seed_strategies(client, users)
    c = client.post("/api/v1/policies", headers=users.h(ADMIN), json=policy_body("TEST_CONFLICT", rules=[
        rule("R_A", 10, leaf("dpd", "between", [1, 30]), {"strategy_code": "TEST_EARLY", "recommended_action": "SEND_REMINDER"}),
        rule("R_B", 10, leaf("dpd", "between", [20, 60]), {"strategy_code": "TEST_LATE", "recommended_action": "AGENT_CALL"})]))
    pid = c.json()["policy_id"]
    assert client.post(f"/api/v1/policies/{pid}/validate", headers=users.h(ADMIN)).json()["errors"][0]["code"] == "CONFLICTING_RULES"
    s = post(client, users, ADMIN, pid, "submit")
    assert s.status_code == 422 and s.json()["error"]["details"]["report"]["errors"][0]["rules"] == ["R_A", "R_B"]


def test_scheduled_effective_date_and_replacement(client, users, clock):
    first = make_active(client, users)
    pid = first["policy_id"]
    nv = client.post(f"/api/v1/policies/{pid}/versions", json={"effective_from": (TODAY + timedelta(days=10)).isoformat()}, headers=users.h(ADMIN)).json()
    client.patch(f"/api/v1/policies/{pid}/draft", headers=users.h(ADMIN), json={"expected_row_version": nv["row_version"], "rules": [
        rule("TEST_V2_RULE", 10, leaf("dpd", "gte", 1), {"strategy_code": "TEST_LATE", "recommended_action": "AGENT_CALL", "reason_codes": ["V2"]})]})
    for a, who in (("submit", ADMIN), ("approve", APPROVER), ("activate", APPROVER)):
        assert post(client, users, who, pid, a).status_code == 200
    vs = {v["version_no"]: v["status"] for v in client.get(f"/api/v1/policies/{pid}/versions", headers=users.h(ADMIN)).json()}
    assert vs == {1: "ACTIVE", 2: "ACTIVE"}                                       # v1 keeps running until v2's start date
    def q(day):
        return client.post("/api/v1/strategies/evaluate", headers=users.h(ADMIN), json={"facts": {"dpd": 10}, "business_date": day.isoformat()}).json()

    assert q(TODAY)["policy_version"] == 1 and q(TODAY + timedelta(days=9))["policy_version"] == 1
    assert q(TODAY + timedelta(days=10))["policy_version"] == 2 and q(TODAY + timedelta(days=10))["strategy_code"] == "TEST_LATE"
    # backdated activation is refused: history is never rewritten
    clock.d = TODAY + timedelta(days=11)
    stale = client.post(f"/api/v1/policies/{pid}/versions", json={"effective_from": TODAY.isoformat()}, headers=users.h(ADMIN)).json()
    for a, who in (("submit", ADMIN), ("approve", APPROVER)):
        post(client, users, who, pid, a)
    r = post(client, users, APPROVER, pid, "activate")
    assert r.status_code == 422 and r.json()["error"]["code"] == "effective_date_in_past" and stale["version_no"] == 3


def test_activation_replaces_current_and_rollback_reinstates_history(client, users):
    pid = make_active(client, users)["policy_id"]
    nv = client.post(f"/api/v1/policies/{pid}/versions", json={}, headers=users.h(ADMIN)).json()
    client.patch(f"/api/v1/policies/{pid}/draft", headers=users.h(ADMIN), json={"expected_row_version": nv["row_version"], "rules": [DEFAULT_RULES[1]]})
    for a, who in (("submit", ADMIN), ("approve", APPROVER), ("activate", APPROVER)):
        assert post(client, users, who, pid, a).status_code == 200
    vs = {v["version_no"]: v["status"] for v in client.get(f"/api/v1/policies/{pid}/versions", headers=users.h(ADMIN)).json()}
    assert vs == {1: "RETIRED", 2: "ACTIVE"}
    d2 = client.post("/api/v1/strategies/evaluate", headers=users.h(ADMIN), json={"facts": {"dpd": 10}}).json()
    assert d2["status"] == "NO_MATCH" and d2["policy_version"] == 2
    rb = post(client, users, APPROVER, pid, "activate", version_no=1)              # rollback to the approved historical version
    assert rb.status_code == 200 and rb.json()["version_no"] == 1 and rb.json()["status"] == "ACTIVE"
    vs = {v["version_no"]: v["status"] for v in client.get(f"/api/v1/policies/{pid}/versions", headers=users.h(ADMIN)).json()}
    assert vs == {1: "ACTIVE", 2: "RETIRED"}
    assert client.post("/api/v1/strategies/evaluate", headers=users.h(ADMIN), json={"facts": {"dpd": 10}}).json()["strategy_code"] == "TEST_EARLY"
    # decisions already recorded keep their original version reference
    assert d2["policy_version"] == 2
    kinds = [e["event"] for e in client.get(f"/api/v1/policies/{pid}/history", headers=users.h(APPROVER)).json()["items"]]
    assert "ROLLED_BACK" in kinds and kinds.count("ACTIVATED") == 2


def test_concurrent_activation_leaves_a_valid_state(client, users, factory, app_ctx, tokens):
    pid = make_active(client, users)["policy_id"]
    nv = client.post(f"/api/v1/policies/{pid}/versions", json={}, headers=users.h(ADMIN)).json()
    client.patch(f"/api/v1/policies/{pid}/draft", headers=users.h(ADMIN), json={"expected_row_version": nv["row_version"], "rules": [DEFAULT_RULES[0]]})
    post(client, users, ADMIN, pid, "submit")
    post(client, users, APPROVER, pid, "approve")
    codes: list[int] = []

    def go():
        codes.append(post(client, users, APPROVER, pid, "activate").status_code)

    threads = [threading.Thread(target=go) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(codes).count(200) == 1 and set(codes) <= {200, 409}
    vs = {v["version_no"]: v["status"] for v in client.get(f"/api/v1/policies/{pid}/versions", headers=users.h(ADMIN)).json()}
    assert vs == {1: "RETIRED", 2: "ACTIVE"}


def test_concurrent_approvals_cannot_double_decide(client, users):
    pid = create(client, users)["policy_id"]
    post(client, users, ADMIN, pid, "submit")
    codes: list[int] = []

    def go(action, body):
        codes.append(post(client, users, APPROVER, pid, action, body).status_code)

    ts = [threading.Thread(target=go, args=("approve", {"comment": "a"})) for _ in range(3)] + [threading.Thread(target=go, args=("reject", {"comment": "no"}))]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert codes.count(200) == 1


def test_one_draft_per_policy_and_duplicate_codes(client, users):
    pid = create(client, users)["policy_id"]
    assert client.post(f"/api/v1/policies/{pid}/versions", json={}, headers=users.h(ADMIN)).status_code == 409
    seed_strategies(client, users)
    assert client.post("/api/v1/policies", json=policy_body(), headers=users.h(ADMIN)).status_code == 409


def test_deleting_the_only_draft_abandons_the_policy_but_never_deletes_history(client, users, factory):
    pid = create(client, users)["policy_id"]
    assert client.delete(f"/api/v1/policies/{pid}/draft", headers=users.h(APPROVER)).status_code == 403     # needs policy.delete_draft
    assert client.delete(f"/api/v1/policies/{pid}/draft", headers=users.h(ADMIN)).status_code == 204
    assert client.get(f"/api/v1/policies/{pid}", headers=users.h(ADMIN)).status_code == 404
    assert client.post("/api/v1/policies", json=policy_body(), headers=users.h(ADMIN)).status_code == 201   # the code is free again
    with factory() as s:
        events = {r[0] for r in s.execute(text("SELECT event FROM policy_strategy.policy_approval_history WHERE policy_id=:p"), {"p": pid})}
        assert {"DRAFT_CREATED", "POLICY_DELETED"} <= events                                              # the ledger keeps the story
        audit_actions = {r[0] for r in s.execute(text("SELECT action FROM policy_strategy.policy_audit_logs WHERE policy_id=:p"), {"p": pid})}
        assert "policy.deleted" in audit_actions
    # a submitted / active policy can never be deleted: not by the API ...
    other = make_active(client, users, "TEST_KEEP")["policy_id"]
    assert client.delete(f"/api/v1/policies/{other}/draft", headers=users.h(ADMIN)).status_code == 409
    assert client.get(f"/api/v1/policies/{other}", headers=users.h(ADMIN)).status_code == 200


def test_the_database_refuses_to_delete_a_policy_that_still_has_versions(client, users, factory):
    pid = make_active(client, users, "TEST_PINNED")["policy_id"]
    with factory() as s:
        with pytest.raises(DBAPIError, match="cannot be deleted"):
            s.execute(text("DELETE FROM policy_strategy.policies WHERE id=:p"), {"p": pid})
        s.rollback()


def test_a_later_draft_can_be_deleted_and_the_policy_survives(client, users):
    pid = create(client, users)["policy_id"]
    post(client, users, ADMIN, pid, "submit")
    post(client, users, APPROVER, pid, "reject", {"comment": "again please"})
    client.post(f"/api/v1/policies/{pid}/versions", json={}, headers=users.h(ADMIN))
    assert client.delete(f"/api/v1/policies/{pid}/draft", headers=users.h(ADMIN)).status_code == 204
    assert [v["version_no"] for v in client.get(f"/api/v1/policies/{pid}/versions", headers=users.h(ADMIN)).json()] == [1]


def test_listing_summary_and_global_history(client, users):
    make_active(client, users, "TEST_ONE")
    create(client, users, "TEST_TWO", category="CASE_PRIORITY", rules=[rule("R_P", 1, leaf("dpd", "gte", 1), {"recommended_priority": "HIGH"})])
    page = client.get("/api/v1/policies", headers=users.h(ADMIN)).json()
    assert page["total"] == 2 and {p["policy_code"] for p in page["items"]} == {"TEST_ONE", "TEST_TWO"}
    assert client.get("/api/v1/policies", params={"status": "ACTIVE"}, headers=users.h(ADMIN)).json()["total"] == 1
    assert client.get("/api/v1/policies", params={"q": "TWO"}, headers=users.h(ADMIN)).json()["total"] == 1
    sm = client.get("/api/v1/policies/summary", headers=users.h(ADMIN)).json()
    assert sm["total_policies"] == 2 and sm["active"] == 1 and sm["draft"] == 1 and sm["recently_activated"][0]["policy_code"] == "TEST_ONE"
    ev = client.get("/api/v1/policies/history", headers=users.h(APPROVER)).json()
    assert ev["total"] >= 5 and ev["items"][0]["policy_code"]
    assert client.get("/api/v1/policies/history", headers=users.h(ADMIN)).status_code == 200
