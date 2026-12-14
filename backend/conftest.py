import dj_database_url
import pytest
from django.core.cache import cache
from django.core.management import call_command
from django.db import connections
from django.test import override_settings
from rest_framework.test import APIClient

from config.env import env_str

# Credentials are the only part that changes between the two roles; host, port and options stay
# as settings.py built them from DATABASE_URL.
_CREDENTIAL_KEYS = ("USER", "PASSWORD")


def _use_credentials(credentials: dict) -> None:
    connection = connections["default"]
    connection.close()
    connection.settings_dict.update(credentials)


@pytest.fixture(scope="session")
def _role_credentials() -> dict[str, dict]:
    """The application role (DATABASE_URL) and the owner role (DATABASE_DIRECT_URL)."""
    owner = dj_database_url.parse(env_str("DATABASE_DIRECT_URL"))
    app = connections["default"].settings_dict
    return {
        "owner": {key: owner[key] for key in _CREDENTIAL_KEYS},
        "app": {key: app[key] for key in _CREDENTIAL_KEYS},
    }


@pytest.fixture(scope="session")
def django_db_modify_db_settings(django_db_modify_db_settings_parallel_suffix, _role_credentials):
    """Create and migrate the test database as the owner role, as `migrate` runs in production.

    The application role cannot create a database or tables (ADR 0008).
    """
    _use_credentials(_role_credentials["owner"])


@pytest.fixture(scope="session")
def django_db_setup(django_db_setup, _role_credentials):
    """Run every test as the application role, then hand back to the owner for teardown.

    pytest-django's own django_db_setup (requested above) has created the test database by now.
    """
    _use_credentials(_role_credentials["app"])
    yield
    _use_credentials(_role_credentials["owner"])


@pytest.fixture(scope="session", autouse=True)
def _collected_static(tmp_path_factory):
    """Collect static files once, as the image build does.

    Production storage needs the manifest: without it, any page with {% static %}
    (the admin) fails with "Missing staticfiles manifest entry".
    """
    static_root = tmp_path_factory.mktemp("staticfiles")
    with override_settings(STATIC_ROOT=static_root):
        call_command("collectstatic", "--noinput", verbosity=0)
        yield static_root


@pytest.fixture(autouse=True)
def _clear_cache():
    """Every test starts with empty throttle counters, whatever ran before it."""
    cache.clear()


@pytest.fixture
def api_client() -> APIClient:
    """An unauthenticated DRF test client."""
    return APIClient()
