import json
from pathlib import Path

from app.schemas.contracts import DelinquencyEvent

root = Path(__file__).resolve().parents[1] / "contracts"
(root / "delinquency-event-v1.schema.json").write_text(json.dumps(DelinquencyEvent.model_json_schema(), indent=2) + "\n")
base = {
    "schema_version": 1,
    "event_id": "10000000-0000-4000-8000-000000000001",
    "event_type": "ACCOUNT_DELINQUENT",
    "source_context": "calculated:SYNTHETIC_BANKING:small-n100-seed42-20261106",
    "source_system": "DELINQUENCY_SERVICE",
    "account_id": "20000000-0000-4000-8000-000000000001",
    "account_sequence": 1,
    "effective_at": "2026-11-06T23:59:59.999999+05:00",
    "recorded_at": "2026-11-07T00:00:00+05:00",
    "correlation_id": "example-correlation",
    "previous_dpd": 0,
    "previous_bucket": "CURRENT",
    "current": {
        "account_id": "20000000-0000-4000-8000-000000000001",
        "customer_id": "30000000-0000-4000-8000-000000000001",
        "customer_ref": "CUST-SYN-EXAMPLE",
        "product": "PERSONAL_LOAN",
        "branch": "SYN-BRANCH",
        "risk_band": "LOW",
        "currency": "PKR",
        "resource": {"portfolio_id": "PF-PERSONAL-LOAN"},
        "dpd": 31,
        "bucket": "DPD_31_60",
        "overdue_amount": "25000.00",
        "overdue_obligation_count": 1,
        "oldest_unpaid_due_date": "2026-10-06",
        "delinquency_start_date": "2026-10-07",
        "effective_date": "2026-11-06",
        "source_system": "SYNTHETIC_BANKING",
        "policy_version": "SYN-POLICY-v1",
        "is_collection_eligible": True,
    },
}
for sequence, kind in enumerate(["ACCOUNT_DELINQUENT", "DELINQUENCY_UPDATED", "DELINQUENCY_BUCKET_CHANGED", "DELINQUENCY_CURED"], 1):
    base["event_type"] = kind
    base["account_sequence"] = sequence
    base["event_id"] = f"10000000-0000-4000-8000-{sequence:012}"
    if kind == "DELINQUENCY_UPDATED":
        base["current"]["overdue_amount"] = "15000.00"
        base["previous_bucket"] = "DPD_31_60"
        base["previous_dpd"] = 31
    if kind == "DELINQUENCY_BUCKET_CHANGED":
        base["current"].update(dpd=61, bucket="DPD_61_90", effective_date="2026-12-06")
    if kind == "DELINQUENCY_CURED":
        base["previous_dpd"] = 61
        base["previous_bucket"] = "DPD_61_90"
        base["current"].update(
            dpd=0,
            bucket="CURRENT",
            overdue_amount="0.00",
            overdue_obligation_count=0,
            oldest_unpaid_due_date=None,
            delinquency_start_date=None,
            is_collection_eligible=False,
        )
    base["effective_at"] = base["current"]["effective_date"] + "T23:59:59.999999+05:00"
    base["recorded_at"] = base["current"]["effective_date"] + "T23:59:59.999999+05:00"
    (root / "examples" / f"{kind.lower()}.json").write_text(DelinquencyEvent.model_validate(base).model_dump_json(indent=2) + "\n")
