"""Read-only view of the banking `products` table (loaded by the data-seed tooling) so policy screens can offer real product categories.

Optional by design: without BANKING_DATABASE_URL, or if the read fails, the reference is reported as unavailable and the UI falls back
to plain identifier entry. This connection can SELECT product code/name/category only and never writes.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from functools import lru_cache

from sqlalchemy import Engine, create_engine, text

from app.core.config import get_settings

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ProductRow:
    category: str
    code: str
    name: str


@lru_cache
def _engine() -> Engine | None:
    s = get_settings()
    return create_engine(s.banking_database_url, pool_pre_ping=True, pool_size=2, max_overflow=2) if s.banking_database_url else None


class BankingReference:
    """Dependency object; tests replace it with one over a throwaway engine."""

    def __init__(self, engine: Engine | None = None, schema: str | None = None):
        self._engine_override, self._schema_override = engine, schema

    @property
    def configured(self) -> bool:
        return (self._engine_override or _engine()) is not None

    def products(self) -> list[ProductRow]:
        engine = self._engine_override or _engine()
        if engine is None:
            raise LookupError("banking reference data is not configured")
        schema = self._schema_override or get_settings().banking_schema  # validated as a plain identifier by Settings
        with engine.connect().execution_options(postgresql_readonly=True) as c:
            rows = c.execute(text(f"SELECT category, product_code, product_name FROM {schema}.products ORDER BY category, product_code"))
            return [ProductRow(r[0], r[1], r[2]) for r in rows]


def get_banking_reference() -> BankingReference:
    return BankingReference()
