"""Business time. The service never compares synthetic business dates with the machine's wall clock.

* system   : today in the business timezone (production)
* fixed    : BUSINESS_AS_OF_DATE
* seed_run : the latest loaded data_seed run's `as_of_date` (development replay of historical synthetic data)
"""
from __future__ import annotations

from time import monotonic
from datetime import UTC, date, datetime, time
from typing import Protocol
from zoneinfo import ZoneInfo


class Clock(Protocol):
    def business_date(self) -> date: ...
    def now(self) -> datetime: ...


def end_of_business_day(d: date, tz: str) -> datetime:
    return datetime.combine(d, time(23, 59, 59, 999999), tzinfo=ZoneInfo(tz))


def local_date(ts: datetime, tz: str) -> date:
    return ts.astimezone(ZoneInfo(tz)).date()


class BusinessClock:
    CACHE_SECONDS = 2.0

    def __init__(self, tz: str, mode: str, fixed: date | None = None, latest_seed_date=None):
        self.tz, self.mode, self.fixed, self._latest = tz, mode, fixed, latest_seed_date
        self._cached: date | None = None
        self._cached_at = 0.0

    def now(self) -> datetime:
        return datetime.now(UTC)

    def business_date(self) -> date:
        if self.mode == "fixed" and self.fixed:
            return self.fixed
        if self.mode == "seed_run" and self._latest is not None:
            # Short cache: the banking simulator moves the run's reference date, and the clock must follow within seconds.
            if self._cached is None or monotonic() - self._cached_at > self.CACHE_SECONDS:
                self._cached, self._cached_at = self._latest(), monotonic()
            if self._cached is not None:
                return self._cached
        return datetime.now(ZoneInfo(self.tz)).date()


class FixedClock:
    """Test / replay clock that can be moved."""

    def __init__(self, d: date, tz: str = "Asia/Karachi"):
        self.d, self.tz = d, tz

    def business_date(self) -> date:
        return self.d

    def now(self) -> datetime:
        return datetime.combine(self.d, time(12, 0), tzinfo=ZoneInfo(self.tz))
