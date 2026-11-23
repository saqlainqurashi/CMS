from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", populate_by_name=True)
    app_env: Literal["development", "test", "production"] = Field("development", validation_alias="APP_ENV")
    database_url: str = Field(validation_alias="INTEGRATION_DATABASE_URL")
    banking_database_url: str = Field(validation_alias="INTEGRATION_BANKING_DATABASE_URL")  # read-only on the banking tables
    banking_schema: str = Field("public", validation_alias="BANKING_SCHEMA", pattern=r"^[a-z_][a-z0-9_]{0,62}$")
    run_id: str = Field(min_length=1, max_length=80, validation_alias="BANKING_RUN_ID")
    source_system: str = "BANKING_SIMULATOR"
    jwt_secret_key: str = Field(min_length=32, validation_alias="JWT_SECRET_KEY")
    iam_base_url: str = Field("http://127.0.0.1:8000", validation_alias="IAM_BASE_URL")
    service_subject: str = "svc-integration-service"
    permission: str = "platform.simulator.manage"
    delinquency_base_url: str = Field("http://delinquency-service:8002", validation_alias="DELINQUENCY_BASE_URL")
    collections_base_url: str = Field("http://collections-service:8100", validation_alias="COLLECTIONS_BASE_URL")
    kafka_bootstrap: str = Field("redpanda:9092", validation_alias="KAFKA_BOOTSTRAP_SERVERS")
    topic_banking: str = "banking.account-events.v1"
    topic_delinquency: str = "cms.delinquency-events.v1"
    topic_dlq: str = "cms.integration-dlq.v1"
    topic_partitions: int = Field(3, ge=1)
    group_delinquency: str = "cms-delinquency-bridge"
    group_collections: str = "cms-collections-bridge"
    batch_size: int = Field(100, ge=1, le=1000)
    poll_interval_seconds: float = Field(1.0, gt=0)
    max_attempts: int = Field(5, ge=1, le=20)
    http_timeout_seconds: float = Field(10.0, gt=0)
    roles: Annotated[list[str], NoDecode] = Field(["all"], validation_alias="INTEGRATION_ROLES")

    @model_validator(mode="after")
    def development_only(self):
        if self.app_env == "production":
            raise ValueError("The simulator-fed integration adapter is development/demo only; production needs real bank source adapters")
        return self

    @field_validator("roles", mode="before")
    @classmethod
    def _split(cls, v):
        return [x.strip() for x in v.split(",") if x.strip()] if isinstance(v, str) else v


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
