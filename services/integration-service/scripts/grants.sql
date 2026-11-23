-- DEVELOPMENT / DEMO ONLY. One-time database preparation for the banking simulator + integration pipeline (run as a superuser, e.g.
-- `psql "$ADMIN_URL" -f services/integration-service/scripts/grants.sql`). Replace CHANGE_ME. Runtime and migration roles are separate.
--
--   simulator_user        runtime of banking-simulator-service: DML on the banking tables (it only ever touches SIM- rows) + its own schema
--   simulator_migrator    owns the `simulator` schema (DDL)
--   integration_user      runtime of integration-service: its own `integration` schema, SELECT on the banking tables via banking_reader
--   integration_migrator  owns the `integration` schema (DDL)
--   banking_reader        (already exists for Delinquency) read-only on the banking tables
DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'simulator_user') THEN CREATE ROLE simulator_user LOGIN PASSWORD 'CHANGE_ME'; END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'simulator_migrator') THEN CREATE ROLE simulator_migrator LOGIN PASSWORD 'CHANGE_ME'; END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'integration_user') THEN CREATE ROLE integration_user LOGIN PASSWORD 'CHANGE_ME'; END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'integration_migrator') THEN CREATE ROLE integration_migrator LOGIN PASSWORD 'CHANGE_ME'; END IF;
END $$;

CREATE SCHEMA IF NOT EXISTS simulator AUTHORIZATION simulator_migrator;
CREATE SCHEMA IF NOT EXISTS integration AUTHORIZATION integration_migrator;

-- simulator runtime: its schema + the banking tables it writes (no TRUNCATE/DDL, no event_delivery_status: Kafka is the only delivery path)
GRANT USAGE ON SCHEMA simulator TO simulator_user;
ALTER DEFAULT PRIVILEGES FOR ROLE simulator_migrator IN SCHEMA simulator GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO simulator_user;
ALTER DEFAULT PRIVILEGES FOR ROLE simulator_migrator IN SCHEMA simulator GRANT USAGE, SELECT ON SEQUENCES TO simulator_user;
GRANT USAGE ON SCHEMA public TO simulator_user;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO simulator_user;
GRANT INSERT, UPDATE ON public.customers, public.accounts, public.loan_details, public.repayment_schedules, public.payment_transactions,
      public.ledger_entries, public.account_balance_snapshots, public.banking_events TO simulator_user;
GRANT INSERT ON public.payment_allocations TO simulator_user;
GRANT UPDATE (as_of_date) ON public.seed_runs TO simulator_user;
GRANT INSERT ON public.products TO simulator_user;  -- the simulator can add loan product types

-- integration runtime
GRANT USAGE ON SCHEMA integration TO integration_user;
ALTER DEFAULT PRIVILEGES FOR ROLE integration_migrator IN SCHEMA integration GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO integration_user;
GRANT USAGE ON SCHEMA public TO banking_reader;
GRANT SELECT ON public.banking_events, public.accounts, public.seed_runs TO banking_reader;
