import uuid

from django.conf import settings
from django.db import models
from django.db.models.functions import Length, Lower, Trim
from django.db.models.lookups import GreaterThan
from django.utils import timezone


class Tenant(models.Model):
    """A consultancy: the boundary its data lives in (CONTEXT.md). Global, not under RLS."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=200)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [
            # The name identifies a tenant for the operator's command; the tenant never
            # appears in a URL, so no slug.
            models.UniqueConstraint(Lower("name"), name="tenant_name_unique_ci"),
            models.CheckConstraint(
                condition=GreaterThan(Length(Trim("name")), 0), name="tenant_name_not_blank"
            ),
        ]

    def __str__(self) -> str:
        return self.name


class Role(models.TextChoices):
    """What a membership allows in its tenant. The database stores the code, never the label."""

    OWNER = "owner", "Owner"
    MEMBER = "member", "Member"


class Membership(models.Model):
    """Gives one user access to one tenant with a role. Global, not under RLS (ADR 0008)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    # No index of its own: membership_user_tenant_unique leads with user_id and serves lookups
    # by user, such as listing a user's tenants.
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="memberships",
        db_index=False,
    )
    tenant = models.ForeignKey(Tenant, on_delete=models.PROTECT, related_name="memberships")
    role = models.CharField(max_length=16, choices=Role.choices)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "tenant"], name="membership_user_tenant_unique"
            ),
            # choices are only checked by full_clean(); a new role must update this constraint
            # in its migration.
            models.CheckConstraint(
                condition=models.Q(role__in=Role.values), name="membership_role_valid"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.user} in {self.tenant} ({self.role})"


class TenantSettings(models.Model):
    """The options one tenant chooses for itself (CONTEXT.md). Tenant-owned: RLS comes in #62."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    # OneToOne makes tenant_id unique: one settings row per tenant, in the database too.
    tenant = models.OneToOneField(Tenant, on_delete=models.CASCADE, related_name="settings")
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "tenant settings"

    def __str__(self) -> str:
        return f"Settings of {self.tenant}"
