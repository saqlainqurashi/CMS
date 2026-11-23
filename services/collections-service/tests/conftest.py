"""Test harness.

Integration tests run against DISPOSABLE resources that the suite creates and drops itself:

* a PostgreSQL database holding (a) the banking tables loaded by the repo's own seeder (`python -m seed.cli run --profile small`)
  and (b) the Collections schema built by this service's Alembic migrations;
* a second disposable database + a REAL Identity & Access Service process (started with its own virtualenv, migrated and seeded
  with the repo's IAM seed package and demo users).

    export TEST_DATABASE_URL=postgresql+psycopg://<superuser>:<pw>@127.0.0.1:5432/postgres     # a role allowed to CREATE DATABASE
    .venv/bin/pytest

Without TEST_DATABASE_URL (or without the sibling virtualenvs) DB / IAM tests are skipped, loudly. No development database is touched.
Business time is explicit: tests use a controllable FixedClock, never the wall clock.
"""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
import uuid
from datetime import date
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[3]
SERVICE = Path(__file__).resolve().parents[1]
IAM_DIR = ROOT / "services" / "identity-access-service"
SEED_DIR = ROOT / "data_seed"
IAM_PY = IAM_DIR / ".venv" / "bin" / "python"
SEED_PY = SEED_DIR / ".venv" / "bin" / "python"

ADMIN_URL = os.environ.get("TEST_DATABASE_URL")
SUFFIX = uuid.uuid4().hex[:10]
DB_NAME, IAM_DB_NAME = f"collections_test_{SUFFIX}", f"iam_test_{SUFFIX}"
SECRET = "test-secret-key-0123456789-abcdefghijklmnop"
AS_OF = date(2026, 11, 6)
RUN_ID = f"small-n100-seed42-{AS_OF:%Y%m%d}"
DEMO_PASSWORD = "DemoPass!2345"

from sqlalchemy.engine import make_url  # noqa: E402

if ADMIN_URL:
    TEST_URL = make_url(ADMIN_URL).set(database=DB_NAME).render_as_string(hide_password=False)
    IAM_URL = make_url(ADMIN_URL).set(database=IAM_DB_NAME).render_as_string(hide_password=False)
else:
    TEST_URL = IAM_URL = "postgresql+psycopg://unused@127.0.0.1:1/unused"

os.environ.update({
    "APP_ENV": "test", "DATABASE_URL": TEST_URL, "DATABASE_SCHEMA": "collections", "JWT_SECRET_KEY": SECRET,
    "BANKING_RUN_ID": RUN_ID, "BUSINESS_DATE_MODE": "fixed", "BUSINESS_AS_OF_DATE": AS_OF.isoformat(),
})

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.orm import Session, sessionmaker  # noqa: E402

from app.application.common import AppContext  # noqa: E402
from app.core.clock import FixedClock  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.core.security import TokenService  # noqa: E402
from app.domain.policy import CollectionPolicy  # noqa: E402
from app.infrastructure.banking.postgres import PostgresBankingAdapter  # noqa: E402
from app.infrastructure.iam.client import IamClient  # noqa: E402
from app.main import create_app  # noqa: E402


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _plain(url: str) -> str:
    return url.replace("postgresql+psycopg://", "postgresql://")


def _need(path: Path, why: str) -> None:
    if not path.exists():
        pytest.skip(f"{why} not found at {path}")


# ------------------------------------------------------------------------------------------------------- databases
@pytest.fixture(scope="session")
def _database():
    if not ADMIN_URL:
        pytest.skip("TEST_DATABASE_URL not set: DB tests need a disposable PostgreSQL (see tests/conftest.py)")
    _need(SEED_PY, "data_seed virtualenv")
    admin = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{DB_NAME}"'))
    env = {**os.environ, "DATABASE_URL": _plain(TEST_URL)}
    r = subprocess.run([str(SEED_PY), "-m", "seed.cli", "run", "--profile", "small", "--seed", "42", "--as-of-date", AS_OF.isoformat(),
                        "--skip-validate"], cwd=SEED_DIR, env=env, capture_output=True, text=True, timeout=600)
    if r.returncode != 0:
        pytest.fail(f"banking seed failed:\n{r.stdout[-800:]}\n{r.stderr[-800:]}")
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(SERVICE / "alembic.ini"))
    cfg.set_main_option("script_location", str(SERVICE / "migrations"))
    cfg.attributes["url"] = TEST_URL
    command.upgrade(cfg, "head")
    yield TEST_URL
    from app.core.database import get_banking_engine, get_engine

    get_engine().dispose()
    get_banking_engine().dispose()
    with admin.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{DB_NAME}" WITH (FORCE)'))
    admin.dispose()


COLLECTIONS_TABLES = ("case_audit_logs", "case_status_history", "case_assignments", "case_tasks", "promises_to_pay",
                      "collection_interactions", "escalations", "collection_cases", "processed_events", "account_event_state",
                      "event_consumer_state", "team_routing_rules")


@pytest.fixture(scope="session")
def engine(_database):
    from app.core.database import get_engine

    return get_engine()


@pytest.fixture
def factory(engine) -> sessionmaker[Session]:
    """Clean Collections tables before every test (append-only tables bypass the trigger via TRUNCATE); routing rules re-seeded."""
    with engine.begin() as c:
        c.execute(text("TRUNCATE " + ", ".join(f"collections.{t}" for t in COLLECTIONS_TABLES) + " RESTART IDENTITY CASCADE"))
        c.execute(text("ALTER SEQUENCE collections.case_number_seq RESTART WITH 1"))
    from app.cli import DEV_ROUTES
    from app.infrastructure.models import TeamRoutingRule

    f = sessionmaker(bind=engine, expire_on_commit=False)
    with f() as db:
        for prio, city, cat, team, branch, region, desc in DEV_ROUTES:
            db.add(TeamRoutingRule(priority=prio, city=city, product_category=cat, team_id=team, branch_id=branch, region_id=region,
                                   description=desc))
        db.commit()
    return f


@pytest.fixture
def db(factory):
    with factory() as s:
        yield s


# --------------------------------------------------------------------------------------------------------------- IAM
@pytest.fixture(scope="session")
def iam_url(_database):
    _need(IAM_PY, "IAM virtualenv")
    admin = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{IAM_DB_NAME}"'))
    # IAM's own .env (dev credentials!) is read from its working directory, so EVERY URL-like setting is pinned to the disposable DB
    iam_env = {**os.environ, "APP_ENV": "development", "DATABASE_URL": IAM_URL, "MIGRATION_DATABASE_URL": IAM_URL,
               "DATABASE_SCHEMA": "iam", "JWT_SECRET_KEY": SECRET,
               "SERVICE_SUBJECTS": "svc-collections-service,svc-policy-strategy-service", "IAM_DATABASE_URL": IAM_URL, "DEMO_USER_PASSWORD": DEMO_PASSWORD,
               "AUTHZ_CACHE_TTL_SECONDS": "0"}
    for cmd, cwd in ((["-m", "alembic", "upgrade", "head"], IAM_DIR),):
        r = subprocess.run([str(IAM_PY), *cmd], cwd=cwd, env=iam_env, capture_output=True, text=True, timeout=120)
        assert r.returncode == 0, r.stderr[-800:]
    r = subprocess.run([str(SEED_PY), "-m", "seed.cli", "identity", "seed", "--demo-users"], cwd=SEED_DIR, env=iam_env,
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0 and "Demo users seeded" in r.stdout, r.stdout[-500:] + r.stderr[-500:]
    port = _free_port()
    proc = subprocess.Popen([str(IAM_PY), "-m", "uvicorn", "app.main:factory", "--factory", "--host", "127.0.0.1", "--port", str(port)],
                            cwd=IAM_DIR, env=iam_env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}"
    for _ in range(80):
        try:
            if httpx.get(f"{url}/api/v1/health/ready", timeout=1).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.25)
    else:
        proc.kill()
        pytest.fail("IAM service did not become ready")
    yield url
    proc.terminate()
    proc.wait(timeout=10)
    with admin.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{IAM_DB_NAME}" WITH (FORCE)'))
    admin.dispose()


@pytest.fixture(scope="session")
def tokens():
    return TokenService(SECRET, leeway=0, service_subject="svc-collections-service")


# ----------------------------------------------------------------------------------------------------- app + clock
@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(AS_OF)


@pytest.fixture
def settings(_database) -> Settings:
    return Settings()  # type: ignore[call-arg]


@pytest.fixture
def banking(engine):
    from app.core.database import get_banking_engine

    return PostgresBankingAdapter(get_banking_engine(), schema="public", run_id=RUN_ID, timezone="Asia/Karachi")


@pytest.fixture
def app_ctx(settings, clock, banking, iam_url, tokens) -> AppContext:
    return AppContext(settings=settings, policy=CollectionPolicy.from_settings(settings), clock=clock, banking=banking,
                      iam=IamClient(iam_url, tokens, timeout=5.0))


@pytest.fixture
def client(settings, app_ctx, tokens, factory):
    return TestClient(create_app(settings, ctx=app_ctx, tokens=tokens), raise_server_exceptions=False)


# ------------------------------------------------------------------------------------------------------- identities
class Users:
    def __init__(self, iam_url: str):
        self._url = iam_url
        self.token: dict[str, str] = {}
        self.id: dict[str, str] = {}

    def login(self, username: str) -> str:
        if username not in self.token:
            r = httpx.post(f"{self._url}/api/v1/auth/login", json={"username": username, "password": DEMO_PASSWORD}, timeout=10)
            assert r.status_code == 200, r.text
            self.token[username] = r.json()["access_token"]
            me = httpx.get(f"{self._url}/api/v1/me", headers={"Authorization": f"Bearer {self.token[username]}"}, timeout=10)
            self.id[username] = me.json()["user_id"]
        return self.token[username]

    def h(self, username: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.login(username)}"}

    def uid(self, username: str) -> uuid.UUID:
        self.login(username)
        return uuid.UUID(self.id[username])


@pytest.fixture(scope="session")
def users(iam_url) -> Users:
    return Users(iam_url)


# --------------------------------------------------------------------------------------------------- case factories
@pytest.fixture
def make_case(factory, app_ctx):
    """Open a case for an eligible seeded account (optionally in a given team) using the real service code path."""
    from app.application import case_service
    from app.domain.enums import OpeningSource
    from app.infrastructure.events.ingestor import SYSTEM_CTX

    def _make(team: str | None = "TEAM-001", *, index: int = 0, account_id=None):
        accounts = app_ctx.banking.list_eligible_accounts(AS_OF, limit=500)
        from app.domain.routing import match_route

        with factory() as db:
            rules = case_service.routing_rules(db)
        picked = []
        for a in accounts:
            if account_id is not None and a.account_id != account_id:
                continue
            t = match_route(rules, bank_branch_code=a.bank_branch_code, city=a.city, product_category=a.product_category, dpd=a.dpd)
            if team is None or (t and t.team_id == team):
                picked.append(a)
        assert picked, f"no eligible seeded account routed to {team}"
        snap = picked[index]
        with factory() as db:
            case, how = case_service.open_case_from_snapshot(db, app_ctx, snap, SYSTEM_CTX, source=OpeningSource.SNAPSHOT, as_of=AS_OF)
            db.commit()
            assert how == "created"
            return case.case_id, snap

    return _make


# ------------------------------------------------------------------------------------------------- upstream sandbox
class Upstream:
    """Plays the BANK: posts payments / reversals / delinquency snapshots / events into the (disposable) banking tables, as an upstream
    system would. Everything is removed again at teardown."""

    def __init__(self, engine):
        self.e = engine
        self._undo: list[tuple[str, str, object]] = []

    def _exec(self, sql: str, params: dict) -> None:
        with self.e.begin() as c:
            c.execute(text(sql), params)

    def post_payment(self, account_id, amount, *, effective: date, posted_at, status="POSTED", channel="BRANCH") -> uuid.UUID:
        tid = uuid.uuid4()
        failure = "INSUFFICIENT_FUNDS" if status == "FAILED" else None
        posted = posted_at if status == "POSTED" else None
        self._exec("""INSERT INTO public.payment_transactions (transaction_id, account_id, txn_type, status, amount, currency, channel,
                      initiated_at, posted_at, effective_date, failure_reason, payment_context, idempotency_key)
                      VALUES (:t, :a, 'PAYMENT', :s, :amt, 'PKR', :ch, :ini, :pa, :eff, :fr, 'REGULAR', :k)""",
                   dict(t=tid, a=account_id, s=status, amt=amount, ch=channel, ini=posted_at, pa=posted,
                        eff=effective if status == "POSTED" else None, fr=failure, k=f"test:{tid}"))
        self._undo.append(("payment_transactions", "transaction_id", tid))
        return tid

    def reverse_payment(self, original, account_id, amount, *, posted_at) -> uuid.UUID:
        rid = uuid.uuid4()
        self._exec("""INSERT INTO public.payment_transactions (transaction_id, account_id, txn_type, status, amount, currency, channel,
                      initiated_at, posted_at, effective_date, reverses_transaction_id, reversal_reason, payment_context, idempotency_key)
                      VALUES (:t, :a, 'REVERSAL', 'POSTED', :amt, 'PKR', 'BRANCH', :pa, :pa, :eff, :o, 'CHEQUE_BOUNCED', 'REGULAR', :k)""",
                   dict(t=rid, a=account_id, amt=amount, pa=posted_at, eff=posted_at.date(), o=original, k=f"test:{rid}"))
        self._undo.append(("payment_transactions", "transaction_id", rid))
        return rid

    def set_delinquency(self, account_id, on: date, *, dpd: int, bucket: str, overdue, eligible: bool, reason="TRANSITION") -> None:
        sid = uuid.uuid4()
        self._exec("""INSERT INTO public.delinquency_snapshots (snapshot_id, account_id, snapshot_date, snapshot_reason, dpd, bucket,
                      overdue_amount, overdue_obligation_count, is_collection_eligible, policy_version)
                      VALUES (:i, :a, :d, :r, :dpd, :b, :o, :n, :el, 'TEST-UPSTREAM')""",
                   dict(i=sid, a=account_id, d=on, r=reason, dpd=dpd, b=bucket, o=overdue, n=1 if dpd else 0, el=eligible))
        self._undo.append(("delinquency_snapshots", "snapshot_id", sid))

    def cure(self, account_id, on: date) -> None:
        self.set_delinquency(account_id, on, dpd=0, bucket="CURRENT", overdue=0, eligible=False)

    def emit_event(self, account_id, account_number, customer_id, etype, *, sequence: int, delivered_at, event_id: str | None = None,
                   twice: bool = False) -> str:
        eid = event_id or f"EVT-TEST-{uuid.uuid4().hex[:12]}"
        self._exec("""INSERT INTO public.banking_events (event_id, event_type, source_system, account_id, account_number, customer_id,
                      occurred_at, recorded_at, schema_version, account_sequence, payload)
                      VALUES (:e, :t, 'TEST', :a, :n, :c, :ts, :ts, 1, :s, '{}'::jsonb)""",
                   dict(e=eid, t=etype, a=account_id, n=account_number, c=customer_id, ts=delivered_at, s=sequence))
        for attempt in (1, 2) if twice else (1,):
            self._exec("""INSERT INTO public.event_delivery_status (delivery_id, event_id, attempt_no, delivered_at, delivery_status, is_duplicate)
                          VALUES (:d, :e, :n, :ts, :st, :dup)""",
                       dict(d=uuid.uuid4(), e=eid, n=attempt, ts=delivered_at, st="DUPLICATE" if attempt == 2 else "DELIVERED",
                            dup=attempt == 2))
        self._undo.append(("banking_events", "event_id", eid))
        return eid

    def restore(self) -> None:
        with self.e.begin() as c:
            for table, col, val in reversed(self._undo):
                if table == "banking_events":
                    c.execute(text("DELETE FROM public.event_delivery_status WHERE event_id = :v"), {"v": val})
                c.execute(text(f"DELETE FROM public.{table} WHERE {col} = :v"), {"v": val})  # noqa: S608
        self._undo.clear()


@pytest.fixture
def upstream(engine):
    u = Upstream(engine)
    yield u
    u.restore()


def pytest_configure(config):  # noqa: D103
    sys.path.insert(0, str(SERVICE))
