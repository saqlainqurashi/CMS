-- OPTIONAL. Lets the Policy & Strategy screens list the product categories loaded by the data-seed tooling.
-- Creates a login role that can ONLY read product code/name/category from the banking schema; point BANKING_DATABASE_URL at it.
--   psql -d bank-cms -v reader_pw="'...'" -f scripts/db/grant_banking_products_reader.sql
-- Re-running is safe. The policy runtime role itself keeps NO access to banking schemas.
DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'policy_products_reader') THEN
    CREATE ROLE policy_products_reader LOGIN;
  END IF;
END $$;
ALTER ROLE policy_products_reader PASSWORD :reader_pw;
GRANT CONNECT ON DATABASE "bank-cms" TO policy_products_reader;
GRANT USAGE ON SCHEMA public TO policy_products_reader;
GRANT SELECT (product_code, product_name, category) ON public.products TO policy_products_reader;
