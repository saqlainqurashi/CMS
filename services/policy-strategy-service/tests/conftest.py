"""Test harness.

Integration tests run against DISPOSABLE resources the suite creates and drops itself:

* a PostgreSQL database holding the `policy_strategy` schema built by this service's Alembic migrations;
* a second disposable database + a REAL Identity & Access Service process (started with its own virtualenv, migrated and seeded
  with the repo's IAM seed package and demo users) -- so permissions and /authorization/check are the real thing.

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
DB_NAME, IAM_DB_NAME = f"policy_test_{SUFFIX}", f"iam_test_{SUFFIX}"
SECRET = "test-secret-key-0123456789-abcdefghijklmnop"
TODAY = date(2026, 11, 6)
DEMO_PASSWORD = "DemoPass!2345"

from sqlalchemy.engine import make_url  # noqa: E402

if ADMIN_URL:
    TEST_URL = make_url(ADMIN_URL).set(database=DB_NAME).render_as_string(hide_password=False)
    IAM_URL = make_url(ADMIN_URL).set(database=IAM_DB_NAME).render_as_string(hide_password=False)
else:
    TEST_URL = IAM_URL = "postgresql+psycopg://unused@127.0.0.1:1/unused"

os.environ.update({"APP_ENV": "test", "DATABASE_URL": TEST_URL, "DATABASE_SCHEMA": "policy_strategy", "JWT_SECRET_KEY": SECRET,
                   "BUSINESS_DATE_MODE": "fixed", "BUSINESS_AS_OF_DATE": TODAY.isoformat(),
                   "INTERNAL_SERVICE_SUBJECTS": "svc-collections-service", "ALLOW_SYNTHETIC_FIXTURES": "true"})

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.orm import Session, sessionmaker  # noqa: E402

from app.application.common import AppContext  # noqa: E402
from app.core.clock import FixedClock  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.core.security import TokenService  # noqa: E402
from app.infrastructure.iam.client import IamClient  # noqa: E402
from app.main import create_app  # noqa: E402

TABLES = ("policy_approval_history", "policy_activations", "strategy_decisions", "simulation_runs", "policy_audit_logs",
          "policy_approval_requests", "policy_rules", "policy_versions", "policies", "strategy_definitions")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _need(path: Path, why: str) -> None:
    if not path.exists():
        pytest.skip(f"{why} not found at {path}")


@pytest.fixture(scope="session")
def _database():
    if not ADMIN_URL:
        pytest.skip("TEST_DATABASE_URL not set: DB tests need a disposable PostgreSQL (see tests/conftest.py)")
    admin = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{DB_NAME}"'))
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(SERVICE / "alembic.ini"))
    cfg.set_main_option("script_location", str(SERVICE / "migrations"))
    cfg.attributes["url"] = TEST_URL
    command.upgrade(cfg, "head")
    yield TEST_URL
    from app.core.database import get_engine

    get_engine().dispose()
    with admin.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{DB_NAME}" WITH (FORCE)'))
    admin.dispose()


@pytest.fixture(scope="session")
def engine(_database):
    from app.core.database import get_engine

    return get_engine()


@pytest.fixture
def factory(engine) -> sessionmaker[Session]:
    """Clean every table before each test (TRUNCATE bypasses the append-only row triggers)."""
    with engine.begin() as c:
        c.execute(text("TRUNCATE " + ", ".join(f"policy_strategy.{t}" for t in TABLES) + " RESTART IDENTITY CASCADE"))
    return sessionmaker(bind=engine, expire_on_commit=False)


@pytest.fixture
def db(factory):
    with factory() as s:
        yield s


@pytest.fixture(scope="session")
def iam_url(_database):
    _need(IAM_PY, "IAM virtualenv")
    _need(SEED_PY, "data_seed virtualenv")
    admin = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{IAM_DB_NAME}"'))
    iam_env = {**os.environ, "APP_ENV": "development", "DATABASE_URL": IAM_URL, "MIGRATION_DATABASE_URL": IAM_URL, "DATABASE_SCHEMA": "iam",
               "JWT_SECRET_KEY": SECRET, "SERVICE_SUBJECTS": "svc-policy-strategy-service,svc-collections-service", "IAM_DATABASE_URL": IAM_URL,
               "DEMO_USER_PASSWORD": DEMO_PASSWORD, "AUTHZ_CACHE_TTL_SECONDS": "0"}
    r = subprocess.run([str(IAM_PY), "-m", "alembic", "upgrade", "head"], cwd=IAM_DIR, env=iam_env, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-800:]
    r = subprocess.run([str(SEED_PY), "-m", "seed.cli", "identity", "seed", "--demo-users"], cwd=SEED_DIR, env=iam_env, capture_output=True,
                       text=True, timeout=120)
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
    return TokenService(SECRET, leeway=0, service_subject="svc-policy-strategy-service")


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(TODAY)


@pytest.fixture
def settings(_database) -> Settings:
    return Settings()  # type: ignore[call-arg]


@pytest.fixture
def app_ctx(settings, clock, iam_url, tokens) -> AppContext:
    return AppContext(settings=settings, clock=clock, iam=IamClient(iam_url, tokens, timeout=5.0))


@pytest.fixture
def client(settings, app_ctx, tokens, factory):
    return TestClient(create_app(settings, ctx=app_ctx, tokens=tokens), raise_server_exceptions=False)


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


ADMIN, APPROVER = "policyadmin001", "policyapprover001"


def pytest_configure(config):  # noqa: D103
    sys.path.insert(0, str(SERVICE))
