from __future__ import annotations

from decimal import Decimal
from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    app_env: Literal["development", "test", "production"] = "development"
    database_url: str
    migration_database_url: str | None = None
    banking_database_url: str
    banking_schema: str = "public"
    banking_run_id: str = Field(min_length=1, max_length=80)
    mode: Literal["calculated", "authoritative"] = "calculated"
    source_system: str = Field("SYNTHETIC_BANKING", min_length=1, max_length=30)
    iam_base_url: str = "http://127.0.0.1:8000"
    jwt_secret_key: str = Field(min_length=32)
    token_leeway_seconds: int = Field(30, ge=0, le=120)
    service_subject: str = "svc-delinquency-service"
    service_token_ttl_seconds: int = Field(120, ge=30, le=300)
    # JSON object. Empty default deliberately grants no internal access.
    internal_identities: dict[str, list[str]] = {}
    # Banking branch code -> trusted IAM resource attributes, never inferred from customer city.
    branch_scope_map: dict[str, dict[str, str]] = {}
    policy_version: str = Field("SYN-POLICY-v1", min_length=1, max_length=30)
    grace_days: int = Field(0, ge=0)
    tolerance: Decimal = Field(Decimal("1.00"), ge=0)
    collection_min_dpd: int = Field(1, ge=1)
    collection_min_overdue: Decimal = Field(Decimal("500.00"), ge=0)
    retention_days: int = Field(3650, ge=365)

    @field_validator("banking_schema")
    @classmethod
    def schema_identifier(cls, v: str) -> str:
        import re

        if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", v):
            raise ValueError("Invalid banking schema identifier")
        return v

    @field_validator("database_url", "banking_database_url", "migration_database_url")
    @classmethod
    def postgres_driver(cls, value):
        if value is not None:
            from sqlalchemy.engine import make_url

            if make_url(value).drivername != "postgresql+psycopg":
                raise ValueError("PostgreSQL with psycopg 3 is required")
        return value

    @model_validator(mode="after")
    def validate_context(self):
        if not self.banking_run_id.strip() or not self.policy_version.strip():
            raise ValueError("An explicit banking run and policy version are required")
        for attrs in self.branch_scope_map.values():
            if set(attrs) - {"branch_id", "region_id"}:
                raise ValueError("Branch mapping may contain only branch_id and region_id")
        for subject, purposes in self.internal_identities.items():
            if not subject or len(subject) > 100 or set(purposes) - {"reconcile", "ingest", "replay", "status", "consume"}:
                raise ValueError("Invalid internal identity or purpose")
        if self.service_subject in self.internal_identities:
            raise ValueError("IAM authorization identity cannot also be an internal operator")
        if self.app_env == "production":
            raise ValueError(
                "Synthetic PostgreSQL adapter is development/test only; implement an official banking adapter for production"
            )
        return self

    @property
    def context(self) -> str:
        return f"{self.mode}:{self.source_system}:{self.banking_run_id}"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
