-- Apply explicitly after migration/restore, before starting the runtime API.
\set ON_ERROR_STOP on
BEGIN;
SET LOCAL ROLE ls360_migrator;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO ls360_runtime;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO ls360_runtime;
REVOKE INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER ON public.alembic_version FROM ls360_runtime;
GRANT SELECT ON public.alembic_version TO ls360_runtime;
COMMIT;
