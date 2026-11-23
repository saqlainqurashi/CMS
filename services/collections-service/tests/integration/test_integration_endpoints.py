"""Integration-pipeline contract: Delinquency events -> cases (service-only), reconcile trigger, and the Delinquency overlay adapter."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import httpx
import pytest
from sqlalchemy import func, select

from app.core.security import TokenService
from app.infrastructure.banking.overlay import DelinquencyOverlayAdapter
from app.infrastructure.models import CollectionCase
from tests.conftest import SECRET

pytestmark = [pytest.mark.db]
AS_OF = date(2026, 11, 6)
KHI = ZoneInfo("Asia/Karachi")


def delinquency_event(account_id, *, kind="ACCOUNT_DELINQUENT", sequence=1, dpd=1, bucket="DPD_1_30", overdue="20000.00", eid=None):
    when = datetime(2026, 11, 6, 23, 59, 59, tzinfo=KHI).isoformat()
    return {"schema_version": 1, "event_id": eid or str(uuid.uuid4()), "event_type": kind, "account_id": str(account_id), "account_sequence": sequence,
            "effective_at": when, "recorded_at": when, "correlation_id": "corr-1",
            "current": {"dpd": dpd, "bucket": bucket, "overdue_amount": overdue, "is_collection_eligible": True, "effective_date": "2026-11-06"}}


def svc(subject="svc-integration-service"):
    return {"Authorization": "Bearer " + TokenService(SECRET, service_subject=subject).service_token()}


def test_endpoints_are_service_only(client, app_ctx):
    body = {"as_of": "2026-11-06"}
    assert client.post("/api/v1/internal/reconcile", json=body).status_code == 401
    assert client.post("/api/v1/internal/reconcile", json=body, headers=svc()).status_code == 403  # fail closed by default
    app_ctx.settings.integration_service_subjects = ["svc-integration-service"]
    assert client.post("/api/v1/internal/reconcile", json=body, headers=svc("svc-other")).status_code == 403
    assert client.post("/api/v1/internal/reconcile", json=body, headers=svc()).status_code == 200


def test_delinquency_event_opens_one_case_and_duplicate_is_idempotent(client, app_ctx, banking, factory, upstream):
    app_ctx.settings.integration_service_subjects = ["svc-integration-service"]
    candidate = banking.list_eligible_accounts(AS_OF, limit=500)[0]
    with factory() as db:  # start from "no case" so the event itself must create it
        existing = db.scalar(select(func.count()).select_from(CollectionCase).where(CollectionCase.account_id == candidate.account_id))
    event = delinquency_event(candidate.account_id)
    first = client.post("/api/v1/internal/delinquency-events", json=event, headers=svc())
    assert first.status_code == 200, first.text
    again = client.post("/api/v1/internal/delinquency-events", json=event, headers=svc())
    assert again.status_code == 200 and again.json()["outcome"] == "DUPLICATE"
    assert again.json()["case_id"] == first.json()["case_id"] and first.json()["case_id"]
    with factory() as db:
        active = db.scalars(select(CollectionCase).where(CollectionCase.account_id == candidate.account_id,
                                                         CollectionCase.status != "CLOSED")).all()
    assert len(active) == 1  # never a duplicate active case
    assert first.json()["cases_created"] == (0 if existing else 1)


def test_stale_event_does_not_overwrite_newer_state(client, app_ctx, banking):
    app_ctx.settings.integration_service_subjects = ["svc-integration-service"]
    candidate = banking.list_eligible_accounts(AS_OF, limit=500)[1]
    assert client.post("/api/v1/internal/delinquency-events", json=delinquency_event(candidate.account_id, sequence=5), headers=svc()).status_code == 200
    stale = client.post("/api/v1/internal/delinquency-events", json=delinquency_event(candidate.account_id, kind="DELINQUENCY_UPDATED", sequence=3), headers=svc())
    assert stale.status_code == 200 and stale.json()["outcome"] == "SKIPPED_STALE"


def test_malformed_event_rejected(client, app_ctx):
    app_ctx.settings.integration_service_subjects = ["svc-integration-service"]
    assert client.post("/api/v1/internal/delinquency-events", json={"schema_version": 2}, headers=svc()).status_code == 422


def _overlay(banking, handler, prefix):
    tokens = TokenService(SECRET, service_subject="svc-collections-service")
    return DelinquencyOverlayAdapter(banking, "http://delinquency.test", tokens, prefix=prefix, transport=httpx.MockTransport(handler))


def test_overlay_replaces_delinquency_fields_only_for_prefixed_accounts(banking):
    candidate = banking.list_eligible_accounts(AS_OF, limit=500)[0]
    seen = {}

    def handler(request: httpx.Request):
        seen["path"], seen["auth"] = request.url.path, request.headers["authorization"]
        return httpx.Response(200, json={"snapshot": {"dpd": 3, "bucket": "DPD_1_30", "overdue_amount": "777.00", "is_collection_eligible": True,
                                                       "policy_version": "P1", "effective_date": "2026-11-06",
                                                       "oldest_unpaid_due_date": "2026-11-03", "delinquency_start_date": "2026-11-04"}})

    on = _overlay(banking, handler, candidate.account_number[:3]).get_account_snapshot(candidate.account_id, AS_OF)
    assert (on.dpd, on.overdue_amount, on.policy_version) == (3, Decimal("777.00"), "P1")
    assert on.customer_name == candidate.customer_name and on.outstanding_balance == candidate.outstanding_balance  # non-delinquency fields untouched
    assert seen["path"].endswith(f"/internal/delinquency/accounts/{candidate.account_id}") and seen["auth"].startswith("Bearer ")
    off = _overlay(banking, handler, "NOPE-").get_account_snapshot(candidate.account_id, AS_OF)
    assert off == candidate  # seeded portfolio keeps the static snapshot


def test_overlay_falls_back_on_404_and_fails_closed_on_errors(banking):
    from app.core.exceptions import UpstreamUnavailable

    candidate = banking.list_eligible_accounts(AS_OF, limit=500)[0]
    prefix = candidate.account_number[:3]
    assert _overlay(banking, lambda r: httpx.Response(404), prefix).get_account_snapshot(candidate.account_id, AS_OF) == candidate
    with pytest.raises(UpstreamUnavailable):
        _overlay(banking, lambda r: httpx.Response(500), prefix).get_account_snapshot(candidate.account_id, AS_OF)
    with pytest.raises(UpstreamUnavailable):
        _overlay(banking, lambda r: httpx.Response(200, text="nope"), prefix).get_account_snapshot(candidate.account_id, AS_OF)
