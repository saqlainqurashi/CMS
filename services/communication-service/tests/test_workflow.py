import hashlib
import hmac
import json
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from conftest import CASE, CASE2, CUSTOMER, NOW, OTHER, USER, headers
from sqlalchemy import func, select, text

from app.infrastructure.models import Attempt, Event, Inbound, Message, Outbox, Preference
from app.worker import claim, process_one


def create(client, body):
    return client.post("/api/v1/communications", json=body, headers=headers())


def callback(client, ctx, body, timestamp=None, signature=None, provider="sandbox-sms"):
    raw = json.dumps(body).encode()
    timestamp = str(timestamp or int(time.time()))
    signature = signature or hmac.new(ctx.settings.webhook_secret.encode(), timestamp.encode() + b"." + raw, hashlib.sha256).hexdigest()
    return client.post(
        "/api/v1/webhooks/" + provider,
        content=raw,
        headers={"content-type": "application/json", "x-provider-timestamp": timestamp, "x-provider-signature": signature},
    )


@pytest.mark.parametrize("channel", ["SMS", "EMAIL"])
def test_sandbox_end_to_end(client, ctx, setup_message, channel):
    body = setup_message(channel)
    preview = client.post("/api/v1/templates/preview", json=body, headers=headers())
    assert preview.status_code == 200, preview.text
    assert preview.json()["eligible"] and "****1234" in preview.json()["content"]["body"]
    response = create(client, body)
    assert response.status_code == 201, response.text
    mid = response.json()["id"]
    assert response.json()["status"] == "QUEUED" and response.json()["simulated"]
    assert process_one(ctx)
    data = client.get("/api/v1/communications/" + mid, headers=headers()).json()
    assert data["status"] == "ACCEPTED" and data["delivered_at"] is None
    delivered = callback(
        client,
        ctx,
        {"event_id": "delivery-1", "type": "status", "provider_id": data["provider_id"], "status": "DELIVERED"},
        provider="sandbox-" + channel.lower(),
    )
    assert delivered.status_code == 200 and delivered.json()["outcome"] == "APPLIED"
    result = client.get("/api/v1/communications/" + mid, headers=headers()).json()
    assert result["status"] == "DELIVERED" and result["simulated"]
    for part in ["attempts", "history", "audit"]:
        response = client.get(f"/api/v1/communications/{mid}/{part}", headers=headers())
        assert response.status_code == 200 and response.json()["total"] > 0
    assert client.get("/api/v1/communications/dashboard", headers=headers()).json()["confirmed_deliveries"] == 1
    with ctx.sessions() as db:
        assert db.scalar(select(func.count()).select_from(Outbox)) == 4
        message = db.get(Message, uuid.UUID(mid))
        assert "Development notice" not in message.rendered_ciphertext


def test_auth_and_scope(client, ctx, setup_message):
    body = setup_message()
    assert client.post("/api/v1/communications", json=body).status_code == 401
    ctx.iam.denied = True
    assert create(client, body).status_code == 403
    ctx.iam.denied = False
    mid = create(client, body).json()["id"]
    assert client.get("/api/v1/communications/" + mid, headers=headers(OTHER)).status_code == 403
    assert client.get("/api/v1/communications", headers=headers(OTHER)).json()["total"] == 0
    body["case_id"] = str(CASE2)
    assert create(client, body).status_code == 403
    ctx.iam.unavailable = True
    assert client.get("/api/v1/communications/" + mid, headers=headers()).status_code == 503


@pytest.mark.parametrize("status", ["DRAFT", "PENDING_APPROVAL", "APPROVED", "INACTIVE"])
def test_unapproved_template_rejected(client, setup_message, status):
    assert create(client, setup_message(status=status)).status_code == 422


def test_duplicate_request_and_cross_case_notification(client, ctx, setup_message):
    body = setup_message()
    first = create(client, body)
    assert first.status_code == 201
    assert create(client, body).json()["id"] == first.json()["id"]
    body["idempotency_key"] = "different-idempotency-key"
    assert create(client, body).json()["id"] == first.json()["id"]
    assert process_one(ctx)
    assert not process_one(ctx)
    with ctx.sessions() as db:
        assert db.scalar(select(func.count()).select_from(Attempt)) == 1


def test_idempotency_payload_conflict(client, setup_message):
    body = setup_message()
    assert create(client, body).status_code == 201
    body["notification_ref"] = "different-notice"
    assert create(client, body).status_code == 409


def test_schedule_quiet_hours_and_cancellation(client, ctx, setup_message):
    body = setup_message()
    body["scheduled_at"] = "2026-11-09T23:00:00+05:00"
    response = create(client, body)
    assert response.status_code == 201
    assert response.json()["scheduled_at"].startswith("2026-11-10T09:00:00")
    assert not process_one(ctx)
    assert client.post("/api/v1/communications/" + response.json()["id"] + "/cancel", headers=headers()).json()["status"] == "CANCELLED"


def test_suppression_at_create_and_after_queue(client, ctx, setup_message):
    body = setup_message()
    with ctx.sessions.begin() as db:
        db.scalar(select(Preference)).suppressed = True
    assert create(client, body).status_code == 422
    with ctx.sessions.begin() as db:
        db.scalar(select(Preference)).suppressed = False
    mid = create(client, body).json()["id"]
    with ctx.sessions.begin() as db:
        db.scalar(select(Preference)).consent = False
    assert process_one(ctx)
    assert client.get("/api/v1/communications/" + mid, headers=headers()).json()["status"] == "SUPPRESSED"


def test_contact_limits(client, ctx, setup_message):
    body = setup_message()
    assert create(client, body).status_code == 201
    assert process_one(ctx)
    body.update(idempotency_key="second-distinct-key", notification_ref="second-notice")
    assert create(client, body).status_code == 422
    ctx.settings.min_contact_interval_seconds = 0
    ctx.settings.max_contacts_per_day = 1
    assert create(client, body).status_code == 422


@pytest.mark.parametrize("failure,expected", [("transient", "RETRY_SCHEDULED"), ("permanent", "FAILED"), ("uncertain", "FAILED")])
def test_provider_failure(client, ctx, setup_message, failure, expected):
    body = setup_message()
    ctx.settings.sandbox_failure = failure
    mid = create(client, body).json()["id"]
    assert process_one(ctx)
    result = client.get("/api/v1/communications/" + mid, headers=headers()).json()
    assert result["status"] == expected
    if failure == "uncertain":
        assert client.post(f"/api/v1/communications/{mid}/retry", headers=headers()).status_code == 409
    assert not process_one(ctx)


def test_bounded_retry(client, ctx, setup_message, monkeypatch):
    ctx.settings.sandbox_failure = "transient"
    mid = create(client, setup_message()).json()["id"]
    for _attempt in range(ctx.settings.max_attempts):
        assert process_one(ctx)
        with ctx.sessions.begin() as db:
            db.get(Message, uuid.UUID(mid)).scheduled_at = NOW
    data = client.get("/api/v1/communications/" + mid, headers=headers()).json()
    assert data["status"] == "FAILED" and data["attempt_count"] == ctx.settings.max_attempts
    assert client.post(f"/api/v1/communications/{mid}/retry", headers=headers()).status_code == 409


def test_worker_concurrency_and_restart(client, ctx, setup_message):
    mid = create(client, setup_message()).json()["id"]
    with ThreadPoolExecutor(2) as pool:
        claimed = list(pool.map(lambda _: claim(ctx), range(2)))
    assert claimed.count(uuid.UUID(mid)) == 1 and claimed.count(None) == 1
    with ctx.sessions.begin() as db:
        db.get(Message, uuid.UUID(mid)).lease_until = NOW - timedelta(seconds=1)
    assert claim(ctx) is None
    assert client.get("/api/v1/communications/" + mid, headers=headers()).json()["failure_code"] == "WORKER_OUTCOME_UNCERTAIN"


def test_persisted_queue_new_context(client, ctx, setup_message):
    from dataclasses import replace

    mid = create(client, setup_message()).json()["id"]
    assert process_one(replace(ctx))
    assert client.get("/api/v1/communications/" + mid, headers=headers()).json()["status"] == "ACCEPTED"


def test_callbacks_auth_duplicates_ordering(client, ctx, setup_message):
    mid = create(client, setup_message()).json()["id"]
    process_one(ctx)
    data = client.get("/api/v1/communications/" + mid, headers=headers()).json()
    body = {"event_id": "event-1", "type": "status", "provider_id": data["provider_id"], "status": "DELIVERED"}
    assert callback(client, ctx, body, signature="forged").status_code == 403
    assert callback(client, ctx, body, timestamp=int(time.time()) - 301).status_code == 403
    assert callback(client, ctx, body).json()["outcome"] == "APPLIED"
    assert callback(client, ctx, body).json()["duplicate"]
    body.update(event_id="event-2", status="SENT")
    assert callback(client, ctx, body).json()["outcome"] == "IGNORED_STALE"
    assert client.get("/api/v1/communications/" + mid, headers=headers()).json()["status"] == "DELIVERED"
    assert callback(client, ctx, body, provider="unconfigured-live-provider").status_code == 404


def test_inbound_optout_and_unknown_no_ptp(client, ctx, setup_message):
    mid = create(client, setup_message()).json()["id"]
    assert (
        callback(
            client,
            ctx,
            {"event_id": "inbound-unknown", "type": "inbound", "channel": "SMS", "sender": "+923001112222", "content": "I promise to pay"},
        ).json()["outcome"]
        == "UNMATCHED_REVIEW_REQUIRED"
    )
    assert (
        callback(client, ctx, {"event_id": "inbound-stop", "type": "inbound", "channel": "SMS", "sender": "+920001234567", "content": "STOP"}).json()[
            "outcome"
        ]
        == "OPT_OUT_APPLIED"
    )
    assert process_one(ctx)
    assert client.get("/api/v1/communications/" + mid, headers=headers()).json()["status"] == "SUPPRESSED"
    with ctx.sessions() as db:
        assert db.scalar(select(func.count()).select_from(Inbound)) == 2
        assert (
            "promises_to_pay"
            not in db.execute(text("SELECT table_name FROM information_schema.tables WHERE table_schema='communication'")).scalars().all()
        )


def test_cured_case_before_dispatch(client, ctx, setup_message):
    mid = create(client, setup_message()).json()["id"]
    ctx.collections.data["financial"].update(dpd=0, overdue_amount="0")
    assert process_one(ctx)
    assert client.get("/api/v1/communications/" + mid, headers=headers()).json()["status"] == "SUPPRESSED"


def test_internal_operations_require_approved_service(client, ctx, setup_message):
    body = setup_message()
    assert client.post("/api/v1/internal/messages/dispatch", headers=headers()).status_code == 403
    h = headers("svc-test")
    payload = {
        "schema_version": 1,
        "event_id": "source-event-1",
        "event_type": "CASE_OPENED",
        "occurred_at": NOW.isoformat(),
        "request": body,
        "approved_by_user_id": str(USER),
    }
    first = client.post("/api/v1/internal/events/ingest", json=payload, headers=h)
    assert first.status_code == 200, first.text
    assert client.post("/api/v1/internal/events/ingest", json=payload, headers=h).json()["message_id"] == first.json()["message_id"]
    assert client.post("/api/v1/internal/events/replay", json={"source": "svc-test", "event_id": "source-event-1"}, headers=h).status_code == 200
    with ctx.sessions() as db:
        assert db.scalar(select(func.count()).select_from(Message)) == 1
        assert db.scalar(select(func.count()).select_from(Event)) == 1
    events = client.get("/api/v1/internal/outbox", headers=h).json()["items"]
    assert events
    assert client.post("/api/v1/internal/outbox/" + events[0]["id"] + "/ack", headers=h).status_code == 204
    assert client.get("/api/v1/internal/outbox", headers=h).json()["items"] == []


def test_template_governance_versioning(client, ctx):
    body = {
        "code": "DEV_TEMPLATE",
        "name": "Development template",
        "channel": "SMS",
        "purpose": "OVERDUE_REMINDER",
        "body": "Notice {account_masked}",
        "allowed_variables": ["account_masked"],
    }
    response = client.post("/api/v1/templates", json=body, headers=headers())
    assert response.status_code == 201, response.text
    tid = response.json()["id"]
    assert client.post(f"/api/v1/templates/{tid}/activate", headers=headers(OTHER)).status_code == 409
    assert client.post(f"/api/v1/templates/{tid}/submit", headers=headers()).status_code == 200
    assert client.post(f"/api/v1/templates/{tid}/approve", headers=headers()).status_code == 403
    assert client.post(f"/api/v1/templates/{tid}/approve", headers=headers(OTHER)).status_code == 200
    assert client.post(f"/api/v1/templates/{tid}/activate", headers=headers(OTHER)).json()["versions"][0]["status"] == "ACTIVE"
    revision = {"body": "Revised {account_masked}", "allowed_variables": ["account_masked"]}
    result = client.patch(f"/api/v1/templates/{tid}", json=revision, headers=headers())
    assert result.status_code == 200 and len(result.json()["versions"]) == 2
    assert result.json()["versions"][1]["body"] == "Notice {account_masked}"


def test_actual_scheduled_dispatch_and_dispatch_quiet_hours(client, ctx, setup_message, monkeypatch):
    body = setup_message()
    body["scheduled_at"] = "2026-11-09T12:00:00+05:00"
    mid = create(client, body).json()["id"]
    assert not process_one(ctx)
    due = NOW + timedelta(hours=1)
    monkeypatch.setattr("app.worker.now", lambda: due)
    assert process_one(ctx)
    assert client.get("/api/v1/communications/" + mid, headers=headers()).json()["status"] == "ACCEPTED"


def test_queued_message_rechecks_quiet_hours(client, ctx, setup_message):
    mid = create(client, setup_message()).json()["id"]
    ctx.settings.contact_start_hour = 12
    assert process_one(ctx)
    data = client.get("/api/v1/communications/" + mid, headers=headers()).json()
    assert data["status"] == "SCHEDULED" and data["failure_code"] == "OUTSIDE_CONTACT_HOURS"


def test_provider_configuration_and_scope_revocation(client, ctx, setup_message):
    mid = create(client, setup_message()).json()["id"]
    ctx.settings.sms_provider = "unconfigured-real-provider"
    assert process_one(ctx)
    assert client.get("/api/v1/communications/" + mid, headers=headers()).json()["failure_code"] == "PROVIDER_NOT_CONFIGURED"
    ctx.settings.sms_provider = "sandbox"
    body = setup_message("EMAIL")
    mid = create(client, body).json()["id"]
    ctx.iam.denied = True
    assert process_one(ctx)
    ctx.iam.denied = False
    assert client.get("/api/v1/communications/" + mid, headers=headers()).json()["status"] == "SUPPRESSED"


def test_history_database_immutability(client, ctx, setup_message):
    from sqlalchemy.exc import DBAPIError

    create(client, setup_message())
    with pytest.raises(DBAPIError), ctx.sessions.begin() as db:
        db.execute(text("UPDATE communication.message_status_history SET to_status='DELIVERED'"))
    with pytest.raises(DBAPIError), ctx.sessions.begin() as db:
        db.execute(text("DELETE FROM communication.communication_audit_logs"))


def test_concurrent_dispatch_only_one_attempt(client, ctx, setup_message):
    create(client, setup_message())
    with ThreadPoolExecutor(2) as pool:
        assert sum(pool.map(lambda _: int(process_one(ctx)), range(2))) == 1
    with ctx.sessions() as db:
        assert db.scalar(select(func.count()).select_from(Attempt)) == 1


def test_manual_calls_are_only_existing_collection_references(client, ctx):
    interaction = str(uuid.uuid4())
    ctx.collections.data["call_interactions"] = [{"interaction_id": interaction, "channel": "CALL_OUTBOUND"}]
    path = f"/api/v1/cases/{CASE}/call-references"
    first = client.post(path, headers=headers(), json={"interaction_id": interaction})
    assert first.status_code == 201, first.text
    assert client.post(path, headers=headers(), json={"interaction_id": interaction}).json()["id"] == first.json()["id"]
    assert client.post(path, headers=headers(), json={"interaction_id": str(uuid.uuid4())}).status_code == 422
    assert client.get(path, headers=headers(OTHER)).status_code == 403
    with ctx.sessions() as db:
        assert db.scalar(select(func.count()).select_from(Message)) == 0


def test_changed_contact_invalidates_queued_message(client, ctx, setup_message):
    mid = create(client, setup_message()).json()["id"]
    response = client.patch(
        f"/api/v1/preferences/{CUSTOMER}",
        headers=headers(),
        json={
            "case_id": str(CASE),
            "channel": "SMS",
            "address": "+920009999999",
            "source": "changed-test-source",
            "consent": True,
            "verified": True,
            "suppressed": False,
        },
    )
    assert response.status_code == 200, response.text
    assert process_one(ctx)
    data = client.get("/api/v1/communications/" + mid, headers=headers()).json()
    assert data["status"] == "SUPPRESSED" and data["failure_code"] == "RECIPIENT_CHANGED"


def test_failed_event_durable_replay_after_eligibility_fixed(client, ctx, setup_message):
    body = setup_message()
    with ctx.sessions.begin() as db:
        db.scalar(select(Preference)).suppressed = True
    payload = {
        "schema_version": 1,
        "event_id": "failed-event-1",
        "event_type": "CASE_OPENED",
        "occurred_at": NOW.isoformat(),
        "request": body,
        "approved_by_user_id": str(USER),
    }
    h = headers("svc-test")
    first = client.post("/api/v1/internal/events/ingest", json=payload, headers=h)
    assert first.status_code == 200 and first.json()["outcome"] == "FAILED", first.text
    with ctx.sessions.begin() as db:
        db.scalar(select(Preference)).suppressed = False
    replay = client.post("/api/v1/internal/events/replay", json={"source": "svc-test", "event_id": "failed-event-1"}, headers=h)
    assert replay.status_code == 200 and replay.json()["outcome"] == "QUEUED", replay.text
    assert process_one(ctx)
    assert client.get("/api/v1/internal/queue-health", headers=h).json()["by_status"]["ACCEPTED"] == 1


def test_policy_version_change_suppresses_queue(client, ctx, setup_message):
    mid = create(client, setup_message()).json()["id"]
    ctx.settings.policy_version = "DEVELOPMENT-NEW-POLICY"
    assert process_one(ctx)
    assert client.get("/api/v1/communications/" + mid, headers=headers()).json()["failure_code"] == "POLICY_VERSION_CHANGED"


@pytest.mark.parametrize("broken", [False, True])
def test_ptp_reminder_schedule_revalidation(client, ctx, setup_message, monkeypatch, broken):
    body = setup_message(purpose="PTP_REMINDER")
    ptp_id = uuid.uuid4()
    ctx.collections.data["ptps"] = [{"ptp_id": str(ptp_id), "status": "ACTIVE", "promise_date": "2026-11-10", "promised_amount": "1500.00"}]
    body.update(ptp_id=str(ptp_id), scheduled_at="2026-11-09T12:00:00+05:00")
    mid = create(client, body).json()["id"]
    assert not process_one(ctx)
    if broken:
        ctx.collections.data["ptps"][0]["status"] = "BROKEN"
    monkeypatch.setattr("app.worker.now", lambda: NOW + timedelta(hours=1))
    assert process_one(ctx)
    expected = "SUPPRESSED" if broken else "ACCEPTED"
    assert client.get("/api/v1/communications/" + mid, headers=headers()).json()["status"] == expected


def test_cross_case_same_customer_notification_is_coalesced(client, ctx, setup_message):
    body = setup_message()
    first = create(client, body).json()["id"]
    body.update(case_id=str(uuid.uuid4()), idempotency_key=uuid.uuid4().hex)
    second = create(client, body)
    assert second.status_code == 201 and second.json()["id"] == first
    with ctx.sessions() as db:
        assert db.scalar(select(func.count()).select_from(Message)) == 1
