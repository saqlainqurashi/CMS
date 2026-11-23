"""Shared application plumbing: the per-process context, request context, and small helpers."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from app.core.clock import Clock
from app.core.config import Settings
from app.domain.enums import ActorType
from app.infrastructure.iam.client import IamClient


@dataclass
class AppContext:
    """Everything a use case needs besides the database session."""

    settings: Settings
    clock: Clock
    iam: IamClient | None


@dataclass(frozen=True)
class RequestCtx:
    actor_type: ActorType
    actor_id: uuid.UUID | None = None
    actor_ref: str | None = None
    request_id: str | None = None

    @classmethod
    def system(cls, ref: str = "system") -> RequestCtx:
        return cls(ActorType.SYSTEM, None, ref, None)


def utcnow() -> datetime:
    return datetime.now(UTC)
