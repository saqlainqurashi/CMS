"""Audit persistence. `record` participates in the business transaction; `record_independent` commits on its own so denials
and failures survive the request's rollback. The audit table is append-only (trigger + least-privilege grants).

Never put tokens, passwords or unnecessary customer data in audit payloads: sensitive-looking keys are redacted."""
from __future__ import annotations

import logging
import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.application.common import RequestCtx
from app.core.database import get_sessionmaker
from app.domain.enums import AuditOutcome
from app.infrastructure.models import CaseAuditLog

log = logging.getLogger("collections.audit")
_REDACT = ("password", "secret", "token", "authorization")


def _clean(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: ("[REDACTED]" if any(p in str(k).lower() for p in _REDACT) else _clean(v)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in value]
    if isinstance(value, (uuid.UUID, Decimal)):
        return str(value)
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if hasattr(value, "value"):  # enums
        return value.value
    return value


def _row(ctx: RequestCtx, action: str, case_id, outcome, before, after, details, source_event_id) -> CaseAuditLog:
    return CaseAuditLog(case_id=case_id, actor_type=ctx.actor_type.value, actor_id=ctx.actor_id, actor_ref=(ctx.actor_ref or None),
                        action=action, outcome=outcome.value, before=_clean(before) if before else None,
                        after=_clean(after) if after else None, details=_clean(details or {}), request_id=ctx.request_id,
                        source_event_id=source_event_id)


def record(db: Session, ctx: RequestCtx, action: str, *, case_id: uuid.UUID | None = None, outcome: AuditOutcome = AuditOutcome.SUCCESS,
           before: dict | None = None, after: dict | None = None, details: dict | None = None, source_event_id: str | None = None) -> None:
    db.add(_row(ctx, action, case_id, outcome, before, after, details, source_event_id))
    db.flush()


def record_independent(ctx: RequestCtx, action: str, *, case_id: uuid.UUID | None = None, outcome: AuditOutcome = AuditOutcome.DENIED,
                       details: dict | None = None) -> None:
    try:
        with get_sessionmaker()() as s:
            s.add(_row(ctx, action, case_id, outcome, None, None, details, None))
            s.commit()
    except Exception:  # auditing must never turn a denial into a 500 — but failures are loud in the log
        log.exception("could not write independent audit record action=%s", action)
