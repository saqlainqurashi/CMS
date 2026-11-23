"""initial policy_strategy schema

Revision ID: 0001
Revises: 
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from app.infrastructure.models import APPEND_ONLY, SCHEMA

revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('policies',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('policy_code', sa.String(length=64), nullable=False),
    sa.Column('category', sa.String(length=40), nullable=False),
    sa.Column('created_by', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_policies')),
    sa.UniqueConstraint('policy_code', name=op.f('uq_policies_policy_code')),
    schema=SCHEMA
    )
    op.create_index('ix_policies_category', 'policies', ['category'], unique=False, schema=SCHEMA)
    op.create_table('policy_activations',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('policy_id', sa.UUID(), nullable=False),
    sa.Column('version_id', sa.UUID(), nullable=False),
    sa.Column('kind', sa.String(length=10), nullable=False),
    sa.Column('effective_from', sa.Date(), nullable=False),
    sa.Column('replaced_version_id', sa.UUID(), nullable=True),
    sa.Column('activated_by', sa.UUID(), nullable=False),
    sa.Column('activated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('business_date', sa.Date(), nullable=False),
    sa.Column('request_id', sa.String(length=64), nullable=True),
    sa.CheckConstraint("kind IN ('ACTIVATE','ROLLBACK')", name=op.f('ck_policy_activations_kind')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_policy_activations')),
    schema=SCHEMA
    )
    op.create_index('ix_policy_activations_policy', 'policy_activations', ['policy_id', 'activated_at'], unique=False, schema=SCHEMA)
    op.create_table('policy_approval_history',
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('policy_id', sa.UUID(), nullable=False),
    sa.Column('version_id', sa.UUID(), nullable=False),
    sa.Column('event', sa.String(length=20), nullable=False),
    sa.Column('from_status', sa.String(length=12), nullable=True),
    sa.Column('to_status', sa.String(length=12), nullable=False),
    sa.Column('actor_id', sa.UUID(), nullable=False),
    sa.Column('comment', sa.Text(), nullable=True),
    sa.Column('content_hash', sa.String(length=64), nullable=True),
    sa.Column('request_id', sa.String(length=64), nullable=True),
    sa.Column('occurred_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_policy_approval_history')),
    schema=SCHEMA
    )
    op.create_index('ix_policy_approval_history_policy', 'policy_approval_history', ['policy_id', 'occurred_at'], unique=False, schema=SCHEMA)
    op.create_index('ix_policy_approval_history_version', 'policy_approval_history', ['version_id', 'occurred_at'], unique=False, schema=SCHEMA)
    op.create_table('policy_audit_logs',
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('occurred_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('policy_id', sa.UUID(), nullable=True),
    sa.Column('version_id', sa.UUID(), nullable=True),
    sa.Column('actor_type', sa.String(length=8), nullable=False),
    sa.Column('actor_id', sa.UUID(), nullable=True),
    sa.Column('actor_ref', sa.String(length=255), nullable=True),
    sa.Column('action', sa.String(length=60), nullable=False),
    sa.Column('outcome', sa.String(length=10), nullable=False),
    sa.Column('before', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('after', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('details', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    sa.Column('request_id', sa.String(length=64), nullable=True),
    sa.CheckConstraint("actor_type IN ('USER','SERVICE','SYSTEM')", name=op.f('ck_policy_audit_logs_actor_type')),
    sa.CheckConstraint("outcome IN ('SUCCESS','DENIED','FAILURE')", name=op.f('ck_policy_audit_logs_outcome')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_policy_audit_logs')),
    schema=SCHEMA
    )
    op.create_index('ix_policy_audit_logs_action', 'policy_audit_logs', ['action'], unique=False, schema=SCHEMA)
    op.create_index('ix_policy_audit_logs_policy', 'policy_audit_logs', ['policy_id', 'occurred_at'], unique=False, schema=SCHEMA)
    op.create_table('simulation_runs',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('requested_by', sa.UUID(), nullable=False),
    sa.Column('kind', sa.String(length=12), nullable=False),
    sa.Column('category', sa.String(length=40), nullable=False),
    sa.Column('version_id', sa.UUID(), nullable=True),
    sa.Column('compare_version_id', sa.UUID(), nullable=True),
    sa.Column('business_date', sa.Date(), nullable=False),
    sa.Column('case_count', sa.Integer(), nullable=False),
    sa.Column('cases', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('report', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('request_id', sa.String(length=64), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("kind IN ('SINGLE','BATCH','COMPARE')", name=op.f('ck_simulation_runs_kind')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_simulation_runs')),
    schema=SCHEMA
    )
    op.create_index('ix_simulation_runs_requested', 'simulation_runs', ['requested_by', 'created_at'], unique=False, schema=SCHEMA)
    op.create_table('strategy_decisions',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('category', sa.String(length=40), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('policy_id', sa.UUID(), nullable=True),
    sa.Column('version_id', sa.UUID(), nullable=True),
    sa.Column('policy_code', sa.String(length=64), nullable=True),
    sa.Column('version_no', sa.Integer(), nullable=True),
    sa.Column('matched_rule', sa.String(length=64), nullable=True),
    sa.Column('case_ref', sa.String(length=64), nullable=True),
    sa.Column('account_ref', sa.String(length=64), nullable=True),
    sa.Column('enforcement', sa.String(length=10), nullable=False),
    sa.Column('business_date', sa.Date(), nullable=False),
    sa.Column('input_snapshot', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('outcome', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('reason_codes', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('explanation', sa.Text(), nullable=False),
    sa.Column('trace', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('caller_ref', sa.String(length=255), nullable=False),
    sa.Column('caller_user_id', sa.UUID(), nullable=True),
    sa.Column('evaluation_key', sa.String(length=80), nullable=True),
    sa.Column('request_id', sa.String(length=64), nullable=True),
    sa.Column('evaluated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("enforcement IN ('ADVISORY','MANDATORY')", name=op.f('ck_strategy_decisions_enforcement')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_strategy_decisions')),
    schema=SCHEMA
    )
    op.create_index('ix_strategy_decisions_case', 'strategy_decisions', ['case_ref', 'evaluated_at'], unique=False, schema=SCHEMA)
    op.create_index('ix_strategy_decisions_version', 'strategy_decisions', ['version_id', 'evaluated_at'], unique=False, schema=SCHEMA)
    op.create_index('uq_strategy_decisions_key', 'strategy_decisions', ['caller_ref', 'evaluation_key'], unique=True, schema=SCHEMA, postgresql_where=sa.text('evaluation_key IS NOT NULL'))
    op.create_table('strategy_definitions',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('code', sa.String(length=64), nullable=False),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('active', sa.Boolean(), nullable=False),
    sa.Column('synthetic', sa.Boolean(), nullable=False),
    sa.Column('created_by', sa.UUID(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_strategy_definitions')),
    sa.UniqueConstraint('code', name=op.f('uq_strategy_definitions_code')),
    schema=SCHEMA
    )
    op.create_table('policy_versions',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('policy_id', sa.UUID(), nullable=False),
    sa.Column('version_no', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('scope', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    sa.Column('fallback', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('rules_schema_version', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=12), nullable=False),
    sa.Column('effective_from', sa.Date(), nullable=False),
    sa.Column('effective_to', sa.Date(), nullable=True),
    sa.Column('content_hash', sa.String(length=64), nullable=True),
    sa.Column('synthetic', sa.Boolean(), nullable=False),
    sa.Column('derived_from_version_id', sa.UUID(), nullable=True),
    sa.Column('created_by', sa.UUID(), nullable=False),
    sa.Column('last_modified_by', sa.UUID(), nullable=False),
    sa.Column('submitted_by', sa.UUID(), nullable=True),
    sa.Column('submitted_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('approved_by', sa.UUID(), nullable=True),
    sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('rejected_by', sa.UUID(), nullable=True),
    sa.Column('rejected_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('activated_by', sa.UUID(), nullable=True),
    sa.Column('activated_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('retired_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('approval_comments', sa.Text(), nullable=True),
    sa.Column('row_version', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("status = 'DRAFT' OR content_hash IS NOT NULL", name=op.f('ck_policy_versions_sealed_has_hash')),
    sa.CheckConstraint("status IN ('DRAFT','SUBMITTED','APPROVED','REJECTED','ACTIVE','RETIRED')", name=op.f('ck_policy_versions_status')),
    sa.CheckConstraint('effective_to IS NULL OR effective_to >= effective_from', name=op.f('ck_policy_versions_effective_window')),
    sa.ForeignKeyConstraint(['policy_id'], ['policy_strategy.policies.id'], name=op.f('fk_policy_versions_policy_id_policies')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_policy_versions')),
    sa.UniqueConstraint('policy_id', 'version_no', name='uq_policy_versions_policy_version'),
    schema=SCHEMA
    )
    op.create_index('ix_policy_versions_status', 'policy_versions', ['status', 'effective_from'], unique=False, schema=SCHEMA)
    op.create_index('uq_policy_versions_active_start', 'policy_versions', ['policy_id', 'effective_from'], unique=True, schema=SCHEMA, postgresql_where=sa.text("status = 'ACTIVE'"))
    op.create_index('uq_policy_versions_one_draft', 'policy_versions', ['policy_id'], unique=True, schema=SCHEMA, postgresql_where=sa.text("status = 'DRAFT'"))
    op.create_table('policy_approval_requests',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('version_id', sa.UUID(), nullable=False),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('submitted_by', sa.UUID(), nullable=False),
    sa.Column('submitted_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('submission_comment', sa.Text(), nullable=True),
    sa.Column('validation_report', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    sa.Column('decided_by', sa.UUID(), nullable=True),
    sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('decision_comment', sa.Text(), nullable=True),
    sa.CheckConstraint("status IN ('PENDING','APPROVED','REJECTED')", name=op.f('ck_policy_approval_requests_status')),
    sa.CheckConstraint('decided_by IS NULL OR decided_by <> submitted_by', name=op.f('ck_policy_approval_requests_maker_checker')),
    sa.ForeignKeyConstraint(['version_id'], ['policy_strategy.policy_versions.id'], name=op.f('fk_policy_approval_requests_version_id_policy_versions')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_policy_approval_requests')),
    schema=SCHEMA
    )
    op.create_index('uq_policy_approval_requests_pending', 'policy_approval_requests', ['version_id'], unique=True, schema=SCHEMA, postgresql_where=sa.text("status = 'PENDING'"))
    op.create_table('policy_rules',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('version_id', sa.UUID(), nullable=False),
    sa.Column('rule_code', sa.String(length=64), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('priority', sa.Integer(), nullable=False),
    sa.Column('specificity', sa.Integer(), nullable=False),
    sa.Column('condition', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('outcome', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('effective_from', sa.Date(), nullable=True),
    sa.Column('effective_to', sa.Date(), nullable=True),
    sa.Column('enabled', sa.Boolean(), nullable=False),
    sa.CheckConstraint('effective_to IS NULL OR effective_from IS NULL OR effective_to >= effective_from', name=op.f('ck_policy_rules_effective_window')),
    sa.CheckConstraint('priority >= 0', name=op.f('ck_policy_rules_priority')),
    sa.ForeignKeyConstraint(['version_id'], ['policy_strategy.policy_versions.id'], name=op.f('fk_policy_rules_version_id_policy_versions'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_policy_rules')),
    sa.UniqueConstraint('version_id', 'rule_code', name='uq_policy_rules_version_code'),
    schema=SCHEMA
    )

    # ------------------------------------------------------------------------------------------------------------
    # Database-level governance (defence in depth: the application enforces the same rules).
    # ------------------------------------------------------------------------------------------------------------
    # 1) Append-only ledgers: UPDATE and DELETE are rejected for every role, including the owner.
    op.execute(f"""
        CREATE FUNCTION "{SCHEMA}".reject_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION '% is append-only', TG_TABLE_NAME USING ERRCODE = 'insufficient_privilege';
        END $$""")
    for t in APPEND_ONLY:
        op.execute(f"""CREATE TRIGGER {t}_no_update_delete BEFORE UPDATE OR DELETE ON "{SCHEMA}".{t}
                       FOR EACH ROW EXECUTE FUNCTION "{SCHEMA}".reject_mutation()""")

    # 2) A policy version is immutable once it leaves DRAFT; status changes follow the lifecycle only.
    op.execute(f"""
        CREATE FUNCTION "{SCHEMA}".guard_policy_version() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                IF OLD.status <> 'DRAFT' THEN
                    RAISE EXCEPTION 'only a DRAFT policy version can be deleted' USING ERRCODE = 'insufficient_privilege';
                END IF;
                RETURN OLD;
            END IF;
            IF NEW.policy_id <> OLD.policy_id OR NEW.version_no <> OLD.version_no OR NEW.created_by <> OLD.created_by
               OR NEW.synthetic <> OLD.synthetic THEN
                RAISE EXCEPTION 'policy version identity is immutable' USING ERRCODE = 'insufficient_privilege';
            END IF;
            IF NEW.status <> OLD.status AND NOT (
                   (OLD.status = 'DRAFT'     AND NEW.status = 'SUBMITTED') OR
                   (OLD.status = 'SUBMITTED' AND NEW.status IN ('APPROVED','REJECTED')) OR
                   (OLD.status = 'APPROVED'  AND NEW.status = 'ACTIVE') OR
                   (OLD.status = 'ACTIVE'    AND NEW.status = 'RETIRED') OR
                   (OLD.status = 'RETIRED'   AND NEW.status = 'ACTIVE' AND OLD.approved_at IS NOT NULL)) THEN
                RAISE EXCEPTION 'invalid policy version status transition % -> %', OLD.status, NEW.status
                    USING ERRCODE = 'check_violation';
            END IF;
            IF OLD.status <> 'DRAFT' AND (
                   NEW.name IS DISTINCT FROM OLD.name OR NEW.description IS DISTINCT FROM OLD.description
                   OR NEW.scope IS DISTINCT FROM OLD.scope OR NEW.fallback IS DISTINCT FROM OLD.fallback
                   OR NEW.rules_schema_version <> OLD.rules_schema_version OR NEW.effective_from <> OLD.effective_from
                   OR NEW.effective_to IS DISTINCT FROM OLD.effective_to OR NEW.content_hash IS DISTINCT FROM OLD.content_hash
                   OR NEW.derived_from_version_id IS DISTINCT FROM OLD.derived_from_version_id
                   OR NEW.last_modified_by <> OLD.last_modified_by) THEN
                RAISE EXCEPTION 'policy version content is immutable once submitted' USING ERRCODE = 'insufficient_privilege';
            END IF;
            RETURN NEW;
        END $$""")
    op.execute(f"""CREATE TRIGGER policy_versions_guard BEFORE UPDATE OR DELETE ON "{SCHEMA}".policy_versions
                   FOR EACH ROW EXECUTE FUNCTION "{SCHEMA}".guard_policy_version()""")

    # 3) Rules can only change while their version is a DRAFT.
    op.execute(f"""
        CREATE FUNCTION "{SCHEMA}".guard_policy_rule() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE st text; vid uuid;
        BEGIN
            vid := CASE WHEN TG_OP = 'DELETE' THEN OLD.version_id ELSE NEW.version_id END;
            SELECT status INTO st FROM "{SCHEMA}".policy_versions WHERE id = vid;
            IF st IS NOT NULL AND st <> 'DRAFT' THEN
                RAISE EXCEPTION 'rules of a % policy version are immutable', st USING ERRCODE = 'insufficient_privilege';
            END IF;
            RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
        END $$""")
    op.execute(f"""CREATE TRIGGER policy_rules_guard BEFORE INSERT OR UPDATE OR DELETE ON "{SCHEMA}".policy_rules
                   FOR EACH ROW EXECUTE FUNCTION "{SCHEMA}".guard_policy_rule()""")

    # 4) Policy identities are never deleted.
    op.execute(f"""CREATE TRIGGER policies_no_delete BEFORE DELETE ON "{SCHEMA}".policies
                   FOR EACH ROW EXECUTE FUNCTION "{SCHEMA}".reject_mutation()""")

    # 5) Least privilege for the runtime role (when it exists; see scripts/db/init_policy_strategy_roles.sql).
    ledgers = ", ".join(f'"{SCHEMA}".{t}' for t in APPEND_ONLY)
    op.execute(f"""
        DO $$ BEGIN
          IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'policy_strategy_user') THEN
            REVOKE ALL ON ALL TABLES IN SCHEMA "{SCHEMA}" FROM policy_strategy_user;
            GRANT SELECT, INSERT ON {ledgers} TO policy_strategy_user;
            GRANT SELECT, INSERT ON "{SCHEMA}".policies TO policy_strategy_user;
            GRANT SELECT, INSERT, UPDATE, DELETE ON "{SCHEMA}".policy_versions, "{SCHEMA}".policy_rules TO policy_strategy_user;
            GRANT SELECT, INSERT, UPDATE ON "{SCHEMA}".policy_approval_requests, "{SCHEMA}".strategy_definitions TO policy_strategy_user;
            GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA "{SCHEMA}" TO policy_strategy_user;
          END IF;
        END $$""")


def downgrade() -> None:
    for t in APPEND_ONLY:
        op.execute(f'DROP TRIGGER IF EXISTS {t}_no_update_delete ON "{SCHEMA}".{t}')
    op.execute(f'DROP TRIGGER IF EXISTS policies_no_delete ON "{SCHEMA}".policies')
    op.execute(f'DROP TRIGGER IF EXISTS policy_rules_guard ON "{SCHEMA}".policy_rules')
    op.execute(f'DROP TRIGGER IF EXISTS policy_versions_guard ON "{SCHEMA}".policy_versions')
    for fn in ("guard_policy_rule", "guard_policy_version", "reject_mutation"):
        op.execute(f'DROP FUNCTION IF EXISTS "{SCHEMA}".{fn}()')
    op.drop_table('policy_rules', schema=SCHEMA)
    op.drop_index('uq_policy_approval_requests_pending', table_name='policy_approval_requests', schema=SCHEMA, postgresql_where=sa.text("status = 'PENDING'"))
    op.drop_table('policy_approval_requests', schema=SCHEMA)
    op.drop_index('uq_policy_versions_one_draft', table_name='policy_versions', schema=SCHEMA, postgresql_where=sa.text("status = 'DRAFT'"))
    op.drop_index('uq_policy_versions_active_start', table_name='policy_versions', schema=SCHEMA, postgresql_where=sa.text("status = 'ACTIVE'"))
    op.drop_index('ix_policy_versions_status', table_name='policy_versions', schema=SCHEMA)
    op.drop_table('policy_versions', schema=SCHEMA)
    op.drop_table('strategy_definitions', schema=SCHEMA)
    op.drop_index('uq_strategy_decisions_key', table_name='strategy_decisions', schema=SCHEMA, postgresql_where=sa.text('evaluation_key IS NOT NULL'))
    op.drop_index('ix_strategy_decisions_version', table_name='strategy_decisions', schema=SCHEMA)
    op.drop_index('ix_strategy_decisions_case', table_name='strategy_decisions', schema=SCHEMA)
    op.drop_table('strategy_decisions', schema=SCHEMA)
    op.drop_index('ix_simulation_runs_requested', table_name='simulation_runs', schema=SCHEMA)
    op.drop_table('simulation_runs', schema=SCHEMA)
    op.drop_index('ix_policy_audit_logs_policy', table_name='policy_audit_logs', schema=SCHEMA)
    op.drop_index('ix_policy_audit_logs_action', table_name='policy_audit_logs', schema=SCHEMA)
    op.drop_table('policy_audit_logs', schema=SCHEMA)
    op.drop_index('ix_policy_approval_history_version', table_name='policy_approval_history', schema=SCHEMA)
    op.drop_index('ix_policy_approval_history_policy', table_name='policy_approval_history', schema=SCHEMA)
    op.drop_table('policy_approval_history', schema=SCHEMA)
    op.drop_index('ix_policy_activations_policy', table_name='policy_activations', schema=SCHEMA)
    op.drop_table('policy_activations', schema=SCHEMA)
    op.drop_index('ix_policies_category', table_name='policies', schema=SCHEMA)
    op.drop_table('policies', schema=SCHEMA)
