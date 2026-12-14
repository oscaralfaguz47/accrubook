"""The test suite must run as a role that row-level security applies to (ADR 0008).

If any of these fail, the suite is connected as the wrong role and a tenant isolation test
could pass without proving anything.
"""

import pytest
from django.db import connection

pytestmark = pytest.mark.django_db


def _fetch(sql: str) -> list[tuple]:
    with connection.cursor() as cursor:
        cursor.execute(sql)
        return cursor.fetchall()


def test_role_is_not_superuser_and_cannot_bypass_rls():
    assert _fetch("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user") == [
        (False, False)
    ]


def test_role_owns_no_table():
    # A table's owner skips its policies unless FORCE ROW LEVEL SECURITY is set.
    assert (
        _fetch(
            "SELECT tablename FROM pg_tables"
            " WHERE schemaname = 'public' AND tableowner = current_user"
        )
        == []
    )


def test_role_cannot_create_in_public_schema():
    assert _fetch("SELECT has_schema_privilege(current_user, 'public', 'CREATE')") == [(False,)]


def test_role_cannot_truncate_any_table():
    # TRUNCATE ignores row-level security, so the application role never has it, not even in
    # the test database. That rules out Django's transactional tests, which flush with TRUNCATE
    # (ADR 0008).
    assert (
        _fetch(
            "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
            " WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')"
            " AND has_table_privilege(current_user, c.oid, 'TRUNCATE')"
        )
        == []
    )


def test_role_can_read_and_write_data():
    # The privileges file grants data access on the tables migrations create.
    assert _fetch(
        "SELECT bool_and("
        "has_table_privilege(current_user, c.oid, 'SELECT, INSERT, UPDATE, DELETE'))"
        " FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
        " WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')"
    ) == [(True,)]
