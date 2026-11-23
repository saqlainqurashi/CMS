"""Local adapters never open network sockets. Acceptance is distinct from simulated delivery."""

from dataclasses import dataclass
from typing import Protocol

from app.domain.rules import digest


@dataclass(frozen=True)
class ProviderResult:
    status: str
    provider_id: str | None = None
    reason: str | None = None
    retryable: bool = False
    uncertain: bool = False


class Provider(Protocol):
    def send(self, *, idempotency_key: str, address: str, content: dict) -> ProviderResult: ...


class SandboxProvider:
    def __init__(self, channel, failure="none"):
        self.channel, self.failure = channel, failure

    def send(self, *, idempotency_key, address, content):
        if self.failure != "none":
            return ProviderResult(
                "FAILED", reason=f"SANDBOX_{self.failure.upper()}", retryable=self.failure == "transient", uncertain=self.failure == "uncertain"
            )
        return ProviderResult("ACCEPTED", provider_id=f"sandbox-{self.channel.lower()}-{digest(idempotency_key)[:40]}")


def provider_for(settings, channel):
    configured = settings.sms_provider if channel == "SMS" else settings.email_provider
    if settings.provider_mode != "sandbox" or configured != "sandbox":
        return None
    return SandboxProvider(channel, settings.sandbox_failure)
