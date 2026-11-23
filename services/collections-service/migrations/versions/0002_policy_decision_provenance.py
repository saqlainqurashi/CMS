"""record which policy source/decisions governed a case (Policy & Strategy integration)

Additive and backward compatible: existing rows keep policy_source='LOCAL' and no decision refs.

Revision ID: 0002
Revises: 0001
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.infrastructure.models import SCHEMA

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # policy_version now also carries "PSS:<policy>:v<n>,..." labels of governed policies.
    op.alter_column("collection_cases", "policy_version", existing_type=sa.String(40), type_=sa.String(200), schema=SCHEMA)
    op.add_column("collection_cases", sa.Column("policy_source", sa.String(20), server_default="LOCAL", nullable=False), schema=SCHEMA)
    op.add_column("collection_cases", sa.Column("policy_decisions", postgresql.JSONB(astext_type=sa.Text()), nullable=True), schema=SCHEMA)
    op.create_check_constraint("ck_collection_cases_policy_source", "collection_cases",
                               "policy_source IN ('LOCAL','POLICY_SERVICE','LEGACY_FALLBACK')", schema=SCHEMA)


def downgrade() -> None:
    op.drop_constraint("ck_collection_cases_policy_source", "collection_cases", schema=SCHEMA, type_="check")
    op.drop_column("collection_cases", "policy_decisions", schema=SCHEMA)
    op.drop_column("collection_cases", "policy_source", schema=SCHEMA)
    op.execute(f'UPDATE "{SCHEMA}".collection_cases SET policy_version = left(policy_version, 40)')
    op.alter_column("collection_cases", "policy_version", existing_type=sa.String(200), type_=sa.String(40), schema=SCHEMA)
