-- Run with psql as the database administrator against the intended database.
-- Group roles contain no credentials. Provision login/passwords outside source control.
DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='delinquency_owner') THEN CREATE ROLE delinquency_owner NOLOGIN; END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='delinquency_runtime') THEN CREATE ROLE delinquency_runtime NOLOGIN; END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='delinquency_banking_reader') THEN CREATE ROLE delinquency_banking_reader NOLOGIN; END IF;
END $$;
CREATE SCHEMA IF NOT EXISTS delinquency AUTHORIZATION delinquency_owner;
REVOKE ALL ON SCHEMA delinquency FROM PUBLIC;
GRANT USAGE ON SCHEMA delinquency TO delinquency_runtime;
GRANT USAGE ON SCHEMA public TO delinquency_banking_reader;
GRANT SELECT ON public.accounts, public.customers, public.products, public.branches, public.loan_details,
  public.credit_card_details, public.repayment_schedules, public.card_statements, public.payment_transactions,
  public.payment_allocations, public.account_balance_snapshots, public.delinquency_snapshots, public.seed_runs,
  public.risk_profiles, public.banking_events, public.event_delivery_status TO delinquency_banking_reader;
-- Run migrations as delinquency_owner (SET ROLE through your migrator connection), then execute grants below.
-- Separate files allow bootstrap before tables exist without blanket future-table write privileges.
