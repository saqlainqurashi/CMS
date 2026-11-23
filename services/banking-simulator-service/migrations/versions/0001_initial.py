"""simulator state + scenario log

Revision ID: 0001
"""
import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None


def upgrade() -> None:
    op.create_table(
        "state",
        sa.Column("run_id", sa.String(80), primary_key=True),
        sa.Column("business_date", sa.Date, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        schema="simulator",
    )
    op.create_table(
        "scenario_log",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("run_id", sa.String(80), nullable=False),
        sa.Column("action", sa.String(40), nullable=False),
        sa.Column("actor", sa.String(100), nullable=False),
        sa.Column("business_date", sa.Date, nullable=False),
        sa.Column("details", sa.JSON, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        schema="simulator",
    )
    op.create_index("ix_scenario_log_run", "scenario_log", ["run_id", "id"], schema="simulator")


def downgrade() -> None:
    op.drop_table("scenario_log", schema="simulator")
    op.drop_table("state", schema="simulator")
