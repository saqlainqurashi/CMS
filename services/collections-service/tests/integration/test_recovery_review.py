"""Recovery / legal referral review: the officer accepts or returns a referral. Real IAM, real PostgreSQL."""
import pytest
from sqlalchemy import text

pytestmark = pytest.mark.db


def assign(client, users, cid):
    r = client.post(f"/api/v1/cases/{cid}/assign", headers=users.h("supervisor001"),
                    json={"assigned_user_id": str(users.uid("agent001")), "reason": "work it"})
    assert r.status_code == 200, r.text


def refer(client, users, make_case):
    cid, _ = make_case("TEAM-001")
    assign(client, users, cid)
    r = client.post(f"/api/v1/cases/{cid}/escalate", headers=users.h("agent001"),
                    json={"destination": "RECOVERY_LEGAL", "reason": "90+ DPD, refuses contact", "to_user_id": str(users.uid("legal001"))})
    assert r.status_code == 200, r.text
    return cid


def review(client, users, cid, who="legal001", **body):
    return client.post(f"/api/v1/cases/{cid}/recovery-review", headers=users.h(who), json=body)


def test_officer_sees_the_referral_and_its_reason_then_accepts_it(client, users, make_case):
    cid = refer(client, users, make_case)
    queue = client.get("/api/v1/cases?view=my&status=ESCALATED", headers=users.h("legal001")).json()
    assert [c["case_id"] for c in queue["items"]] == [str(cid)]
    detail = client.get(f"/api/v1/cases/{cid}", headers=users.h("legal001")).json()
    assert detail["escalations"][0]["destination_type"] == "RECOVERY_LEGAL" and detail["escalations"][0]["reason"].startswith("90+ DPD")
    r = review(client, users, cid, decision="ACCEPT", note="Reviewed the file, taking it on")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["status"] == "IN_PROGRESS" and d["ownership"]["assigned_user_id"] == str(users.uid("legal001"))   # stays with the officer
    again = review(client, users, cid, decision="ACCEPT", note="again please")
    assert again.status_code == 409 and again.json()["error"]["code"] == "already_accepted"


def test_return_sends_the_case_back_to_the_collections_queue(client, users, make_case, factory):
    cid = refer(client, users, make_case)
    r = review(client, users, cid, decision="RETURN", note="Customer is in an approved restructuring, not a recovery case")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["status"] == "OPEN" and d["ownership"]["assigned_user_id"] is None and d["ownership"]["assigned_team_id"] == "TEAM-001"
    # the officer lost access (ownership moved), and the team's supervisor can see it in the queue again
    assert client.get(f"/api/v1/cases/{cid}", headers=users.h("legal001")).status_code == 403
    assert client.get(f"/api/v1/cases/{cid}", headers=users.h("supervisor001")).status_code == 200
    with factory() as db:
        row = db.execute(text("SELECT action, details->>'decision' d, details->>'note' n, actor_id FROM collections.case_audit_logs "
                              "WHERE case_id=:c AND action='case.recovery_returned'"), {"c": cid}).one()
        assert row.d == "RETURN" and "restructuring" in row.n and str(row.actor_id) == str(users.uid("legal001"))
        reason = db.execute(text("SELECT reason FROM collections.case_status_history WHERE case_id=:c ORDER BY occurred_at DESC LIMIT 1"), {"c": cid}).scalar()
        assert reason.startswith("Returned to collections by recovery")


def test_a_decision_needs_a_reason_and_a_valid_choice(client, users, make_case):
    cid = refer(client, users, make_case)
    for body in ({"decision": "ACCEPT"}, {"decision": "ACCEPT", "note": "ok"}, {"decision": "ACCEPT", "note": "x" * 401},
                 {"decision": "CLOSE", "note": "nope nope"}, {"decision": "ACCEPT", "note": "fine reason", "status": "CLOSED"}):
        assert review(client, users, cid, **body).status_code == 422, body


def test_only_the_recovery_officer_can_decide(client, users, make_case):
    cid = refer(client, users, make_case)
    body = {"decision": "ACCEPT", "note": "trying to act as legal"}
    for who in ("agent001", "supervisor001", "agent002", "manager001", "hardship001"):
        r = review(client, users, cid, who, **body)
        assert r.status_code == 403, (who, r.status_code)                        # no recovery.review, or no scope over this case
    assert client.get(f"/api/v1/cases/{cid}", headers=users.h("legal001")).json()["status"] == "ESCALATED"
    assert client.post(f"/api/v1/cases/{cid}/recovery-review", json=body).status_code == 401


def test_it_only_applies_to_recovery_referrals(client, users, make_case):
    cid, _ = make_case("TEAM-001")
    assign(client, users, cid)
    client.post(f"/api/v1/cases/{cid}/escalate", headers=users.h("agent001"), json={"destination": "COLLECTION_SUPERVISOR", "reason": "needs review"})
    # a supervisor escalation is not a recovery referral, whoever asks
    r = review(client, users, cid, "supervisor001", decision="ACCEPT", note="not a recovery case")
    assert r.status_code in (403, 409)
    plain, _ = make_case("TEAM-001", index=1)
    assert review(client, users, plain, decision="ACCEPT", note="never escalated").status_code in (403, 409, 404)


def test_other_officers_cannot_review_someone_elses_referral(client, users, make_case):
    cid = refer(client, users, make_case)
    # auditors only read (recovery.read); they hold no recovery.review
    assert review(client, users, cid, "auditor001", decision="RETURN", note="auditor should never decide").status_code == 403
    assert client.get(f"/api/v1/cases/{cid}", headers=users.h("legal001")).json()["status"] == "ESCALATED"
