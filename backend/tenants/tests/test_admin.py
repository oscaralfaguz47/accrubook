import pytest

from accounts.models import User
from tenants.models import Membership, Role, Tenant, TenantSettings

pytestmark = pytest.mark.django_db

PASSWORD = "correct-horse-battery-staple"  # noqa: S105 (a test user's password, not a secret)


@pytest.fixture
def operator_client(client):
    client.force_login(User.objects.create_superuser("operator@example.com", PASSWORD))
    return client


@pytest.fixture
def membership():
    tenant = Tenant.objects.create(name="Acme Consulting")
    TenantSettings.objects.create(tenant=tenant)
    user = User.objects.create_user("ana@example.com", PASSWORD)
    return Membership.objects.create(user=user, tenant=tenant, role=Role.OWNER)


@pytest.mark.parametrize("model", ["tenant", "membership", "tenantsettings"])
def test_the_operator_lists_each_model_in_the_admin(operator_client, membership, model):
    response = operator_client.get(f"/admin/tenants/{model}/")

    assert response.status_code == 200
    assert "Acme Consulting" in response.text


def test_the_operator_views_a_membership(operator_client, membership):
    response = operator_client.get(f"/admin/tenants/membership/{membership.pk}/change/")

    assert response.status_code == 200
    assert "ana@example.com" in response.text


# Until #64 puts the last-owner rule in the database, the admin must not be a way around it.
def test_the_admin_cannot_add_a_membership(operator_client):
    assert operator_client.get("/admin/tenants/membership/add/").status_code == 403


def test_the_admin_cannot_change_a_membership(operator_client, membership):
    response = operator_client.post(
        f"/admin/tenants/membership/{membership.pk}/change/",
        {"role": Role.MEMBER, "is_active": ""},
    )

    assert response.status_code == 403
    membership.refresh_from_db()
    assert (membership.role, membership.is_active) == (Role.OWNER, True)


def test_the_admin_cannot_delete_a_membership(operator_client, membership):
    response = operator_client.post(
        f"/admin/tenants/membership/{membership.pk}/delete/", {"post": "yes"}
    )

    assert response.status_code == 403
    assert Membership.objects.filter(pk=membership.pk).exists()


# A tenant is created together with its first owner and its settings (CONTEXT.md), so only the
# create_tenant command creates either.
@pytest.mark.parametrize("model", ["tenant", "tenantsettings"])
def test_the_admin_cannot_add_a_tenant_or_its_settings(operator_client, model):
    assert operator_client.get(f"/admin/tenants/{model}/add/").status_code == 403
