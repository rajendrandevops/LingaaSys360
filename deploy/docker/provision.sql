-- OPERATOR-APPROVED FRESH CLUSTER ONLY. This is never mounted as an init script.
-- Run as the bootstrap role inside the new deployment, before any API starts.
\set ON_ERROR_STOP on
\getenv deployment_db POSTGRES_DB
BEGIN;
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_tables WHERE schemaname = 'public') THEN
    RAISE EXCEPTION 'Provisioning requires a fresh empty public schema';
  END IF;
END $$;
CREATE ROLE ls360_migrator LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE ls360_runtime LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
ALTER DATABASE :"deployment_db" OWNER TO ls360_migrator;
REVOKE ALL ON DATABASE :"deployment_db" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"deployment_db" TO ls360_migrator, ls360_runtime;
REVOKE CONNECT ON DATABASE postgres, template1 FROM PUBLIC;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
ALTER SCHEMA public OWNER TO ls360_migrator;
GRANT USAGE ON SCHEMA public TO ls360_runtime;
-- Read-only system identity for the fixed-target migration preflight only.
GRANT EXECUTE ON FUNCTION pg_catalog.pg_control_system() TO ls360_migrator;
ALTER DEFAULT PRIVILEGES FOR ROLE ls360_migrator IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO ls360_runtime;
ALTER DEFAULT PRIVILEGES FOR ROLE ls360_migrator IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO ls360_runtime;
COMMIT;
-- Passwords are deliberately absent. Use psql \password interactively as documented.
