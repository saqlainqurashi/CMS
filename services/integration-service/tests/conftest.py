"""Disposable PostgreSQL (TEST_DATABASE_URL = a role that can CREATE DATABASE) + a REAL Kafka-compatible broker (KAFKA_TEST_BOOTSTRAP)."""
from __future__ import annotations

import os
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from seed.models import tables as t
from sqlalchemy import create_engine, insert, text
from sqlalchemy.engine import make_url

RUN = "int-test-run"
SECRET = "integration-test-secret-0123456789-abcdef"
KHI = timezone(timedelta(hours=5))
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def bootstrap():
    value = os.environ.get("KAFKA_TEST_BOOTSTRAP")
    if not value:
        pytest.skip("KAFKA_TEST_BOOTSTRAP is not set (a real broker is required; nothing here is mocked)")
    return value


@pytest.fixture(scope="session")
def engine():
    admin_url = os.environ.get("TEST_DATABASE_URL")
    if not admin_url:
        pytest.skip("TEST_DATABASE_URL is not set")
    name = f"int_test_{uuid.uuid4().hex[:8]}"
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    url = make_url(admin_url).set(database=name).render_as_string(hide_password=False)
    eng = create_engine(url)
    t.metadata.create_all(eng)
    os.environ["INTEGRATION_DATABASE_URL"] = url
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(cfg, "head")
    with eng.begin() as c:
        c.execute(insert(t.seed_runs).values(run_id=RUN, seed=1, profile="small", as_of_date=date(2026, 11, 6), config={}, config_hash="x", status="LOADED"))
        c.execute(insert(t.branches).values(branch_id=uuid.uuid4(), branch_code="BR-T1", branch_name="T", city="Lahore", province="Punjab"))
        c.execute(insert(t.products).values(product_id=uuid.uuid4(), product_code="PL", product_name="PL", category="PERSONAL_LOAN", config={}))
    yield eng
    eng.dispose()
    with admin.connect() as c:
        c.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))


@pytest.fixture()
def settings(engine, bootstrap):
    from app.config import Settings

    suffix = uuid.uuid4().hex[:6]
    return Settings(INTEGRATION_DATABASE_URL=str(engine.url.render_as_string(hide_password=False)), INTEGRATION_BANKING_DATABASE_URL=str(engine.url.render_as_string(hide_password=False)),
                    BANKING_RUN_ID=RUN, JWT_SECRET_KEY=SECRET, KAFKA_BOOTSTRAP_SERVERS=bootstrap, topic_banking=f"t.banking.{suffix}",
                    topic_delinquency=f"t.delinq.{suffix}", topic_dlq=f"t.dlq.{suffix}", group_delinquency=f"g-d-{suffix}", group_collections=f"g-c-{suffix}",
                    topic_partitions=2, max_attempts=2, poll_interval_seconds=0.2)


@pytest.fixture()
def clean(engine):
    with engine.begin() as c:
        for table in ("banking_events", "accounts", "customers"):
            c.execute(text(f"DELETE FROM {table}"))
        for table in ("event_flow", "delinquency_relay", "date_cursor"):
            c.execute(text(f"DELETE FROM integration.{table}"))


@pytest.fixture()
def account(engine, clean):
    with engine.begin() as c:
        branch = c.scalar(text("SELECT branch_id FROM branches LIMIT 1"))
        product = c.scalar(text("SELECT product_id FROM products LIMIT 1"))
        cid, aid = uuid.uuid4(), uuid.uuid4()
        c.execute(insert(t.customers).values(customer_id=cid, run_id=RUN, customer_ref="SIM-C-000001", full_name="Demo", gender="OTHER", birth_year=1985, city="Lahore",
                                             province="Punjab", employment_type="SALARIED", income_band="LOW", monthly_income=1, national_id_token="x",
                                             phone_placeholder="x", email_placeholder="x@x.invalid", home_branch_id=branch, customer_since=date(2026, 1, 1)))
        c.execute(insert(t.accounts).values(account_id=aid, run_id=RUN, account_number="SIM-A-000001", customer_id=cid, product_id=product, branch_id=branch,
                                            currency="PKR", status="ACTIVE", opened_date=date(2026, 1, 1)))
    return dict(account_id=aid, customer_id=cid, account_number="SIM-A-000001")


def add_event(engine, account, seq, etype="PAYMENT_POSTED", *, source="BANKING_SIMULATOR", payload=None, minute=0):
    ts = datetime(2026, 11, 6, 9, minute, tzinfo=KHI)
    payload = {"business_date": "2026-11-06", "transaction_id": str(uuid.uuid4())} if payload is None else payload
    event_id = f"SIM-EVT-{uuid.uuid4()}"
    import json

    with engine.begin() as c:
        c.execute(text("""INSERT INTO banking_events(event_id,event_type,source_system,account_id,account_number,customer_id,occurred_at,recorded_at,schema_version,account_sequence,payload)
                          VALUES (:e,:t,:s,:a,:n,:c,:ts,:ts,1,:q,CAST(:p AS jsonb))"""),
                  dict(e=event_id, t=etype, s=source, a=account["account_id"], n=account["account_number"], c=account["customer_id"], ts=ts, q=seq, p=json.dumps(payload)))
    return event_id
