-- One-off, SAFE initialisation of the Collections database roles and schema. Run by a DBA / superuser:
--   psql -d bank-cms -v migrator_pw="'...'" -v runtime_pw="'...'" -f scripts/db/init_collections_roles.sql
-- Passwords are supplied as psql variables so they never live in this file.
--
-- * Creates schema `collections`, owned by the migration role. It is the ONLY schema this service can write.
-- * Gives the runtime role READ-ONLY access to the upstream banking tables (data_seed, schema `public`).
--   Collections never writes collection results back into authoritative financial tables.
-- * Grants nothing on the IAM schema.
-- Re-running is safe (idempotent).

DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'collections_migrator') THEN
    CREATE ROLE collections_migrator LOGIN;
  END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'collections_user') THEN
    CREATE ROLE collections_user LOGIN;
  END IF;
END $$;

ALTER ROLE collections_migrator PASSWORD :migrator_pw;
ALTER ROLE collections_user PASSWORD :runtime_pw;

CREATE SCHEMA IF NOT EXISTS collections AUTHORIZATION collections_migrator;
GRANT CONNECT ON DATABASE "bank-cms" TO collections_migrator, collections_user;
GRANT USAGE ON SCHEMA collections TO collections_user;
ALTER ROLE collections_migrator SET search_path = collections;
ALTER ROLE collections_user SET search_path = collections;

-- Objects created later by the migration role are automatically usable by the runtime role.
ALTER DEFAULT PRIVILEGES FOR ROLE collections_migrator IN SCHEMA collections
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO collections_user;
ALTER DEFAULT PRIVILEGES FOR ROLE collections_migrator IN SCHEMA collections
  GRANT USAGE, SELECT ON SEQUENCES TO collections_user;
-- NOTE: migration 0001 narrows the append-only tables (audit, status history, assignments, escalations) to SELECT, INSERT.

REVOKE ALL ON SCHEMA collections FROM PUBLIC;

-- Upstream banking data: read-only, table by table (never `ALL TABLES`).
GRANT USAGE ON SCHEMA public TO collections_user;
GRANT SELECT ON public.seed_runs, public.branches, public.products, public.customers, public.accounts,
                public.loan_details, public.credit_card_details, public.repayment_schedules, public.card_statements,
                public.payment_transactions, public.payment_allocations, public.account_balance_snapshots,
                public.delinquency_snapshots, public.banking_events, public.event_delivery_status
  TO collections_user;
