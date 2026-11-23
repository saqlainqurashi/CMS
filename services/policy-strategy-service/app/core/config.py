"""Service configuration. Everything comes from the environment / .env; there are no secret defaults.

This service holds NO business thresholds in code or configuration: eligibility, priority bands, PTP rules, escalation
conditions ... live in governed, versioned policies stored in PostgreSQL (schema `policy_strategy`).
"""
from __future__ import annotations

import re
from datetime import date
from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

_IDENT = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


def _csv(v):
    if isinstance(v, str):
        return [p.strip() for p in v.split(",") if p.strip()]
    return v


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)

    app_name: str = "policy-strategy-service"
    app_env: str = Field("development", pattern="^(development|test|production)$")

    # --- Owned database (schema `policy_strategy`) ------------------------------------------------------------------
    database_url: str
    migration_database_url: str | None = None
    database_schema: str = "policy_strategy"

    # --- Banking reference data (OPTIONAL, read-only) ------------------------------------------------------------------
    # Lets the policy screens offer the product categories that are actually loaded (the data-seed `products` table) instead of
    # a fixed list. A separate SELECT-only role (scripts/db/grant_banking_products_reader.sql); unset = reference data unavailable.
    banking_database_url: str | None = None
    banking_schema: str = "public"

    # --- Identity & Access Service ----------------------------------------------------------------------------------
    iam_base_url: str = "http://localhost:8000"
    iam_timeout_seconds: float = Field(3.0, gt=0, le=30)
    jwt_secret_key: str | None = Field(None, description="Shared HS256 secret used by IAM to sign access tokens")
    token_leeway_seconds: int = Field(30, ge=0, le=120)
    service_subject: str = "svc-policy-strategy-service"
    service_token_ttl_seconds: int = Field(120, ge=30, le=900)
    # Service identities (token `sub`) allowed to call the INTERNAL evaluation/resolution API. Empty = internal API disabled.
    internal_service_subjects: Annotated[list[str], NoDecode] = []

    # --- Business time ----------------------------------------------------------------------------------------------
    business_timezone: str = "Asia/Karachi"
    business_date_mode: Literal["system", "fixed"] = "system"
    business_as_of_date: date | None = None

    # --- Limits -----------------------------------------------------------------------------------------------------
    max_rules_per_version: int = Field(200, ge=1, le=2000)
    max_simulation_cases: int = Field(500, ge=1, le=5000)
    max_request_bytes: int = Field(1_048_576, ge=1024)

    # --- Development fixtures ---------------------------------------------------------------------------------------
    # Synthetic sample policies/strategies can be loaded by the CLI only when this is true; refused in production.
    allow_synthetic_fixtures: bool = False

    cors_allowed_origins: Annotated[list[str], NoDecode] = []
    enable_api_docs: bool | None = None

    @field_validator("cors_allowed_origins", "internal_service_subjects", mode="before")
    @classmethod
    def _split(cls, v):
        return _csv(v)

    @field_validator("jwt_secret_key", "migration_database_url", "banking_database_url", "enable_api_docs", "business_as_of_date", mode="before")
    @classmethod
    def _empty_to_none(cls, v):
        return None if isinstance(v, str) and not v.strip() else v

    @field_validator("database_schema", "banking_schema")
    @classmethod
    def _schema_ident(cls, v: str) -> str:
        if not _IDENT.match(v):  # interpolated into SQL, so strictly an identifier
            raise ValueError("schema names must be simple lower-case identifiers")
        return v

    @model_validator(mode="after")
    def _rules(self) -> Settings:
        if self.business_date_mode == "fixed" and self.business_as_of_date is None:
            raise ValueError("BUSINESS_AS_OF_DATE is required when BUSINESS_DATE_MODE=fixed")
        if any(not s.startswith("svc-") for s in self.internal_service_subjects):
            raise ValueError("INTERNAL_SERVICE_SUBJECTS entries must be service identities starting with 'svc-'")
        if self.app_env == "production":
            if not self.jwt_secret_key or len(self.jwt_secret_key) < 32:
                raise ValueError("JWT_SECRET_KEY (at least 32 characters) is required in production")
            if "*" in self.cors_allowed_origins:
                raise ValueError("Wildcard CORS origin is not allowed in production")
            if self.business_date_mode != "system":
                raise ValueError("BUSINESS_DATE_MODE must be 'system' in production")
            if self.allow_synthetic_fixtures:
                raise ValueError("ALLOW_SYNTHETIC_FIXTURES must be false in production")
            if self.docs_enabled:
                raise ValueError("API docs must be disabled in production")
        return self

    @property
    def docs_enabled(self) -> bool:
        return self.enable_api_docs if self.enable_api_docs is not None else self.app_env != "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
