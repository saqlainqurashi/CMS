-- DEVELOPMENT ONLY. Creates the three login roles the delinquency service's .env expects, ALL with the throwaway password 12345.
-- Never use in a shared or production database. Idempotent (re-running resets the passwords).
-- Run as the database administrator AFTER init_delinquency_roles.sql:
--   psql -d bank-cms -f scripts/db/init_delinquency_roles.sql -f scripts/db/dev_login_roles.sql
-- then migrate (as delinquency_migrator) and run scripts/db/grant_runtime.sql.

DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'delinquency_migrator') THEN CREATE ROLE delinquency_migrator LOGIN; END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'delinquency_app')      THEN CREATE ROLE delinquency_app LOGIN; END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'banking_reader')       THEN CREATE ROLE banking_reader LOGIN; END IF;
END $$;

ALTER ROLE delinquency_migrator PASSWORD '12345';
ALTER ROLE delinquency_app      PASSWORD '12345';
ALTER ROLE banking_reader       PASSWORD '12345';

-- Memberships: the migrator acts AS the owner (so migrations create owner-owned objects); the runtime and the upstream reader get only
-- their narrow group roles. Neither group inherits the other's rights.
GRANT delinquency_owner          TO delinquency_migrator;
GRANT delinquency_runtime        TO delinquency_app;
GRANT delinquency_banking_reader TO banking_reader;
ALTER ROLE delinquency_migrator SET role = 'delinquency_owner';   -- every migrator session starts as SET ROLE delinquency_owner
