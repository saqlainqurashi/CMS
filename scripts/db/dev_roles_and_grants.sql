-- DEVELOPMENT ONLY. One idempotent script that creates every database role the project needs, gives each its schema and grants,
-- and sets all passwords to the single throwaway value passed as :pw (see scripts/setup-dev-db.sh, default 12345).
--
-- Safe to re-run at any time. Grants on tables that do not exist yet are skipped, so run it again after each step that creates tables
-- (data_seed migrations, then each service's migrations): every run picks up whatever exists by then.
--
-- It mirrors, in one place, these per-service scripts (keep them in sync if you change one):
--   identity-access-service/scripts/db/init_iam_roles.sql          collections-service/scripts/db/init_collections_roles.sql
--   communication-service/scripts/db/init_communication_roles.sql  policy-strategy-service/scripts/db/init_policy_strategy_roles.sql
--   delinquency-service/scripts/db/{init_delinquency_roles,dev_login_roles,grant_runtime}.sql
--   integration-service/scripts/grants.sql                         data_seed/scripts/grant_seed_owner.sql
--
-- Run as a database administrator connected to the target database, e.g. via scripts/setup-dev-db.sh.

\set ON_ERROR_STOP on
SET client_min_messages = warning;
\o /dev/null
SELECT set_config('dev.pw', :'pw', false);

-- ------------------------------------------------------------------------------------------------ roles + passwords
DO $$
DECLARE r text;
BEGIN
  -- group roles (no login): Delinquency's least-privilege split
  FOREACH r IN ARRAY ARRAY['delinquency_owner', 'delinquency_runtime', 'delinquency_banking_reader'] LOOP
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = r) THEN EXECUTE format('CREATE ROLE %I NOLOGIN', r); END IF;
  END LOOP;
  -- login roles
  FOREACH r IN ARRAY ARRAY[
      'seed_owner',
      'iam_migrator', 'iam_user',
      'collections_migrator', 'collections_user',
      'communication_migrator', 'communication_user',
      'policy_strategy_migrator', 'policy_strategy_user',
      'delinquency_migrator', 'delinquency_app', 'banking_reader',
      'simulator_migrator', 'simulator_user',
      'integration_migrator', 'integration_user'] LOOP
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = r) THEN EXECUTE format('CREATE ROLE %I LOGIN', r); END IF;
    EXECUTE format('ALTER ROLE %I LOGIN PASSWORD %L', r, current_setting('dev.pw'));
    EXECUTE format('GRANT CONNECT ON DATABASE %I TO %I', current_database(), r);
  END LOOP;
END $$;

-- Delinquency: the migrator acts AS the owner; the runtime and the upstream reader get only their narrow group roles.
GRANT delinquency_owner TO delinquency_migrator;
GRANT delinquency_runtime TO delinquency_app;
GRANT delinquency_banking_reader TO banking_reader;
ALTER ROLE delinquency_migrator SET role = 'delinquency_owner';

-- ------------------------------------------------------------------------------------------------ schemas + default privileges
-- (schema, owner, runtime role). The owner runs DDL; the runtime role only reads/writes rows of objects the owner creates later.
DO $$
DECLARE s record;
BEGIN
  FOR s IN SELECT * FROM (VALUES
      ('iam', 'iam_migrator', 'iam_user'),
      ('collections', 'collections_migrator', 'collections_user'),
      ('communication', 'communication_migrator', 'communication_user'),
      ('policy_strategy', 'policy_strategy_migrator', 'policy_strategy_user'),
      ('simulator', 'simulator_migrator', 'simulator_user'),
      ('integration', 'integration_migrator', 'integration_user')) AS v(schema_name, owner_role, runtime_role) LOOP
    EXECUTE format('CREATE SCHEMA IF NOT EXISTS %I AUTHORIZATION %I', s.schema_name, s.owner_role);
    EXECUTE format('REVOKE ALL ON SCHEMA %I FROM PUBLIC', s.schema_name);
    EXECUTE format('GRANT USAGE ON SCHEMA %I TO %I', s.schema_name, s.runtime_role);
    EXECUTE format('ALTER ROLE %I SET search_path = %I', s.owner_role, s.schema_name);
    EXECUTE format('ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA %I GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO %I',
                   s.owner_role, s.schema_name, s.runtime_role);
    EXECUTE format('ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA %I GRANT USAGE, SELECT ON SEQUENCES TO %I',
                   s.owner_role, s.schema_name, s.runtime_role);
  END LOOP;
  -- the runtime roles use their own schema by default
  ALTER ROLE iam_user SET search_path = iam;
  ALTER ROLE collections_user SET search_path = collections;
  ALTER ROLE communication_user SET search_path = communication;
  ALTER ROLE policy_strategy_user SET search_path = policy_strategy;
END $$;

CREATE SCHEMA IF NOT EXISTS delinquency AUTHORIZATION delinquency_owner;
REVOKE ALL ON SCHEMA delinquency FROM PUBLIC;
GRANT USAGE ON SCHEMA delinquency TO delinquency_runtime;
ALTER DEFAULT PRIVILEGES FOR ROLE delinquency_owner IN SCHEMA delinquency GRANT SELECT ON TABLES TO delinquency_runtime;
ALTER DEFAULT PRIVILEGES FOR ROLE delinquency_owner IN SCHEMA delinquency GRANT USAGE, SELECT ON SEQUENCES TO delinquency_runtime;

-- ------------------------------------------------------------------------------------------------ seeder: owns the banking tables (public)
GRANT USAGE, CREATE ON SCHEMA public TO seed_owner;
-- the seeder's "Clear database" button needs to empty every service schema (data_seed/scripts/grant_seed_owner.sql); only existing schemas
DO $$
DECLARE s text; o text;
BEGIN
  FOREACH s IN ARRAY ARRAY['iam', 'collections', 'communication', 'delinquency', 'policy_strategy'] LOOP
    IF to_regnamespace(s) IS NULL THEN CONTINUE; END IF;
    EXECUTE format('GRANT USAGE ON SCHEMA %I TO seed_owner', s);
    EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE ON ALL TABLES IN SCHEMA %I TO seed_owner', s);
    EXECUTE format('GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA %I TO seed_owner', s);
    SELECT pg_get_userbyid(nspowner) INTO o FROM pg_namespace WHERE nspname = s;
    EXECUTE format('ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA %I GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE ON TABLES TO seed_owner', o, s);
    EXECUTE format('ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA %I GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO seed_owner', o, s);
  END LOOP;
END $$;

-- ------------------------------------------------------------------------------------------------ grants on tables that exist right now
-- A helper that grants only on the tables that exist (the banking tables appear after the data_seed migration, service tables after theirs).
CREATE OR REPLACE FUNCTION pg_temp.grant_on(privs text, tbls text[], grantee text) RETURNS void LANGUAGE plpgsql AS $$
DECLARE t text; present text[] := '{}';
BEGIN
  FOREACH t IN ARRAY tbls LOOP
    IF to_regclass(t) IS NOT NULL THEN present := present || t; END IF;
  END LOOP;
  IF array_length(present, 1) IS NOT NULL THEN
    EXECUTE format('GRANT %s ON %s TO %I', privs, (SELECT string_agg(x::regclass::text, ', ') FROM unnest(present) x), grantee);
  END IF;
END $$;

-- Collections: read-only upstream banking data, table by table (never ALL TABLES)
SELECT pg_temp.grant_on('SELECT', ARRAY['public.seed_runs', 'public.branches', 'public.products', 'public.customers', 'public.accounts',
  'public.loan_details', 'public.credit_card_details', 'public.repayment_schedules', 'public.card_statements', 'public.payment_transactions',
  'public.payment_allocations', 'public.account_balance_snapshots', 'public.delinquency_snapshots', 'public.banking_events',
  'public.event_delivery_status'], 'collections_user');
GRANT USAGE ON SCHEMA public TO collections_user, delinquency_banking_reader, banking_reader, simulator_user;

-- Delinquency: read-only upstream reader, and its runtime's rights inside its own schema
SELECT pg_temp.grant_on('SELECT', ARRAY['public.accounts', 'public.customers', 'public.products', 'public.branches', 'public.loan_details',
  'public.credit_card_details', 'public.repayment_schedules', 'public.card_statements', 'public.payment_transactions',
  'public.payment_allocations', 'public.account_balance_snapshots', 'public.delinquency_snapshots', 'public.seed_runs',
  'public.risk_profiles', 'public.banking_events', 'public.event_delivery_status'], 'delinquency_banking_reader');
DO $$
BEGIN
  IF to_regnamespace('delinquency') IS NOT NULL THEN
    GRANT SELECT ON ALL TABLES IN SCHEMA delinquency TO delinquency_runtime;
    GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA delinquency TO delinquency_runtime;
  END IF;
END $$;
SELECT pg_temp.grant_on('INSERT, UPDATE', ARRAY['delinquency.account_delinquency_state', 'delinquency.processed_events',
  'delinquency.event_consumer_state'], 'delinquency_runtime');
SELECT pg_temp.grant_on('INSERT', ARRAY['delinquency.delinquency_history', 'delinquency.delinquency_audit_logs', 'delinquency.event_outbox',
  'delinquency.outbox_acknowledgements'], 'delinquency_runtime');
SELECT pg_temp.grant_on('INSERT, DELETE', ARRAY['delinquency.reconciliation_runs'], 'delinquency_runtime');

-- Banking simulator: writes only the banking tables it needs (it only ever touches SIM- rows); no event_delivery_status (Kafka is the only path)
DO $$
BEGIN
  IF to_regclass('public.accounts') IS NOT NULL THEN GRANT SELECT ON ALL TABLES IN SCHEMA public TO simulator_user; END IF;
END $$;
SELECT pg_temp.grant_on('INSERT, UPDATE', ARRAY['public.customers', 'public.accounts', 'public.loan_details', 'public.repayment_schedules',
  'public.payment_transactions', 'public.ledger_entries', 'public.account_balance_snapshots', 'public.banking_events'], 'simulator_user');
SELECT pg_temp.grant_on('INSERT', ARRAY['public.payment_allocations'], 'simulator_user');
DO $$
BEGIN
  IF to_regclass('public.seed_runs') IS NOT NULL THEN GRANT UPDATE (as_of_date) ON public.seed_runs TO simulator_user;
GRANT INSERT ON public.products TO simulator_user;  -- the simulator can add loan product types (Product types page) END IF;
END $$;

-- Integration worker reads the banking events through the shared read-only reader
SELECT pg_temp.grant_on('SELECT', ARRAY['public.banking_events', 'public.accounts', 'public.seed_runs'], 'banking_reader');

-- ------------------------------------------------------------------------------------------------ report
\o
SELECT rolname AS role, rolcanlogin AS login, rolpassword IS NOT NULL AS has_password
FROM pg_roles
WHERE rolname IN ('seed_owner', 'iam_migrator', 'iam_user', 'collections_migrator', 'collections_user', 'communication_migrator',
                  'communication_user', 'policy_strategy_migrator', 'policy_strategy_user', 'delinquency_migrator', 'delinquency_app',
                  'banking_reader', 'simulator_migrator', 'simulator_user', 'integration_migrator', 'integration_user')
ORDER BY rolname;
