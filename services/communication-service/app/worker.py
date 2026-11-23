"""Durable queue with committed leases. Never blindly resend a crashed/uncertain attempt."""

import random
import time
from datetime import timedelta
from functools import partial

from sqlalchemy import select

from app.core.exceptions import AppError, Unprocessable
from app.domain.rules import PENDING, next_time, permitted_time, render, validate_address
from app.infrastructure.models import Attempt, Message, Template, Version
from app.infrastructure.providers import provider_for
from app.service import customer_lock, eligibility, now, transition, variables_for


def claim(ctx):
    update_status = partial(transition, actor=ctx.settings.service_subject)
    with ctx.sessions.begin() as db:
        # Expired in-flight leases are uncertain, not proven failed sends. Do not resend.
        expired = db.scalars(
            select(Message).where(Message.status == "DISPATCHING", Message.lease_until < now()).with_for_update(skip_locked=True).limit(100)
        ).all()
        for message in expired:
            update_status(db, message, "FAILED", "WORKER_OUTCOME_UNCERTAIN")
        message = db.scalar(
            select(Message)
            .where(Message.status.in_(PENDING), Message.scheduled_at <= now())
            .order_by(Message.scheduled_at, Message.id)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if message is None:
            return None
        update_status(db, message, "DISPATCHING")
        message.lease_until = now() + timedelta(seconds=ctx.settings.lease_seconds)
        return message.id


def process_one(ctx):
    update_status = partial(transition, actor=ctx.settings.service_subject)
    message_id = claim(ctx)
    if message_id is None:
        return False
    with ctx.sessions.begin() as db:
        message = db.scalar(select(Message).where(Message.id == message_id).with_for_update())
        customer_lock(db, message.customer_ref)
        try:
            case = ctx.collections.case(message.case_id)
            ctx.authorize(message.requested_by, "communication.create", case)
            if message.policy_version != ctx.settings.policy_version:
                update_status(db, message, "SUPPRESSED", "POLICY_VERSION_CHANGED")
                return True
            version = db.scalar(select(Version).where(Version.id == message.template_version_id).with_for_update(read=True))
            if version.status != "ACTIVE":
                update_status(db, message, "SUPPRESSED", "TEMPLATE_NOT_ACTIVE")
                return True
            if not permitted_time(ctx.settings, now()):
                update_status(db, message, "SCHEDULED", "OUTSIDE_CONTACT_HOURS")
                message.scheduled_at = next_time(ctx.settings, now())
                return True
            pref, reason = eligibility(db, ctx, case, version, message.channel, now())
            if reason:
                update_status(db, message, "SUPPRESSED", reason)
                return True
            if message.recipient_ref != pref.id or message.context.get("recipient_revision") != pref.revision:
                update_status(db, message, "SUPPRESSED", "RECIPIENT_CHANGED")
                return True
            version._purpose = db.get(Template, version.template_id).purpose
            content = render(version, variables_for(ctx.settings, case, version, message.context.get("ptp_id")))
            address = validate_address(message.channel, ctx.unseal(pref.address_ciphertext), external=not message.simulated)
            provider = provider_for(ctx.settings, message.channel)
            if provider is None:
                update_status(db, message, "FAILED", "PROVIDER_NOT_CONFIGURED")
                return True
        except AppError as exc:
            update_status(
                db,
                message,
                "SUPPRESSED" if exc.status_code < 500 else "FAILED",
                "CONTEXT_NOT_ELIGIBLE" if isinstance(exc, Unprocessable) else "REVALIDATION_FAILED",
            )
            return True
        # Persist latest masked content; it is never included in logs, queue metrics or outbox events.
        message.rendered_ciphertext = ctx.seal(content)
        message.attempt_count += 1
        started = time.monotonic()
        result = provider.send(idempotency_key=str(message.id), address=address, content=content)
        db.add(
            Attempt(
                message_id=message.id,
                number=message.attempt_count,
                outcome=result.status,
                reason=result.reason,
                latency_ms=int((time.monotonic() - started) * 1000),
            )
        )
        if result.uncertain:
            update_status(db, message, "FAILED", "PROVIDER_OUTCOME_UNCERTAIN")
        elif result.status == "ACCEPTED":
            message.provider_id = result.provider_id
            message.submitted_at = now()
            update_status(db, message, "ACCEPTED")
        elif result.retryable and message.attempt_count < ctx.settings.max_attempts:
            update_status(db, message, "RETRY_SCHEDULED", result.reason)
            delay = ctx.settings.retry_base_seconds * 2 ** (message.attempt_count - 1) + random.SystemRandom().uniform(0, 10)
            message.scheduled_at = next_time(ctx.settings, now() + timedelta(seconds=delay))
        else:
            update_status(db, message, "FAILED", result.reason)
            if not result.retryable:
                pref.revision += 1
                pref.suppressed = True
                pref.restriction = "DELIVERY_FAILURE"
                pref.source, pref.updated_by, pref.updated_at = "provider-failure", ctx.settings.service_subject, now()
                from app.service import audit

                audit(db, ctx.settings.service_subject, "preference.delivery_failure", pref.id, message.correlation_id, "worker")
        message.lease_until = None
    return True


def process_pending(ctx, limit=100):
    count = 0
    while count < limit and process_one(ctx):
        count += 1
    return count
