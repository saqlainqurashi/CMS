"""INTERNAL service-to-service API. Never routed by the gateway. Callers must present an IAM-signed service token whose `sub` is listed
in INTERNAL_SERVICE_SUBJECTS (e.g. svc-collections-service)."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_app_ctx, get_internal_ctx
from app.application import evaluation_service
from app.application.common import AppContext, RequestCtx
from app.core.database import get_db
from app.domain.enums import PolicyCategory
from app.domain.rules import normalise_facts
from app.schemas.common import ERROR_RESPONSES
from app.schemas.evaluation import BundleOut, BundleRequest, DecisionOut, EvaluateRequest, Facts

router = APIRouter(prefix="/internal/v1", tags=["Internal"], responses=ERROR_RESPONSES)


@router.post("/evaluate", response_model=DecisionOut, summary="Evaluate one policy category (service callers)")
def evaluate(data: EvaluateRequest, db: Session = Depends(get_db), ctx: RequestCtx = Depends(get_internal_ctx),
             app: AppContext = Depends(get_app_ctx)):
    return evaluation_service.evaluate(db, app, ctx, category=data.category, facts=data.facts, business_date=data.business_date,
                                       case_ref=data.case_ref, account_ref=data.account_ref, evaluation_key=data.evaluation_key,
                                       enforcement=data.enforcement, include_trace=data.include_trace)


@router.post("/evaluate/bundle", response_model=BundleOut, summary="Evaluate several categories for one case in a single call")
def bundle(data: BundleRequest, db: Session = Depends(get_db), ctx: RequestCtx = Depends(get_internal_ctx),
           app: AppContext = Depends(get_app_ctx)):
    bd = data.business_date or app.clock.business_date()
    out: dict[str, DecisionOut] = {}
    for cat in dict.fromkeys(data.categories):
        key = f"{data.evaluation_key}:{cat.value}" if data.evaluation_key else None
        out[cat.value] = evaluation_service.evaluate(db, app, ctx, category=cat, facts=data.facts, business_date=bd, case_ref=data.case_ref,
                                                     account_ref=data.account_ref, evaluation_key=key, enforcement=data.enforcement)
    return BundleOut(business_date=bd, decisions=out)


@router.get("/policies/resolve", summary="Which active policy version applies (no decision is recorded)")
def resolve_policy(category: PolicyCategory, business_date: date | None = None, product_category: str | None = None,
                   region_id: str | None = None, branch_id: str | None = None, portfolio_id: str | None = None,
                   db: Session = Depends(get_db), ctx: RequestCtx = Depends(get_internal_ctx), app: AppContext = Depends(get_app_ctx)):
    facts = normalise_facts(Facts.model_validate({"product_category": product_category, "region_id": region_id, "branch_id": branch_id,
                                                  "portfolio_id": portfolio_id}).supplied())
    bd = business_date or app.clock.business_date()
    r = evaluation_service.resolve_active(db, category.value, facts, bd)
    if r.version is None or r.policy is None:
        return {"resolved": False, "status": r.status.value if r.status else None, "reason": r.text, "business_date": bd}
    return {"resolved": True, "policy_id": r.policy.id, "policy_code": r.policy.policy_code, "policy_version": r.version.version_no,
            "version_id": r.version.id, "content_hash": r.version.content_hash, "business_date": bd}
