"""Where Collections obtains policy decisions.

POLICY_SERVICE_MODE
  off       the local development-assumption policy (app.policy) decides, exactly as before. Nothing is called.
  advisory  the local policy still decides; the governed policy is consulted and its decision refs are recorded. If the Policy service is
            unavailable the recommendation is reported as UNAVAILABLE and the operation continues.
  enforced  the ACTIVE governed policy decides eligibility, priority, PTP and reopen/closure parameters. Anything other than a clear
            DECIDED answer FAILS CLOSED (503 policy_unavailable) -- there is no silent permissive default. A development-only switch
            (POLICY_LEGACY_FALLBACK, refused in production) allows the local policy instead; every use is logged and counted.

Collections keeps ownership of cases, PTP outcomes and closure; this module only asks "what do the governed rules say?" and records which
policy version / decision produced the answer (`policy_source`, `policy_decisions` on the case, and the audit trail).
"""
from __future__ import annotations

import logging
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.application.common import AppContext
from app.core.exceptions import Unprocessable
from app.domain.enums import PRIORITY_RANK, Priority, PtpStatus
from app.infrastructure.banking.base import AccountSnapshot
from app.infrastructure.models import CollectionCase, CollectionInteraction, PromiseToPay
from app.infrastructure.policy.client import PolicyDecision, PolicyUnavailable

log = logging.getLogger("collections.policy")
FALLBACK_USES: Counter[str] = Counter()  # observable: exposed via /health/policy and logged at WARNING on every use
FAILED_CONTACT = ("NO_ANSWER", "WRONG_NUMBER")
LOCAL, REMOTE, FALLBACK = "LOCAL", "POLICY_SERVICE", "LEGACY_FALLBACK"


class PolicyDecisionRequired(Unprocessable):
    """The governed policy answered, but not with a usable DECIDED outcome (e.g. manual review). Operations that need it do not proceed."""

    code = "policy_decision_required"


@dataclass
class Governed:
    """Provenance of a policy answer, to be preserved on the Collections operation."""

    source: str = LOCAL
    refs: list[dict[str, Any]] = field(default_factory=list)
    note: str | None = None

    def version_label(self, local_version: str) -> str:
        if self.source == REMOTE and self.refs:
            return ("PSS:" + ",".join(f"{r['policy_code']}:v{r['policy_version']}" for r in self.refs if r.get("policy_code")))[:200]
        return local_version


def mode(app: AppContext) -> str:
    return app.settings.policy_service_mode if app.policy_client is not None else "off"


# --------------------------------------------------------------------------------------------------------------- facts
def _s(v: Any) -> Any:
    return str(v) if isinstance(v, Decimal) else v


def snapshot_facts(snap: AccountSnapshot) -> dict[str, Any]:
    f = {"dpd": snap.dpd, "delinquency_bucket": snap.bucket, "overdue_amount": _s(snap.overdue_amount),
         "outstanding_balance": _s(snap.outstanding_balance), "product_category": snap.product_category, "product_code": snap.product_code,
         "account_status": snap.account_status, "is_collection_eligible": snap.is_collection_eligible}
    return {k: v for k, v in f.items() if v is not None}


def case_facts(db: Session, case: CollectionCase, snap: AccountSnapshot | None = None) -> dict[str, Any]:
    """Facts Collections itself owns about a case (contacts, promises). Nothing is inferred: absent knowledge stays absent."""
    f: dict[str, Any] = snapshot_facts(snap) if snap else {
        "dpd": case.dpd, "delinquency_bucket": case.bucket, "overdue_amount": _s(case.overdue_amount),
        "outstanding_balance": _s(case.outstanding_balance), "product_category": case.product_category, "product_code": case.product_code}
    attempts = db.scalar(select(func.count()).select_from(CollectionInteraction).where(CollectionInteraction.case_id == case.case_id)) or 0
    failed = db.scalar(select(func.count()).select_from(CollectionInteraction).where(
        CollectionInteraction.case_id == case.case_id, CollectionInteraction.outcome.in_(FAILED_CONTACT))) or 0
    last = db.scalar(select(CollectionInteraction.outcome).where(CollectionInteraction.case_id == case.case_id)
                     .order_by(CollectionInteraction.contacted_at.desc()).limit(1))
    ptps = list(db.execute(select(PromiseToPay.status, func.count()).where(PromiseToPay.case_id == case.case_id)
                           .group_by(PromiseToPay.status)).all())
    by = dict(ptps)
    latest = db.scalar(select(PromiseToPay.status).where(PromiseToPay.case_id == case.case_id).order_by(PromiseToPay.created_at.desc()).limit(1))
    f.update({"contact_attempts": attempts, "failed_contact_attempts": failed, "has_active_ptp": by.get(PtpStatus.ACTIVE.value, 0) > 0,
              "broken_ptp_count": by.get(PtpStatus.BROKEN.value, 0), "case_priority": case.priority, "region_id": case.region_id,
              "portfolio_id": case.portfolio_id})
    if last:
        f["last_contact_outcome"] = last
    if latest:
        f["latest_ptp_status"] = latest
    return {k: v for k, v in f.items() if v is not None}


# --------------------------------------------------------------------------------------------------------------- remote
def _fetch(app: AppContext, categories: list[str], facts: dict[str, Any], *, as_of: date, case_ref: str | None, account_ref: str | None,
           enforcement: str) -> dict[str, PolicyDecision]:
    assert app.policy_client is not None
    return app.policy_client.evaluate_bundle(categories, facts, as_of=as_of, case_ref=case_ref, account_ref=account_ref,
                                             evaluation_key=uuid.uuid4().hex, enforcement=enforcement)


def _unavailable(app: AppContext, what: str, exc: Exception) -> Governed:
    """enforced + failure: fail closed unless the development-only legacy fallback is explicitly on."""
    if app.settings.policy_legacy_fallback and app.settings.app_env != "production":
        FALLBACK_USES[what] += 1
        log.warning("POLICY LEGACY FALLBACK USED for %s (governed policy unavailable: %s) -- development only", what, exc)
        return Governed(FALLBACK, [], f"fallback:{what}")
    if isinstance(exc, PolicyUnavailable):
        raise exc
    raise PolicyUnavailable(f"The governed policy is unavailable for {what}") from exc


def _require(d: PolicyDecision, what: str) -> PolicyDecision:
    if not d.decided:
        raise PolicyDecisionRequired(f"The governed {what} policy gave no safe automatic decision ({d.status}); manual review is required",
                                     details={"category": d.category, "status": d.status, "decision_id": d.decision_id,
                                              "reason_codes": d.raw.get("reason_codes", [])})
    return d


# ----------------------------------------------------------------------------------------------------------- eligibility
def eligibility(app: AppContext, snap: AccountSnapshot, *, local: bool, case_ref: str | None = None) -> tuple[bool, Governed]:
    """`local` = the local verdict (upstream flags AND local thresholds). Returns (eligible, provenance)."""
    m = mode(app)
    if m == "off":
        return local, Governed()
    upstream_ok = snap.account_status == "ACTIVE" and snap.is_collection_eligible  # authoritative upstream facts always apply
    if m == "advisory":
        g = Governed()
        if upstream_ok:
            try:
                d = _fetch(app, ["ELIGIBILITY"], snapshot_facts(snap), as_of=app.clock.business_date(), case_ref=case_ref,
                           account_ref=str(snap.account_id), enforcement="ADVISORY")["ELIGIBILITY"]
                g = Governed(LOCAL, [d.ref], None if d.decided else f"policy:{d.status}")
            except PolicyUnavailable:
                g = Governed(LOCAL, [], "policy:UNAVAILABLE")
        return local, g
    if not upstream_ok:
        return False, Governed(REMOTE)
    try:
        d = _require(_fetch(app, ["ELIGIBILITY"], snapshot_facts(snap), as_of=app.clock.business_date(), case_ref=case_ref,
                            account_ref=str(snap.account_id), enforcement="MANDATORY")["ELIGIBILITY"], "eligibility")
    except PolicyUnavailable as exc:
        g = _unavailable(app, "eligibility", exc)
        return local, g
    return bool(d.raw.get("eligible")), Governed(REMOTE, [d.ref])


# --------------------------------------------------------------------------------------------------------------- priority
def priority(app: AppContext, snap: AccountSnapshot, *, db: Session | None = None, case: CollectionCase | None = None) -> tuple[Priority, Governed]:
    local = app.policy.priority(dpd=snap.dpd, overdue=snap.overdue_amount)
    m = mode(app)
    if m == "off":
        return local, Governed()
    facts = case_facts(db, case, snap) if db is not None and case is not None else snapshot_facts(snap)
    if not case:  # a brand-new case has, by definition, no contact or promise history: state that as fact rather than leave it unknown
        facts.update({"contact_attempts": 0, "failed_contact_attempts": 0, "broken_ptp_count": 0, "has_active_ptp": False})
    ref = str(case.case_id) if case else None
    try:
        d = _fetch(app, ["CASE_PRIORITY"], facts, as_of=app.clock.business_date(), case_ref=ref, account_ref=str(snap.account_id),
                   enforcement="MANDATORY" if m == "enforced" else "ADVISORY")["CASE_PRIORITY"]
    except PolicyUnavailable as exc:
        if m == "advisory":
            return local, Governed(LOCAL, [], "policy:UNAVAILABLE")
        return local, _unavailable(app, "priority", exc)
    if m == "advisory":
        return local, Governed(LOCAL, [d.ref], None if d.decided else f"policy:{d.status}")
    _require(d, "priority")
    return Priority(d.raw["recommended_priority"]), Governed(REMOTE, [d.ref])


def escalate_only(current: str, computed: Priority) -> Priority | None:
    """Automatic reassessment only ever RAISES priority (existing Collections rule); returns the new value or None."""
    return computed if PRIORITY_RANK[computed] > PRIORITY_RANK[Priority(current)] else None


# ------------------------------------------------------------------------------------------------------------- parameters
@dataclass(frozen=True)
class PtpParams:
    max_horizon_days: int
    grace_days: int
    tolerance_amount: Decimal
    tolerance_pct: Decimal
    creation_allowed: bool
    governed: Governed


def _local_ptp(app: AppContext, g: Governed | None = None) -> PtpParams:
    p = app.policy
    return PtpParams(p.ptp_max_horizon_days, p.ptp_grace_days, p.ptp_tolerance_amount, p.ptp_tolerance_pct, True, g or Governed())


def ptp_params(app: AppContext, db: Session, case: CollectionCase, *, creating: bool = False) -> PtpParams:
    m = mode(app)
    if m == "off":
        return _local_ptp(app)
    try:
        d = _fetch(app, ["PTP_RULES"], case_facts(db, case), as_of=app.clock.business_date(), case_ref=str(case.case_id),
                   account_ref=str(case.account_id), enforcement="MANDATORY" if m == "enforced" else "ADVISORY")["PTP_RULES"]
    except PolicyUnavailable as exc:
        if m == "advisory":
            return _local_ptp(app, Governed(LOCAL, [], "policy:UNAVAILABLE"))
        return _local_ptp(app, _unavailable(app, "ptp", exc))
    if m == "advisory":
        return _local_ptp(app, Governed(LOCAL, [d.ref]))
    prm = d.parameters
    allowed = prm.get("ptp_creation_allowed", True)
    if not d.decided and not (d.status == "MANUAL_REVIEW" and allowed is False):
        _require(d, "promise-to-pay")
    if creating and allowed is False:
        raise PolicyDecisionRequired("The governed policy does not permit a new promise on this case; supervisor review is required",
                                     code="ptp_creation_not_permitted", details={"decision_id": d.decision_id})
    missing = [k for k in ("ptp_max_horizon_days", "ptp_grace_days", "ptp_tolerance_amount") if k not in prm]
    if missing:
        raise PolicyDecisionRequired(f"The governed promise-to-pay policy does not define: {', '.join(missing)}",
                                     code="policy_parameters_missing", details={"decision_id": d.decision_id})
    return PtpParams(int(prm["ptp_max_horizon_days"]), int(prm["ptp_grace_days"]), Decimal(str(prm["ptp_tolerance_amount"])),
                     Decimal(str(prm.get("ptp_tolerance_pct", "0"))), allowed is not False, Governed(REMOTE, [d.ref]))


@dataclass(frozen=True)
class ClosureParams:
    reopen_window_days: int
    auto_close_on_cure: bool
    governed: Governed


def closure_params(app: AppContext, db: Session, case: CollectionCase, *, snap: AccountSnapshot | None = None,
                   closed_on: date | None = None) -> ClosureParams:
    local = ClosureParams(app.policy.reopen_window_days, app.policy.auto_close_on_cure, Governed())
    m = mode(app)
    if m == "off":
        return local
    facts = case_facts(db, case, snap)
    if closed_on is not None:
        facts["days_since_closure"] = max(0, (app.clock.business_date() - closed_on).days)
    try:
        d = _fetch(app, ["CLOSURE_REOPEN"], facts, as_of=app.clock.business_date(), case_ref=str(case.case_id),
                   account_ref=str(case.account_id), enforcement="MANDATORY" if m == "enforced" else "ADVISORY")["CLOSURE_REOPEN"]
    except PolicyUnavailable as exc:
        if m == "advisory":
            return ClosureParams(local.reopen_window_days, local.auto_close_on_cure, Governed(LOCAL, [], "policy:UNAVAILABLE"))
        g = _unavailable(app, "closure", exc)
        return ClosureParams(local.reopen_window_days, local.auto_close_on_cure, g)
    if m == "advisory":
        return ClosureParams(local.reopen_window_days, local.auto_close_on_cure, Governed(LOCAL, [d.ref]))
    _require(d, "closure/reopening")
    prm = d.parameters
    missing = [k for k in ("reopen_window_days", "auto_close_on_cure") if k not in prm]
    if missing:
        raise PolicyDecisionRequired(f"The governed closure policy does not define: {', '.join(missing)}", code="policy_parameters_missing",
                                     details={"decision_id": d.decision_id})
    return ClosureParams(int(prm["reopen_window_days"]), bool(prm["auto_close_on_cure"]), Governed(REMOTE, [d.ref]))


# --------------------------------------------------------------------------------------------------------- recommendation
def recommendation(app: AppContext, db: Session, case: CollectionCase) -> dict[str, Any]:
    """Advisory strategy/escalation/follow-up recommendation for display. Never blocks anything; failure is stated explicitly."""
    m = mode(app)
    if m == "off":
        return {"available": False, "mode": m, "reason": "POLICY_SERVICE_MODE is off"}
    try:
        got = _fetch(app, ["STRATEGY_SELECTION", "ESCALATION", "FOLLOW_UP"], case_facts(db, case), as_of=app.clock.business_date(),
                     case_ref=str(case.case_id), account_ref=str(case.account_id), enforcement="ADVISORY")
    except PolicyUnavailable:
        return {"available": False, "mode": m, "reason": "The policy service is unavailable; no recommendation can be shown"}
    keep = ("status", "decision_id", "policy_code", "policy_version", "strategy_code", "strategy_name", "recommended_action",
            "recommended_priority", "follow_up_window", "escalation", "allowed_actions", "restricted_actions", "reason_codes", "explanation",
            "missing_fields", "effective_business_date", "advisory")
    return {"available": True, "mode": m, "decisions": {c: {k: d.raw.get(k) for k in keep} for c, d in got.items()}}


def remember(case: CollectionCase, g: Governed) -> None:
    """Preserve the governing source and decision refs on the case (bounded history)."""
    case.policy_source = g.source
    if g.refs:
        case.policy_decisions = ([*(case.policy_decisions or []), *g.refs])[-20:]


def audit_details(g: Governed) -> dict[str, Any]:
    return {"policy_source": g.source, "policy_decisions": g.refs, **({"policy_note": g.note} if g.note else {})}
