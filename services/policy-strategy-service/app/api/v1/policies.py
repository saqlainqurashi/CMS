from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.api.deps import get_app_ctx, get_caller, pagination
from app.application import policy_service as svc
from app.application.authz import Caller
from app.application.common import AppContext
from app.core.database import get_db
from app.domain.enums import PolicyCategory, PolicyStatus
from app.schemas.common import ERROR_RESPONSES, Page
from app.schemas.policies import (
    AuditOut,
    Comment,
    DraftUpdate,
    HistoryOut,
    PolicyCreate,
    PolicyOut,
    ReviewComment,
    ValidationReport,
    VersionCreate,
    VersionOut,
    VersionSummary,
)

router = APIRouter(prefix="/policies", tags=["Policies"], responses=ERROR_RESPONSES)


def _policy_out(p, v, count, active_no) -> PolicyOut:
    return PolicyOut(id=p.id, policy_code=p.policy_code, category=p.category, name=v.name, description=v.description, created_by=p.created_by,
                     created_at=p.created_at, latest_version=VersionSummary.model_validate(v), active_version_no=active_no, version_count=count)


@router.get("", response_model=Page[PolicyOut], summary="List policies (latest version of each)")
def list_policies(q: str | None = Query(None, max_length=60), category: PolicyCategory | None = None, status: PolicyStatus | None = None,
                  page: tuple[int, int] = Depends(pagination), db: Session = Depends(get_db), caller: Caller = Depends(get_caller)):
    rows, total = svc.list_policies(db, caller, q=q, category=category.value if category else None, status=status.value if status else None,
                                    limit=page[0], offset=page[1])
    return Page(items=[_policy_out(*r) for r in rows], total=total, limit=page[0], offset=page[1])


@router.get("/summary", summary="Dashboard counters")
def summary(db: Session = Depends(get_db), caller: Caller = Depends(get_caller)):
    return svc.policy_summary(db, caller)


@router.get("/history", summary="Lifecycle events across all policies")
def global_history(event: str | None = Query(None, pattern="^[A-Z_]{3,20}$"), page: tuple[int, int] = Depends(pagination),
                   db: Session = Depends(get_db), caller: Caller = Depends(get_caller)):
    rows, total = svc.global_history(db, caller, event, page[0], page[1])
    items = [{**HistoryOut.model_validate(h).model_dump(mode="json"), "policy_code": code} for h, code in rows]
    return {"items": items, "total": total, "limit": page[0], "offset": page[1]}


@router.post("", response_model=VersionOut, status_code=201, summary="Create a policy with its first DRAFT version")
def create(data: PolicyCreate, db: Session = Depends(get_db), caller: Caller = Depends(get_caller), app: AppContext = Depends(get_app_ctx)):
    _, v = svc.create_policy(db, app, caller, data)
    return v


@router.get("/{policy_id}", response_model=PolicyOut, summary="Policy with its latest version summary")
def get(policy_id: uuid.UUID, db: Session = Depends(get_db), caller: Caller = Depends(get_caller)):
    svc.require_permission(caller, "policy.read")
    p = svc.get_policy(db, policy_id)
    vs = svc.list_versions(db, caller, policy_id)
    active = max((x.version_no for x in vs if x.status == "ACTIVE"), default=None)
    return _policy_out(p, vs[0], len(vs), active)


@router.get("/{policy_id}/versions", response_model=list[VersionSummary], summary="Version history (newest first)")
def versions(policy_id: uuid.UUID, db: Session = Depends(get_db), caller: Caller = Depends(get_caller)):
    return svc.list_versions(db, caller, policy_id)


@router.get("/{policy_id}/versions/{version_no}", response_model=VersionOut, summary="One version with its rules")
def version(policy_id: uuid.UUID, version_no: int, db: Session = Depends(get_db), caller: Caller = Depends(get_caller)):
    svc.require_permission(caller, "policy.read")
    return svc.get_version(db, policy_id, version_no)


@router.post("/{policy_id}/versions", response_model=VersionOut, status_code=201, summary="Create a new DRAFT version from an existing one")
def new_version(policy_id: uuid.UUID, data: VersionCreate, db: Session = Depends(get_db), caller: Caller = Depends(get_caller),
                app: AppContext = Depends(get_app_ctx)):
    return svc.create_version(db, app, caller, policy_id, data.from_version_no, data.effective_from)


@router.patch("/{policy_id}/draft", response_model=VersionOut, summary="Edit the DRAFT version (optimistic concurrency)")
def patch_draft(policy_id: uuid.UUID, data: DraftUpdate, db: Session = Depends(get_db), caller: Caller = Depends(get_caller),
                app: AppContext = Depends(get_app_ctx)):
    return svc.update_draft(db, app, caller, policy_id, data)


@router.delete("/{policy_id}/draft", status_code=204, summary="Delete the DRAFT version")
def delete_draft(policy_id: uuid.UUID, db: Session = Depends(get_db), caller: Caller = Depends(get_caller),
                 app: AppContext = Depends(get_app_ctx)):
    svc.delete_draft(db, app, caller, policy_id)
    return Response(status_code=204)


@router.post("/{policy_id}/validate", response_model=ValidationReport, summary="Validate rules, strategy codes and rule conflicts")
def validate(policy_id: uuid.UUID, version_no: int | None = Query(None, ge=1), db: Session = Depends(get_db), caller: Caller = Depends(get_caller)):
    return svc.validate_draft(db, caller, policy_id, version_no)


@router.post("/{policy_id}/submit", response_model=VersionOut, summary="Submit the DRAFT for approval (maker)")
def submit(policy_id: uuid.UUID, data: Comment, db: Session = Depends(get_db), caller: Caller = Depends(get_caller),
           app: AppContext = Depends(get_app_ctx)):
    return svc.submit(db, app, caller, policy_id, data.comment)


@router.post("/{policy_id}/approve", response_model=VersionOut, summary="Approve the submitted version (checker; never the maker)")
def approve(policy_id: uuid.UUID, data: Comment, db: Session = Depends(get_db), caller: Caller = Depends(get_caller),
            app: AppContext = Depends(get_app_ctx)):
    return svc.approve(db, app, caller, policy_id, data.comment)


@router.post("/{policy_id}/reject", response_model=VersionOut, summary="Reject the submitted version (comment required)")
def reject(policy_id: uuid.UUID, data: ReviewComment, db: Session = Depends(get_db), caller: Caller = Depends(get_caller),
           app: AppContext = Depends(get_app_ctx)):
    return svc.reject(db, app, caller, policy_id, data.comment)


@router.post("/{policy_id}/activate", response_model=VersionOut,
             summary="Activate the approved version (or roll back to a previously approved version_no)")
def activate(policy_id: uuid.UUID, data: Comment, version_no: int | None = Query(None, ge=1), db: Session = Depends(get_db),
             caller: Caller = Depends(get_caller), app: AppContext = Depends(get_app_ctx)):
    return svc.activate(db, app, caller, policy_id, version_no, data.comment)


@router.get("/{policy_id}/history", response_model=Page[HistoryOut], summary="Approval / activation ledger for the policy")
def history(policy_id: uuid.UUID, page: tuple[int, int] = Depends(pagination), db: Session = Depends(get_db), caller: Caller = Depends(get_caller)):
    rows, total = svc.history(db, caller, policy_id, page[0], page[1])
    return Page(items=rows, total=total, limit=page[0], offset=page[1])


@router.get("/{policy_id}/audit", response_model=Page[AuditOut], summary="Audit trail for the policy")
def audit_trail(policy_id: uuid.UUID, page: tuple[int, int] = Depends(pagination), db: Session = Depends(get_db),
                caller: Caller = Depends(get_caller)):
    rows, total = svc.audit_trail(db, caller, policy_id, page[0], page[1])
    return Page(items=rows, total=total, limit=page[0], offset=page[1])
