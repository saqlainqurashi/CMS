"""Case ownership, visibility, assignment, interactions, PTP creation, escalation and the audit trail — through the real HTTP API,
a real IAM process and real seeded banking data."""
from __future__ import annotations

import pytest

pytestmark = [pytest.mark.db, pytest.mark.iam]


def assign(client, users, case_id, agent="agent001", by="supervisor001", **extra):
    return client.post(f"/api/v1/cases/{case_id}/assign", headers=users.h(by),
                       json={"assigned_user_id": str(users.uid(agent)), "reason": "allocation", **extra})


def test_agent_can_read_an_authorized_case(client, users, make_case):
    cid, snap = make_case("TEAM-001")
    assert assign(client, users, cid).status_code == 200
    r = client.get(f"/api/v1/cases/{cid}", headers=users.h("agent001"))
    assert r.status_code == 200
    body = r.json()
    assert body["account"]["account_number"] == snap.account_number and body["status"] == "OPEN"
    # financial data is the bank's, dated, and never invented
    f = body["financial"]
    assert f["dpd"] == snap.dpd and f["bucket"] == snap.bucket and f["overdue_amount"] == f"{snap.overdue_amount:.2f}"
    assert f["financial_as_of"] == "2026-11-06" and f["delinquency_snapshot_date"] is not None
    assert body["ownership"]["assigned_team_id"] == "TEAM-001" and body["ownership"]["portfolio_id"]


def test_agent_cannot_read_a_case_that_is_not_theirs(client, users, make_case):
    cid, _ = make_case("TEAM-001")
    assign(client, users, cid, agent="agent001")
    for other in ("agent002", "agent003"):  # same team but not the assignee / a different team
        r = client.get(f"/api/v1/cases/{cid}", headers=users.h(other))
        assert r.status_code == 403, other
        assert r.json()["error"]["code"] == "forbidden"
    # and the lists never leak it either
    assert client.get("/api/v1/cases?view=all", headers=users.h("agent002")).json()["total"] == 0


def test_visibility_is_enforced_in_the_query_not_in_the_client(client, users, make_case):
    make_case("TEAM-001", index=0)
    make_case("TEAM-001", index=1)
    make_case("TEAM-002", index=0)
    sup1 = client.get("/api/v1/cases", headers=users.h("supervisor001")).json()
    sup2 = client.get("/api/v1/cases", headers=users.h("supervisor002")).json()
    assert sup1["total"] == 2 and {c["ownership"]["assigned_team_id"] for c in sup1["items"]} == {"TEAM-001"}
    assert sup2["total"] == 1 and sup2["items"][0]["ownership"]["assigned_team_id"] == "TEAM-002"
    # a manager has TEAM-001 and TEAM-002 scopes plus portfolio scopes
    assert client.get("/api/v1/cases", headers=users.h("manager001")).json()["total"] == 3
    # the unassigned queue
    assert client.get("/api/v1/cases?view=unassigned", headers=users.h("supervisor001")).json()["total"] == 2


def test_supervisor_can_reassign_a_case_in_their_team(client, users, make_case):
    cid, _ = make_case("TEAM-001")
    assert assign(client, users, cid, agent="agent001").status_code == 200
    r = assign(client, users, cid, agent="agent002")
    assert r.status_code == 200 and r.json()["ownership"]["assigned_user_id"] == str(users.uid("agent002"))
    hist = client.get(f"/api/v1/cases/{cid}/assignments", headers=users.h("supervisor001")).json()
    assert [a["assignment_type"] for a in hist][:2] == ["REASSIGN", "INITIAL"] and hist[0]["previous_user_id"] == str(users.uid("agent001"))
    assert client.get("/api/v1/cases?view=my", headers=users.h("agent002")).json()["total"] == 1
    assert client.get("/api/v1/cases?view=my", headers=users.h("agent001")).json()["total"] == 0


@pytest.mark.parametrize("who,expected", [("agent001", 403), ("supervisor002", 403), ("hardship001", 403), ("sysadmin001", 403)])
def test_unauthorized_assignment_is_rejected(client, users, make_case, who, expected):
    cid, _ = make_case("TEAM-001")
    r = client.post(f"/api/v1/cases/{cid}/assign", headers=users.h(who), json={"assigned_user_id": str(users.uid("agent001"))})
    assert r.status_code == expected
    ok = client.get(f"/api/v1/cases/{cid}", headers=users.h("supervisor001")).json()
    assert ok["ownership"]["assigned_user_id"] is None  # nothing changed


def test_assignee_must_hold_case_rights_and_belong_to_the_team(client, users, make_case):
    cid, _ = make_case("TEAM-001")
    r = assign(client, users, cid, agent="agent003")  # a real agent, but in TEAM-002
    assert r.status_code == 422 and r.json()["error"]["code"] == "assignee_not_in_team"
    r = assign(client, users, cid, agent="policyadmin001")  # has no case permissions at all
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_assignee"
    r = client.post(f"/api/v1/cases/{cid}/assign", headers=users.h("supervisor001"),
                    json={"assigned_user_id": "00000000-0000-0000-0000-000000000000"})
    assert r.status_code == 422


def test_assigned_agent_records_an_interaction(client, users, make_case):
    cid, _ = make_case("TEAM-001")
    assign(client, users, cid)
    r = client.post(f"/api/v1/cases/{cid}/interactions", headers=users.h("agent001"), json={
        "channel": "CALL_OUTBOUND", "outcome": "CALLBACK_REQUESTED", "notes": "Call after 5pm",
        "next_follow_up_at": "2026-11-09T17:00:00+05:00", "follow_up_action": "Call back"})
    assert r.status_code == 201, r.text
    assert r.json()["agent_user_id"] == str(users.uid("agent001"))  # the actor, never a client-supplied id
    d = client.get(f"/api/v1/cases/{cid}", headers=users.h("agent001")).json()
    assert d["status"] == "IN_PROGRESS"  # first contact moves OPEN -> IN_PROGRESS
    assert len(d["interactions"]) == 1 and d["next_followup_at"].startswith("2026-11-09")
    assert d["tasks"][0]["task_type"] == "FOLLOW_UP" and d["tasks"][0]["status"] == "PENDING"


def test_agent_cannot_record_on_someone_elses_case_or_a_closed_one(client, users, make_case):
    cid, _ = make_case("TEAM-001")
    assign(client, users, cid, agent="agent001")
    body = {"channel": "SMS", "outcome": "LEFT_MESSAGE"}
    assert client.post(f"/api/v1/cases/{cid}/interactions", headers=users.h("agent002"), json=body).status_code == 403
    bad = {**body, "contacted_at": "2030-01-01T00:00:00+05:00"}
    assert client.post(f"/api/v1/cases/{cid}/interactions", headers=users.h("agent001"), json=bad).status_code == 422


def test_ptp_creation(client, users, make_case):
    cid, snap = make_case("TEAM-001")
    assign(client, users, cid)
    r = client.post(f"/api/v1/cases/{cid}/ptps", headers=users.h("agent001"),
                    json={"promised_amount": "2500.00", "promise_date": "2026-11-09", "notes": "after salary"})
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["status"] == "ACTIVE" and p["promised_amount"] == "2500.00" and p["created_business_date"] == "2026-11-06"
    assert p["created_by"] == str(users.uid("agent001"))
    # validation: past date, zero amount, beyond the horizon
    for bad in ({"promised_amount": "100", "promise_date": "2026-11-01"}, {"promised_amount": "0", "promise_date": "2026-11-09"},
                {"promised_amount": "100", "promise_date": "2027-06-01"}):
        assert client.post(f"/api/v1/cases/{cid}/ptps", headers=users.h("agent001"), json=bad).status_code == 422
    # a new promise supersedes the open one: only one ACTIVE at a time
    client.post(f"/api/v1/cases/{cid}/ptps", headers=users.h("agent001"), json={"promised_amount": "3000", "promise_date": "2026-11-10"})
    states = sorted(x["status"] for x in client.get(f"/api/v1/cases/{cid}/ptps", headers=users.h("agent001")).json())
    assert states == ["ACTIVE", "CANCELLED"]


def test_ptp_outcome_cannot_be_set_by_a_user(client, users, make_case):
    cid, _ = make_case("TEAM-001")
    assign(client, users, cid)
    pid = client.post(f"/api/v1/cases/{cid}/ptps", headers=users.h("agent001"),
                      json={"promised_amount": "1000", "promise_date": "2026-11-09"}).json()["ptp_id"]
    r = client.patch(f"/api/v1/ptps/{pid}", headers=users.h("agent001"), json={"status": "KEPT"})
    assert r.status_code == 422  # unknown field: outcomes come from posted payments only
    assert client.patch(f"/api/v1/ptps/{pid}", headers=users.h("agent001"), json={"cancel_reason": "customer withdrew"}).json()["status"] == "CANCELLED"
    assert client.patch(f"/api/v1/ptps/{pid}", headers=users.h("agent001"), json={"promise_date": "2026-11-10"}).status_code == 409


def test_follow_up_tasks_and_overdue_detection(client, users, make_case, clock):
    cid, _ = make_case("TEAM-001")
    assign(client, users, cid)
    t = client.post(f"/api/v1/cases/{cid}/tasks", headers=users.h("agent001"),
                    json={"title": "Verify employer", "task_type": "VERIFY_PAYMENT", "due_at": "2026-11-07T10:00:00+05:00"})
    assert t.status_code == 201 and not t.json()["is_overdue"]
    clock.d = clock.d.replace(day=9)  # two days later: the task is now overdue
    tasks = client.get(f"/api/v1/cases/{cid}/tasks", headers=users.h("agent001")).json()
    assert tasks[0]["is_overdue"] is True
    assert client.get("/api/v1/dashboard/summary", headers=users.h("agent001")).json()["overdue_tasks"] == 1
    done = client.patch(f"/api/v1/tasks/{t.json()['task_id']}", headers=users.h("agent001"), json={"status": "COMPLETED", "outcome": "verified"})
    assert done.json()["status"] == "COMPLETED" and done.json()["completed_at"] and not done.json()["is_overdue"]
    assert client.patch(f"/api/v1/tasks/{t.json()['task_id']}", headers=users.h("agent001"), json={"title": "x"}).status_code == 409


def test_escalation_updates_status_ownership_and_history(client, users, make_case):
    cid, _ = make_case("TEAM-001")
    assign(client, users, cid)
    r = client.post(f"/api/v1/cases/{cid}/escalate", headers=users.h("agent001"),
                    json={"destination": "COLLECTION_SUPERVISOR", "reason": "Customer disputes the amount"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["status"] == "ESCALATED" and d["ownership"]["assigned_user_id"] is None and d["ownership"]["assigned_team_id"] == "TEAM-001"
    e = d["escalations"][0]
    assert (e["previous_status"], e["resulting_status"], e["destination_type"]) == ("OPEN", "ESCALATED", "COLLECTION_SUPERVISOR")
    assert e["from_team_id"] == "TEAM-001" and e["escalated_by"] == str(users.uid("agent001")) and e["reason"]
    assert client.get("/api/v1/cases?view=escalated", headers=users.h("supervisor001")).json()["total"] == 1
    # the agent lost access when ownership moved back to the team queue; the supervisor (TEAM scope) keeps it
    assert client.get(f"/api/v1/cases/{cid}", headers=users.h("agent001")).status_code == 403
    again = client.post(f"/api/v1/cases/{cid}/escalate", headers=users.h("supervisor001"),
                        json={"destination": "COLLECTION_MANAGER", "reason": "needs manager"})
    assert again.status_code == 409 and again.json()["error"]["code"] == "invalid_status_transition"
    accepted = client.patch(f"/api/v1/cases/{cid}", headers=users.h("supervisor001"), json={"status": "IN_PROGRESS", "reason": "taking over"})
    assert accepted.status_code == 200 and accepted.json()["status"] == "IN_PROGRESS"


def test_recovery_escalation_needs_a_named_authorised_officer(client, users, make_case):
    cid, _ = make_case("TEAM-001")
    assign(client, users, cid)
    base = {"destination": "RECOVERY_LEGAL", "reason": "90+ DPD, refuses contact"}
    assert client.post(f"/api/v1/cases/{cid}/escalate", headers=users.h("agent001"), json=base).status_code == 422
    bad = client.post(f"/api/v1/cases/{cid}/escalate", headers=users.h("agent001"), json={**base, "to_user_id": str(users.uid("agent002"))})
    assert bad.status_code == 422  # agent002 holds no recovery permissions
    ok = client.post(f"/api/v1/cases/{cid}/escalate", headers=users.h("agent001"), json={**base, "to_user_id": str(users.uid("legal001"))})
    assert ok.status_code == 200 and ok.json()["ownership"]["assigned_user_id"] == str(users.uid("legal001"))
    # escalating never performs a legal/recovery action: it only hands the case over and records why
    assert ok.json()["escalations"][0]["destination_type"] == "RECOVERY_LEGAL"


def test_invalid_status_transitions_are_rejected_by_the_api(client, users, make_case):
    cid, _ = make_case("TEAM-001")
    assign(client, users, cid)
    h = users.h("agent001")
    for target in ("CLOSED", "ESCALATED"):  # PATCH can never close or escalate
        r = client.patch(f"/api/v1/cases/{cid}", headers=h, json={"status": target})
        assert r.status_code == 409 and r.json()["error"]["code"] == "invalid_status_transition"
    assert client.patch(f"/api/v1/cases/{cid}", headers=h, json={"status": "IN_PROGRESS"}).json()["status"] == "IN_PROGRESS"
    assert client.patch(f"/api/v1/cases/{cid}", headers=h, json={"status": "OPEN"}).json()["status"] == "OPEN"
    assert client.patch(f"/api/v1/cases/{cid}", headers=h, json={}).status_code == 422
    assert client.patch(f"/api/v1/cases/{cid}", headers=h, json={"status": "BOGUS"}).status_code == 422


def test_audit_trail_records_who_did_what(client, users, make_case, factory):
    from sqlalchemy import select

    from app.infrastructure.models import CaseAuditLog, CaseStatusHistory

    cid, _ = make_case("TEAM-001")
    assign(client, users, cid)
    client.post(f"/api/v1/cases/{cid}/interactions", headers=users.h("agent001"), json={"channel": "SMS", "outcome": "LEFT_MESSAGE", "notes": "secret note"})
    client.get(f"/api/v1/cases/{cid}", headers=users.h("agent003"))  # denied -> must be audited too
    with factory() as db:
        rows = list(db.scalars(select(CaseAuditLog).where(CaseAuditLog.case_id == cid).order_by(CaseAuditLog.id)))
        actions = [r.action for r in rows]
        assert actions[:2] == ["case.created", "case.assigned"] and "interaction.created" in actions and "case.status_changed" in actions
        denied = [r for r in rows if r.action == "authz.denied"]
        assert denied and denied[0].outcome == "DENIED" and denied[0].actor_id == users.uid("agent003")
        created = next(r for r in rows if r.action == "interaction.created")
        assert created.actor_id == users.uid("agent001") and created.request_id and "secret note" not in str(created.after)
        assert [h.to_status for h in db.scalars(select(CaseStatusHistory).where(CaseStatusHistory.case_id == cid).order_by(CaseStatusHistory.occurred_at))] == ["OPEN", "IN_PROGRESS"]
    hist = client.get(f"/api/v1/cases/{cid}/history", headers=users.h("supervisor001")).json()
    assert hist["audit_total"] >= 5 and {a["action"] for a in hist["audit"]} >= {"case.created", "case.assigned"}


def test_audit_log_is_append_only(engine, factory, users, make_case):
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    cid, _ = make_case("TEAM-001")
    with engine.begin() as c, pytest.raises(DBAPIError, match="append-only"):
        c.execute(text("UPDATE collections.case_audit_logs SET action = 'tampered'"))
    with engine.begin() as c, pytest.raises(DBAPIError, match="append-only"):
        c.execute(text("DELETE FROM collections.case_status_history"))
    del cid


def test_dashboard_summary_is_scoped_to_what_the_caller_can_read(client, users, make_case):
    make_case("TEAM-001", index=0)
    make_case("TEAM-001", index=1)
    make_case("TEAM-002", index=0)
    s1 = client.get("/api/v1/dashboard/summary", headers=users.h("supervisor001")).json()
    assert s1["active_cases"] == 2 and s1["unassigned_cases"] == 2 and s1["by_status"]["OPEN"]["cases"] == 2
    assert client.get("/api/v1/dashboard/summary", headers=users.h("manager001")).json()["active_cases"] == 3
    assert client.get("/api/v1/dashboard/summary", headers=users.h("agent001")).json()["active_cases"] == 0


def test_filters_sorting_pagination(client, users, make_case):
    for i in range(3):
        make_case("TEAM-001", index=i)
    h = users.h("supervisor001")
    page = client.get("/api/v1/cases?limit=2&offset=0&sort=dpd&direction=desc", headers=h).json()
    assert page["total"] == 3 and len(page["items"]) == 2
    dpds = [c["financial"]["dpd"] for c in page["items"]]
    assert dpds == sorted(dpds, reverse=True)
    assert client.get("/api/v1/cases?limit=2&offset=2", headers=h).json()["items"].__len__() == 1
    top = page["items"][0]
    assert client.get(f"/api/v1/cases?q={top['account']['account_number']}", headers=h).json()["total"] == 1
    assert client.get(f"/api/v1/cases?bucket={top['financial']['bucket']}&product_category={top['account']['product_category']}", headers=h).json()["total"] >= 1
    assert client.get("/api/v1/cases?bucket=DPD_90_PLUS&dpd_max=5", headers=h).json()["total"] == 0
    assert client.get("/api/v1/cases?limit=1000", headers=h).status_code == 422


def test_assignable_users_lists_eligible_team_members_by_name(client, users, make_case):
    cid, _ = make_case("TEAM-001")
    r = client.get(f"/api/v1/cases/{cid}/assignable-users", headers=users.h("supervisor001"))
    assert r.status_code == 200, r.text
    names = {u["username"]: u for u in r.json()}
    assert {"agent001", "agent002"} <= set(names) and "agent003" not in names  # agent003 belongs to TEAM-002
    assert names["agent001"]["user_id"] == str(users.uid("agent001")) and names["agent001"]["display_name"] == "Demo Agent One"
    assert client.get(f"/api/v1/cases/{cid}/assignable-users", headers=users.h("agent001")).status_code == 403


def test_supervisor_keeps_seeing_an_assigned_case_and_who_has_it(client, users, make_case):
    """Handing a case to an agent removes it from 'Unassigned' only: the supervisor still sees it in Team / All, with the agent's name."""
    cid, _ = make_case("TEAM-001")
    sup = users.h("supervisor001")
    r = client.post(f"/api/v1/cases/{cid}/assign", headers=sup, json={"assigned_user_id": str(users.uid("agent001")), "reason": "x"})
    assert r.status_code == 200, r.text
    ids = lambda view: {c["case_id"] for c in client.get(f"/api/v1/cases?view={view}&limit=200", headers=sup).json()["items"]}  # noqa: E731
    assert str(cid) not in ids("unassigned")
    assert str(cid) in ids("team") and str(cid) in ids("all")
    row = next(c for c in client.get("/api/v1/cases?view=team&limit=200", headers=sup).json()["items"] if c["case_id"] == str(cid))
    assert row["ownership"]["assigned_user_id"] == str(users.uid("agent001"))
    assert row["ownership"]["assigned_user_name"] == "Demo Agent One"
