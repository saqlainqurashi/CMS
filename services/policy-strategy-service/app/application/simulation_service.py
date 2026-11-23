"""Policy simulation: evaluate a DRAFT / SUBMITTED / APPROVED / ACTIVE (any stored) version against SYNTHETIC cases, optionally
comparing two versions. Read-only with respect to operational data: it writes only its own report row (simulation_runs); it never creates
decisions, cases, communications, payments or escalations. Real case snapshots are intentionally not accepted in v1."""
from __future__ import annotations

import itertools
import uuid
from collections import Counter
from datetime import date
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.application import audit
from app.application.authz import Caller, require_permission
from app.application.common import AppContext
from app.application.policy_service import compiled_from_rows, get_policy, get_version, validate_version
from app.core.exceptions import NotFound, Unprocessable
from app.domain.engine import Resolution, resolve
from app.domain.enums import Perm, PolicyStatus
from app.domain.rules import normalise_facts
from app.infrastructure.models import Policy, PolicyVersion, SimulationRun
from app.schemas.evaluation import Facts, Token


class SimulationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    policy_id: uuid.UUID
    version_no: int | None = Field(None, ge=1, description="Defaults to the latest version")
    compare_version_no: int | None = Field(None, ge=1)
    compare_to_active: bool = False
    business_date: date | None = None
    source: str = Field("SYNTHETIC", pattern="^SYNTHETIC$", description="Only synthetic cases are accepted")
    cases: list[Facts] = Field(default_factory=list)
    grid: dict[Token, list[Any]] = Field(default_factory=dict, description="Cartesian product of fact values to generate cases")
    include_trace: bool = False


def _cases(app: AppContext, req: SimulationRequest) -> list[dict[str, Any]]:
    out = [normalise_facts(c.supplied()) for c in req.cases]
    if req.grid:
        keys = sorted(req.grid)
        size = 1
        for k in keys:
            size *= max(len(req.grid[k]), 1)
        if size + len(out) > app.settings.max_simulation_cases:
            raise Unprocessable(f"The grid would generate {size} cases; at most {app.settings.max_simulation_cases} are allowed", code="too_many_cases")
        for combo in itertools.product(*(req.grid[k] for k in keys)):
            try:
                out.append(normalise_facts(Facts.model_validate(dict(zip(keys, combo, strict=True))).supplied()))
            except Exception as exc:
                raise Unprocessable(f"Invalid grid value: {type(exc).__name__}", code="invalid_grid") from None
    if not out:
        raise Unprocessable("Provide at least one case or a grid", code="no_cases")
    if len(out) > app.settings.max_simulation_cases:
        raise Unprocessable(f"At most {app.settings.max_simulation_cases} cases are allowed", code="too_many_cases")
    return out


def _brief(res: Resolution) -> dict[str, Any]:
    o = res.outcome
    esc = o.get("escalation") or {}
    return {"status": res.status.value, "matched_rule": res.matched_rule, "strategy_code": o.get("strategy_code"),
            "recommended_action": o.get("recommended_action"), "recommended_priority": o.get("recommended_priority"),
            "eligible": o.get("eligible"), "escalation_required": bool(esc.get("required")) if esc else False,
            "reason_codes": res.reason_codes, "explanation": res.explanation, "missing_fields": res.missing_fields}


def _summary(results: list[dict[str, Any]]) -> dict[str, Any]:
    c = lambda key: dict(sorted(Counter(str(r[key]) for r in results if r[key] is not None).items()))  # noqa: E731
    return {"status_counts": c("status"), "strategy_distribution": c("strategy_code"), "priority_distribution": c("recommended_priority"),
            "action_distribution": c("recommended_action"), "matched_rule_breakdown": c("matched_rule"),
            "escalation_counts": {"recommended": sum(1 for r in results if r["escalation_required"]),
                                  "not_recommended": sum(1 for r in results if not r["escalation_required"])}}


def _run(version: PolicyVersion, cases: list[dict[str, Any]], bd: date, trace: bool) -> tuple[list[dict[str, Any]], list[Resolution]]:
    rules = compiled_from_rows(sorted(version.rules, key=lambda r: r.position))
    resolutions = [resolve(rules, c, bd, version.fallback) for c in cases]
    out = []
    for i, (c, res) in enumerate(zip(cases, resolutions, strict=True)):
        row = {"index": i, "input": {k: str(v) if not isinstance(v, (int, bool, str)) else v for k, v in c.items()}, **_brief(res)}
        if trace:
            row["trace"] = [e.as_dict() for e in res.evaluations if e.result != "INACTIVE"]
        out.append(row)
    return out, resolutions


def _explain_change(a: dict, b: dict) -> str:
    parts = []
    if a["matched_rule"] != b["matched_rule"]:
        parts.append(f"rule {a['matched_rule'] or 'none'} -> {b['matched_rule'] or 'none'}")
    for f in ("status", "strategy_code", "recommended_action", "recommended_priority", "escalation_required", "eligible"):
        if a[f] != b[f]:
            parts.append(f"{f}: {a[f]} -> {b[f]}")
    return "; ".join(parts) or "outcome details differ"


def simulate(db: Session, app: AppContext, caller: Caller, req: SimulationRequest) -> dict[str, Any]:
    require_permission(caller, Perm.SIMULATE, policy_id=req.policy_id)
    policy: Policy = get_policy(db, req.policy_id)
    base = get_version(db, req.policy_id, req.version_no)
    other: PolicyVersion | None = None
    if req.compare_version_no is not None:
        other = get_version(db, req.policy_id, req.compare_version_no)
    elif req.compare_to_active:
        try:
            other = get_version(db, req.policy_id, statuses=(PolicyStatus.ACTIVE,))
        except NotFound:
            raise Unprocessable("The policy has no active version to compare with", code="no_active_version") from None
    bd = req.business_date or app.clock.business_date()
    cases = _cases(app, req)
    results, _ = _run(base, cases, bd, req.include_trace)
    report: dict[str, Any] = {
        "policy_code": policy.policy_code, "category": policy.category, "version_no": base.version_no, "version_status": base.status,
        "business_date": bd.isoformat(), "case_count": len(cases), "source": "SYNTHETIC", "validation": validate_version(db, policy, base),
        "summary": _summary(results), "results": results}
    kind = "BATCH" if len(cases) > 1 else "SINGLE"
    if other is not None:
        kind = "COMPARE"
        results_b, _ = _run(other, cases, bd, False)
        changes = []
        for a, b in zip(results, results_b, strict=True):
            keys = ("status", "matched_rule", "strategy_code", "recommended_action", "recommended_priority", "escalation_required", "eligible")
            changed = [k for k in keys if a[k] != b[k]]
            if changed:
                changes.append({"index": a["index"], "input": a["input"], "before": {k: b[k] for k in keys}, "after": {k: a[k] for k in keys},
                                "changed_fields": changed, "explanation": _explain_change(b, a)})
        report["comparison"] = {"compared_version_no": other.version_no, "compared_version_status": other.status, "changed_count": len(changes),
                                "unchanged_count": len(cases) - len(changes), "summary_before": _summary(results_b), "summary_after": report["summary"],
                                "changes": changes[:200]}
    sim_id = uuid.uuid4()
    report["simulation_id"] = str(sim_id)
    report["kind"] = kind
    run = SimulationRun(id=sim_id, requested_by=caller.user_id, kind=kind, category=policy.category, version_id=base.id,
                        compare_version_id=other.id if other else None, business_date=bd, case_count=len(cases),
                        cases=[r["input"] for r in results][:200], report=report, request_id=caller.ctx.request_id)
    db.add(run)  # written once: simulation_runs is append-only
    db.flush()
    audit.record(db, caller.ctx, "policy.simulated", policy_id=req.policy_id, version_id=base.id,
                 details={"simulation_id": run.id, "cases": len(cases), "kind": kind})
    return report


def get_simulation(db: Session, caller: Caller, simulation_id: uuid.UUID) -> dict[str, Any]:
    require_permission(caller, Perm.SIMULATE)
    run = db.get(SimulationRun, simulation_id)
    if run is None:
        raise NotFound("Simulation not found")
    if run.requested_by != caller.user_id and not caller.access.has(Perm.VIEW_AUDIT):
        raise NotFound("Simulation not found")  # do not reveal other people's runs
    return run.report


def list_simulations(db: Session, caller: Caller, limit: int, offset: int) -> list[SimulationRun]:
    require_permission(caller, Perm.SIMULATE)
    q = select(SimulationRun).order_by(SimulationRun.created_at.desc()).limit(limit).offset(offset)
    if not caller.access.has(Perm.VIEW_AUDIT):
        q = q.where(SimulationRun.requested_by == caller.user_id)
    return list(db.scalars(q))
