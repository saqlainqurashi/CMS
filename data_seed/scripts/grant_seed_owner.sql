-- Lets the seed role (SEED_DATABASE_URL, e.g. seed_owner) clear data from every service schema,
-- which the "Clear database" button needs. Development / test databases only.
-- Run once as a Postgres admin against the bank-cms database:
--   psql -d bank-cms -f data_seed/scripts/grant_seed_owner.sql
DO $$
DECLARE s text; owner text;
BEGIN
  FOREACH s IN ARRAY ARRAY['iam','collections','communication','delinquency','policy_strategy'] LOOP
    EXECUTE format('GRANT USAGE ON SCHEMA %I TO seed_owner', s);
    EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE ON ALL TABLES IN SCHEMA %I TO seed_owner', s);
    EXECUTE format('GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA %I TO seed_owner', s);
    -- tables created later by migrations get the same grants
    SELECT pg_catalog.pg_get_userbyid(nspowner) INTO owner FROM pg_namespace WHERE nspname = s;
    EXECUTE format('ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA %I GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE ON TABLES TO seed_owner', owner, s);
    EXECUTE format('ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA %I GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO seed_owner', owner, s);
  END LOOP;
END $$;
