"""initial collections schema

Revision ID: 0001
Revises: 
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from app.infrastructure.models import SCHEMA

revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


APPEND_ONLY = ("case_audit_logs", "case_status_history", "case_assignments", "escalations")


def upgrade() -> None:
    op.execute(f'CREATE SEQUENCE IF NOT EXISTS "{SCHEMA}".case_number_seq START 1')
    op.create_table('account_event_state',
    sa.Column('account_id', sa.UUID(), nullable=False),
    sa.Column('last_sequence', sa.Integer(), nullable=False),
    sa.Column('last_event_id', sa.String(length=80), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('account_id', name=op.f('pk_account_event_state')),
    schema=SCHEMA
    )
    op.create_table('case_audit_logs',
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('occurred_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('case_id', sa.UUID(), nullable=True),
    sa.Column('actor_type', sa.String(length=8), nullable=False),
    sa.Column('actor_id', sa.UUID(), nullable=True),
    sa.Column('actor_ref', sa.String(length=255), nullable=True),
    sa.Column('action', sa.String(length=60), nullable=False),
    sa.Column('outcome', sa.String(length=10), nullable=False),
    sa.Column('before', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('after', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('details', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    sa.Column('request_id', sa.String(length=64), nullable=True),
    sa.Column('source_event_id', sa.String(length=80), nullable=True),
    sa.CheckConstraint("actor_type IN ('USER','SYSTEM','SERVICE')", name=op.f('ck_case_audit_logs_actor_type')),
    sa.CheckConstraint("outcome IN ('SUCCESS','DENIED','FAILURE')", name=op.f('ck_case_audit_logs_outcome')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_case_audit_logs')),
    schema=SCHEMA
    )
    op.create_index('ix_case_audit_logs_action', 'case_audit_logs', ['action'], unique=False, schema=SCHEMA)
    op.create_index('ix_case_audit_logs_actor', 'case_audit_logs', ['actor_id'], unique=False, schema=SCHEMA)
    op.create_index('ix_case_audit_logs_case', 'case_audit_logs', ['case_id', 'occurred_at'], unique=False, schema=SCHEMA)
    op.create_table('collection_cases',
    sa.Column('case_id', sa.UUID(), nullable=False),
    sa.Column('case_number', sa.String(length=20), nullable=False),
    sa.Column('account_id', sa.UUID(), nullable=False),
    sa.Column('account_number', sa.String(length=30), nullable=False),
    sa.Column('customer_id', sa.UUID(), nullable=False),
    sa.Column('customer_ref', sa.String(length=30), nullable=False),
    sa.Column('customer_name', sa.String(length=120), nullable=False),
    sa.Column('source_run_id', sa.String(length=80), nullable=True),
    sa.Column('product_code', sa.String(length=30), nullable=False),
    sa.Column('product_category', sa.String(length=20), nullable=False),
    sa.Column('bank_branch_code', sa.String(length=20), nullable=True),
    sa.Column('currency', sa.String(length=3), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('priority', sa.String(length=10), nullable=False),
    sa.Column('opening_source', sa.String(length=10), nullable=False),
    sa.Column('opening_event_id', sa.String(length=80), nullable=True),
    sa.Column('policy_version', sa.String(length=40), nullable=False),
    sa.Column('opened_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('closed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('closure_reason', sa.String(length=30), nullable=True),
    sa.Column('closed_by', sa.UUID(), nullable=True),
    sa.Column('closed_business_date', sa.Date(), nullable=True),
    sa.Column('reopen_count', sa.Integer(), nullable=False),
    sa.Column('dpd', sa.Integer(), nullable=False),
    sa.Column('bucket', sa.String(length=12), nullable=False),
    sa.Column('overdue_amount', sa.Numeric(precision=16, scale=2), nullable=False),
    sa.Column('outstanding_balance', sa.Numeric(precision=16, scale=2), nullable=True),
    sa.Column('balance_as_of', sa.Date(), nullable=True),
    sa.Column('financial_as_of', sa.Date(), nullable=False),
    sa.Column('delinquency_snapshot_date', sa.Date(), nullable=True),
    sa.Column('financial_synced_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('cure_detected_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_event_sequence', sa.Integer(), nullable=True),
    sa.Column('assigned_user_id', sa.UUID(), nullable=True),
    sa.Column('assigned_team_id', sa.String(length=64), nullable=True),
    sa.Column('branch_id', sa.String(length=64), nullable=True),
    sa.Column('region_id', sa.String(length=64), nullable=True),
    sa.Column('portfolio_id', sa.String(length=64), nullable=True),
    sa.Column('last_activity_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('next_followup_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("(status = 'CLOSED') = (closed_at IS NOT NULL)", name=op.f('ck_collection_cases_closed_consistent')),
    sa.CheckConstraint("bucket IN ('CURRENT','DPD_1_30','DPD_31_60','DPD_61_90','DPD_90_PLUS')", name=op.f('ck_collection_cases_bucket')),
    sa.CheckConstraint("opening_source IN ('EVENT','SNAPSHOT','MANUAL','REOPEN')", name=op.f('ck_collection_cases_opening_source')),
    sa.CheckConstraint("priority IN ('LOW','MEDIUM','HIGH','CRITICAL')", name=op.f('ck_collection_cases_priority')),
    sa.CheckConstraint("status IN ('OPEN','IN_PROGRESS','ESCALATED','CLOSED')", name=op.f('ck_collection_cases_status')),
    sa.CheckConstraint('closed_at IS NULL OR closure_reason IS NOT NULL', name=op.f('ck_collection_cases_closure_reason_required')),
    sa.CheckConstraint('dpd >= 0 AND overdue_amount >= 0 AND reopen_count >= 0', name=op.f('ck_collection_cases_nonneg')),
    sa.PrimaryKeyConstraint('case_id', name=op.f('pk_collection_cases')),
    sa.UniqueConstraint('case_number', name=op.f('uq_collection_cases_case_number')),
    schema=SCHEMA
    )
    op.create_index('ix_collection_cases_account', 'collection_cases', ['account_id', 'opened_at'], unique=False, schema=SCHEMA)
    op.create_index('ix_collection_cases_assignee', 'collection_cases', ['assigned_user_id', 'status'], unique=False, schema=SCHEMA)
    op.create_index('ix_collection_cases_branch', 'collection_cases', ['branch_id'], unique=False, schema=SCHEMA)
    op.create_index('ix_collection_cases_bucket', 'collection_cases', ['bucket', 'status'], unique=False, schema=SCHEMA)
    op.create_index('ix_collection_cases_followup', 'collection_cases', ['next_followup_at'], unique=False, schema=SCHEMA, postgresql_where=sa.text("status <> 'CLOSED'"))
    op.create_index('ix_collection_cases_opened', 'collection_cases', ['opened_at'], unique=False, schema=SCHEMA)
    op.create_index('ix_collection_cases_portfolio', 'collection_cases', ['portfolio_id'], unique=False, schema=SCHEMA)
    op.create_index('ix_collection_cases_priority', 'collection_cases', ['priority', 'status'], unique=False, schema=SCHEMA)
    op.create_index('ix_collection_cases_status', 'collection_cases', ['status'], unique=False, schema=SCHEMA)
    op.create_index('ix_collection_cases_team', 'collection_cases', ['assigned_team_id', 'status'], unique=False, schema=SCHEMA)
    op.create_index('uq_collection_cases_one_active_per_account', 'collection_cases', ['account_id'], unique=True, schema=SCHEMA, postgresql_where=sa.text("status <> 'CLOSED'"))
    op.create_table('event_consumer_state',
    sa.Column('consumer', sa.String(length=80), nullable=False),
    sa.Column('cursor_delivered_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('cursor_delivery_id', sa.UUID(), nullable=True),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('events_applied', sa.BigInteger(), nullable=False),
    sa.Column('events_duplicate', sa.BigInteger(), nullable=False),
    sa.Column('events_failed', sa.BigInteger(), nullable=False),
    sa.Column('events_stale', sa.BigInteger(), nullable=False),
    sa.Column('events_no_action', sa.BigInteger(), nullable=False),
    sa.PrimaryKeyConstraint('consumer', name=op.f('pk_event_consumer_state')),
    schema=SCHEMA
    )
    op.create_table('processed_events',
    sa.Column('event_id', sa.String(length=80), nullable=False),
    sa.Column('event_type', sa.String(length=40), nullable=False),
    sa.Column('account_id', sa.UUID(), nullable=False),
    sa.Column('account_sequence', sa.Integer(), nullable=True),
    sa.Column('occurred_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('outcome', sa.String(length=16), nullable=False),
    sa.Column('attempts', sa.Integer(), nullable=False),
    sa.Column('error', sa.String(length=500), nullable=True),
    sa.Column('case_id', sa.UUID(), nullable=True),
    sa.Column('first_seen_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('processed_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('duplicate_deliveries', sa.Integer(), nullable=False),
    sa.CheckConstraint("outcome IN ('APPLIED','NO_ACTION','SKIPPED_STALE','FAILED')", name=op.f('ck_processed_events_outcome')),
    sa.PrimaryKeyConstraint('event_id', name=op.f('pk_processed_events')),
    schema=SCHEMA
    )
    op.create_index('ix_processed_events_account', 'processed_events', ['account_id', 'account_sequence'], unique=False, schema=SCHEMA)
    op.create_index('ix_processed_events_failed', 'processed_events', ['attempts'], unique=False, schema=SCHEMA, postgresql_where=sa.text("outcome = 'FAILED'"))
    op.create_table('team_routing_rules',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('priority', sa.Integer(), nullable=False),
    sa.Column('bank_branch_code', sa.String(length=20), nullable=True),
    sa.Column('city', sa.String(length=60), nullable=True),
    sa.Column('product_category', sa.String(length=20), nullable=True),
    sa.Column('dpd_min', sa.Integer(), nullable=True),
    sa.Column('dpd_max', sa.Integer(), nullable=True),
    sa.Column('team_id', sa.String(length=64), nullable=False),
    sa.Column('branch_id', sa.String(length=64), nullable=True),
    sa.Column('region_id', sa.String(length=64), nullable=True),
    sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('description', sa.String(length=200), nullable=True),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_team_routing_rules')),
    sa.UniqueConstraint('priority', name='uq_team_routing_rules_priority'),
    schema=SCHEMA
    )
    op.create_table('case_assignments',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('case_id', sa.UUID(), nullable=False),
    sa.Column('assignment_type', sa.String(length=12), nullable=False),
    sa.Column('assigned_user_id', sa.UUID(), nullable=True),
    sa.Column('assigned_team_id', sa.String(length=64), nullable=True),
    sa.Column('previous_user_id', sa.UUID(), nullable=True),
    sa.Column('previous_team_id', sa.String(length=64), nullable=True),
    sa.Column('assigned_by', sa.UUID(), nullable=True),
    sa.Column('reason', sa.String(length=500), nullable=True),
    sa.Column('request_id', sa.String(length=64), nullable=True),
    sa.Column('assigned_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("assignment_type IN ('AUTO_ROUTE','INITIAL','MANUAL','REASSIGN','UNASSIGN','ESCALATION')", name=op.f('ck_case_assignments_type')),
    sa.ForeignKeyConstraint(['case_id'], ['collections.collection_cases.case_id'], name=op.f('fk_case_assignments_case_id_collection_cases'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_case_assignments')),
    schema=SCHEMA
    )
    op.create_index('ix_case_assignments_case', 'case_assignments', ['case_id', 'assigned_at'], unique=False, schema=SCHEMA)
    op.create_table('case_status_history',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('case_id', sa.UUID(), nullable=False),
    sa.Column('from_status', sa.String(length=16), nullable=True),
    sa.Column('to_status', sa.String(length=16), nullable=False),
    sa.Column('reason', sa.String(length=500), nullable=True),
    sa.Column('actor_type', sa.String(length=8), nullable=False),
    sa.Column('actor_id', sa.UUID(), nullable=True),
    sa.Column('source_event_id', sa.String(length=80), nullable=True),
    sa.Column('request_id', sa.String(length=64), nullable=True),
    sa.Column('occurred_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("from_status IS NULL OR from_status IN ('OPEN','IN_PROGRESS','ESCALATED','CLOSED')", name=op.f('ck_case_status_history_from_status')),
    sa.CheckConstraint("to_status IN ('OPEN','IN_PROGRESS','ESCALATED','CLOSED')", name=op.f('ck_case_status_history_to_status')),
    sa.ForeignKeyConstraint(['case_id'], ['collections.collection_cases.case_id'], name=op.f('fk_case_status_history_case_id_collection_cases'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_case_status_history')),
    schema=SCHEMA
    )
    op.create_index('ix_case_status_history_case', 'case_status_history', ['case_id', 'occurred_at'], unique=False, schema=SCHEMA)
    op.create_table('case_tasks',
    sa.Column('task_id', sa.UUID(), nullable=False),
    sa.Column('case_id', sa.UUID(), nullable=False),
    sa.Column('task_type', sa.String(length=20), nullable=False),
    sa.Column('title', sa.String(length=200), nullable=False),
    sa.Column('notes', sa.String(length=1000), nullable=True),
    sa.Column('assigned_user_id', sa.UUID(), nullable=True),
    sa.Column('due_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('status', sa.String(length=12), nullable=False),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('outcome', sa.String(length=500), nullable=True),
    sa.Column('created_by', sa.UUID(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("(status = 'COMPLETED') = (completed_at IS NOT NULL)", name=op.f('ck_case_tasks_completed_consistent')),
    sa.CheckConstraint("status IN ('PENDING','COMPLETED','CANCELLED')", name=op.f('ck_case_tasks_status')),
    sa.CheckConstraint("task_type IN ('CALL_BACK','FOLLOW_UP','FIELD_VISIT','VERIFY_PAYMENT','DOCUMENT_REQUEST','OTHER')", name=op.f('ck_case_tasks_type')),
    sa.ForeignKeyConstraint(['case_id'], ['collections.collection_cases.case_id'], name=op.f('fk_case_tasks_case_id_collection_cases'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('task_id', name=op.f('pk_case_tasks')),
    schema=SCHEMA
    )
    op.create_index('ix_case_tasks_assignee', 'case_tasks', ['assigned_user_id', 'status'], unique=False, schema=SCHEMA)
    op.create_index('ix_case_tasks_case', 'case_tasks', ['case_id', 'due_at'], unique=False, schema=SCHEMA)
    op.create_index('ix_case_tasks_pending_due', 'case_tasks', ['due_at'], unique=False, schema=SCHEMA, postgresql_where=sa.text("status = 'PENDING'"))
    op.create_table('collection_interactions',
    sa.Column('interaction_id', sa.UUID(), nullable=False),
    sa.Column('case_id', sa.UUID(), nullable=False),
    sa.Column('agent_user_id', sa.UUID(), nullable=False),
    sa.Column('channel', sa.String(length=16), nullable=False),
    sa.Column('outcome', sa.String(length=24), nullable=False),
    sa.Column('notes', sa.Text(), nullable=True),
    sa.Column('contacted_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('follow_up_action', sa.String(length=200), nullable=True),
    sa.Column('next_follow_up_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("channel IN ('CALL_OUTBOUND','CALL_INBOUND','SMS','EMAIL','FIELD_VISIT','BRANCH_VISIT','LETTER','OTHER')", name=op.f('ck_collection_interactions_channel')),
    sa.CheckConstraint("outcome IN ('CUSTOMER_CONTACTED','NO_ANSWER','WRONG_NUMBER','CALLBACK_REQUESTED','PROMISE_OBTAINED','AMOUNT_DISPUTED','HARDSHIP_REPORTED','ESCALATION_REQUESTED','REFUSED_TO_PAY','LEFT_MESSAGE')", name=op.f('ck_collection_interactions_outcome')),
    sa.ForeignKeyConstraint(['case_id'], ['collections.collection_cases.case_id'], name=op.f('fk_collection_interactions_case_id_collection_cases'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('interaction_id', name=op.f('pk_collection_interactions')),
    schema=SCHEMA
    )
    op.create_index('ix_collection_interactions_case', 'collection_interactions', ['case_id', 'contacted_at'], unique=False, schema=SCHEMA)
    op.create_table('escalations',
    sa.Column('escalation_id', sa.UUID(), nullable=False),
    sa.Column('case_id', sa.UUID(), nullable=False),
    sa.Column('destination_type', sa.String(length=24), nullable=False),
    sa.Column('from_team_id', sa.String(length=64), nullable=True),
    sa.Column('to_team_id', sa.String(length=64), nullable=True),
    sa.Column('to_user_id', sa.UUID(), nullable=True),
    sa.Column('reason', sa.Text(), nullable=False),
    sa.Column('escalated_by', sa.UUID(), nullable=False),
    sa.Column('previous_status', sa.String(length=16), nullable=False),
    sa.Column('resulting_status', sa.String(length=16), nullable=False),
    sa.Column('escalated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("destination_type IN ('COLLECTION_SUPERVISOR','COLLECTION_MANAGER','RECOVERY_LEGAL','OTHER')", name=op.f('ck_escalations_destination')),
    sa.ForeignKeyConstraint(['case_id'], ['collections.collection_cases.case_id'], name=op.f('fk_escalations_case_id_collection_cases'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('escalation_id', name=op.f('pk_escalations')),
    schema=SCHEMA
    )
    op.create_index('ix_escalations_case', 'escalations', ['case_id', 'escalated_at'], unique=False, schema=SCHEMA)
    op.create_table('promises_to_pay',
    sa.Column('ptp_id', sa.UUID(), nullable=False),
    sa.Column('case_id', sa.UUID(), nullable=False),
    sa.Column('promised_amount', sa.Numeric(precision=16, scale=2), nullable=False),
    sa.Column('promise_date', sa.Date(), nullable=False),
    sa.Column('created_business_date', sa.Date(), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('notes', sa.String(length=500), nullable=True),
    sa.Column('created_by', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('fulfilled_amount', sa.Numeric(precision=16, scale=2), nullable=False),
    sa.Column('fulfillment_date', sa.Date(), nullable=True),
    sa.Column('evaluated_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('evaluated_as_of', sa.Date(), nullable=True),
    sa.Column('status_reason', sa.String(length=80), nullable=True),
    sa.Column('payment_refs', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("status IN ('ACTIVE','KEPT','PARTIALLY_KEPT','BROKEN','CANCELLED')", name=op.f('ck_promises_to_pay_status')),
    sa.CheckConstraint('fulfilled_amount >= 0', name=op.f('ck_promises_to_pay_fulfilled_nonneg')),
    sa.CheckConstraint('promise_date >= created_business_date', name=op.f('ck_promises_to_pay_date_not_before_creation')),
    sa.CheckConstraint('promised_amount > 0', name=op.f('ck_promises_to_pay_amount_pos')),
    sa.ForeignKeyConstraint(['case_id'], ['collections.collection_cases.case_id'], name=op.f('fk_promises_to_pay_case_id_collection_cases'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('ptp_id', name=op.f('pk_promises_to_pay')),
    schema=SCHEMA
    )
    op.create_index('ix_promises_to_pay_case', 'promises_to_pay', ['case_id', 'created_at'], unique=False, schema=SCHEMA)
    op.create_index('ix_promises_to_pay_due', 'promises_to_pay', ['promise_date'], unique=False, schema=SCHEMA, postgresql_where=sa.text("status = 'ACTIVE'"))

    # --- append-only history / audit tables: reject UPDATE and DELETE for every role (including the owner) -------------
    op.execute(f"""
        CREATE FUNCTION "{SCHEMA}".reject_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION '% is append-only', TG_TABLE_NAME USING ERRCODE = 'insufficient_privilege';
        END $$""")
    for t in APPEND_ONLY:
        op.execute(f"""
            CREATE TRIGGER {t}_no_update_delete BEFORE UPDATE OR DELETE ON "{SCHEMA}".{t}
            FOR EACH ROW EXECUTE FUNCTION "{SCHEMA}".reject_mutation()""")
    # Narrow the runtime role (if it exists) to what append-only tables need; grant the sequences it uses.
    op.execute(f"""
        DO $$ BEGIN
          IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'collections_user') THEN
            REVOKE ALL ON "{SCHEMA}".case_audit_logs, "{SCHEMA}".case_status_history, "{SCHEMA}".case_assignments,
                          "{SCHEMA}".escalations FROM collections_user;
            GRANT SELECT, INSERT ON "{SCHEMA}".case_audit_logs, "{SCHEMA}".case_status_history, "{SCHEMA}".case_assignments,
                                    "{SCHEMA}".escalations TO collections_user;
            GRANT USAGE, SELECT ON SEQUENCE "{SCHEMA}".case_audit_logs_id_seq TO collections_user;
            GRANT USAGE, SELECT ON SEQUENCE "{SCHEMA}".case_number_seq TO collections_user;
          END IF;
        END $$""")


def downgrade() -> None:
    for t in APPEND_ONLY:
        op.execute(f'DROP TRIGGER IF EXISTS {t}_no_update_delete ON "{SCHEMA}".{t}')
    op.execute(f'DROP FUNCTION IF EXISTS "{SCHEMA}".reject_mutation()')
    op.drop_index('ix_promises_to_pay_due', table_name='promises_to_pay', schema=SCHEMA, postgresql_where=sa.text("status = 'ACTIVE'"))
    op.drop_index('ix_promises_to_pay_case', table_name='promises_to_pay', schema=SCHEMA)
    op.drop_table('promises_to_pay', schema=SCHEMA)
    op.drop_index('ix_escalations_case', table_name='escalations', schema=SCHEMA)
    op.drop_table('escalations', schema=SCHEMA)
    op.drop_index('ix_collection_interactions_case', table_name='collection_interactions', schema=SCHEMA)
    op.drop_table('collection_interactions', schema=SCHEMA)
    op.drop_index('ix_case_tasks_pending_due', table_name='case_tasks', schema=SCHEMA, postgresql_where=sa.text("status = 'PENDING'"))
    op.drop_index('ix_case_tasks_case', table_name='case_tasks', schema=SCHEMA)
    op.drop_index('ix_case_tasks_assignee', table_name='case_tasks', schema=SCHEMA)
    op.drop_table('case_tasks', schema=SCHEMA)
    op.drop_index('ix_case_status_history_case', table_name='case_status_history', schema=SCHEMA)
    op.drop_table('case_status_history', schema=SCHEMA)
    op.drop_index('ix_case_assignments_case', table_name='case_assignments', schema=SCHEMA)
    op.drop_table('case_assignments', schema=SCHEMA)
    op.drop_table('team_routing_rules', schema=SCHEMA)
    op.drop_index('ix_processed_events_failed', table_name='processed_events', schema=SCHEMA, postgresql_where=sa.text("outcome = 'FAILED'"))
    op.drop_index('ix_processed_events_account', table_name='processed_events', schema=SCHEMA)
    op.drop_table('processed_events', schema=SCHEMA)
    op.drop_table('event_consumer_state', schema=SCHEMA)
    op.drop_index('uq_collection_cases_one_active_per_account', table_name='collection_cases', schema=SCHEMA, postgresql_where=sa.text("status <> 'CLOSED'"))
    op.drop_index('ix_collection_cases_team', table_name='collection_cases', schema=SCHEMA)
    op.drop_index('ix_collection_cases_status', table_name='collection_cases', schema=SCHEMA)
    op.drop_index('ix_collection_cases_priority', table_name='collection_cases', schema=SCHEMA)
    op.drop_index('ix_collection_cases_portfolio', table_name='collection_cases', schema=SCHEMA)
    op.drop_index('ix_collection_cases_opened', table_name='collection_cases', schema=SCHEMA)
    op.drop_index('ix_collection_cases_followup', table_name='collection_cases', schema=SCHEMA, postgresql_where=sa.text("status <> 'CLOSED'"))
    op.drop_index('ix_collection_cases_bucket', table_name='collection_cases', schema=SCHEMA)
    op.drop_index('ix_collection_cases_branch', table_name='collection_cases', schema=SCHEMA)
    op.drop_index('ix_collection_cases_assignee', table_name='collection_cases', schema=SCHEMA)
    op.drop_index('ix_collection_cases_account', table_name='collection_cases', schema=SCHEMA)
    op.drop_table('collection_cases', schema=SCHEMA)
    op.drop_index('ix_case_audit_logs_case', table_name='case_audit_logs', schema=SCHEMA)
    op.drop_index('ix_case_audit_logs_actor', table_name='case_audit_logs', schema=SCHEMA)
    op.drop_index('ix_case_audit_logs_action', table_name='case_audit_logs', schema=SCHEMA)
    op.drop_table('case_audit_logs', schema=SCHEMA)
    op.drop_table('account_event_state', schema=SCHEMA)
    op.execute(f'DROP SEQUENCE IF EXISTS "{SCHEMA}".case_number_seq')
