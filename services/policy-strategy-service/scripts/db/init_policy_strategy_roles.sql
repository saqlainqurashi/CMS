-- One-off, SAFE initialisation of the Policy & Strategy database roles and schema. Run by a DBA / superuser:
--   psql -d bank-cms -v migrator_pw="'...'" -v runtime_pw="'...'" -f scripts/db/init_policy_strategy_roles.sql
-- Passwords are supplied as psql variables so they never live in this file. Re-running is safe (idempotent).
--
-- * Schema `policy_strategy` is owned by the migration role and is the ONLY schema this service can write.
-- * The runtime role gets no access to IAM, Collections, Delinquency, Communication or banking schemas.
-- * Migration 0001 narrows the runtime role further (append-only ledgers: SELECT, INSERT only).

DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'policy_strategy_migrator') THEN
    CREATE ROLE policy_strategy_migrator LOGIN;
  END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'policy_strategy_user') THEN
    CREATE ROLE policy_strategy_user LOGIN;
  END IF;
END $$;

ALTER ROLE policy_strategy_migrator PASSWORD :migrator_pw;
ALTER ROLE policy_strategy_user PASSWORD :runtime_pw;

CREATE SCHEMA IF NOT EXISTS policy_strategy AUTHORIZATION policy_strategy_migrator;
GRANT CONNECT ON DATABASE "bank-cms" TO policy_strategy_migrator, policy_strategy_user;
GRANT USAGE ON SCHEMA policy_strategy TO policy_strategy_user;
ALTER ROLE policy_strategy_migrator SET search_path = policy_strategy;
ALTER ROLE policy_strategy_user SET search_path = policy_strategy;

ALTER DEFAULT PRIVILEGES FOR ROLE policy_strategy_migrator IN SCHEMA policy_strategy
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO policy_strategy_user;
ALTER DEFAULT PRIVILEGES FOR ROLE policy_strategy_migrator IN SCHEMA policy_strategy
  GRANT USAGE, SELECT ON SEQUENCES TO policy_strategy_user;

REVOKE ALL ON SCHEMA policy_strategy FROM PUBLIC;
