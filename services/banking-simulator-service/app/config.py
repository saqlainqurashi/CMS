from __future__ import annotations

from decimal import Decimal
from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    """Environment variables use the SIMULATOR_ prefix, except the shared ones named below."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", populate_by_name=True)
    app_env: Literal["development", "test", "production"] = Field("development", validation_alias="APP_ENV")
    database_url: str = Field(validation_alias="SIMULATOR_DATABASE_URL")
    run_id: str = Field(min_length=1, max_length=80, validation_alias="BANKING_RUN_ID")
    iam_base_url: str = Field("http://127.0.0.1:8000", validation_alias="IAM_BASE_URL")
    jwt_secret_key: str = Field(min_length=32, validation_alias="JWT_SECRET_KEY")
    permission: str = "platform.simulator.manage"
    # Service identities (JWT subjects) allowed to post the demo receipt endpoint only. Empty = that endpoint is off.
    internal_subjects: Annotated[list[str], NoDecode] = Field([], validation_alias="SIMULATOR_INTERNAL_SUBJECTS")
    # >0 enables the scheduled mode: the simulated business date advances one day every N real seconds.
    auto_advance_seconds: int = Field(0, ge=0, validation_alias="SIMULATOR_AUTO_ADVANCE_SECONDS")

    # Only used to word the overdue-scenario preview (mirror Delinquency's COLLECTION_MIN_DPD / COLLECTION_MIN_OVERDUE); they decide nothing.
    collection_min_dpd: int = Field(1, ge=1, validation_alias="COLLECTION_MIN_DPD")
    collection_min_overdue: Decimal = Field(Decimal("500"), ge=0, validation_alias="COLLECTION_MIN_OVERDUE")

    # Mirrors Collections' AUTO_ASSIGN_MIN_DPD so the overdue preview can say whether an agent will be assigned automatically (it decides nothing).
    auto_assign_min_dpd: int = Field(8, ge=1, validation_alias="AUTO_ASSIGN_MIN_DPD")
    auto_assign_enabled: bool = Field(True, validation_alias="AUTO_ASSIGN_ENABLED")

    @field_validator("internal_subjects", mode="before")
    @classmethod
    def _split_subjects(cls, v):
        return [x.strip() for x in v.split(",") if x.strip()] if isinstance(v, str) else v

    @model_validator(mode="after")
    def development_only(self):
        if self.app_env == "production":
            raise ValueError("The banking simulator is development/demo only and refuses to start with APP_ENV=production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
