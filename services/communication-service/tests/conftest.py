"""PostgreSQL integration harness. Every run creates/drops its own database, never development data."""

import copy
import os
import uuid
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import jwt
import pytest
from alembic import command
from alembic.config import Config
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.core.exceptions import AuthorizationUnavailable
from app.core.security import TokenService
from app.infrastructure.context import Context
from app.infrastructure.models import Base, Preference, Template, Version
from app.main import create_app

SECRET = "communication-test-secret-at-least-32-chars"
USER = uuid.uuid4()
OTHER = uuid.uuid4()
CASE = uuid.uuid4()
CASE2 = uuid.uuid4()
CUSTOMER = "SYN-CUSTOMER-TEST"
NOW = datetime(2026, 11, 9, 6, 0, tzinfo=UTC)  # Monday 11:00 Karachi
ALL_PERMISSIONS = {
    f"communication.{p}": None
    for p in [
        "read",
        "create",
        "schedule",
        "cancel",
        "retry",
        "preferences.manage",
        "template.read",
        "template.manage",
        "template.approve",
        "report.read",
        "audit.read",
    ]
}


class FakeIam:
    def __init__(self):
        self.denied = False
        self.unavailable = False
        self.permissions = dict(ALL_PERMISSIONS)

    def my_access(self, token):
        if self.unavailable:
            raise AuthorizationUnavailable("Authorization unavailable")
        claims = jwt.decode(token, SECRET, algorithms=["HS256"], audience="bank-cms-iam")
        return SimpleNamespace(user_id=uuid.UUID(claims["sub"]), permissions=self.permissions)

    def check(self, *, user_id, permission, resource):
        if self.unavailable:
            raise AuthorizationUnavailable("Authorization unavailable")
        allowed = not self.denied and permission in self.permissions
        if resource:
            allowed = allowed and resource["assigned_user_id"] == str(user_id)
        return SimpleNamespace(allowed=allowed)


class FakeCollections:
    def __init__(self):
        self.data = {
            "schema_version": 1,
            "case_id": str(CASE),
            "status": "OPEN",
            "business_date": "2026-11-09",
            "account": {"account_id": str(uuid.uuid4()), "account_number": "SYN-TEST-1234", "product_category": "PERSONAL_LOAN"},
            "customer": {"customer_id": str(uuid.uuid4()), "customer_ref": CUSTOMER},
            "ownership": {"assigned_user_id": str(USER), "assigned_team_id": "TEAM-001", "portfolio_id": "ALL", "branch_id": "B1", "region_id": "R1"},
            "financial": {"dpd": 12, "overdue_amount": "1500.00"},
            "ptps": [],
        }

    def case(self, case_id):
        data = copy.deepcopy(self.data)
        data["case_id"] = str(case_id)
        if str(case_id) == str(CASE2):
            data["ownership"]["assigned_user_id"] = str(OTHER)
        return data


@pytest.fixture(scope="session")
def test_url():
    admin_url = os.environ.get("TEST_DATABASE_URL")
    if not admin_url:
        pytest.skip("TEST_DATABASE_URL required: disposable PostgreSQL integration tests")
    name = "communication_test_" + uuid.uuid4().hex[:12]
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    url = make_url(admin_url).set(database=name).render_as_string(hide_password=False)
    os.environ.update(
        DATABASE_URL=url,
        JWT_SECRET_KEY=SECRET,
        CONTENT_ENCRYPTION_KEY=Fernet.generate_key().decode(),
        WEBHOOK_SECRET="communication-test-webhook-secret-32-chars",
        APP_ENV="test",
    )
    from app.core.config import get_settings

    get_settings.cache_clear()
    cfg = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    cfg.attributes["url"] = url
    cfg.set_main_option("script_location", str(Path(__file__).parents[1] / "migrations"))
    command.upgrade(cfg, "head")
    yield url
    with admin.connect() as c:
        c.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
    admin.dispose()


@pytest.fixture
def ctx(test_url, monkeypatch):
    settings = Settings(
        _env_file=None,
        database_url=test_url,
        jwt_secret_key=SECRET,
        content_encryption_key=Fernet.generate_key().decode(),
        webhook_secret="communication-test-webhook-secret-32-chars",
        app_env="test",
        event_service_subjects=["svc-test"],
    )
    engine = create_engine(test_url)
    with engine.begin() as c:
        c.execute(text("TRUNCATE " + ",".join("communication." + t.name for t in Base.metadata.sorted_tables) + " CASCADE"))
    ctx = Context(
        settings,
        sessionmaker(engine, expire_on_commit=False),
        TokenService(SECRET),
        FakeIam(),
        FakeCollections(),
        Fernet(settings.content_encryption_key.encode()),
    )
    monkeypatch.setattr("app.service.now", lambda: NOW)
    monkeypatch.setattr("app.worker.now", lambda: NOW)
    monkeypatch.setattr("app.api.now", lambda: NOW)
    yield ctx
    engine.dispose()


@pytest.fixture
def client(ctx):
    return TestClient(create_app(ctx.settings, ctx), raise_server_exceptions=True)


def headers(user=USER):
    token = jwt.encode({"sub": str(user), "iss": "bank-cms-iam", "aud": "bank-cms-iam", "exp": 4102444800}, SECRET, algorithm="HS256")
    return {"Authorization": "Bearer " + token}


@pytest.fixture
def setup_message(ctx):
    def setup(channel="SMS", status="ACTIVE", purpose="OVERDUE_REMINDER"):
        with ctx.sessions.begin() as db:
            t = Template(id=uuid.uuid4(), code="REMINDER_" + channel, name="Development reminder", purpose=purpose, channel=channel)
            db.add(t)
            db.flush()
            v = Version(
                template_id=t.id,
                version=1,
                body="Development notice for {account_masked}. {help_reference}.",
                subject="Notice" if channel == "EMAIL" else "",
                html_body="",
                allowed_variables=["account_masked", "help_reference"],
                status=status,
                created_by=str(OTHER),
            )
            p = Preference(
                id=uuid.uuid4(),
                customer_ref=CUSTOMER,
                channel=channel,
                address_ciphertext=ctx.seal("+920001234567" if channel == "SMS" else "synthetic@example.invalid"),
                consent=True,
                verified=True,
                suppressed=False,
                source="test-fixture",
                updated_by=str(USER),
                updated_at=NOW,
            )
            db.add_all([v, p])
        return {
            "case_id": str(CASE),
            "template_id": str(t.id),
            "template_version": 1,
            "channel": channel,
            "idempotency_key": "test-key-" + uuid.uuid4().hex,
            "notification_ref": "notification-1",
        }

    return setup
