"""The one-time switch to accounts.User, run against a real pre-switch database (ADR 0009).

Exception to the test suite's database role (ADR 0008, #58): the fixture below connects as the
owner role (DATABASE_DIRECT_URL), because the switch drops and creates tables, which the
application role cannot do. It is used only in this module, only for a scratch database with a
unique name that the fixture always drops, and never for the default connection, which keeps
running as the application role (core/tests/test_database_role.py checks it).

The scratch database is loaded from pre_switch_database.sql, the schema and data every
environment had before the switch. #66 deletes this module with the command.
"""

import uuid
from io import StringIO
from pathlib import Path

import dj_database_url
import psycopg
import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connections
from psycopg import sql

from config.env import env_str

PRE_SWITCH_SQL = Path(__file__).with_name("pre_switch_database.sql")
ALIAS = "pre_switch"

# Every table, column, constraint and index in the public schema, as comparable text.
SCHEMA_SQL = """
SELECT 'column ' || c.relname || '.' || a.attname || ' '
       || format_type(a.atttypid, a.atttypmod)
       || CASE WHEN a.attnotnull THEN ' not null' ELSE '' END
FROM pg_attribute a
JOIN pg_class c ON c.oid = a.attrelid
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public' AND c.relkind = 'r' AND a.attnum > 0 AND NOT a.attisdropped
UNION ALL
SELECT 'constraint ' || conrelid::regclass || ' ' || conname || ' ' || pg_get_constraintdef(oid)
FROM pg_constraint
WHERE connamespace = 'public'::regnamespace
UNION ALL
SELECT 'index ' || indexdef FROM pg_indexes WHERE schemaname = 'public'
ORDER BY 1
"""


def _owner_conninfo(dbname: str) -> dict:
    owner = dj_database_url.parse(env_str("DATABASE_DIRECT_URL"))
    return {
        "host": owner["HOST"],
        "port": owner["PORT"] or 5432,
        "user": owner["USER"],
        "password": owner["PASSWORD"],
        "dbname": dbname,
    }


@pytest.fixture
def pre_switch_database(django_db_setup, django_db_blocker):
    """A scratch database in the pre-switch state, reachable as the ALIAS connection."""
    name = f"test_pre_switch_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(**_owner_conninfo("postgres"), autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    try:
        with psycopg.connect(**_owner_conninfo(name)) as loader:
            loader.execute(PRE_SWITCH_SQL.read_text())
        owner = _owner_conninfo(name)
        connections.settings[ALIAS] = {
            **connections["default"].settings_dict,
            "NAME": name,
            "USER": owner["user"],
            "PASSWORD": owner["password"],
        }
        with django_db_blocker.unblock():
            yield ALIAS
    finally:
        if ALIAS in connections.settings:
            connections[ALIAS].close()
            del connections[ALIAS]
            del connections.settings[ALIAS]
        with psycopg.connect(**_owner_conninfo("postgres"), autocommit=True) as admin:
            admin.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name))
            )


def _fetch(alias: str, query: str) -> list[tuple]:
    with connections[alias].cursor() as cursor:
        cursor.execute(query)
        return cursor.fetchall()


def _swap(alias: str) -> str:
    out = StringIO()
    call_command("migrate_with_user_swap", database=alias, stdout=out)
    return out.getvalue()


def test_switches_a_pre_switch_database_to_the_schema_of_a_new_one(pre_switch_database):
    output = _swap(pre_switch_database)

    assert "Removed auth.User tables and admin history." in output
    assert _fetch(pre_switch_database, SCHEMA_SQL) == _fetch("default", SCHEMA_SQL)
    assert _fetch(
        pre_switch_database,
        "SELECT confrelid::regclass::text FROM pg_constraint"
        " WHERE conrelid = 'django_admin_log'::regclass AND contype = 'f'"
        " AND conname LIKE '%user_id%'",
    ) == [("accounts_user",)]


def test_a_second_run_applies_nothing(pre_switch_database):
    _swap(pre_switch_database)

    output = _swap(pre_switch_database)

    assert "Removed" not in output
    assert "No migrations to apply." in output


def test_refuses_and_changes_nothing_when_auth_user_holds_a_row(pre_switch_database):
    _fetch(
        pre_switch_database,
        "INSERT INTO auth_user (password, is_superuser, username, first_name, last_name, email,"
        " is_staff, is_active, date_joined)"
        " VALUES ('x', false, 'old', '', '', 'old@example.com', false, true, now())"
        " RETURNING id",
    )

    with pytest.raises(CommandError, match="auth_user holds rows"):
        _swap(pre_switch_database)

    assert _fetch(
        pre_switch_database,
        "SELECT (SELECT count(*) FROM django_migrations WHERE app = 'admin'),"
        " (SELECT count(*) FROM auth_user),"
        " to_regclass('django_admin_log') IS NOT NULL,"
        " to_regclass('accounts_user') IS NULL",
    ) == [(3, 1, True, True)]


@pytest.mark.django_db
def test_on_a_new_database_it_only_migrates():
    output = _swap("default")

    assert "Removed" not in output
    assert "No migrations to apply." in output
