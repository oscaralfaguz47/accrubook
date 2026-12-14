#!/bin/sh
# Creates the database roles of ADR 0008 in the local and CI PostgreSQL container. The postgres
# image runs this once, when its data volume is empty, as the bootstrap superuser
# (POSTGRES_USER). After that nothing connects as the superuser:
#   accrubook_owner  owns the database and runs migrations. It has BYPASSRLS like Neon's
#                    neondb_owner, and CREATEDB so the test suite can create its database.
#   accrubook_app    the application and the test suite. No SUPERUSER, no BYPASSRLS, data
#                    access only, from infra/postgres/app-role-privileges.sql.
#
# This file is for the throwaway local and CI container only. Never run it, or its template1
# step, against Neon: there the roles and privileges are set by hand (#22).
set -eu

: "${DB_OWNER_PASSWORD:?DB_OWNER_PASSWORD is required (see .env.example)}"
: "${DB_APP_PASSWORD:?DB_APP_PASSWORD is required (see .env.example)}"

PRIVILEGES_SQL=/accrubook-postgres/app-role-privileges.sql

# Passwords reach SQL as psql variables (:'name' quotes them as literals), never by string
# concatenation, and the quoted heredoc keeps the shell from expanding anything in it.
psql --no-psqlrc --set ON_ERROR_STOP=1 \
  --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  --set owner_password="$DB_OWNER_PASSWORD" \
  --set app_password="$DB_APP_PASSWORD" \
  --set app_db="$POSTGRES_DB" \
  --set privileges_sql="$PRIVILEGES_SQL" <<'SQL'
CREATE ROLE accrubook_owner LOGIN NOSUPERUSER BYPASSRLS CREATEDB PASSWORD :'owner_password';
CREATE ROLE accrubook_app LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB PASSWORD :'app_password';

-- The database owner owns its public schema (through pg_database_owner), so the owner role can
-- create tables in it without a separate grant.
ALTER DATABASE :"app_db" OWNER TO accrubook_owner;

SET ROLE accrubook_owner;
\i :privileges_sql
RESET ROLE;

-- pytest-django creates the test database from template1, and CREATE DATABASE copies the
-- template's default privileges. Setting them in template1 gives the test database exactly the
-- application role's privileges from the same file. Local and CI container only: template1 in
-- Neon is never changed.
\connect template1
SET ROLE accrubook_owner;
\i :privileges_sql
RESET ROLE;
SQL
