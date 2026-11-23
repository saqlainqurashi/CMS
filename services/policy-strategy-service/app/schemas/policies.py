from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.domain.enums import PolicyCategory, PolicyStatus
from app.domain.rules import CODE
from app.schemas.common import ORMModel

_SCOPE_KEYS = ("product_categories", "region_ids", "branch_ids", "portfolio_ids")


class Scope(BaseModel):
    """Applicability. An omitted/empty dimension means 'all'. Only these dimensions exist."""

    model_config = ConfigDict(extra="forbid")
    product_categories: list[str] = Field(default_factory=list, max_length=50)
    region_ids: list[str] = Field(default_factory=list, max_length=100)
    branch_ids: list[str] = Field(default_factory=list, max_length=100)
    portfolio_ids: list[str] = Field(default_factory=list, max_length=100)

    @field_validator(*_SCOPE_KEYS)
    @classmethod
    def _tokens(cls, v):
        for x in v:
            if not x or len(x) > 64 or not x.replace("-", "").replace("_", "").replace(".", "").isalnum():
                raise ValueError("scope values must be simple identifiers")
        return sorted(set(v))

    def canonical(self) -> dict[str, list[str]]:
        return {k: v for k, v in self.model_dump().items() if v}


class PolicyCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    policy_code: str
    name: str = Field(min_length=3, max_length=120)
    description: str | None = Field(None, max_length=2000)
    category: PolicyCategory
    scope: Scope = Field(default_factory=Scope)
    effective_from: date | None = Field(None, description="Defaults to the current business date")
    effective_to: date | None = None
    fallback: dict[str, Any] | None = Field(None, description="Explicit outcome when no rule matches (omit for manual review)")
    rules: list[dict[str, Any]] = Field(default_factory=list)
    synthetic: bool = False

    @field_validator("policy_code")
    @classmethod
    def _code(cls, v):
        if not CODE.match(v):
            raise ValueError("policy_code must be UPPER_SNAKE_CASE (2-64 characters)")
        return v


class DraftUpdate(BaseModel):
    """PATCH of the DRAFT version. `expected_row_version` is the optimistic-concurrency token returned by the last read."""

    model_config = ConfigDict(extra="forbid")
    expected_row_version: int = Field(ge=1)
    name: str | None = Field(None, min_length=3, max_length=120)
    description: str | None = Field(None, max_length=2000)
    scope: Scope | None = None
    effective_from: date | None = None
    effective_to: date | None = None
    clear_effective_to: bool = False
    fallback: dict[str, Any] | None = None
    clear_fallback: bool = False
    rules: list[dict[str, Any]] | None = Field(None, description="Replaces the complete rule list")


class VersionCreate(BaseModel):
    """Create a new editable DRAFT from an existing version (the only way to change an approved/active/rejected one)."""

    model_config = ConfigDict(extra="forbid")
    from_version_no: int | None = Field(None, ge=1, description="Defaults to the latest version")
    effective_from: date | None = None


class Comment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    comment: str | None = Field(None, max_length=2000)


class ReviewComment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    comment: str = Field(min_length=3, max_length=2000, description="Required reviewer comment")


class RuleOut(ORMModel):
    rule_code: str
    position: int
    name: str
    description: str | None
    priority: int
    specificity: int
    condition: dict[str, Any]
    outcome: dict[str, Any]
    effective_from: date | None
    effective_to: date | None
    enabled: bool


class VersionOut(ORMModel):
    id: uuid.UUID
    policy_id: uuid.UUID
    version_no: int
    name: str
    description: str | None
    scope: dict[str, Any]
    fallback: dict[str, Any] | None
    status: PolicyStatus
    effective_from: date
    effective_to: date | None
    content_hash: str | None
    synthetic: bool
    created_by: uuid.UUID
    last_modified_by: uuid.UUID
    submitted_by: uuid.UUID | None
    submitted_at: datetime | None
    approved_by: uuid.UUID | None
    approved_at: datetime | None
    rejected_by: uuid.UUID | None
    rejected_at: datetime | None
    activated_by: uuid.UUID | None
    activated_at: datetime | None
    retired_at: datetime | None
    approval_comments: str | None
    row_version: int
    created_at: datetime
    updated_at: datetime
    rules: list[RuleOut] = []


class VersionSummary(ORMModel):
    id: uuid.UUID
    version_no: int
    status: PolicyStatus
    effective_from: date
    effective_to: date | None
    synthetic: bool
    created_by: uuid.UUID
    submitted_by: uuid.UUID | None
    approved_by: uuid.UUID | None
    activated_by: uuid.UUID | None
    approved_at: datetime | None
    activated_at: datetime | None
    updated_at: datetime
    row_version: int


class PolicyOut(BaseModel):
    id: uuid.UUID
    policy_code: str
    category: PolicyCategory
    name: str
    description: str | None
    created_by: uuid.UUID
    created_at: datetime
    latest_version: VersionSummary
    active_version_no: int | None = None
    version_count: int


class ValidationReport(BaseModel):
    valid: bool
    rule_count: int
    errors: list[dict[str, Any]]
    warnings: list[dict[str, Any]]


class HistoryOut(ORMModel):
    id: int
    policy_id: uuid.UUID
    version_id: uuid.UUID
    event: str
    from_status: str | None
    to_status: str
    actor_id: uuid.UUID
    comment: str | None
    content_hash: str | None
    request_id: str | None
    occurred_at: datetime


class AuditOut(ORMModel):
    id: int
    occurred_at: datetime
    policy_id: uuid.UUID | None
    version_id: uuid.UUID | None
    actor_type: str
    actor_id: uuid.UUID | None
    actor_ref: str | None
    action: str
    outcome: str
    details: dict[str, Any]
    request_id: str | None


class StrategyDefinitionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str
    name: str = Field(min_length=3, max_length=120)
    description: str | None = Field(None, max_length=1000)

    @field_validator("code")
    @classmethod
    def _c(cls, v):
        if not CODE.match(v):
            raise ValueError("code must be UPPER_SNAKE_CASE")
        return v


class StrategyDefinitionPatch(BaseModel):
    """Rename, describe or retire a strategy. The code never changes (rules refer to it)."""

    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(None, min_length=3, max_length=120)
    description: str | None = Field(None, max_length=1000)
    active: bool | None = None


class StrategyDefinitionOut(ORMModel):
    code: str
    name: str
    description: str | None
    active: bool
    synthetic: bool
    used_by: list[str] = Field(default_factory=list, description="Policies whose live or in-flight versions recommend it")
