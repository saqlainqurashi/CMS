"""Migrations apply, are reversible and match the models; the schema keeps its safety properties."""
from __future__ import annotations

import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.infrastructure.models import SCHEMA, Base

pytestmark = pytest.mark.db
SERVICE = Path(__file__).resolve().parents[2]


@pytest.fixture
def scratch():
    admin_url = os.environ.get("TEST_DATABASE_URL")
    if not admin_url:
        pytest.skip("TEST_DATABASE_URL not set")
    name = f"collections_mig_{uuid.uuid4().hex[:8]}"
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    url = make_url(admin_url).set(database=name).render_as_string(hide_password=False)
    cfg = Config(str(SERVICE / "alembic.ini"))
    cfg.set_main_option("script_location", str(SERVICE / "migrations"))
    cfg.attributes["url"] = url
    eng = create_engine(url)
    yield cfg, eng
    eng.dispose()
    with admin.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))


def tables(eng):
    with eng.connect() as c:
        return {r[0] for r in c.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = :s"), {"s": SCHEMA})}


def test_migrations_apply_roll_back_and_reapply(scratch):
    cfg, eng = scratch
    command.upgrade(cfg, "head")
    expected = {"collection_cases", "case_assignments", "case_status_history", "collection_interactions", "promises_to_pay", "case_tasks",
                "escalations", "case_audit_logs", "processed_events", "account_event_state", "event_consumer_state", "team_routing_rules",
                "alembic_version_collections"}
    assert tables(eng) == expected
    command.downgrade(cfg, "base")
    assert tables(eng) <= {"alembic_version_collections"}
    command.upgrade(cfg, "head")
    assert tables(eng) == expected


def test_models_and_migrations_have_no_drift(scratch):
    cfg, eng = scratch
    command.upgrade(cfg, "head")
    with eng.connect() as conn:
        ctx = MigrationContext.configure(conn, opts={"include_schemas": True, "compare_type": True, "version_table": "alembic_version_collections",
                                                    "version_table_schema": SCHEMA,
                                                    "include_object": lambda o, n, t, r, c: t != "table" or getattr(o, "schema", None) == SCHEMA})
        assert compare_metadata(ctx, Base.metadata) == []


def test_no_foreign_keys_leave_the_collections_schema(scratch):
    cfg, eng = scratch
    command.upgrade(cfg, "head")
    with eng.connect() as c:
        outside = c.execute(text("""SELECT conrelid::regclass, confrelid::regclass FROM pg_constraint
                                    WHERE contype = 'f' AND connamespace = CAST(:s AS regnamespace)
                                      AND confrelid::regclass::text NOT LIKE :p"""), {"s": SCHEMA, "p": f"{SCHEMA}.%"}).all()
        assert outside == []  # no dependency on IAM or banking tables
        inside = c.execute(text("SELECT count(*) FROM pg_constraint WHERE contype = 'f' AND connamespace = CAST(:s AS regnamespace)"), {"s": SCHEMA}).scalar()
        assert inside >= 6  # real referential integrity within the schema


def test_schema_enforces_the_business_invariants(scratch):
    cfg, eng = scratch
    command.upgrade(cfg, "head")
    with eng.connect() as c:
        idx = {r[0]: r[1] for r in c.execute(text("SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = :s"), {"s": SCHEMA})}
        assert "WHERE" in idx["uq_collection_cases_one_active_per_account"] and "UNIQUE" in idx["uq_collection_cases_one_active_per_account"]
        checks = {r[0] for r in c.execute(text("SELECT conname FROM pg_constraint WHERE contype = 'c' AND connamespace = CAST(:s AS regnamespace)"), {"s": SCHEMA})}
        assert {"ck_collection_cases_status", "ck_promises_to_pay_amount_pos", "ck_promises_to_pay_status", "ck_case_tasks_status",
                "ck_collection_cases_closed_consistent"} <= checks
        triggers = {r[0] for r in c.execute(text("SELECT tgname FROM pg_trigger WHERE NOT tgisinternal"))}
        assert {"case_audit_logs_no_update_delete", "case_status_history_no_update_delete", "case_assignments_no_update_delete",
                "escalations_no_update_delete"} <= triggers
        assert {"processed_events"} <= tables(eng)
        pk = c.execute(text("SELECT count(*) FROM pg_constraint WHERE contype = 'p' AND conrelid = CAST(:t AS regclass)"),
                       {"t": f"{SCHEMA}.processed_events"}).scalar()
        assert pk == 1  # event_id is the primary key: dedupe is a database guarantee
