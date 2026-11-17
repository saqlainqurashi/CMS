"""Clear all data from the shared database EXCEPT the signed-in Super Administrator and the IAM catalog needed to sign in.
Dev/test only (the seed-admin service refuses other environments). One transaction: all or nothing."""
from __future__ import annotations

from sqlalchemy import Engine, text

from seed.config import ConfigError

SCHEMAS = ("public", "iam", "collections", "communication", "delinquency", "policy_strategy")
# IAM tables that are kept: the permission catalog, and the user tables (which are then filtered to one user).
KEEP = {"iam": {"roles", "permissions", "role_permissions", "role_conflicts", "access_scopes",
                "users", "user_roles", "user_access_scopes"}}
SUPER_ROLE = "SUPER_ADMIN"


def clear_database(engine: Engine, *, keep_subject: str) -> dict:
    """Returns {"tables": n, "users_removed": n}. Raises ConfigError (nothing changed) if the user to keep is not a Super Administrator."""
    with engine.begin() as c:
        row = c.execute(text(
            "select u.id, u.username from iam.users u join iam.user_roles ur on ur.user_id = u.id join iam.roles r on r.id = ur.role_id "
            "where u.external_identity_id = :uid and r.code = :role and u.status = 'ACTIVE'"), {"uid": keep_subject, "role": SUPER_ROLE}).first()
        if not row:
            raise ConfigError("The signed-in user is not an active Super Administrator, so nothing was cleared.")
        uid = row[0]
        tables = [(s, t) for s, t in c.execute(text(
            "select schemaname, tablename from pg_tables where schemaname = any(:s) and tablename not like 'alembic\\_version%' order by 1,2"),
            {"s": list(SCHEMAS)}) if t not in KEEP.get(s, set())]
        c.execute(text("TRUNCATE " + ", ".join(f'"{s}"."{t}"' for s, t in tables) + ""))
        # The kept user rows may point at other users (created_by / updated_by); detach before removing them.
        c.execute(text("update iam.users set created_by = null, updated_by = null where id = :u"), {"u": uid})
        c.execute(text("delete from iam.user_roles where user_id <> :u"), {"u": uid})
        c.execute(text("delete from iam.user_access_scopes where user_id <> :u"), {"u": uid})
        removed = c.execute(text("delete from iam.users where id <> :u"), {"u": uid}).rowcount
        c.execute(text("insert into iam.audit_logs (actor_type, actor_ref, action, outcome, details) "
                       "values ('USER', :ref, 'seed.database_cleared', 'SUCCESS', cast(:d as jsonb))"),
                  {"ref": str(uid), "d": '{"kept_user": "%s"}' % row[1]})
    return {"tables": len(tables), "users_removed": removed}
