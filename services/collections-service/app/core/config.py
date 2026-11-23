"""Service configuration. Everything comes from the environment / .env; there are no secret defaults.

Policy values (eligibility thresholds, priority bands, PTP rules ...) are DEVELOPMENT ASSUMPTIONS taken from the synthetic
seed's defaults. They are configuration, not Allied Bank policy; the future Policy & Strategy Service owns the real ones.
"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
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

    app_name: str = "collections-service"
    app_env: str = Field("development", pattern="^(development|test|production)$")

    # --- Collections-owned database (schema `collections`) -------------------------------------------------------
    database_url: str
    migration_database_url: str | None = None
    database_schema: str = "collections"

    # --- Upstream banking data (read-only). Defaults to the same server; use a separate read-only role. ------------
    banking_database_url: str | None = None
    banking_schema: str = "public"
    banking_run_id: str | None = Field(None, description="Restrict to one data_seed run (the dev DB can hold several)")

    # --- Identity & Access Service ----------------------------------------------------------------------------------
    iam_base_url: str = "http://localhost:8000"
    iam_timeout_seconds: float = Field(3.0, gt=0, le=30)
    jwt_secret_key: str | None = Field(None, description="Shared HS256 secret used by IAM to sign access tokens")
    token_leeway_seconds: int = Field(30, ge=0, le=120)
    communication_service_subjects: Annotated[list[str], NoDecode] = []
    # --- Integration pipeline (Kafka bridge). Both are optional: unset = behaviour unchanged. ----------------------------------
    # Service identities allowed to push Delinquency events / trigger reconciliation (the Integration Service).
    integration_service_subjects: Annotated[list[str], NoDecode] = []
    # When set, accounts whose number starts with the prefix take their delinquency state from the Delinquency Service (its single owner)
    # instead of the seeder's static `delinquency_snapshots` table. The seeded portfolio (other prefixes) is untouched.
    delinquency_service_base_url: str | None = None
    delinquency_service_account_prefix: str = "SIM-"
    delinquency_service_timeout_seconds: float = Field(3.0, gt=0, le=30)
    # DEMO ONLY: when set (and DEMO_PAYMENTS_ENABLED), a confirmed demo payment is posted to the simulated bank so all states follow.
    simulator_service_base_url: str | None = None
    simulator_service_timeout_seconds: float = Field(5.0, gt=0, le=30)
    service_subject: str = "svc-collections-service"
    service_token_ttl_seconds: int = Field(120, ge=30, le=900)
    require_team_membership_for_assignment: bool = True
    # A new case is given to the least-loaded agent (member role MEMBER) of its team as soon as it is routed. Supervisors (LEAD) are never
    # auto-assigned; if no agent qualifies, or IAM is unavailable, the case simply stays in the team's Unassigned queue for manual assignment.
    auto_assign_enabled: bool = True
    # Early delinquency (DPD below this) is handled by automated follow-up (e.g. e-mail) and stays in the team queue; from this DPD upward a
    # case is given to an agent automatically, at creation or as soon as a later refresh takes it over the line.
    auto_assign_min_dpd: int = Field(8, ge=1, le=365)

    # --- Business time ----------------------------------------------------------------------------------------------
    business_timezone: str = "Asia/Karachi"
    business_date_mode: Literal["system", "fixed", "seed_run"] = "system"
    business_as_of_date: date | None = None

    # --- Collection policy (development assumptions) ---------------------------------------------------------------
    policy_version: str = "COLLECTIONS-DEV-1"
    collection_min_dpd: int = Field(1, ge=1)
    collection_min_overdue: Decimal = Decimal("500.00")
    priority_critical_dpd: int = 91
    priority_high_dpd: int = 61
    priority_medium_dpd: int = 31
    priority_critical_overdue: Decimal = Decimal("500000.00")
    auto_close_on_cure: bool = True
    reopen_window_days: int = Field(30, ge=0, le=365)
    ptp_max_horizon_days: int = Field(60, ge=1, le=365)
    ptp_grace_days: int = Field(0, ge=0, le=14)
    ptp_tolerance_amount: Decimal = Decimal("1.00")
    ptp_tolerance_pct: Decimal = Field(Decimal("0"), ge=0, le=Decimal("20"))
    # Escalation routing: destination type -> {"same_team": bool} (extensible; see domain/escalation.py)
    escalation_requires_reason: bool = True

    # --- Policy & Strategy Service integration ----------------------------------------------------------------------
    # off      : unchanged behaviour. The local development-assumption policy above is used and nothing is called.
    # advisory : the local policy still decides; the Policy service is asked for recommendations and decision refs are recorded.
    #            If it is down the recommendation is shown as unavailable (explicit degradation); operations are not blocked.
    # enforced : eligibility, priority, PTP and reopen parameters come from the ACTIVE governed policy. If no clear DECIDED answer is
    #            available the operation FAILS CLOSED (503) -- unless the development-only legacy fallback is switched on.
    policy_service_mode: Literal["off", "advisory", "enforced"] = "off"
    policy_service_base_url: str = "http://localhost:8004"
    policy_service_timeout_seconds: float = Field(1.5, gt=0, le=10)
    policy_service_retries: int = Field(1, ge=0, le=3)
    policy_legacy_fallback: bool = Field(False, description="DEVELOPMENT ONLY: use the local policy when the governed one is unavailable")

    demo_payments_enabled: bool = False

    # --- Event ingestion --------------------------------------------------------------------------------------------
    ingestion_consumer_name: str = "banking-events-poller"
    ingestion_batch_size: int = Field(200, ge=1, le=5000)
    ingestion_max_attempts: int = Field(5, ge=1, le=50)
    ingestion_poll_interval_seconds: int = Field(0, ge=0, le=3600, description="0 disables the in-process poller")

    cors_allowed_origins: Annotated[list[str], NoDecode] = []
    enable_api_docs: bool | None = None

    @field_validator("cors_allowed_origins", "communication_service_subjects", "integration_service_subjects", mode="before")
    @classmethod
    def _split(cls, v):
        return _csv(v)

    @field_validator("jwt_secret_key", "migration_database_url", "banking_database_url", "banking_run_id", "enable_api_docs",
                     "business_as_of_date", "delinquency_service_base_url", "simulator_service_base_url", mode="before")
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
        if self.app_env == "production":
            if self.demo_payments_enabled:
                raise ValueError("DEMO_PAYMENTS_ENABLED must be false in production")
            if not self.jwt_secret_key or len(self.jwt_secret_key) < 32:
                raise ValueError("JWT_SECRET_KEY (at least 32 characters) is required in production")
            if "*" in self.cors_allowed_origins:
                raise ValueError("Wildcard CORS origin is not allowed in production")
            if self.business_date_mode != "system":
                raise ValueError("BUSINESS_DATE_MODE must be 'system' in production")
            if self.policy_legacy_fallback:
                raise ValueError("POLICY_LEGACY_FALLBACK is development-only and must be false in production")
        if self.policy_legacy_fallback and self.policy_service_mode != "enforced":
            raise ValueError("POLICY_LEGACY_FALLBACK only makes sense with POLICY_SERVICE_MODE=enforced")
        return self

    @property
    def demo_payments_available(self) -> bool:
        return self.demo_payments_enabled and self.app_env in {"development", "test"}

    @property
    def docs_enabled(self) -> bool:
        return self.enable_api_docs if self.enable_api_docs is not None else self.app_env != "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
