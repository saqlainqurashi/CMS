-- DBA executes with psql -v migrator_pw="'...'" -v runtime_pw="'...'" -f this-file.sql
DO $$ BEGIN
 IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='communication_migrator') THEN CREATE ROLE communication_migrator LOGIN; END IF;
 IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='communication_user') THEN CREATE ROLE communication_user LOGIN; END IF;
END $$;
ALTER ROLE communication_migrator PASSWORD :migrator_pw;
ALTER ROLE communication_user PASSWORD :runtime_pw;
CREATE SCHEMA IF NOT EXISTS communication AUTHORIZATION communication_migrator;
REVOKE ALL ON SCHEMA communication FROM PUBLIC;
GRANT USAGE ON SCHEMA communication TO communication_user;
ALTER DEFAULT PRIVILEGES FOR ROLE communication_migrator IN SCHEMA communication GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO communication_user;
ALTER DEFAULT PRIVILEGES FOR ROLE communication_migrator IN SCHEMA communication GRANT USAGE, SELECT ON SEQUENCES TO communication_user;
-- No banking, IAM, Collections or Delinquency table grants.
