"""Username/password login."""
import pytest

from tests.conftest import PASSWORD

pytestmark = pytest.mark.db
LOGIN = "/api/v1/auth/login"


def login(client, username, password):
    return client.post(LOGIN, json={"username": username, "password": password})


def test_login_returns_working_token(w, admin):
    r = login(w.client, admin.username, PASSWORD)
    assert r.status_code == 200 and r.json()["token_type"] == "bearer"
    me = w.client.get("/api/v1/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"})
    assert me.status_code == 200


def test_username_is_case_insensitive(w, admin):
    assert login(w.client, admin.username.upper(), PASSWORD).status_code == 200


@pytest.mark.parametrize("username,password", [("sysadmin1", "wrong-password"), ("nobody", PASSWORD)])
def test_bad_credentials_are_indistinguishable(w, admin, username, password):
    r = login(w.client, username, password)
    assert r.status_code == 401 and r.json()["error"]["message"] == "Invalid username or password"


def test_inactive_user_cannot_login(w):
    u = w.user("gone1", status="INACTIVE")
    assert login(w.client, u.username, PASSWORD).status_code == 401


def test_user_without_password_cannot_login(w):
    u = w.user("nopass1")
    u.password_hash = None
    w.db.commit()
    assert login(w.client, u.username, "").status_code == 422  # empty password rejected by validation
    assert login(w.client, u.username, PASSWORD).status_code == 401


def test_failed_login_is_audited(w, admin):
    login(w.client, admin.username, "wrong-password")
    r = w.client.get("/api/v1/audit-logs?action=auth.login_failed", headers=w.h(admin))
    assert r.status_code == 200 and r.json()["items"]


def test_admin_can_create_user_with_password(w, admin):
    body = {"username": "newagent1", "display_name": "New Agent", "email": "newagent1@example.invalid",
            "password": "initial-password-1"}
    assert w.client.post("/api/v1/users", json=body, headers=w.h(admin)).status_code == 201
    assert login(w.client, "newagent1", "initial-password-1").status_code == 200


# ---------------------------------------------------------------- change own password
PWD = "/api/v1/me/password"


def _token(w, username, password):
    return {"Authorization": f"Bearer {login(w.client, username, password).json()['access_token']}"}


def test_change_password_then_login_with_new(w, admin):
    h = _token(w, admin.username, PASSWORD)
    r = w.client.post(PWD, headers=h, json={"current_password": PASSWORD, "new_password": "a-brand-new-passphrase"})
    assert r.status_code == 204
    assert login(w.client, admin.username, PASSWORD).status_code == 401
    assert login(w.client, admin.username, "a-brand-new-passphrase").status_code == 200


def test_change_password_requires_correct_current_password(w, admin):
    h = _token(w, admin.username, PASSWORD)
    r = w.client.post(PWD, headers=h, json={"current_password": "not-it-at-all", "new_password": "a-brand-new-passphrase"})
    assert r.status_code == 403 and "incorrect" in r.json()["error"]["message"]
    assert login(w.client, admin.username, PASSWORD).status_code == 200  # unchanged


@pytest.mark.parametrize("new,expected", [("short", "10-128"), (PASSWORD, "different")])
def test_change_password_enforces_policy(w, admin, new, expected):
    h = _token(w, admin.username, PASSWORD)
    r = w.client.post(PWD, headers=h, json={"current_password": PASSWORD, "new_password": new})
    assert r.status_code == 400 and expected in r.json()["error"]["message"]


def test_change_password_needs_authentication(w):
    r = w.client.post(PWD, json={"current_password": "x", "new_password": "y" * 12})
    assert r.status_code == 401


def test_change_password_is_audited_without_the_password(w, admin):
    h = _token(w, admin.username, PASSWORD)
    w.client.post(PWD, headers=h, json={"current_password": PASSWORD, "new_password": "a-brand-new-passphrase"})
    from sqlalchemy import select

    from app.domain.models import AuditLog

    rows = w.db.scalars(select(AuditLog).where(AuditLog.action == "auth.password_changed")).all()
    assert len(rows) == 1 and "passphrase" not in str(rows[0].details)
