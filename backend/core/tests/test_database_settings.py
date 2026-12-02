"""Database settings work behind Neon's pooler and fail fast (ADR 0007)."""

import runpy

import pytest
from django.conf import settings

SETTINGS_FILE = settings.BASE_DIR / "config" / "settings.py"
NEON_LIKE_URL = "postgres://app:test-only@db.example.com/app?sslmode=verify-full&sslrootcert=system"


def load_default_database(monkeypatch, url: str) -> dict:
    """Run settings.py with ``url`` as DATABASE_URL and return the default database."""
    monkeypatch.setenv("DATABASE_URL", url)
    return runpy.run_path(str(SETTINGS_FILE))["DATABASES"]["default"]


def test_server_side_cursors_are_disabled_for_the_transaction_pooler(monkeypatch):
    database = load_default_database(monkeypatch, NEON_LIKE_URL)

    assert database["DISABLE_SERVER_SIDE_CURSORS"] is True


def test_persistent_connections_end_before_neon_scales_to_zero(monkeypatch):
    database = load_default_database(monkeypatch, NEON_LIKE_URL)

    assert 0 < database["CONN_MAX_AGE"] < 300
    assert database["CONN_HEALTH_CHECKS"] is True


def test_connect_timeout_comes_from_code_and_wins_over_the_url(monkeypatch):
    database = load_default_database(monkeypatch, NEON_LIKE_URL + "&connect_timeout=99")

    assert database["OPTIONS"]["connect_timeout"] == 10


def test_tls_options_in_the_url_reach_the_driver(monkeypatch):
    options = load_default_database(monkeypatch, NEON_LIKE_URL)["OPTIONS"]

    assert options["sslmode"] == "verify-full"
    assert options["sslrootcert"] == "system"


def test_database_url_is_required(monkeypatch):
    monkeypatch.delenv("DATABASE_URL")

    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        runpy.run_path(str(SETTINGS_FILE))
