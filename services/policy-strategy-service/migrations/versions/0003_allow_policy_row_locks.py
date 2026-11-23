"""Allow runtime policy row locks while keeping policy identities immutable.

PostgreSQL SELECT FOR UPDATE requires UPDATE privilege on at least one column.
Revision ID: 0003
Revises: 0002
"""
from alembic import op

from app.infrastructure.models import SCHEMA

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Row locking does not fire this trigger; actual UPDATEs must still be refused.
    op.execute(f'''CREATE TRIGGER policies_no_update BEFORE UPDATE ON "{SCHEMA}".policies
                   FOR EACH ROW EXECUTE FUNCTION "{SCHEMA}".reject_mutation()''')
    op.execute(f'''
        DO $$ BEGIN
          IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'policy_strategy_user') THEN
            GRANT UPDATE (id) ON "{SCHEMA}".policies TO policy_strategy_user;
          END IF;
        END $$''')


def downgrade() -> None:
    op.execute(f'''
        DO $$ BEGIN
          IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'policy_strategy_user') THEN
            REVOKE UPDATE (id) ON "{SCHEMA}".policies FROM policy_strategy_user;
          END IF;
        END $$''')
    op.execute(f'DROP TRIGGER IF EXISTS policies_no_update ON "{SCHEMA}".policies')
