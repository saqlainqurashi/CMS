"""Disposable-database fixtures. Needs TEST_DATABASE_URL (a role that can CREATE DATABASE); never uses the dev database."""
from __future__ import annotations

import os
import uuid
from datetime import date

import pytest
from seed.models import tables as t
from sqlalchemy import create_engine, insert, text
from sqlalchemy.engine import make_url

RUN = "sim-test-run"
START = date(2026, 11, 6)


@pytest.fixture(scope="session")
def engine():
    admin_url = os.environ.get("TEST_DATABASE_URL")
    if not admin_url:
        pytest.skip("TEST_DATABASE_URL is not set")
    name = f"sim_test_{uuid.uuid4().hex[:8]}"
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    eng = create_engine(make_url(admin_url).set(database=name))
    t.metadata.create_all(eng)
    with eng.begin() as c:
        c.execute(text("CREATE SCHEMA simulator"))
        c.execute(text("CREATE TABLE simulator.state(run_id varchar(80) primary key, business_date date not null, updated_at timestamptz not null default now())"))
        c.execute(text("CREATE TABLE simulator.scenario_log(id bigserial primary key, run_id varchar(80) not null, action varchar(40) not null, actor varchar(100) not null, "
                       "business_date date not null, details json not null, created_at timestamptz not null default now())"))
        c.execute(insert(t.seed_runs).values(run_id=RUN, seed=1, profile="small", as_of_date=START, config={"policy": {}}, config_hash="x", status="LOADED"))
        c.execute(insert(t.branches).values(branch_id=uuid.uuid4(), branch_code="BR-T1", branch_name="Test", city="Lahore", province="Punjab"))
        for code, cat in (("PL-STD", "PERSONAL_LOAN"), ("AF-STD", "ASSET_FINANCING")):
            c.execute(insert(t.products).values(product_id=uuid.uuid4(), product_code=code, product_name=code, category=cat, config={}))
    yield eng
    eng.dispose()
    with admin.connect() as c:
        c.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))


@pytest.fixture()
def sim(engine):
    from app.service import Simulator

    with engine.begin() as c:
        for table in ("payment_allocations", "payment_transactions", "ledger_entries", "account_balance_snapshots", "banking_events",
                      "repayment_schedules", "loan_details", "accounts", "customers"):
            c.execute(text(f"DELETE FROM {table}"))
        c.execute(text("DELETE FROM simulator.state"))
        c.execute(text("DELETE FROM simulator.scenario_log"))
        c.execute(text("UPDATE seed_runs SET as_of_date=:d"), {"d": START})
    return Simulator(engine, RUN)
