#!/usr/bin/env python3
"""DEMO ONLY: author and activate a realistic set of collection-strategy policies through the real maker-checker workflow.

    policyadmin001   creates the strategy catalogue + the policies and submits them   (maker)
    policyapprover001 approves and activates them                                      (checker; a different person)

Nothing is written to the database directly: every step goes through the Policy & Strategy API, so approval history, sealing hashes and
audit trails are real. Safe to re-run: policies whose code already exists are skipped.

    python3 scripts/seed_demo_policies.py                      # IAM on :8000, Policy service on :8004, password 12345678
    python3 scripts/seed_demo_policies.py --republish          # new version of policies that already exist (same workflow)
    IAM_URL=... POLICY_URL=... DEMO_PASSWORD=... python3 scripts/seed_demo_policies.py

A policy cannot start in the past, and the demo's business date (the banking run date) can be behind the real date. If the engine answers
"NO_ACTIVE_POLICY", set POLICY_STRATEGY_BUSINESS_DATE_MODE=fixed and POLICY_STRATEGY_BUSINESS_AS_OF_DATE=<run date> in .env, restart the
policy service, run this with --republish, then remove both settings (the policies keep applying to every later date).

These are DEMO thresholds, not an approved bank policy. Edit the rules below (or use the /policy-strategy workspace) to change them.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request

IAM = os.environ.get("IAM_URL", "http://localhost:8000").rstrip("/")
POLICY = os.environ.get("POLICY_URL", "http://localhost:8004").rstrip("/")
PASSWORD = os.environ.get("DEMO_PASSWORD", "12345678")


def call(method: str, url: str, token: str | None = None, body: dict | None = None) -> tuple[int, dict | list | None]:
    req = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body is not None else None)
    req.add_header("content-type", "application/json")
    if token:
        req.add_header("authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            raw = r.read()
            return r.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw)
        except ValueError:
            return e.code, {"raw": raw.decode(errors="replace")[:300]}


def login(username: str) -> str:
    status, body = call("POST", f"{IAM}/api/v1/auth/login", body={"username": username, "password": PASSWORD})
    if status != 200 or not isinstance(body, dict) or "access_token" not in body:
        sys.exit(f"cannot sign in as {username}: HTTP {status} {body}")
    return body["access_token"]


# ------------------------------------------------------------------------------------------------------------------------ the content
def leaf(field, op, value):
    return {"field": field, "op": op, "value": value}


def rule(code, name, priority, condition, outcome):
    return {"rule_code": code, "name": name, "priority": priority, "condition": condition, "outcome": outcome}


SUP = {"required": True, "destination": "COLLECTION_SUPERVISOR"}

STRATEGIES = [
    ("EARLY_REMINDER", "Early delinquency reminder", "Gentle reminder; most early overdue customers pay after a nudge."),
    ("EARLY_CARD_CALL", "Early delinquency call (cards)", "Cards roll quickly: a call, not just a message."),
    ("MID_STAGE_PLAN", "Mid-stage structured contact plan", "Several planned contacts and a payment-promise attempt."),
    ("LATE_STAGE_FIELD", "Late-stage field follow-up", "Contact attempts alone are not enough; visit the customer."),
    ("LEGAL_REFERRAL", "Recovery and legal referral", "Beyond 90 days: recovery / legal review."),
    ("BROKEN_PROMISE_REVIEW", "Broken promise review", "Customer promised and did not pay more than once."),
    ("HARDSHIP_ASSESSMENT", "Hardship assessment", "Customer reported hardship: assess before any pressure."),
    ("PTP_MONITOR", "Promise-to-pay monitoring", "A promise is active: follow up around the due date."),
    ("UNREACHABLE_CUSTOMER", "Unreachable customer", "Repeated failed contacts: change the approach."),
    ("CURE_MONITOR", "Cured account monitoring", "Nothing is overdue: confirm the cure and close."),
]

ALL_SOFT = ["SEND_REMINDER", "AGENT_CALL", "SCHEDULE_FOLLOW_UP"]

POLICIES = [
    ("DEMO_STRATEGY", "STRATEGY_SELECTION", "Collection strategy by case condition", None, [
        rule("STRAT_HARDSHIP", "Hardship reported at last contact", 95,
             {"all": [leaf("contact_attempts", "gte", 1), leaf("last_contact_outcome", "eq", "HARDSHIP_REPORTED")]},
             {"strategy_code": "HARDSHIP_ASSESSMENT", "recommended_action": "HARDSHIP_ASSESSMENT", "recommended_priority": "MEDIUM",
              "allowed_actions": ["HARDSHIP_ASSESSMENT", "RESTRUCTURING_REFERRAL", "SCHEDULE_FOLLOW_UP"],
              "restricted_actions": ["ESCALATE", "RECOVERY_LEGAL_REVIEW", "FIELD_VISIT"], "follow_up_min_days": 2, "follow_up_max_days": 3,
              "reason_codes": ["HARDSHIP_REPORTED"],
              "explanation": "The customer reported hardship at the last contact. Refer for hardship assessment; do not escalate or pressure."}),
        rule("STRAT_BROKEN_PTP", "Two or more broken promises", 90, leaf("broken_ptp_count", "gte", 2),
             {"strategy_code": "BROKEN_PROMISE_REVIEW", "recommended_action": "SUPERVISOR_REVIEW", "recommended_priority": "HIGH",
              "escalation": SUP, "allowed_actions": ["SUPERVISOR_REVIEW", "AGENT_CALL", "FIELD_VISIT"], "follow_up_min_days": 1,
              "follow_up_max_days": 2, "reason_codes": ["BROKEN_PROMISES"],
              "explanation": "The customer has broken promises more than once. A supervisor should review before another promise is accepted."}),
        rule("STRAT_ACTIVE_PTP", "A promise to pay is active", 85, leaf("has_active_ptp", "eq", True),
             {"strategy_code": "PTP_MONITOR", "recommended_action": "SCHEDULE_FOLLOW_UP", "allowed_actions": ["SCHEDULE_FOLLOW_UP", "SEND_REMINDER"],
              "restricted_actions": ["RECOVERY_LEGAL_REVIEW"], "follow_up_min_days": 1, "follow_up_max_days": 2, "reason_codes": ["PTP_ACTIVE"],
              "explanation": "A promise to pay is active. Do not chase harder; remind the customer shortly before the due date and check the payment."}),
        rule("STRAT_UNREACHABLE", "Five or more failed contact attempts", 80, leaf("failed_contact_attempts", "gte", 5),
             {"strategy_code": "UNREACHABLE_CUSTOMER", "recommended_action": "FIELD_VISIT", "recommended_priority": "HIGH", "escalation": SUP,
              "allowed_actions": ["FIELD_VISIT", "SUPERVISOR_REVIEW"], "follow_up_min_days": 1, "follow_up_max_days": 3,
              "reason_codes": ["UNREACHABLE"],
              "explanation": "Calls and messages are not reaching the customer. Verify contact details and try a field visit."}),
        rule("STRAT_LEGAL", "More than 90 days past due", 70, leaf("dpd", "gte", 91),
             {"strategy_code": "LEGAL_REFERRAL", "recommended_action": "RECOVERY_LEGAL_REVIEW", "recommended_priority": "CRITICAL",
              "escalation": {"required": True, "destination": "RECOVERY_LEGAL"},
              "allowed_actions": ["RECOVERY_LEGAL_REVIEW", "RESTRUCTURING_REFERRAL", "FIELD_VISIT", "AGENT_CALL"], "follow_up_min_days": 1,
              "follow_up_max_days": 1, "reason_codes": ["DPD_91_PLUS"],
              "explanation": "More than 90 days overdue. Refer to recovery / legal review; restructuring may still be offered."}),
        rule("STRAT_LATE", "61 to 90 days past due", 60, leaf("dpd", "between", [61, 90]),
             {"strategy_code": "LATE_STAGE_FIELD", "recommended_action": "FIELD_VISIT", "recommended_priority": "HIGH",
              "allowed_actions": ["FIELD_VISIT", "AGENT_CALL", "RESTRUCTURING_REFERRAL", "SUPERVISOR_REVIEW"], "follow_up_min_days": 1,
              "follow_up_max_days": 2, "reason_codes": ["DPD_61_90"],
              "explanation": "Late stage. Visit the customer, and discuss restructuring if repayment is not possible."}),
        rule("STRAT_MID", "31 to 60 days past due", 50, leaf("dpd", "between", [31, 60]),
             {"strategy_code": "MID_STAGE_PLAN", "recommended_action": "STRUCTURED_CONTACT_PLAN", "recommended_priority": "MEDIUM",
              "allowed_actions": ["STRUCTURED_CONTACT_PLAN", "AGENT_CALL", "SCHEDULE_FOLLOW_UP"], "follow_up_min_days": 2, "follow_up_max_days": 3,
              "reason_codes": ["DPD_31_60"],
              "explanation": "Mid stage. Call the customer, agree a payment date (promise to pay) and follow up closely."}),
        rule("STRAT_EARLY_CARD", "1 to 30 days past due, credit card", 35,
             {"all": [leaf("dpd", "between", [1, 30]), leaf("product_category", "eq", "CREDIT_CARD")]},
             {"strategy_code": "EARLY_CARD_CALL", "recommended_action": "AGENT_CALL", "recommended_priority": "LOW",
              "allowed_actions": ["AGENT_CALL", "SEND_REMINDER", "SCHEDULE_FOLLOW_UP"], "follow_up_min_days": 2, "follow_up_max_days": 3,
              "reason_codes": ["DPD_1_30_CARD"], "explanation": "Early stage on a credit card. Call the customer; cards roll into higher buckets quickly."}),
        rule("STRAT_EARLY", "1 to 30 days past due", 30, leaf("dpd", "between", [1, 30]),
             {"strategy_code": "EARLY_REMINDER", "recommended_action": "SEND_REMINDER", "recommended_priority": "LOW",
              "allowed_actions": ALL_SOFT, "follow_up_min_days": 3, "follow_up_max_days": 5, "reason_codes": ["DPD_1_30"],
              "explanation": "Early stage. Send a reminder and call if there is no payment within a few days."}),
        rule("STRAT_CURED", "Nothing overdue", 10, leaf("dpd", "eq", 0),
             {"strategy_code": "CURE_MONITOR", "recommended_action": "CLOSURE_ASSESSMENT", "allowed_actions": ["CLOSURE_ASSESSMENT"],
              "reason_codes": ["CURED"], "explanation": "The account is no longer overdue. Confirm the payment and let the case close."}),
    ]),
    ("DEMO_ESCALATION", "ESCALATION", "Escalation by case condition", {"escalation": {"required": False}, "reason_codes": ["NO_ESCALATION"]}, [
        rule("ESC_HARDSHIP", "Hardship reported: do not escalate", 95,
             {"all": [leaf("contact_attempts", "gte", 1), leaf("last_contact_outcome", "eq", "HARDSHIP_REPORTED")]},
             {"escalation": {"required": False}, "reason_codes": ["HARDSHIP_NO_ESCALATION"],
              "explanation": "Hardship was reported. Escalation is held back until the assessment is done."}),
        rule("ESC_LEGAL", "More than 90 days past due", 90, leaf("dpd", "gte", 91),
             {"escalation": {"required": True, "destination": "RECOVERY_LEGAL"}, "reason_codes": ["DPD_91_PLUS"],
              "explanation": "More than 90 days overdue: escalate to recovery / legal."}),
        rule("ESC_BROKEN_PTP", "Two or more broken promises", 80, leaf("broken_ptp_count", "gte", 2),
             {"escalation": SUP, "reason_codes": ["BROKEN_PROMISES"], "explanation": "Repeated broken promises: escalate to the supervisor."}),
        rule("ESC_UNREACHABLE", "Five or more failed contacts", 75, leaf("failed_contact_attempts", "gte", 5),
             {"escalation": SUP, "reason_codes": ["UNREACHABLE"], "explanation": "Customer cannot be reached: escalate to the supervisor."}),
        rule("ESC_LARGE_LATE", "61-90 days past due with a large overdue amount", 60,
             {"all": [leaf("dpd", "between", [61, 90]), leaf("overdue_amount", "gte", "100000")]},
             {"escalation": {"required": True, "destination": "COLLECTION_MANAGER"}, "reason_codes": ["LARGE_LATE_STAGE"],
              "explanation": "A large overdue amount at late stage: bring in the collection manager."}),
    ]),
    ("DEMO_FOLLOW_UP", "FOLLOW_UP", "Follow-up timing by case condition", None, [
        rule("FU_PTP", "A promise is active", 90, leaf("has_active_ptp", "eq", True),
             {"recommended_action": "SCHEDULE_FOLLOW_UP", "follow_up_min_days": 1, "follow_up_max_days": 2, "reason_codes": ["PTP_ACTIVE"],
              "explanation": "Follow up around the promise date."}),
        rule("FU_LEGAL", "More than 90 days past due", 70, leaf("dpd", "gte", 91),
             {"recommended_action": "AGENT_CALL", "follow_up_min_days": 1, "follow_up_max_days": 1, "reason_codes": ["DPD_91_PLUS"],
              "explanation": "Daily follow-up at this stage."}),
        rule("FU_LATE", "61 to 90 days past due", 60, leaf("dpd", "between", [61, 90]),
             {"recommended_action": "AGENT_CALL", "follow_up_min_days": 1, "follow_up_max_days": 2, "reason_codes": ["DPD_61_90"],
              "explanation": "Follow up every one to two days."}),
        rule("FU_MID", "31 to 60 days past due", 50, leaf("dpd", "between", [31, 60]),
             {"recommended_action": "AGENT_CALL", "follow_up_min_days": 2, "follow_up_max_days": 3, "reason_codes": ["DPD_31_60"],
              "explanation": "Follow up every two to three days."}),
        rule("FU_EARLY", "1 to 30 days past due", 30, leaf("dpd", "between", [1, 30]),
             {"recommended_action": "SEND_REMINDER", "follow_up_min_days": 3, "follow_up_max_days": 5, "reason_codes": ["DPD_1_30"],
              "explanation": "Follow up in three to five days."}),
    ]),
]


# ------------------------------------------------------------------------------------------------------------------------------ run
def push(pid: str, code: str, maker: str, checker: str) -> None:
    status, report = call("POST", f"{POLICY}/api/v1/policies/{pid}/validate", maker)
    if status != 200 or (isinstance(report, dict) and report.get("valid") is False):
        sys.exit(f"{code}: validation failed: {json.dumps(report)[:600]}")
    for who, step, comment in ((maker, "submit", "Demo policy for review"), (checker, "approve", "Approved for the demo"),
                               (checker, "activate", "Activated for the demo")):
        status, body = call("POST", f"{POLICY}/api/v1/policies/{pid}/{step}", who, {"comment": comment})
        if status != 200:
            sys.exit(f"{code}: {step} failed: HTTP {status} {json.dumps(body)[:600]}")


def main() -> None:
    republish = "--republish" in sys.argv[1:]
    maker, checker = login("policyadmin001"), login("policyapprover001")

    status, existing = call("GET", f"{POLICY}/api/v1/strategies/definitions", maker)
    if status != 200:
        sys.exit(f"cannot read the strategy catalogue: HTTP {status} {existing}")
    have = {d["code"] for d in existing}
    for code, name, description in STRATEGIES:
        if code in have:
            continue
        status, body = call("POST", f"{POLICY}/api/v1/strategies/definitions", maker, {"code": code, "name": name, "description": description})
        print(f"  strategy {code}: {'created' if status == 201 else f'FAILED {status} {body}'}")

    status, listing = call("GET", f"{POLICY}/api/v1/policies?limit=200", maker)
    known = {p["policy_code"]: p for p in listing.get("items", [])} if status == 200 else {}
    for code, category, name, fallback, rules in POLICIES:
        if code in known:
            if not republish:
                print(f"{code}: already exists, skipped (use --republish to publish a new version)")
                continue
            status, created = call("POST", f"{POLICY}/api/v1/policies/{known[code]['id']}/versions", maker, {})
            if status != 201:
                sys.exit(f"{code}: new version failed: HTTP {status} {json.dumps(created)[:400]}")
            status, patched = call("PATCH", f"{POLICY}/api/v1/policies/{known[code]['id']}/draft", maker,
                                   {"expected_row_version": created["row_version"], "rules": rules, **({"fallback": fallback} if fallback else {})})
            if status != 200:
                sys.exit(f"{code}: updating the draft failed: HTTP {status} {json.dumps(patched)[:600]}")
            push(known[code]["id"], code, maker, checker)
            print(f"{code}: new version v{created.get('version_no')} approved and ACTIVE from {created.get('effective_from')}")
            continue
        payload = {"policy_code": code, "name": name, "category": category, "rules": rules, "description": "DEMO policy (not an approved bank policy)"}
        if fallback:
            payload["fallback"] = fallback
        status, created = call("POST", f"{POLICY}/api/v1/policies", maker, payload)
        if status != 201:
            sys.exit(f"{code}: create failed: HTTP {status} {created}")
        push(created.get("policy_id") or created["id"], code, maker, checker)
        print(f"{code}: created, approved and ACTIVE ({len(rules)} rules)")
    print("done")


if __name__ == "__main__":
    main()
