from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_app_ctx, get_caller
from app.application import audit, evaluation_service, policy_service
from app.application.authz import Caller, require_permission
from app.application.common import AppContext
from app.core.database import get_db
from app.core.exceptions import Conflict, NotFound
from app.domain.enums import Perm
from app.infrastructure.models import StrategyDefinition
from app.schemas.common import ERROR_RESPONSES
from app.schemas.evaluation import DecisionOut, EvaluateRequest
from app.schemas.policies import StrategyDefinitionIn, StrategyDefinitionOut, StrategyDefinitionPatch

router = APIRouter(prefix="/strategies", tags=["Strategies"], responses=ERROR_RESPONSES)


@router.post("/evaluate", response_model=DecisionOut, summary="Evaluate facts against the ACTIVE policy (advisory decision)")
def evaluate(data: EvaluateRequest, db: Session = Depends(get_db), caller: Caller = Depends(get_caller), app: AppContext = Depends(get_app_ctx)):
    require_permission(caller, Perm.READ)
    return evaluation_service.evaluate(db, app, caller.ctx, category=data.category, facts=data.facts, business_date=data.business_date,
                                       case_ref=data.case_ref, account_ref=data.account_ref, evaluation_key=data.evaluation_key,
                                       enforcement="ADVISORY", include_trace=data.include_trace, caller_user_id=caller.user_id)


def _out(db: Session, row: StrategyDefinition) -> StrategyDefinitionOut:
    out = StrategyDefinitionOut.model_validate(row)
    out.used_by = policy_service.strategy_usage(db, row.code)
    return out


@router.get("/definitions", response_model=list[StrategyDefinitionOut], summary="Strategy catalogue rules may recommend")
def definitions(include_inactive: bool = Query(False, description="Include retired strategies (catalogue management)"),
                db: Session = Depends(get_db), caller: Caller = Depends(get_caller)):
    require_permission(caller, Perm.READ)
    q = select(StrategyDefinition).order_by(StrategyDefinition.code)
    if not include_inactive:
        q = q.where(StrategyDefinition.active.is_(True))
    return [_out(db, r) for r in db.scalars(q)]


@router.patch("/definitions/{code}", response_model=StrategyDefinitionOut, summary="Rename, describe or retire a strategy")
def patch_definition(code: str, data: StrategyDefinitionPatch, db: Session = Depends(get_db), caller: Caller = Depends(get_caller)):
    require_permission(caller, Perm.UPDATE_DRAFT)
    row = db.scalars(select(StrategyDefinition).where(StrategyDefinition.code == code).with_for_update()).first()
    if row is None:
        raise NotFound("Strategy not found")
    before = {"name": row.name, "description": row.description, "active": row.active}
    if data.active is False and row.active:
        used = policy_service.strategy_usage(db, code)
        if used:  # retiring it would leave draft / submitted / approved / active policies pointing at a missing strategy
            raise Conflict("This strategy is still used by live or in-flight policy versions", code="strategy_in_use", details={"policies": used})
    fields = data.model_fields_set
    if "name" in fields and data.name is not None:
        row.name = data.name
    if "description" in fields:
        row.description = data.description
    if "active" in fields and data.active is not None:
        row.active = data.active
    db.flush()
    audit.record(db, caller.ctx, "strategy.definition_updated", before=before,
                 after={"name": row.name, "description": row.description, "active": row.active}, details={"code": code})
    return _out(db, row)


@router.post("/definitions", response_model=StrategyDefinitionOut, status_code=201, summary="Add a strategy to the catalogue")
def add_definition(data: StrategyDefinitionIn, db: Session = Depends(get_db), caller: Caller = Depends(get_caller)):
    require_permission(caller, Perm.CREATE)
    row = StrategyDefinition(code=data.code, name=data.name, description=data.description, created_by=caller.user_id)
    try:
        with db.begin_nested():
            db.add(row)
            db.flush()
    except IntegrityError:
        raise Conflict("A strategy with this code already exists", code="strategy_exists") from None
    audit.record(db, caller.ctx, "strategy.definition_created", details={"code": data.code})
    return _out(db, row)
