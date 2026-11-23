"""allow deleting a policy that has no versions left (a never-submitted draft that was abandoned)

A policy identity can still never be deleted while ANY version exists: submitted, approved, active and retired versions are
immutable history, and versions can only be deleted while DRAFT. The append-only ledgers keep the record of the deletion.

Revision ID: 0002
Revises: 0001
"""
from alembic import op

from app.infrastructure.models import SCHEMA

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(f'DROP TRIGGER IF EXISTS policies_no_delete ON "{SCHEMA}".policies')
    op.execute(f"""
        CREATE FUNCTION "{SCHEMA}".guard_policy_delete() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF EXISTS (SELECT 1 FROM "{SCHEMA}".policy_versions WHERE policy_id = OLD.id) THEN
                RAISE EXCEPTION 'a policy with versions cannot be deleted' USING ERRCODE = 'insufficient_privilege';
            END IF;
            RETURN OLD;
        END $$""")
    op.execute(f"""CREATE TRIGGER policies_no_delete BEFORE DELETE ON "{SCHEMA}".policies
                   FOR EACH ROW EXECUTE FUNCTION "{SCHEMA}".guard_policy_delete()""")
    op.execute(f"""
        DO $$ BEGIN
          IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'policy_strategy_user') THEN
            GRANT DELETE ON "{SCHEMA}".policies TO policy_strategy_user;
          END IF;
        END $$""")


def downgrade() -> None:
    op.execute(f"""
        DO $$ BEGIN
          IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'policy_strategy_user') THEN
            REVOKE DELETE ON "{SCHEMA}".policies FROM policy_strategy_user;
          END IF;
        END $$""")
    op.execute(f'DROP TRIGGER IF EXISTS policies_no_delete ON "{SCHEMA}".policies')
    op.execute(f'DROP FUNCTION IF EXISTS "{SCHEMA}".guard_policy_delete()')
    op.execute(f"""CREATE TRIGGER policies_no_delete BEFORE DELETE ON "{SCHEMA}".policies
                   FOR EACH ROW EXECUTE FUNCTION "{SCHEMA}".reject_mutation()""")
