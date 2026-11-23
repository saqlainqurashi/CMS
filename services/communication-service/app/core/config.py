from functools import lru_cache
from typing import Literal
from zoneinfo import ZoneInfo

from cryptography.fernet import Fernet
from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str
    migration_database_url: str | None = None
    app_env: Literal["development", "test", "production"] = "development"
    jwt_secret_key: str = Field(min_length=32)
    content_encryption_key: str
    iam_base_url: str = "http://localhost:8000"
    collections_base_url: str = "http://localhost:8100"
    service_subject: str = "svc-communication-service"
    event_service_subjects: list[str] = []
    webhook_secret: str = Field(min_length=32)
    provider_mode: Literal["sandbox", "production"] = "sandbox"
    sms_provider: str = "sandbox"
    email_provider: str = "sandbox"
    policy_version: str = "COMMUNICATION-DEV-1"
    business_timezone: str = "Asia/Karachi"
    contact_start_hour: int = Field(9, ge=0, le=23)
    contact_end_hour: int = Field(18, ge=1, le=24)
    contact_days: list[int] = [0, 1, 2, 3, 4]
    holidays: list[str] = []
    max_contacts_per_day: int = Field(3, ge=1, le=100)
    min_contact_interval_seconds: int = Field(3600, ge=0)
    max_attempts: int = Field(3, ge=1, le=10)
    retry_base_seconds: int = Field(60, ge=1)
    lease_seconds: int = Field(120, ge=30)
    maker_checker: bool = True
    opt_out_keywords: list[str] = ["STOP", "UNSUBSCRIBE"]
    # Explicit development fault injection. Not caller-controlled and never enabled in production.
    sandbox_failure: Literal["none", "transient", "permanent", "uncertain"] = "none"
    help_reference: str = "Development sandbox support"

    @model_validator(mode="after")
    def validate_configuration(self):
        Fernet(self.content_encryption_key.encode())
        ZoneInfo(self.business_timezone)
        if self.contact_start_hour >= self.contact_end_hour or not self.contact_days or any(d not in range(7) for d in self.contact_days):
            raise ValueError("Invalid contact calendar")
        if self.app_env == "production" and (self.provider_mode == "sandbox" or self.sandbox_failure != "none"):
            raise ValueError("Production requires approved policy and configured real providers; sandbox is development only")
        # There is deliberately no pretend live provider.
        if self.provider_mode == "production":
            raise ValueError("Live dispatch unavailable: no verified provider/contact-source integration configured")
        return self


@lru_cache
def get_settings():
    return Settings()
