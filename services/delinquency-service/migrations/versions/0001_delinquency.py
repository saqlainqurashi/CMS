"""Owned delinquency state, immutable history, inbox, outbox and operational ledgers."""

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from alembic import op

revision = "0001_delinquency"
down_revision = None
branch_labels = None
depends_on = None


def schema():
    spec = spec_from_file_location("delinquency_initial_schema", Path(__file__).parents[1] / "initial_schema.py")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.metadata


def upgrade():
    schema().create_all(op.get_bind())
    op.execute("""CREATE FUNCTION delinquency.reject_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'append-only delinquency record'; END $$""")
    for name in ("delinquency_history", "delinquency_audit_logs", "event_outbox"):
        op.execute(
            f"CREATE TRIGGER immutable_{name} BEFORE UPDATE OR DELETE ON delinquency.{name} FOR EACH ROW EXECUTE FUNCTION delinquency.reject_mutation()"
        )


def downgrade():
    schema().drop_all(op.get_bind())
    op.execute("DROP FUNCTION delinquency.reject_mutation()")
