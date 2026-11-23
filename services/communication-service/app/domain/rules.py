"""Versioned development rules. No bank or statutory policy is implied."""

import hashlib
import html
import json
import re
from datetime import timedelta
from string import Formatter
from zoneinfo import ZoneInfo

from app.core.exceptions import Conflict, Unprocessable

VARIABLES = {
    "customer_display_name",
    "product_category",
    "account_masked",
    "overdue_amount",
    "payment_due_date",
    "days_past_due",
    "promise_date",
    "promised_amount",
    "help_reference",
}
PENDING = {"QUEUED", "SCHEDULED", "RETRY_SCHEDULED"}
TRANSITIONS = {
    "QUEUED": {"DISPATCHING", "CANCELLED", "SUPPRESSED", "SCHEDULED", "EXPIRED"},
    "SCHEDULED": {"DISPATCHING", "CANCELLED", "SUPPRESSED", "EXPIRED"},
    "RETRY_SCHEDULED": {"DISPATCHING", "CANCELLED", "SUPPRESSED", "SCHEDULED", "EXPIRED"},
    "DISPATCHING": {"ACCEPTED", "FAILED", "RETRY_SCHEDULED", "SUPPRESSED", "SCHEDULED"},
    "ACCEPTED": {"SENT", "DELIVERED", "FAILED"},
    "SENT": {"DELIVERED", "FAILED"},
    "FAILED": {"RETRY_SCHEDULED"},
}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def validate_address(channel, address, external=False):
    if any(c in address for c in "\r\n\x00"):
        raise Unprocessable("Invalid recipient address")
    if channel == "SMS":
        value = re.sub(r"[ -]", "", address)
        valid = bool(re.fullmatch(r"\+[1-9][0-9]{7,14}", value))
        synthetic = value.startswith("+92000")
    elif channel == "EMAIL":
        value = address
        valid = bool(re.fullmatch(r"[^\s@<>]+@[^\s@<>]+\.[A-Za-z]{2,}", value))
        domain = value.rsplit("@", 1)[-1].lower()
        synthetic = domain.endswith((".invalid", ".test", ".example", ".localhost")) or domain in {"example.com", "example.net", "example.org"}
    else:
        raise Unprocessable("Unsupported external channel")
    if not valid or (external and synthetic):
        raise Unprocessable("Recipient is invalid or synthetic for external delivery")
    return value


def fields(text):
    try:
        result = set()
        for _, name, spec, conversion in Formatter().parse(text):
            if name is not None:
                if name not in VARIABLES or spec or conversion:
                    raise ValueError()
                result.add(name)
        return result
    except ValueError:
        raise Unprocessable("Only approved, simple template variables are permitted") from None


def validate_template(subject, body, html_body, allowed):
    if "\r" in subject or "\n" in subject:
        raise Unprocessable("Subject header injection rejected")
    used = fields(subject) | fields(body) | fields(html_body)
    if not set(allowed) <= VARIABLES or not used <= set(allowed):
        raise Unprocessable("Template variable allowlist mismatch")
    # HTML is intentionally restricted to formatting tags without attributes/URLs.
    if re.sub(r"</?(?:p|br|strong|em|b|i|ul|ol|li)\s*/?>", "", html_body, flags=re.I).find("<") >= 0:
        raise Unprocessable("HTML supports formatting tags only, without attributes")


def render(version, variables):
    validate_template(version.subject, version.body, version.html_body, version.allowed_variables)
    used = fields(version.subject) | fields(version.body) | fields(version.html_body)
    if not used <= variables.keys() or not variables.keys() <= set(version.allowed_variables):
        raise Unprocessable("Missing or unapproved variables")
    values = {k: str(v) for k, v in variables.items()}
    if any(len(v) > 200 or any(c in v for c in "\r\n\x00") for v in values.values()):
        raise Unprocessable("Unsafe template value")
    return {
        "subject": version.subject.format_map(values),
        "body": version.body.format_map(values),
        "html_body": version.html_body.format_map({k: html.escape(v, quote=True) for k, v in values.items()}),
    }


def permitted_time(settings, at):
    local = at.astimezone(ZoneInfo(settings.business_timezone))
    return (
        local.weekday() in settings.contact_days
        and local.date().isoformat() not in settings.holidays
        and settings.contact_start_hour <= local.hour < settings.contact_end_hour
    )


def next_time(settings, at):
    local = at.astimezone(ZoneInfo(settings.business_timezone))
    if permitted_time(settings, at):
        return at
    for _ in range(370):
        candidate = local.replace(hour=settings.contact_start_hour, minute=0, second=0, microsecond=0)
        if candidate >= local and permitted_time(settings, candidate):
            return candidate
        local = (local + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    raise Conflict("No permitted contact day in the next year")


def check_transition(old, new):
    if new not in TRANSITIONS.get(old, set()):
        raise Conflict("Invalid or stale delivery status transition")
