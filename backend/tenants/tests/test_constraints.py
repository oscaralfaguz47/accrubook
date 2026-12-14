"""The database enforces the model rules, even for writes that skip the model (ADR 0008).

Each test writes with QuerySet.update() or a bulk insert, which bypass save() and full_clean(),
so only a database constraint can refuse the row.
"""

import pytest
from django.db import IntegrityError, transaction

from accounts.models import User
from tenants.models import Membership, Role, Tenant, TenantSettings

pytestmark = pytest.mark.django_db

PASSWORD = "correct-horse-battery-staple"  # noqa: S105 (a test user's password, not a secret)


def test_the_database_rejects_a_tenant_name_that_differs_only_in_case():
    Tenant.objects.create(name="Acme Consulting")
    other = Tenant.objects.create(name="Beta Advisors")

    with pytest.raises(IntegrityError, match="tenant_name_unique_ci"), transaction.atomic():
        Tenant.objects.filter(pk=other.pk).update(name="ACME consulting")


@pytest.mark.parametrize("blank", ["", "   "])
def test_the_database_rejects_a_blank_tenant_name(blank):
    tenant = Tenant.objects.create(name="Acme Consulting")

    with pytest.raises(IntegrityError, match="tenant_name_not_blank"), transaction.atomic():
        Tenant.objects.filter(pk=tenant.pk).update(name=blank)


def test_the_database_rejects_a_second_membership_for_the_same_user_and_tenant():
    user = User.objects.create_user("ana@example.com", PASSWORD)
    tenant = Tenant.objects.create(name="Acme Consulting")
    Membership.objects.create(user=user, tenant=tenant, role=Role.OWNER)

    with pytest.raises(IntegrityError, match="membership_user_tenant_unique"), transaction.atomic():
        Membership.objects.bulk_create([Membership(user=user, tenant=tenant, role=Role.MEMBER)])


def test_the_database_rejects_a_role_that_does_not_exist():
    user = User.objects.create_user("ana@example.com", PASSWORD)
    tenant = Tenant.objects.create(name="Acme Consulting")
    membership = Membership.objects.create(user=user, tenant=tenant, role=Role.MEMBER)

    with pytest.raises(IntegrityError, match="membership_role_valid"), transaction.atomic():
        Membership.objects.filter(pk=membership.pk).update(role="admin")


def test_the_database_rejects_a_second_settings_row_for_a_tenant():
    tenant = Tenant.objects.create(name="Acme Consulting")
    TenantSettings.objects.create(tenant=tenant)

    with (
        pytest.raises(IntegrityError, match="tenants_tenantsettings_tenant_id_key"),
        transaction.atomic(),
    ):
        TenantSettings.objects.bulk_create([TenantSettings(tenant=tenant)])
