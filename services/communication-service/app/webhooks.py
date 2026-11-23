"""Sandbox callback protocol: HMAC-SHA256(timestamp + '.' + exact request body)."""

import hashlib
import hmac
import time
import uuid

from fastapi import APIRouter, Depends, Request
from pydantic import ValidationError
from sqlalchemy import select

from app.api import context, database
from app.core.exceptions import Forbidden, NotFound, Unprocessable
from app.domain.rules import TRANSITIONS, validate_address
from app.infrastructure.models import Inbound, Message, Preference, Webhook
from app.schemas import Callback
from app.service import audit, customer_lock, now, transition

router = APIRouter()


@router.post("/webhooks/{provider}")
async def webhook(provider: str, request: Request, ctx=Depends(context), db=Depends(database)):
    if provider not in {"sandbox-sms", "sandbox-email"} or ctx.settings.provider_mode != "sandbox":
        raise NotFound("Configured provider not found")
    raw = await request.body()
    if len(raw) > 16000:
        raise Unprocessable("Callback too large")
    timestamp = request.headers.get("x-provider-timestamp", "")
    signature = request.headers.get("x-provider-signature", "")
    try:
        valid_time = abs(time.time() - int(timestamp)) <= 300
    except ValueError:
        valid_time = False
    expected = hmac.new(ctx.settings.webhook_secret.encode(), timestamp.encode() + b"." + raw, hashlib.sha256).hexdigest()
    if not valid_time or not hmac.compare_digest(expected, signature):
        raise Forbidden("Callback authentication failed")
    try:
        body = Callback.model_validate_json(raw)
    except ValidationError:
        raise Unprocessable("Invalid callback") from None
    customer_lock(db, f"{provider}:{body.event_id}")
    duplicate = db.scalar(select(Webhook).where(Webhook.provider == provider, Webhook.event_id == body.event_id))
    if duplicate:
        return {"outcome": duplicate.outcome, "duplicate": True, "simulated": True}
    channel = "SMS" if provider == "sandbox-sms" else "EMAIL"
    event = Webhook(id=uuid.uuid4(), provider=provider, event_id=body.event_id, provider_id=body.provider_id, outcome="UNMATCHED")
    db.add(event)
    db.flush()
    message = None
    if body.provider_id:
        message = db.scalar(select(Message).where(Message.provider_id == body.provider_id, Message.channel == channel).with_for_update())
    if body.type == "status":
        if body.status is None or not body.provider_id:
            raise Unprocessable("Status callback requires provider ID and status")
        if message:
            if body.status in TRANSITIONS.get(message.status, set()):
                transition(
                    db, message, body.status, "PROVIDER_DELIVERY_FAILED" if body.status == "FAILED" else None, actor=provider, source="webhook"
                )
                if body.status == "DELIVERED":
                    message.delivered_at = now()
                event.outcome = "APPLIED"
            else:
                event.outcome = "IGNORED_STALE"
    else:
        if body.channel != channel or not body.sender or body.content is None:
            raise Unprocessable("Inbound callback requires matching channel, sender and content")
        sender = validate_address(channel, body.sender)
        # No untrusted customer/case ID from a webhook; correlate via known verified contacts only.
        matches = [
            p
            for p in db.scalars(select(Preference).where(Preference.channel == channel, Preference.verified.is_(True)))
            if ctx.unseal(p.address_ciphertext) == sender
        ]
        matched = matches[0] if len(matches) == 1 else None
        event.outcome = "MATCHED_REVIEW_REQUIRED" if matched else "UNMATCHED_REVIEW_REQUIRED"
        if body.content.strip().upper() in ctx.settings.opt_out_keywords:
            # Ambiguous shared addresses are suppressed for all matching customers, never interpreted as a commitment.
            for pref in sorted(matches, key=lambda p: p.customer_ref):
                customer_lock(db, pref.customer_ref)
                pref.revision += 1
                pref.consent, pref.suppressed, pref.restriction = False, True, "INBOUND_OPT_OUT"
                pref.source, pref.updated_by, pref.updated_at = provider, provider, now()
                audit(db, provider, "preference.opt_out", pref.id, request.state.request_id, "webhook")
            event.outcome = "OPT_OUT_APPLIED" if matches else "UNMATCHED_OPT_OUT"
        db.add(
            Inbound(
                webhook_id=event.id,
                channel=channel,
                content_ciphertext=ctx.seal({"sender": sender, "content": body.content}),
                customer_ref=matched.customer_ref if matched else None,
                message_id=message.id if message and matched and message.customer_ref == matched.customer_ref else None,
                outcome=event.outcome,
            )
        )
    audit(db, provider, "provider.callback", event.id, request.state.request_id, "webhook", event.outcome)
    return {"outcome": event.outcome, "duplicate": False, "simulated": True}
