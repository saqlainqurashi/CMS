"""Bootstrap the Super Administrator: seeds the IAM catalog, creates the user with a random password and e-mails it.

Not a demo user: the password is generated here, never stored in the repository, and delivered only by e-mail (or printed
when the operator explicitly asks for it). The IAM service has no change-password flow yet, so `--reset-password` is the
way to rotate it.
"""
from __future__ import annotations

import re
import secrets
import string

from sqlalchemy import Engine, select
from sqlalchemy.dialects.postgresql import insert

from seed.config import ConfigError
from seed.identity import runner

ROLE = "SUPER_ADMIN"
DEV_PASSWORD = "12345678"  # used ONLY when APP_ENV=development (guarded in password_for); below IAM's 10-char policy on purpose: login accepts it


def password_for(app_env: str | None) -> str:
    """Development convenience: a fixed, well-known password. Any other environment gets a random one."""
    return DEV_PASSWORD if (app_env or "").strip().lower() == "development" else generate_password()

USERNAME = re.compile(r"^[a-z0-9][a-z0-9._-]{2,63}$")
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
SYMBOLS = "!@#%^*-_=+"


def generate_password(length: int = 20) -> str:
    """Random, copy-paste friendly (no quotes, spaces, `$`, backslashes), with every character class present."""
    pools = [string.ascii_lowercase, string.ascii_uppercase, string.digits, SYMBOLS]
    chars = [secrets.choice(p) for p in pools] + [secrets.choice("".join(pools)) for _ in range(length - len(pools))]
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)


def credentials_email(username: str, password: str, login_url: str) -> tuple[str, str]:
    body = (
        "A Super Administrator account has been created for the Collect360 Collection Management System.\n\n"
        f"  Sign-in page: {login_url}\n"
        f"  Username:     {username}\n"
        f"  Password:     {password}\n\n"
        "Keep this message private and delete it once the password is stored safely. "
        "If you did not expect it, contact your system owner.\n"
    )
    return "Your Collect360 Super Administrator credentials", body


def create_superadmin(engine: Engine, *, email: str, username: str = "superadmin", display_name: str = "Super Administrator",
                      login_url: str, reset_password: bool = False, send=None, password: str | None = None) -> str:
    """Returns the password (generated unless one is given). `send(to, subject, body)` runs INSIDE the transaction: if delivery fails, nothing is
    committed, so the account never exists with a password nobody received."""
    email = email.strip().lower()
    if not EMAIL.match(email) or len(email) > 254:
        raise ConfigError("Invalid e-mail address.")
    if not USERNAME.match(username):
        raise ConfigError("Username must be 3-64 chars: lowercase letters, digits, '.', '_' or '-'.")
    runner.seed_catalog(engine)  # roles and permissions must exist first; idempotent
    t = runner._tables(engine)
    password = password or generate_password()
    with engine.begin() as conn:
        rid = runner._ids(conn, t["roles"], "code")
        if ROLE not in rid:
            raise ConfigError("SUPER_ADMIN role is missing after seeding the catalog.")
        users = t["users"]
        existing = conn.execute(select(users.c.id).where(users.c.username == username)).scalar_one_or_none()
        if existing and not reset_password:
            raise ConfigError(f"User '{username}' already exists. Use --reset-password to issue a new password and e-mail it.")
        pw_hash = runner._hash_password(password)
        if existing:
            uid = existing
            conn.execute(users.update().where(users.c.id == uid).values(email=email, password_hash=pw_hash, status="ACTIVE"))
        else:
            uid = conn.execute(insert(users).values(
                external_identity_id=username, username=username, display_name=display_name, email=email,
                password_hash=pw_hash).returning(users.c.id)).scalar_one()
        conn.execute(insert(t["user_roles"]).values(user_id=uid, role_id=rid[ROLE], assigned_by=None).on_conflict_do_nothing())
        scope = conn.execute(select(t["access_scopes"].c.id).where(
            (t["access_scopes"].c.scope_type == "GLOBAL"))).scalars().first()
        if scope:
            conn.execute(insert(t["user_access_scopes"]).values(user_id=uid, scope_id=scope).on_conflict_do_nothing())
        conn.execute(insert(t["audit_logs"]).values(
            actor_type="SYSTEM", actor_ref="seed.superadmin", action="seed.superadmin_reset" if existing else "seed.superadmin_create",
            outcome="SUCCESS", details={"username": username}))
        if send:
            send(email, *credentials_email(username, password, login_url))
    return password
