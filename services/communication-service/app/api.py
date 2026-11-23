import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func, select

from app.core.exceptions import AppError, Conflict, Forbidden, NotFound, Unauthenticated, Unprocessable
from app.core.security import InvalidToken
from app.domain.rules import PENDING, validate_address, validate_template
from app.infrastructure.models import Attempt, Audit, Event, History, Message, Outbox, OutboxAck, Preference, Template, Version
from app.schemas import CallReferenceInput, Compose, MessageOut, PreferenceInput, Replay, RevisionInput, TemplateInput, Trigger
from app.service import audit, authorized_message, customer_lock, load_template, now, prepare, retry, transition

router = APIRouter()
bearer = HTTPBearer(auto_error=False)


@dataclass
class Caller:
    user_id: uuid.UUID
    token: str
    permissions: dict


def context(request: Request):
    return request.app.state.ctx


def database(ctx=Depends(context)):
    with ctx.sessions.begin() as db:
        yield db


def caller(request: Request, creds: HTTPAuthorizationCredentials | None = Depends(bearer), ctx=Depends(context)):
    if not creds:
        raise Unauthenticated("Authentication required")
    try:
        ctx.tokens.verify(creds.credentials)
    except InvalidToken:
        raise Unauthenticated("Invalid or expired token") from None
    access = ctx.iam.my_access(creds.credentials)
    request.state.actor = str(access.user_id)
    return Caller(access.user_id, creds.credentials, access.permissions)


def service_subject(creds: HTTPAuthorizationCredentials | None = Depends(bearer), ctx=Depends(context)):
    if not creds:
        raise Unauthenticated("Service identity required")
    try:
        subject = ctx.tokens.verify(creds.credentials)["sub"]
    except InvalidToken:
        raise Unauthenticated("Invalid service token") from None
    if subject not in ctx.settings.event_service_subjects:
        raise Forbidden("Service identity is not approved for event operations")
    return subject


def permission(c, code):
    if code not in c.permissions:
        raise Forbidden("Insufficient permissions")


def row(value):
    return {column.name: getattr(value, column.name) for column in value.__table__.columns}


def template_out(db, template):
    return {
        **row(template),
        "versions": [row(v) for v in db.scalars(select(Version).where(Version.template_id == template.id).order_by(Version.version.desc()))],
    }


@router.get("/templates")
def templates(c=Depends(caller), db=Depends(database), limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0)):
    permission(c, "communication.template.read")
    return {
        "items": [template_out(db, t) for t in db.scalars(select(Template).order_by(Template.code).limit(limit).offset(offset))],
        "total": db.scalar(select(func.count()).select_from(Template)),
        "limit": limit,
        "offset": offset,
    }


@router.post("/templates", status_code=201)
def create_template(body: TemplateInput, request: Request, c=Depends(caller), db=Depends(database)):
    permission(c, "communication.template.manage")
    validate_template(body.subject, body.body, body.html_body, body.allowed_variables)
    if db.scalar(select(Template).where(Template.code == body.code)):
        raise Conflict("Template code already exists")
    t = Template(id=uuid.uuid4(), **body.model_dump(include={"code", "name", "channel", "purpose", "language"}))
    db.add(t)
    db.flush()
    db.add(
        Version(
            template_id=t.id, version=1, created_by=str(c.user_id), **body.model_dump(include={"subject", "body", "html_body", "allowed_variables"})
        )
    )
    audit(db, c.user_id, "template.create", t.id, request.state.request_id)
    db.flush()
    return template_out(db, t)


@router.get("/templates/{template_id}")
def get_template(template_id: uuid.UUID, c=Depends(caller), db=Depends(database)):
    permission(c, "communication.template.read")
    t, _ = load_template(db, template_id)
    return template_out(db, t)


@router.patch("/templates/{template_id}")
def revise_template(template_id: uuid.UUID, body: RevisionInput, request: Request, c=Depends(caller), db=Depends(database)):
    permission(c, "communication.template.manage")
    validate_template(body.subject, body.body, body.html_body, body.allowed_variables)
    t, old = load_template(db, template_id, lock=True)
    t.current_version += 1
    db.add(Version(template_id=t.id, version=t.current_version, created_by=str(c.user_id), **body.model_dump()))
    audit(db, c.user_id, "template.revise", t.id, request.state.request_id)
    db.flush()
    return template_out(db, t)


@router.post("/templates/{template_id}/{action}")
def template_action(
    template_id: uuid.UUID,
    action: str,
    request: Request,
    version_number: int | None = Query(None, ge=1),
    c=Depends(caller),
    db=Depends(database),
    ctx=Depends(context),
):
    rules = {
        "submit": ("DRAFT", "PENDING_APPROVAL", "manage"),
        "approve": ("PENDING_APPROVAL", "APPROVED", "approve"),
        "activate": ("APPROVED", "ACTIVE", "approve"),
        "deactivate": ("ACTIVE", "INACTIVE", "approve"),
    }
    if action not in rules:
        raise NotFound("Template action not found")
    before, after, perm = rules[action]
    permission(c, f"communication.template.{perm}")
    t, v = load_template(db, template_id, version_number, lock=True)
    if v.status != before:
        raise Conflict("Invalid template transition")
    if action in {"approve", "activate"} and ctx.settings.maker_checker and v.created_by == str(c.user_id):
        raise Forbidden("Maker cannot approve or activate their own template")
    if action == "approve":
        v.approved_by, v.approved_at = str(c.user_id), now()
    if action == "activate":
        for active in db.scalars(select(Version).where(Version.template_id == t.id, Version.status == "ACTIVE")):
            active.status = "INACTIVE"
    v.status = after
    audit(db, c.user_id, f"template.{action}", v.id, request.state.request_id)
    db.flush()
    return template_out(db, t)


@router.post("/templates/preview")
def preview(body: Compose, request: Request, c=Depends(caller), db=Depends(database), ctx=Depends(context)):
    return prepare(db, ctx, c.user_id, body, request.state.request_id, preview=True)


@router.post("/communications", response_model=MessageOut, status_code=201)
def create_message(body: Compose, request: Request, c=Depends(caller), db=Depends(database), ctx=Depends(context)):
    return prepare(db, ctx, c.user_id, body, request.state.request_id)


def visible_messages(db, ctx, c, case_id=None, customer_ref=None, channel=None, status=None, start=None, end=None):
    permission(c, "communication.read")
    query = select(Message).order_by(Message.created_at.desc(), Message.id)
    for column, value in ((Message.case_id, case_id), (Message.customer_ref, customer_ref), (Message.channel, channel), (Message.status, status)):
        if value is not None:
            query = query.where(column == value)
    if start:
        query = query.where(Message.created_at >= start)
    if end:
        query = query.where(Message.created_at <= end)
    # Current authoritative scope checked for each distinct case. No stale copied ownership or browser attributes.
    # This favors correctness for MVP; batch scope contracts can optimize larger deployments.
    allowed, result = {}, []
    for m in db.scalars(query):
        if m.case_id not in allowed:
            try:
                ctx.authorize(c.user_id, "communication.read", ctx.collections.case(m.case_id))
                allowed[m.case_id] = True
            except Forbidden:
                allowed[m.case_id] = False
        if allowed[m.case_id]:
            result.append(m)
    return result


@router.get("/communications")
def messages(
    case_id: uuid.UUID | None = None,
    customer_ref: str | None = Query(None, max_length=100),
    channel: str | None = None,
    status: str | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
    c=Depends(caller),
    db=Depends(database),
    ctx=Depends(context),
):
    rows = visible_messages(db, ctx, c, case_id, customer_ref, channel, status, start, end)
    return {"items": [MessageOut.model_validate(m) for m in rows[offset : offset + limit]], "total": len(rows), "limit": limit, "offset": offset}


@router.get("/cases/{case_id}/communications")
def case_messages(
    case_id: uuid.UUID,
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
    c=Depends(caller),
    db=Depends(database),
    ctx=Depends(context),
):
    ctx.authorize(c.user_id, "communication.read", ctx.collections.case(case_id))
    return messages(
        case_id=case_id, customer_ref=None, channel=None, status=None, start=None, end=None, limit=limit, offset=offset, c=c, db=db, ctx=ctx
    )


@router.get("/communications/dashboard")
def dashboard(c=Depends(caller), db=Depends(database), ctx=Depends(context)):
    permission(c, "communication.report.read")
    rows = visible_messages(db, ctx, c)
    report_scope, permitted = {}, []
    for m in rows:
        if m.case_id not in report_scope:
            try:
                ctx.authorize(c.user_id, "communication.report.read", ctx.collections.case(m.case_id))
                report_scope[m.case_id] = True
            except Forbidden:
                report_scope[m.case_id] = False
        if report_scope[m.case_id]:
            permitted.append(m)
    rows = permitted
    by_status, by_channel, usage = {}, {}, {}
    for m in rows:
        by_status[m.status] = by_status.get(m.status, 0) + 1
        metrics = by_channel.setdefault(m.channel, {"requested": 0, "submitted": 0, "delivered": 0})
        metrics["requested"] += 1
        metrics["submitted"] += int(m.submitted_at is not None)
        metrics["delivered"] += int(m.delivered_at is not None)
        usage[m.template_code] = usage.get(m.template_code, 0) + 1
    return {
        "requested": len(rows),
        "submitted": sum(m.submitted_at is not None for m in rows),
        "confirmed_deliveries": sum(m.delivered_at is not None for m in rows),
        "by_status": by_status,
        "by_channel": by_channel,
        "template_usage": usage,
        "retry_count": sum(max(0, m.attempt_count - 1) for m in rows),
        "simulated": True,
        "provider_mode": ctx.settings.provider_mode,
    }


@router.get("/communications/failures")
def failures(limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0), c=Depends(caller), db=Depends(database), ctx=Depends(context)):
    return messages(
        case_id=None, customer_ref=None, channel=None, status="FAILED", start=None, end=None, limit=limit, offset=offset, c=c, db=db, ctx=ctx
    )


@router.get("/communications/scheduled")
def scheduled(limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0), c=Depends(caller), db=Depends(database), ctx=Depends(context)):
    rows = [m for m in visible_messages(db, ctx, c) if m.status in PENDING]
    return {"items": [MessageOut.model_validate(m) for m in rows[offset : offset + limit]], "total": len(rows), "limit": limit, "offset": offset}


@router.get("/communications/{message_id}", response_model=MessageOut)
def message(message_id: uuid.UUID, c=Depends(caller), db=Depends(database), ctx=Depends(context)):
    return authorized_message(db, ctx, c.user_id, message_id)


@router.get("/communications/{message_id}/{part}")
def message_history(
    message_id: uuid.UUID,
    part: str,
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
    c=Depends(caller),
    db=Depends(database),
    ctx=Depends(context),
):
    m = authorized_message(db, ctx, c.user_id, message_id)
    model = {"history": History, "attempts": Attempt, "audit": Audit}.get(part)
    if model is None:
        raise NotFound("History resource not found")
    if model is Audit:
        ctx.authorize(c.user_id, "communication.audit.read", ctx.collections.case(m.case_id))
    predicate = Audit.resource == str(m.id) if model is Audit else model.message_id == m.id
    return {
        "items": [row(v) for v in db.scalars(select(model).where(predicate).limit(limit).offset(offset))],
        "total": db.scalar(select(func.count()).select_from(model).where(predicate)),
        "limit": limit,
        "offset": offset,
    }


@router.post("/communications/{message_id}/{action}", response_model=MessageOut)
def message_action(message_id: uuid.UUID, action: str, request: Request, c=Depends(caller), db=Depends(database), ctx=Depends(context)):
    if action not in {"cancel", "retry"}:
        raise NotFound("Action not found")
    m = authorized_message(db, ctx, c.user_id, message_id, f"communication.{action}", lock=True)
    if action == "cancel":
        if m.status not in PENDING:
            raise Conflict("Only pending messages can be cancelled")
        transition(db, m, "CANCELLED", actor=c.user_id, source="api")
    else:
        retry(db, ctx, c.user_id, m)
    audit(db, c.user_id, f"message.{action}", m.id, request.state.request_id)
    return m


@router.get("/preferences/{customer_ref}")
def preferences(customer_ref: str, case_id: uuid.UUID, c=Depends(caller), db=Depends(database), ctx=Depends(context)):
    case = ctx.collections.case(case_id)
    ctx.authorize(c.user_id, "communication.read", case)
    if case["customer"]["customer_ref"] != customer_ref:
        raise Forbidden("Customer does not match case")
    return {
        "items": [
            {k: v for k, v in row(p).items() if k != "address_ciphertext"}
            for p in db.scalars(select(Preference).where(Preference.customer_ref == customer_ref))
        ]
    }


@router.patch("/preferences/{customer_ref}")
def update_preferences(customer_ref: str, body: PreferenceInput, request: Request, c=Depends(caller), db=Depends(database), ctx=Depends(context)):
    case = ctx.collections.case(body.case_id)
    ctx.authorize(c.user_id, "communication.preferences.manage", case)
    if case["customer"]["customer_ref"] != customer_ref:
        raise Forbidden("Customer does not match case")
    address = validate_address(body.channel, body.address)
    customer_lock(db, customer_ref)
    pref = db.scalar(select(Preference).where(Preference.customer_ref == customer_ref, Preference.channel == body.channel))
    if pref is None:
        pref = Preference(id=uuid.uuid4(), customer_ref=customer_ref, channel=body.channel)
        db.add(pref)
    pref.revision = (pref.revision or 0) + 1
    pref.address_ciphertext = ctx.seal(address)
    for key in ("consent", "verified", "suppressed", "restriction", "source"):
        setattr(pref, key, getattr(body, key))
    pref.updated_by, pref.updated_at = str(c.user_id), now()
    audit(db, c.user_id, "preference.update", pref.id, request.state.request_id)
    db.flush()
    return {k: v for k, v in row(pref).items() if k != "address_ciphertext"}


@router.post("/internal/events/ingest")
def ingest(body: Trigger, request: Request, source=Depends(service_subject), db=Depends(database), ctx=Depends(context)):
    customer_lock(db, f"{source}:{body.event_id}")
    old = db.scalar(select(Event).where(Event.source == source, Event.event_id == body.event_id))
    if old:
        return {"event_id": old.event_id, "outcome": old.outcome, "message_id": old.message_id}
    if body.occurred_at > now() + timedelta(minutes=5) or body.occurred_at < now() - timedelta(days=1):
        raise Unprocessable("Stale or future trigger requires governed replay")
    # Service identity alone cannot grant a business permission: an approving user's current IAM scope is required.
    message_id, outcome, reason = None, "QUEUED", None
    try:
        with db.begin_nested():
            m = prepare(db, ctx, body.approved_by_user_id, body.request, request.state.request_id, source=body.event_type)
            message_id = m.id
    except AppError as exc:
        outcome, reason = "FAILED", exc.code
    e = Event(source=source, event_id=body.event_id, payload=body.model_dump(mode="json"), outcome=outcome, message_id=message_id)
    db.add(e)
    audit(db, source, "event.ingest", body.event_id, request.state.request_id, "event", outcome)
    return {"event_id": body.event_id, "outcome": outcome, "message_id": message_id, "reason_code": reason}


@router.post("/internal/events/replay")
def replay_event(body: Replay, request: Request, source=Depends(service_subject), db=Depends(database), ctx=Depends(context)):
    if source != body.source:
        raise Forbidden("Cannot replay another service source")
    event = db.scalar(select(Event).where(Event.source == source, Event.event_id == body.event_id).with_for_update())
    if not event:
        raise NotFound("Event not found")
    audit(db, source, "event.replay", event.id, request.state.request_id, "event")
    # Failed events remain durable. Replays revalidate current eligibility and preserve the intended notification key.
    reason = None
    if event.outcome == "FAILED":
        original = Trigger.model_validate(event.payload)
        try:
            with db.begin_nested():
                m = prepare(db, ctx, original.approved_by_user_id, original.request, request.state.request_id, source=original.event_type)
                event.message_id, event.outcome = m.id, "QUEUED"
        except AppError as exc:
            reason = exc.code
    return {"event_id": event.event_id, "outcome": event.outcome, "message_id": event.message_id, "reason_code": reason}


@router.get("/internal/outbox")
def outbox(source=Depends(service_subject), db=Depends(database), limit: int = Query(100, ge=1, le=500)):
    from sqlalchemy import exists

    q = (
        select(Outbox)
        .where(~exists(select(OutboxAck.event_id).where(OutboxAck.event_id == Outbox.id, OutboxAck.consumer == source)))
        .order_by(Outbox.occurred_at, Outbox.id)
        .limit(limit)
    )
    return {"items": [row(o) for o in db.scalars(q)], "schema_version": 1}


@router.post("/internal/outbox/{event_id}/ack", status_code=204)
def acknowledge(event_id: uuid.UUID, source=Depends(service_subject), db=Depends(database)):
    from sqlalchemy.dialects.postgresql import insert

    if not db.get(Outbox, event_id):
        raise NotFound("Outbox event not found")
    db.execute(insert(OutboxAck).values(event_id=event_id, consumer=source).on_conflict_do_nothing())


@router.get("/cases/{case_id}/call-references")
def call_references(case_id: uuid.UUID, c=Depends(caller), db=Depends(database), ctx=Depends(context)):
    from app.infrastructure.models import CallReference

    ctx.authorize(c.user_id, "communication.read", ctx.collections.case(case_id))
    return {"items": [row(ref) for ref in db.scalars(select(CallReference).where(CallReference.case_id == case_id).limit(100))]}


@router.post("/cases/{case_id}/call-references", status_code=201)
def reference_call(case_id: uuid.UUID, body: CallReferenceInput, request: Request, c=Depends(caller), db=Depends(database), ctx=Depends(context)):
    from app.infrastructure.models import CallReference

    case = ctx.collections.case(case_id)
    ctx.authorize(c.user_id, "communication.create", case)
    interaction = next((i for i in case.get("call_interactions", []) if i["interaction_id"] == str(body.interaction_id)), None)
    if not interaction:
        raise Unprocessable("Existing Collections call interaction required")
    customer_lock(db, "call-reference:" + str(body.interaction_id))
    old = db.scalar(select(CallReference).where(CallReference.interaction_id == body.interaction_id))
    if old:
        return row(old)
    ref = CallReference(case_id=case_id, interaction_id=body.interaction_id, direction=interaction["channel"], recorded_by=str(c.user_id))
    db.add(ref)
    db.flush()
    audit(db, c.user_id, "call.reference", ref.id, request.state.request_id)
    return row(ref)


@router.get("/internal/queue-health")
def queue_health(source=Depends(service_subject), db=Depends(database)):
    counts = dict(db.execute(select(Message.status, func.count()).group_by(Message.status)).all())
    oldest = db.scalar(select(func.min(Message.scheduled_at)).where(Message.status.in_(PENDING)))
    latency = db.scalar(select(func.avg(Attempt.latency_ms)))
    return {
        "by_status": counts,
        "oldest_pending_at": oldest,
        "provider_latency_ms_mean": latency,
        "dead_letter_count": counts.get("FAILED", 0),
        "simulated": True,
    }
