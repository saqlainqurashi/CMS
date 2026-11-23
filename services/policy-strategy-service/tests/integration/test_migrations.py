"""Migrations on a clean database, and the runtime role's least-privilege grants."""
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError

from tests.conftest import ADMIN_URL, SERVICE

pytestmark = pytest.mark.db


def test_upgrade_downgrade_upgrade_and_grants():
    from alembic import command
    from alembic.config import Config

    if not ADMIN_URL:
        pytest.skip("TEST_DATABASE_URL not set")
    name = "policy_migr_test_x1"
    admin = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    url = make_url(ADMIN_URL).set(database=name).render_as_string(hide_password=False)
    created_role = False
    with admin.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        c.execute(text(f'CREATE DATABASE "{name}"'))
        if not c.scalar(text("SELECT 1 FROM pg_roles WHERE rolname='policy_strategy_user'")):
            c.execute(text("CREATE ROLE policy_strategy_user NOLOGIN"))
            created_role = True
    try:
        cfg = Config(str(SERVICE / "alembic.ini"))
        cfg.set_main_option("script_location", str(SERVICE / "migrations"))
        cfg.attributes["url"] = url
        command.upgrade(cfg, "head")
        command.downgrade(cfg, "base")
        command.upgrade(cfg, "head")
        eng = create_engine(url)
        with eng.connect() as c:
            tables = {r[0] for r in c.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='policy_strategy'"))}
            assert {"policies", "policy_versions", "policy_rules", "policy_approval_requests", "policy_approval_history", "policy_activations",
                    "strategy_definitions", "strategy_decisions", "simulation_runs", "policy_audit_logs"} <= tables
            fks = c.execute(text("""SELECT count(*) FROM information_schema.table_constraints tc JOIN information_schema.constraint_column_usage u
                                    ON tc.constraint_name=u.constraint_name WHERE tc.constraint_type='FOREIGN KEY' AND tc.table_schema='policy_strategy'
                                    AND u.table_schema<>'policy_strategy'""")).scalar()
            assert fks == 0                                              # no foreign keys into other services' schemas
            c.execute(text("GRANT USAGE ON SCHEMA policy_strategy TO policy_strategy_user"))
            c.commit()
            c.execute(text("""INSERT INTO policy_strategy.policies (id, policy_code, category, created_by)
                              VALUES ('00000000-0000-0000-0000-000000000001', 'TEST_ROW_LOCK', 'ELIGIBILITY',
                                      '00000000-0000-0000-0000-000000000002')"""))
            c.execute(text("SET ROLE policy_strategy_user"))
            c.commit()
            granted = lambda t, p: c.scalar(text(f"SELECT has_table_privilege('policy_strategy.{t}', '{p}')"))  # noqa: E731
            for t in ("policy_audit_logs", "policy_approval_history", "policy_activations", "strategy_decisions", "simulation_runs"):
                assert granted(t, "INSERT") and granted(t, "SELECT") and not granted(t, "UPDATE") and not granted(t, "DELETE")
            assert granted("policy_versions", "UPDATE") and not granted("policies", "UPDATE")
            # DELETE on policies is granted only so an abandoned never-submitted draft can be removed; a trigger refuses it
            # while ANY version exists (see test_workflow), and identities can never be edited
            assert granted("policies", "DELETE")
            assert c.scalar(text("SELECT has_column_privilege('policy_strategy.policies', 'id', 'UPDATE')"))
            # Exercise the same ORM lock used by submit/edit/approve/activate, as the actual runtime role.
            from uuid import UUID

            from sqlalchemy.orm import Session

            from app.application.policy_service import lock_policy

            with Session(bind=c) as session:
                assert lock_policy(session, UUID("00000000-0000-0000-0000-000000000001")).policy_code == "TEST_ROW_LOCK"
            for statement in ("UPDATE policy_strategy.policies SET id = gen_random_uuid()",
                              "UPDATE policy_strategy.policies SET policy_code = 'EDITED'"):
                with pytest.raises(DBAPIError) as error, c.begin_nested():
                    c.execute(text(statement))
                assert error.value.orig.sqlstate == "42501"
            with pytest.raises(DBAPIError):
                c.execute(text("CREATE TABLE policy_strategy.evil (id int)"))     # runtime role has no DDL
        eng.dispose()
    finally:
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
            if created_role:
                c.execute(text("DROP OWNED BY policy_strategy_user"))
                c.execute(text("DROP ROLE policy_strategy_user"))
        admin.dispose()
