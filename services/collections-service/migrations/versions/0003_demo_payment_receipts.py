"""Store clearly separate demo receipts without writing to banking tables.

Revision ID: 0003
Revises: 0002
"""
import sqlalchemy as sa
from alembic import op

from app.infrastructure.models import SCHEMA

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("promises_to_pay", sa.Column("demo_received_amount", sa.Numeric(16, 2), nullable=False, server_default="0"), schema=SCHEMA)
    op.add_column("promises_to_pay", sa.Column("demo_received_on", sa.Date(), nullable=True), schema=SCHEMA)


def downgrade() -> None:
    op.drop_column("promises_to_pay", "demo_received_on", schema=SCHEMA)
    op.drop_column("promises_to_pay", "demo_received_amount", schema=SCHEMA)
