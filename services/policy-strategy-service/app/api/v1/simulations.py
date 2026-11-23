from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_app_ctx, get_caller, pagination
from app.application import simulation_service as sim
from app.application.authz import Caller
from app.application.common import AppContext
from app.core.database import get_db
from app.schemas.common import ERROR_RESPONSES

router = APIRouter(prefix="/simulations", tags=["Simulations"], responses=ERROR_RESPONSES)


@router.post("", status_code=201, summary="Simulate a stored policy version against synthetic cases (optionally compare two versions)")
def run(data: sim.SimulationRequest, db: Session = Depends(get_db), caller: Caller = Depends(get_caller), app: AppContext = Depends(get_app_ctx)):
    return sim.simulate(db, app, caller, data)


@router.get("", summary="Your recent simulations")
def list_runs(page: tuple[int, int] = Depends(pagination), db: Session = Depends(get_db), caller: Caller = Depends(get_caller)):
    rows = sim.list_simulations(db, caller, page[0], page[1])
    return {"items": [{"id": r.id, "kind": r.kind, "category": r.category, "case_count": r.case_count, "business_date": r.business_date,
                       "created_at": r.created_at} for r in rows], "limit": page[0], "offset": page[1]}


@router.get("/{simulation_id}", summary="A stored simulation report")
def get(simulation_id: uuid.UUID, db: Session = Depends(get_db), caller: Caller = Depends(get_caller)):
    return sim.get_simulation(db, caller, simulation_id)
