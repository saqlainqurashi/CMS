import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, text

from app.core.exceptions import Conflict, NotFound, Unprocessable
from app.domain.rules import check_transition, digest, next_time, render
from app.infrastructure.models import Audit, History, Message, Outbox, Preference, Template, Version


def now():
    return datetime.now(UTC)


def audit(db, actor, action, resource, correlation, source="api", outcome="SUCCESS"):
    db.add(Audit(actor=str(actor), action=action, resource=str(resource), correlation_id=correlation, source=source, outcome=outcome))


def customer_lock(db, customer_ref):
    # Shared by create, preferences, inbound, and dispatch: serializes cross-case customer contact limits.
    key = int(digest(customer_ref)[:15], 16)
    db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": key})


def transition(db, message, status, reason=None, *, actor="svc-communication-service", source="worker"):
    previous = message.status
    if previous is not None:
        check_transition(previous, status)
    message.status, message.failure_code = status, reason
    db.flush()  # Persist the request before its FK-linked append-only history.
    db.add(History(message_id=message.id, from_status=previous, to_status=status, reason=reason))
    db.add(
        Outbox(
            message_id=message.id,
            payload={
                "schema_version": 1,
                "event_type": "COMMUNICATION_STATUS_CHANGED",
                "communication_id": str(message.id),
                "case_id": str(message.case_id),
                "status": status,
                "simulated": message.simulated,
                "correlation_id": message.correlation_id,
                "reason_code": reason,
            },
        )
    )
    audit(db, actor, f"message.{status.lower()}", message.id, message.correlation_id, source)


def load_template(db, template_id, version_number=None, lock=False):
    stmt = select(Template).where(Template.id == template_id)
    if lock:
        stmt = stmt.with_for_update()
    template = db.scalar(stmt)
    if template is None:
        raise NotFound("Template not found")
    version = db.scalar(select(Version).where(Version.template_id == template_id, Version.version == (version_number or template.current_version)))
    if version is None:
        raise NotFound("Template version not found")
    return template, version


def variables_for(settings, case, version, ptp_id=None):
    values = {
        "customer_display_name": "Customer",
        "account_masked": "****" + case["account"]["account_number"][-4:],
        "product_category": case["account"]["product_category"],
        "overdue_amount": case["financial"]["overdue_amount"],
        "days_past_due": str(case["financial"]["dpd"]),
        "payment_due_date": case.get("payment_due_date") or "",
        "help_reference": settings.help_reference,
    }
    if ptp_id:
        ptp = next((p for p in case.get("ptps", []) if p["ptp_id"] == str(ptp_id)), None)
        if not ptp:
            raise Unprocessable("Promise to Pay context not found")
        purpose = getattr(version, "_purpose", None)
        if purpose in {"PTP_CONFIRMATION", "PTP_REMINDER"} and ptp["status"] != "ACTIVE":
            raise Unprocessable("Promise to Pay is no longer active")
        if purpose == "PTP_BROKEN" and ptp["status"] != "BROKEN":
            raise Unprocessable("Promise to Pay is not broken")
        values.update(promise_date=ptp["promise_date"], promised_amount=ptp["promised_amount"])
    return {k: v for k, v in values.items() if k in version.allowed_variables}


def eligible_case(case, purpose):
    servicing = {"CASE_RESOLUTION", "PAYMENT_ACKNOWLEDGMENT", "CALLBACK_CONFIRMATION"}
    if purpose not in servicing and (
        case["status"] == "CLOSED"
        or case.get("cure_detected_at")
        or case["financial"]["dpd"] <= 0
        or Decimal(case["financial"]["overdue_amount"]) <= 0
    ):
        raise Unprocessable("Case is closed or cured; collection notice is not eligible")


def preference(db, customer_ref, channel):
    return db.scalar(select(Preference).where(Preference.customer_ref == customer_ref, Preference.channel == channel))


def eligibility(db, ctx, case, version, channel, at):
    eligible_case(case, db.get(Template, version.template_id).purpose)
    customer_ref = case["customer"]["customer_ref"]
    pref = preference(db, customer_ref, channel)
    if not pref or not pref.verified or not pref.consent or pref.suppressed or pref.restriction:
        return pref, "CONTACT_NOT_ELIGIBLE"
    # Limits across ALL cases and channels for this customer, evaluated in configured business time.
    local = at.astimezone(ZoneInfo(ctx.settings.business_timezone))
    start = local.replace(hour=0, minute=0, second=0, microsecond=0)
    submitted = list(
        db.scalars(
            select(Message).where(
                Message.customer_ref == customer_ref, Message.submitted_at >= start, Message.submitted_at < start + timedelta(days=1)
            )
        )
    )
    if len(submitted) >= ctx.settings.max_contacts_per_day:
        return pref, "DAILY_CONTACT_LIMIT"
    latest = db.scalar(select(func.max(Message.submitted_at)).where(Message.customer_ref == customer_ref))
    if latest and ctx.settings.min_contact_interval_seconds > 0 and (at - latest).total_seconds() < ctx.settings.min_contact_interval_seconds:
        return pref, "MINIMUM_CONTACT_INTERVAL"
    return pref, None


def prepare(db, ctx, user_id, body, correlation, *, preview=False, source="MANUAL"):
    case = ctx.collections.case(body.case_id)
    ctx.authorize(user_id, "communication.create", case)
    if body.scheduled_at:
        ctx.authorize(user_id, "communication.schedule", case)
    template, version = load_template(db, body.template_id, body.template_version)
    if version.status != "ACTIVE" or template.channel != body.channel:
        raise Unprocessable("Selected template version must be active and match the channel")
    trigger_purposes = {
        "CASE_OPENED": "OVERDUE_REMINDER",
        "FOLLOWUP_DUE": "PAYMENT_DUE_FOLLOWUP",
        "PTP_CREATED": "PTP_CONFIRMATION",
        "PTP_DUE_SOON": "PTP_REMINDER",
        "PTP_BROKEN": "PTP_BROKEN",
        "CASE_ESCALATED": "CASE_ESCALATION",
        "CASE_CLOSED": "CASE_RESOLUTION",
        "ACCOUNT_DELINQUENT": "OVERDUE_REMINDER",
        "DELINQUENCY_BUCKET_CHANGED": "DELINQUENCY_STATUS_UPDATE",
        "DELINQUENCY_CURED": "CASE_RESOLUTION",
    }
    if source != "MANUAL" and trigger_purposes.get(source) != template.purpose:
        raise Unprocessable("Trigger does not match the approved template purpose")
    version._purpose = template.purpose
    content = render(version, variables_for(ctx.settings, case, version, body.ptp_id))
    at = body.scheduled_at or now()
    if at < now() - timedelta(seconds=30):
        raise Unprocessable("Schedule must not be in the past")
    at = next_time(ctx.settings, at)
    customer_ref = case["customer"]["customer_ref"]
    customer_lock(db, "idempotency:" + body.idempotency_key)
    customer_lock(db, customer_ref)
    pref, reason = eligibility(db, ctx, case, version, body.channel, at)
    if preview:
        return {
            "content": content,
            "eligible": reason is None,
            "reason_code": reason,
            "scheduled_at": at,
            "policy_version": ctx.settings.policy_version,
            "simulated": True,
        }
    fingerprint = digest(body.model_dump(mode="json"))
    notification_key = digest([customer_ref, body.channel, template.purpose, body.notification_ref])
    # Authorization is deliberately checked before idempotency lookup (no cross-user data leakage).
    existing = db.scalar(select(Message).where((Message.idempotency_key == body.idempotency_key) | (Message.notification_key == notification_key)))
    if existing:
        existing_case = ctx.collections.case(existing.case_id)
        ctx.authorize(user_id, "communication.read", existing_case)
        if existing.idempotency_key == body.idempotency_key and existing.fingerprint != fingerprint:
            raise Conflict("Idempotency key already used with different request")
        return existing
    if reason:
        raise Unprocessable("Contact policy does not permit this request", code=reason.lower())
    message = Message(
        id=uuid.uuid4(),
        case_id=body.case_id,
        account_ref=case["account"]["account_id"],
        customer_ref=customer_ref,
        channel=body.channel,
        template_version_id=version.id,
        template_code=template.code,
        recipient_ref=pref.id,
        rendered_ciphertext=ctx.seal(content),
        source=source,
        requested_by=user_id,
        correlation_id=correlation,
        policy_version=ctx.settings.policy_version,
        idempotency_key=body.idempotency_key,
        fingerprint=fingerprint,
        notification_key=notification_key,
        context={"ptp_id": str(body.ptp_id) if body.ptp_id else None, "recipient_revision": pref.revision},
        scheduled_at=at,
        status=None,
        simulated=True,
    )
    db.add(message)
    transition(db, message, "SCHEDULED" if at > now() + timedelta(seconds=1) else "QUEUED", actor=user_id, source="api")
    db.flush()
    return message


def authorized_message(db, ctx, user_id, message_id, permission="communication.read", lock=False):
    stmt = select(Message).where(Message.id == message_id)
    if lock:
        stmt = stmt.with_for_update()
    message = db.scalar(stmt)
    if message is None:
        raise NotFound("Communication not found")
    ctx.authorize(user_id, permission, ctx.collections.case(message.case_id))
    return message


def retry(db, ctx, user_id, message):
    ctx.authorize(user_id, "communication.retry", ctx.collections.case(message.case_id))
    if message.status != "FAILED" or message.failure_code in {"PROVIDER_OUTCOME_UNCERTAIN", "WORKER_OUTCOME_UNCERTAIN"}:
        raise Conflict("Message cannot be retried; uncertain outcomes require provider reconciliation")
    if message.attempt_count >= ctx.settings.max_attempts:
        raise Conflict("Maximum attempts reached; message remains in dead-letter history")
    transition(db, message, "RETRY_SCHEDULED", actor=user_id, source="api")
    message.scheduled_at = next_time(ctx.settings, now())
    audit(db, user_id, "message.manual_retry", message.id, message.correlation_id)
    return message
