"""Engines / sessions. Sync SQLAlchemy 2.x with psycopg 3 (matches the repo's other modules).

Two engines: the Collections-owned one (search_path = collections) and an optional separate engine for the read-only
banking adapter. Business transactions are one-per-request: commit on success, roll back on any error.
"""
from __future__ import annotations

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


@lru_cache
def get_engine() -> Engine:
    s = get_settings()
    return create_engine(s.database_url, pool_pre_ping=True, pool_size=10, max_overflow=10,
                         connect_args={"options": f"-c search_path={s.database_schema}"})


@lru_cache
def get_banking_engine() -> Engine:
    s = get_settings()
    return create_engine(s.banking_database_url or s.database_url, pool_pre_ping=True, pool_size=5, max_overflow=5,
                         execution_options={"postgresql_readonly": True})


@lru_cache
def get_sessionmaker() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False)


def get_db() -> Iterator[Session]:
    session = get_sessionmaker()()
    try:
        yield session
        session.commit()
    except BaseException:
        session.rollback()
        raise
    finally:
        session.close()
