"""Shared application plumbing: the per-process context, request context, and small helpers."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from app.core.clock import Clock
from app.core.config import Settings
from app.domain.enums import ActorType
from app.domain.policy import CollectionPolicy
from app.infrastructure.banking.base import BankingDataAdapter
from app.infrastructure.iam.client import IamClient
from app.infrastructure.models import CollectionCase
from app.infrastructure.policy.client import PolicyStrategyClient


@dataclass
class AppContext:
    """Everything a use case needs besides the database session."""

    settings: Settings
    policy: CollectionPolicy
    clock: Clock
    banking: BankingDataAdapter
    iam: IamClient | None
    policy_client: PolicyStrategyClient | None = None  # None = Policy & Strategy integration not configured (mode off)
    bank_client: Any = None  # demo only: SimulatorBankClient when demo receipts should be posted to the simulated bank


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


def resource_attrs(case: CollectionCase) -> dict[str, Any]:
    """Trusted resource attributes sent to IAM. Read from OUR database, never from the request."""
    return {"case_id": str(case.case_id), "assigned_user_id": str(case.assigned_user_id) if case.assigned_user_id else None,
            "assigned_team_id": case.assigned_team_id, "branch_id": case.branch_id, "region_id": case.region_id,
            "portfolio_id": case.portfolio_id}
