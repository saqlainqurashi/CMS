"""Executed by Collections' disposable real-IAM test. No external communications are possible."""

import hashlib
import hmac
import json
import os
import time
import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import patch
import httpx
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from app.core.config import get_settings
from app.infrastructure.context import build_context
from app.main import create_app
from app.worker import process_one

settings = get_settings()
command.upgrade(Config("alembic.ini"), "head")
ctx = build_context(settings)
client = TestClient(create_app(settings, ctx))
clock = [datetime.now(UTC)]
for target in ("app.service.now", "app.worker.now", "app.webhooks.now"):
    patch(target, side_effect=lambda: clock[0]).start()
case_id = os.environ["SCENARIO_CASE_ID"]
password = os.environ["SCENARIO_PASSWORD"]


def login(name):
    response = httpx.post(settings.iam_base_url + "/api/v1/auth/login", json={"username": name, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": "Bearer " + response.json()["access_token"]}


agent, supervisor, maker, checker, unauthorized = [login(n) for n in ["agent001", "supervisor001", "policyadmin001", "policyapprover001", "agent002"]]
case = ctx.collections.case(case_id)
result = {"real_iam": True, "real_collections": True, "simulated": True, "channels": {}}
for channel in ["SMS", "EMAIL"]:
    response = client.post(
        "/api/v1/templates",
        headers=maker,
        json={
            "code": "E2E_" + channel,
            "name": "Synthetic integration template",
            "channel": channel,
            "purpose": "OVERDUE_REMINDER",
            "subject": "Development notice" if channel == "EMAIL" else "",
            "body": "Development notice for {account_masked}. {help_reference}.",
            "allowed_variables": ["account_masked", "help_reference"],
        },
    )
    assert response.status_code == 201, response.text
    tid = response.json()["id"]
    for action, actor in [("submit", maker), ("approve", checker), ("activate", checker)]:
        response = client.post(f"/api/v1/templates/{tid}/{action}", headers=actor)
        assert response.status_code == 200, response.text
    recipient = {
        "case_id": case_id,
        "channel": channel,
        "address": "+920001234567" if channel == "SMS" else "test@example.invalid",
        "source": "disposable-test-verified-synthetic",
        "consent": True,
        "verified": True,
        "suppressed": False,
    }
    response = client.patch("/api/v1/preferences/" + case["customer"]["customer_ref"], headers=supervisor, json=recipient)
    assert response.status_code == 200, response.text
    body = {
        "case_id": case_id,
        "template_id": tid,
        "template_version": 1,
        "channel": channel,
        "idempotency_key": uuid.uuid4().hex,
        "notification_ref": "real-integration-" + channel,
    }
    preview = client.post("/api/v1/templates/preview", headers=agent, json=body)
    assert preview.status_code == 200 and preview.json()["eligible"], preview.text
    response = client.post("/api/v1/communications", headers=agent, json=body)
    assert response.status_code == 201, response.text
    mid = response.json()["id"]
    assert client.post("/api/v1/communications", headers=agent, json=body).json()["id"] == mid
    assert client.get("/api/v1/communications/" + mid, headers=unauthorized).status_code == 403
    assert process_one(ctx)
    response = client.get("/api/v1/communications/" + mid, headers=agent)
    assert response.json()["status"] == "ACCEPTED", response.text
    payload = json.dumps(
        {"event_id": uuid.uuid4().hex, "type": "status", "provider_id": response.json()["provider_id"], "status": "DELIVERED"}
    ).encode()
    timestamp = str(int(time.time()))
    signature = hmac.new(settings.webhook_secret.encode(), timestamp.encode() + b"." + payload, hashlib.sha256).hexdigest()
    response = client.post(
        "/api/v1/webhooks/sandbox-" + channel.lower(),
        content=payload,
        headers={"Content-Type": "application/json", "X-Provider-Timestamp": timestamp, "X-Provider-Signature": signature},
    )
    assert response.status_code == 200 and response.json()["outcome"] == "APPLIED", response.text
    result["channels"][channel] = {"communication_id": mid, "status": "DELIVERED", "duplicate_idempotent": True, "unauthorized_denied": True}
    if channel == "SMS":
        ctx.settings.sandbox_failure = "transient"
        body.update(idempotency_key=uuid.uuid4().hex, notification_ref="transient-retry")
        retry_response = client.post("/api/v1/communications", headers=agent, json=body)
        assert retry_response.status_code == 201, retry_response.text
        assert process_one(ctx)
        retry_id = retry_response.json()["id"]
        queued = client.get("/api/v1/communications/" + retry_id, headers=agent).json()
        assert queued["status"] == "RETRY_SCHEDULED", queued
        future = datetime.fromisoformat(queued["scheduled_at"]) + timedelta(seconds=1)
        ctx.settings.sandbox_failure = "none"
        clock[0] = future
        assert process_one(ctx)
        assert client.get("/api/v1/communications/" + retry_id, headers=agent).json()["status"] == "ACCEPTED"
        result["transient_retry"] = True
    body.update(idempotency_key=uuid.uuid4().hex, notification_ref="suppression-check")
    response = client.post("/api/v1/communications", headers=agent, json=body)
    assert response.status_code == 201, response.text
    suppressed_id = response.json()["id"]
    recipient["suppressed"] = True
    assert client.patch("/api/v1/preferences/" + case["customer"]["customer_ref"], headers=supervisor, json=recipient).status_code == 200
    assert process_one(ctx)
    assert client.get("/api/v1/communications/" + suppressed_id, headers=agent).json()["status"] == "SUPPRESSED"
    recipient["suppressed"] = False
    assert client.patch("/api/v1/preferences/" + case["customer"]["customer_ref"], headers=supervisor, json=recipient).status_code == 200
result["queue_suppression"] = True
result["dashboard"] = client.get("/api/v1/communications/dashboard", headers=supervisor).json()
assert result["dashboard"]["confirmed_deliveries"] == 2
# Persist synthetic evidence for optional browser verification while fixture services are running.
if os.environ.get("SCENARIO_EVIDENCE"):
    from pathlib import Path

    Path(os.environ["SCENARIO_EVIDENCE"]).write_text(json.dumps(result, indent=2))
print(json.dumps(result))
