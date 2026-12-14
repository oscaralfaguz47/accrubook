-- Privileges of the application role, accrubook_app (ADR 0008). This file is the only place
-- they are defined. The local and CI init script runs it, and the maintainer runs it in each
-- Neon project (#22). Do not grant the application role anything elsewhere.
--
-- Run it connected to the application's database as the owner role, the role that runs
-- migrations (accrubook_owner locally, neondb_owner in Neon). Default privileges apply to
-- objects that role creates from now on; the GRANT ... ON ALL statements cover the ones that
-- already exist. Running it again changes nothing.
--
-- Data access only. The application role gets no TRUNCATE (it ignores row-level security),
-- no REFERENCES and no TRIGGER, and it cannot create objects or own any.

GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO accrubook_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO accrubook_app;

ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO accrubook_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO accrubook_app;
