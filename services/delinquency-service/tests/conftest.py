"""Only creates/drops UUID-named disposable databases; never migrates a provided database itself."""

import importlib.util
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parents[3]
SERVICE = ROOT / "services/delinquency-service"
SEED = ROOT / "data_seed"
IAM = ROOT / "services/identity-access-service"
sys.path.insert(0, str(SEED))
SECRET = "disposable-test-only-0123456789-abcdefghijklmnop"
PASSWORD = "test-only-password-1234"
RUN = "small-n100-seed42-20261106"
ADMIN = os.environ.get("TEST_DATABASE_URL")


def run(args, cwd, env):
    result = subprocess.run(args, cwd=cwd, env={**os.environ, **env}, capture_output=True, text=True, timeout=180)
    assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-3000:]


@pytest.fixture(scope="session")
def database():
    if not ADMIN:
        pytest.skip("TEST_DATABASE_URL required; suite creates its own disposable databases")
    name = "delinquency_test_" + uuid4().hex[:12]
    admin = create_engine(ADMIN, isolation_level="AUTOCOMMIT")
    url = make_url(ADMIN).set(database=name).render_as_string(hide_password=False)
    plain = make_url(url).set(drivername="postgresql").render_as_string(hide_password=False)
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    engine = create_engine(url)
    try:
        run(
            [
                str(SEED / ".venv/bin/python"),
                "-m",
                "seed.cli",
                "run",
                "--profile",
                "small",
                "--seed",
                "42",
                "--as-of-date",
                "2026-11-06",
                "--skip-validate",
            ],
            SEED,
            {"DATABASE_URL": plain},
        )
        cfg = Config(str(SERVICE / "alembic.ini"))
        cfg.set_main_option("script_location", str(SERVICE / "migrations"))
        cfg.attributes["url"] = url
        command.upgrade(cfg, "head")
        yield engine, url, cfg
    finally:
        engine.dispose()
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture
def settings(database):
    from app.core.config import Settings

    _, url, _ = database
    return Settings(
        _env_file=None,
        database_url=url,
        banking_database_url=url,
        banking_run_id=RUN,
        jwt_secret_key=SECRET,
        app_env="test",
        internal_identities={
            "svc-delinquency-worker": ["reconcile", "ingest", "replay", "status"],
            "svc-collections-service": ["consume"],
        },
    )


@pytest.fixture
def factory(database):
    engine, _, _ = database
    # All these tables belong to this test suite's database. Truncation never targets supplied/shared databases.
    with engine.begin() as c:
        c.execute(
            text(
                "TRUNCATE delinquency.account_delinquency_state, delinquency.delinquency_history, delinquency.processed_events, "
                "delinquency.event_outbox, delinquency.outbox_acknowledgements, delinquency.event_consumer_state, "
                "delinquency.reconciliation_runs, delinquency.delinquency_audit_logs RESTART IDENTITY CASCADE"
            )
        )
    return sessionmaker(engine)


@pytest.fixture
def banking(database, settings):
    from app.infrastructure.banking.postgres import PostgresBankingAdapter

    return PostgresBankingAdapter(database[0], settings)


@pytest.fixture
def reconciler(factory, banking, settings):
    from app.application.reconciliation import Reconciler

    return Reconciler(factory, banking, settings)


@pytest.fixture(scope="session")
def iam_url(database):
    _, url, _ = database
    env = {
        "DATABASE_URL": url,
        "MIGRATION_DATABASE_URL": url,
        "IAM_DATABASE_URL": url,
        "DATABASE_SCHEMA": "iam",
        "JWT_SECRET_KEY": SECRET,
        "APP_ENV": "test",
        "SERVICE_SUBJECTS": "svc-delinquency-service",
        "AUTHZ_CACHE_TTL_SECONDS": "0",
        "DEMO_USER_PASSWORD": PASSWORD,
    }
    run([str(IAM / ".venv/bin/python"), "-m", "alembic", "upgrade", "head"], IAM, env)
    run([str(SEED / ".venv/bin/python"), "-m", "seed.cli", "identity", "seed", "--demo-users"], SEED, env)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    with open(os.devnull, "w") as sink:
        process = subprocess.Popen(
            [
                str(IAM / ".venv/bin/python"),
                "-m",
                "uvicorn",
                "app.main:factory",
                "--factory",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
            ],
            cwd=IAM,
            env={**os.environ, **env},
            stdout=sink,
            stderr=sink,
        )
        try:
            url = f"http://127.0.0.1:{port}"
            for _ in range(80):
                try:
                    if httpx.get(url + "/api/v1/health/ready", timeout=1).status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(0.1)
            else:
                pytest.fail("Disposable IAM failed to start")
            yield url
        finally:
            process.terminate()
            process.wait(timeout=10)


@pytest.fixture
def client(factory, settings, banking, iam_url):
    from app.main import create_app

    settings.iam_base_url = iam_url
    with TestClient(create_app(settings, factory=factory, banking=banking), raise_server_exceptions=False) as client:
        yield client


@pytest.fixture
def headers(iam_url):
    tokens = {}

    def get(name):
        if name.startswith("svc-"):
            from app.core.security import TokenService

            return {"Authorization": "Bearer " + TokenService(SECRET, service_subject=name).service_token()}
        if name not in tokens:
            r = httpx.post(iam_url + "/api/v1/auth/login", json={"username": name, "password": PASSWORD}, timeout=10)
            assert r.status_code == 200, r.text
            tokens[name] = r.json()["access_token"]
        return {"Authorization": "Bearer " + tokens[name]}

    return get


@pytest.fixture(scope="session")
def golden():
    spec = importlib.util.spec_from_file_location("banking_golden", SEED / "tests/conftest.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
