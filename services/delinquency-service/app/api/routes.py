from datetime import date
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import exists, func, insert, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.api.deps import Caller, authorize, internal, user, visibility
from app.application.reconciliation import now
from app.core.exceptions import Forbidden, NotFound, Unprocessable
from app.infrastructure import models as m
from app.schemas.contracts import BatchRequest, Bucket, Evaluation, IngestRequest, ReplayRequest

router = APIRouter(prefix="/api/v1")
PUBLIC = "/delinquency"
INTERNAL = "/internal/delinquency"
User = Annotated[Caller, Depends(user)]


def money_json(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {key: money_json(item) for key, item in value.items()}
    if isinstance(value, list):
        return [money_json(item) for item in value]
    return value


def context(request):
    return m.state.c.source_context == request.app.state.settings.context


def page(db, stmt, limit, offset):
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    return dict(
        items=[money_json(dict(r)) for r in db.execute(stmt.limit(limit).offset(offset)).mappings()],
        total=total,
        limit=limit,
        offset=offset,
    )


def state_page(
    request,
    caller,
    *,
    limit,
    offset,
    bucket=None,
    product=None,
    branch=None,
    risk_band=None,
    eligible=None,
    delinquent=True,
    worsening=False,
    sort="dpd",
    direction="desc",
):
    where = [context(request), visibility(request, caller)]
    if delinquent:
        where.append(m.state.c.bucket != "CURRENT")
    for column, value in (
        (m.state.c.bucket, bucket),
        (m.state.c.product, product),
        (m.state.c.branch, branch),
        (m.state.c.risk_band, risk_band),
        (m.state.c.eligible, eligible),
    ):
        if value is not None:
            where.append(column == value)
    if worsening:
        where.append(
            exists(
                select(m.history.c.id).where(
                    m.history.c.account_id == m.state.c.account_id,
                    m.history.c.source_context == m.state.c.source_context,
                    m.history.c.applied_to_current,
                    m.history.c.version == m.state.c.version,
                    m.history.c.snapshot["dpd"].as_integer() > m.history.c.previous["dpd"].as_integer(),
                )
            )
        )
    column = {"dpd": m.state.c.dpd, "overdue_amount": m.state.c.overdue_amount, "effective_date": m.state.c.effective_date}[sort]
    stmt = (
        select(m.state.c.account_id, m.state.c.version, m.state.c.snapshot, m.state.c.updated_at)
        .where(*where)
        .order_by(column.desc() if direction == "desc" else column.asc(), m.state.c.account_id)
    )
    with request.app.state.factory() as db:
        return page(db, stmt, limit, offset)


@router.get(PUBLIC + "/accounts")
def accounts(
    request: Request,
    caller: User,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    bucket: Bucket | None = None,
    product: str | None = None,
    branch: str | None = None,
    risk_band: str | None = None,
    eligible: bool | None = None,
    delinquent: bool = True,
    worsening: bool = False,
    sort: Literal["dpd", "overdue_amount", "effective_date"] = "dpd",
    direction: Literal["asc", "desc"] = "desc",
):
    return state_page(
        request,
        caller,
        limit=limit,
        offset=offset,
        bucket=bucket,
        product=product,
        branch=branch,
        risk_band=risk_band,
        eligible=eligible,
        delinquent=delinquent,
        worsening=worsening,
        sort=sort,
        direction=direction,
    )


@router.get(PUBLIC + "/eligible-accounts")
def eligible_accounts(request: Request, caller: User, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    return state_page(request, caller, limit=limit, offset=offset, eligible=True)


def account_state(request, caller, account_id):
    if not any(p in caller.access.permissions for p in ("delinquency.read", "delinquency.read_portfolio")):
        raise Forbidden("Insufficient permissions")
    with request.app.state.factory() as db:
        row = db.execute(select(m.state).where(context(request), m.state.c.account_id == account_id)).mappings().first()
    if row is None:
        raise NotFound("Delinquency state not found")
    # Check whichever granted permission covers this resource. Any IAM failure denies the entire request.
    for permission in ("delinquency.read", "delinquency.read_portfolio"):
        if (
            permission in caller.access.permissions
            and request.app.state.iam.check(user_id=caller.access.user_id, permission=permission, resource=row["resource"]).allowed
        ):
            return row
    raise Forbidden("Resource access denied")


@router.get(PUBLIC + "/accounts/{account_id}")
def account(request: Request, caller: User, account_id: UUID):
    return money_json(dict(account_state(request, caller, account_id)))


@router.get(PUBLIC + "/accounts/{account_id}/history")
def history(
    request: Request,
    caller: User,
    account_id: UUID,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    from_date: date | None = None,
    to_date: date | None = None,
    transitions_only: bool = False,
):
    account_state(request, caller, account_id)
    stmt = select(m.history).where(
        m.history.c.source_context == request.app.state.settings.context, m.history.c.account_id == account_id
    )
    if transitions_only:
        stmt = stmt.where(m.history.c.event_type.in_(["ACCOUNT_DELINQUENT", "DELINQUENCY_BUCKET_CHANGED", "DELINQUENCY_CURED"]))
    if from_date:
        stmt = stmt.where(m.history.c.effective_date >= from_date)
    if to_date:
        stmt = stmt.where(m.history.c.effective_date <= to_date)
    with request.app.state.factory() as db:
        return page(
            db, stmt.order_by(m.history.c.effective_date.desc(), m.history.c.processed_at.desc(), m.history.c.id), limit, offset
        )


@router.get(PUBLIC + "/accounts/{account_id}/transitions")
def transitions(request: Request, caller: User, account_id: UUID, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    return history(request, caller, account_id, limit, offset, transitions_only=True)


def visible_history(request, caller):
    return [
        m.history.c.source_context == request.app.state.settings.context,
        exists(
            select(m.state.c.account_id).where(
                context(request), visibility(request, caller), m.state.c.account_id == m.history.c.account_id
            )
        ),
    ]


@router.get(PUBLIC + "/cures")
def cures(
    request: Request, caller: User, from_date: date, to_date: date, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)
):
    if from_date > to_date:
        raise Unprocessable("from_date must precede to_date")
    stmt = select(m.history).where(
        *visible_history(request, caller),
        m.history.c.event_type == "DELINQUENCY_CURED",
        m.history.c.effective_date.between(from_date, to_date),
    )
    with request.app.state.factory() as db:
        return page(db, stmt.order_by(m.history.c.effective_date.desc(), m.history.c.id), limit, offset)


@router.get(PUBLIC + "/buckets/summary")
def buckets(request: Request, caller: User):
    with request.app.state.factory() as db:
        return [
            money_json(dict(r))
            for r in db.execute(
                select(m.state.c.bucket, func.count().label("accounts"), func.sum(m.state.c.overdue_amount).label("overdue_amount"))
                .where(context(request), visibility(request, caller))
                .group_by(m.state.c.bucket)
                .order_by(m.state.c.bucket)
            ).mappings()
        ]


@router.get(PUBLIC + "/dashboard")
def dashboard(request: Request, caller: User, from_date: date, to_date: date):
    if from_date > to_date or (to_date - from_date).days > 366:
        raise Unprocessable("Dashboard range must be ordered and at most 366 days")
    visible = visibility(request, caller)
    wh = visible_history(request, caller)
    with request.app.state.factory() as db:
        totals = dict(
            db.execute(
                select(
                    func.count().label("total_accounts"),
                    func.count(func.distinct(m.state.c.snapshot["customer_id"].astext)).label("total_customers"),
                    func.count().filter(m.state.c.bucket != "CURRENT").label("delinquent_accounts"),
                    func.coalesce(func.sum(m.state.c.overdue_amount).filter(m.state.c.bucket != "CURRENT"), 0).label(
                        "overdue_exposure"
                    ),
                    func.count().filter(m.state.c.eligible).label("eligible_accounts"),
                    func.min(m.state.c.effective_date).label("oldest_state_date"),
                    func.max(m.state.c.effective_date).label("latest_state_date"),
                ).where(context(request), visible)
            )
            .mappings()
            .one()
        )
        products = [
            money_json(dict(r))
            for r in db.execute(
                select(m.state.c.product, func.count().label("accounts"), func.sum(m.state.c.overdue_amount).label("overdue_amount"))
                .where(context(request), visible, m.state.c.bucket != "CURRENT")
                .group_by(m.state.c.product)
            ).mappings()
        ]
        events = dict(
            db.execute(
                select(m.history.c.event_type, func.count())
                .where(*wh, m.history.c.effective_date.between(from_date, to_date))
                .group_by(m.history.c.event_type)
            ).all()
        )
        migrations = [
            money_json(dict(r))
            for r in db.execute(
                select(
                    m.history.c.previous["bucket"].astext.label("from_bucket"),
                    m.history.c.snapshot["bucket"].astext.label("to_bucket"),
                    func.count().label("count"),
                )
                .where(
                    *wh, m.history.c.event_type == "DELINQUENCY_BUCKET_CHANGED", m.history.c.effective_date.between(from_date, to_date)
                )
                .group_by(text("1"), text("2"))
            ).mappings()
        ]
        # One latest observation per account/day; corrections stay auditable without double-counting the exposure trend.
        daily = (
            select(
                m.history.c.account_id,
                m.history.c.effective_date,
                m.history.c.snapshot,
                func.row_number()
                .over(
                    partition_by=[m.history.c.account_id, m.history.c.effective_date],
                    order_by=[m.history.c.posting_cutoff.desc(), m.history.c.processed_at.desc()],
                )
                .label("rn"),
            )
            .where(*wh, m.history.c.effective_date.between(from_date, to_date))
            .subquery()
        )
        trends = [
            money_json(dict(r))
            for r in db.execute(
                select(
                    daily.c.effective_date,
                    func.count().label("observed_accounts"),
                    func.sum(daily.c.snapshot["overdue_amount"].astext.cast(m.state.c.overdue_amount.type)).label("overdue_amount"),
                )
                .where(daily.c.rn == 1)
                .group_by(daily.c.effective_date)
                .order_by(daily.c.effective_date)
            ).mappings()
        ]
    return money_json(
        {
            **totals,
            "source_context": request.app.state.settings.context,
            "buckets": buckets(request, caller),
            "products": products,
            "new_delinquent_accounts": events.get("ACCOUNT_DELINQUENT", 0),
            "cured_accounts": events.get("DELINQUENCY_CURED", 0),
            "bucket_migrations": migrations,
            "observed_exposure_trend": trends,
            "from_date": from_date,
            "to_date": to_date,
        }
    )


def audit_action(request, actor, action, account_id=None, details=None):
    with request.app.state.factory.begin() as db:
        db.execute(
            insert(m.audit).values(
                id=uuid4(),
                actor=actor,
                action=action,
                account_id=account_id,
                recorded_at=now(),
                correlation_id=request.state.request_id,
                details=details or {},
            )
        )


@router.post(INTERNAL + "/reconcile/batch")
def batch(request: Request, body: BatchRequest, actor=Depends(internal("reconcile"))):
    audit_action(request, actor, "reconcile.batch", details=body.model_dump(mode="json"))
    ids = request.app.state.banking.accounts(body, body.after, body.limit)
    results = []
    for account_id in ids:
        try:
            status = request.app.state.reconciler.reconcile(account_id, body, request.state.request_id)
        except Exception:
            status = "FAILED"  # run ledger contains sanitized error type; continue other accounts.
        results.append({"account_id": account_id, "status": status})
    return {"items": results, "next_after": ids[-1] if len(ids) == body.limit else None}


@router.post(INTERNAL + "/reconcile/{account_id}")
def reconcile(request: Request, account_id: UUID, body: Evaluation, actor=Depends(internal("reconcile"))):
    audit_action(request, actor, "reconcile.account", account_id, body.model_dump(mode="json"))
    return {"status": request.app.state.reconciler.reconcile(account_id, body, request.state.request_id)}


@router.post(INTERNAL + "/events/ingest")
def ingest(request: Request, body: IngestRequest, actor=Depends(internal("ingest"))):
    audit_action(request, actor, "events.ingest", details=body.model_dump(mode="json"))
    return request.app.state.reconciler.ingest(body, body.limit, request.state.request_id)


@router.post(INTERNAL + "/events/replay")
def replay(request: Request, body: ReplayRequest, actor=Depends(internal("replay"))):
    audit_action(request, actor, "events.replay", details=body.model_dump(mode="json"))
    return {
        "items": [
            {"event_id": eid, "status": request.app.state.reconciler.process(eid, body, request.state.request_id)}
            for eid in body.event_ids
        ]
    }


@router.get(INTERNAL + "/accounts/{account_id}")
def internal_account(request: Request, account_id: UUID, actor=Depends(internal("consume"))):
    """Current derived delinquency state for service-to-service readers (Collections). Delinquency stays the only owner of this state."""
    with request.app.state.factory() as db:
        row = db.execute(select(m.state).where(context(request), m.state.c.account_id == account_id)).mappings().first()
    if row is None:
        raise NotFound("Delinquency state not found")
    return money_json(dict(row))


@router.get(INTERNAL + "/processing-status")
def processing_status(
    request: Request, actor=Depends(internal("status")), limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)
):
    ctx = request.app.state.settings.context
    with request.app.state.factory() as db:
        statuses = dict(
            db.execute(
                select(m.processed.c.status, func.count()).where(m.processed.c.source_context == ctx).group_by(m.processed.c.status)
            ).all()
        )
        failed = page(
            db,
            select(m.processed)
            .where(m.processed.c.source_context == ctx, m.processed.c.status == "FAILED")
            .order_by(m.processed.c.processed_at.desc(), m.processed.c.event_id),
            limit,
            offset,
        )
        checkpoints = [
            money_json(dict(r)) for r in db.execute(select(m.checkpoint).where(m.checkpoint.c.source_context == ctx)).mappings()
        ]
        runs = page(
            db, select(m.runs).where(m.runs.c.source_context == ctx).order_by(m.runs.c.finished_at.desc(), m.runs.c.id), limit, offset
        )
        outbox_count = db.scalar(select(func.count()).select_from(m.outbox).where(m.outbox.c.source_context == ctx))
    return {"events": statuses, "failed_events": failed, "checkpoints": checkpoints, "runs": runs, "outbox_events": outbox_count}


@router.get(INTERNAL + "/outbox")
def outbox(request: Request, actor=Depends(internal("consume")), limit: int = Query(100, ge=1, le=1000)):
    # Ack-based delivery is safe even when sequence positions commit out of order across concurrent accounts.
    stmt = select(m.outbox).where(
        m.outbox.c.source_context == request.app.state.settings.context,
        ~exists(select(m.acks.c.event_id).where(m.acks.c.event_id == m.outbox.c.id, m.acks.c.consumer == actor)),
    )
    with request.app.state.factory() as db:
        return {"items": [money_json(dict(r)) for r in db.execute(stmt.order_by(m.outbox.c.position).limit(limit)).mappings()]}


@router.post(INTERNAL + "/outbox/{event_id}/ack", status_code=204)
def acknowledge(request: Request, event_id: UUID, actor=Depends(internal("consume"))):
    with request.app.state.factory.begin() as db:
        if not db.scalar(
            select(m.outbox.c.id).where(m.outbox.c.id == event_id, m.outbox.c.source_context == request.app.state.settings.context)
        ):
            raise NotFound("Outgoing event not found")
        db.execute(pg_insert(m.acks).values(event_id=event_id, consumer=actor, acknowledged_at=now()).on_conflict_do_nothing())


@router.get(INTERNAL + "/audit")
def audit_logs(request: Request, caller: User, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    authorize(request, caller, "delinquency.audit.read", {"portfolio_id": "ALL"})
    with request.app.state.factory() as db:
        return page(db, select(m.audit).order_by(m.audit.c.recorded_at.desc(), m.audit.c.id), limit, offset)
