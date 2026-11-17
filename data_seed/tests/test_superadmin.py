import smtplib

import pytest

from seed import mailer
from seed.config import ConfigError
from seed.identity import superadmin as sa


def test_generated_password_is_strong_and_shell_safe():
    pws = {sa.generate_password() for _ in range(200)}
    assert len(pws) == 200
    for p in pws:
        assert len(p) == 20
        assert any(c.islower() for c in p) and any(c.isupper() for c in p)
        assert any(c.isdigit() for c in p) and any(c in sa.SYMBOLS for c in p)
        assert not set(p) & set("$'\"\\ `")


def test_credentials_email_contains_login_details():
    subject, body = sa.credentials_email("superadmin", "pw-123", "https://cms.example/login")
    assert "Super Administrator" in subject
    assert "superadmin" in body and "pw-123" in body and "https://cms.example/login" in body


@pytest.mark.parametrize("email", ["", "nope", "a@b", "a b@c.de"])
def test_rejects_invalid_email_before_touching_the_database(email):
    with pytest.raises(ConfigError):
        sa.create_superadmin(None, email=email, login_url="x")  # engine is never used


def test_rejects_invalid_username():
    with pytest.raises(ConfigError):
        sa.create_superadmin(None, email="a@b.co", username="Bad Name", login_url="x")


def test_mailer_requires_configuration(monkeypatch):
    for k in ("AWS_SES_USERNAME", "AWS_SES_PASSWORD", "AWS_SES_FROM_EMAIL"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(ConfigError):
        mailer.send_mail("a@b.co", "s", "b")


def test_mailer_never_leaks_credentials(monkeypatch):
    monkeypatch.setenv("AWS_SES_USERNAME", "AKIAUSER")
    monkeypatch.setenv("AWS_SES_PASSWORD", "supersecret")
    monkeypatch.setenv("AWS_SES_FROM_EMAIL", "from@example.com")

    class Boom:
        def __init__(self, *a, **k): ...
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def starttls(self, **k): ...
        def login(self, *a): raise smtplib.SMTPAuthenticationError(535, b"bad supersecret")

    monkeypatch.setattr(mailer.smtplib, "SMTP", Boom)
    with pytest.raises(ConfigError) as err:
        mailer.send_mail("a@b.co", "s", "b")
    assert "supersecret" not in str(err.value) and "AKIAUSER" not in str(err.value)


@pytest.mark.parametrize("env,fixed", [("development", True), (" Development ", True), ("test", False), ("production", False), ("", False), (None, False)])
def test_fixed_password_only_in_development(env, fixed):
    pw = sa.password_for(env)
    assert (pw == "12345678") is fixed
    if not fixed:
        assert len(pw) == 20
