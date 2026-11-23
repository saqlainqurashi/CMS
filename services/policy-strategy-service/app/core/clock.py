"""Business time. UTC timestamps are stored; the business date is evaluated in the business timezone (Asia/Karachi)."""
from __future__ import annotations

from datetime import UTC, date, datetime, time
from typing import Protocol
from zoneinfo import ZoneInfo


class Clock(Protocol):
    def business_date(self) -> date: ...
    def now(self) -> datetime: ...


class BusinessClock:
    def __init__(self, tz: str, mode: str = "system", fixed: date | None = None):
        self.tz, self.mode, self.fixed = tz, mode, fixed

    def now(self) -> datetime:
        return datetime.now(UTC)

    def business_date(self) -> date:
        if self.mode == "fixed" and self.fixed:
            return self.fixed
        return datetime.now(ZoneInfo(self.tz)).date()


class FixedClock:
    """Test / replay clock that can be moved."""

    def __init__(self, d: date, tz: str = "Asia/Karachi"):
        self.d, self.tz = d, tz

    def business_date(self) -> date:
        return self.d

    def now(self) -> datetime:
        return datetime.combine(self.d, time(12, 0), tzinfo=ZoneInfo(self.tz)).astimezone(UTC)
