"""Minimal AWS SES SMTP sender used only for bootstrap mail (superadmin credentials).

Configuration (environment): AWS_SES_USERNAME / AWS_SES_PASSWORD (SES *SMTP* credentials), AWS_SES_FROM_EMAIL and optionally
AWS_SES_REGION (default us-east-1). Secrets are never logged or included in exception text.
"""
from __future__ import annotations

import os
import smtplib
import ssl
from email.message import EmailMessage

from seed.config import ConfigError


def ses_configured() -> bool:
    return all(os.environ.get(k) for k in ("AWS_SES_USERNAME", "AWS_SES_PASSWORD", "AWS_SES_FROM_EMAIL"))


def send_mail(to: str, subject: str, body: str) -> None:
    if not ses_configured():
        raise ConfigError("AWS SES is not configured: set AWS_SES_USERNAME, AWS_SES_PASSWORD and AWS_SES_FROM_EMAIL.")
    region = os.environ.get("AWS_SES_REGION") or "us-east-1"
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = os.environ["AWS_SES_FROM_EMAIL"], to, subject
    msg.set_content(body)
    try:
        with smtplib.SMTP(f"email-smtp.{region}.amazonaws.com", 587, timeout=20) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            smtp.login(os.environ["AWS_SES_USERNAME"], os.environ["AWS_SES_PASSWORD"])
            smtp.send_message(msg)
    except smtplib.SMTPAuthenticationError:
        raise ConfigError("SES rejected the SMTP credentials (check AWS_SES_USERNAME/PASSWORD and AWS_SES_REGION).") from None
    except smtplib.SMTPRecipientsRefused:
        raise ConfigError("SES refused the recipient. In SES sandbox mode the address must be verified.") from None
    except (smtplib.SMTPException, OSError) as exc:
        raise ConfigError(f"Could not send the e-mail through SES ({type(exc).__name__}).") from None
