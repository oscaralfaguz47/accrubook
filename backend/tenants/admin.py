from django.contrib import admin

from .models import Membership, Tenant, TenantSettings


# Tenants and their settings are created only by the create_tenant command, together with the
# first owner (CONTEXT.md). Nothing here deletes them.
@admin.register(Tenant)
class TenantAdmin(admin.ModelAdmin):
    list_display = ["name", "created_at"]
    search_fields = ["name"]
    ordering = ["name"]
    readonly_fields = ["id", "created_at"]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(TenantSettings)
class TenantSettingsAdmin(admin.ModelAdmin):
    list_display = ["tenant", "updated_at"]
    ordering = ["tenant__name"]
    readonly_fields = ["id", "tenant", "created_at", "updated_at"]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


# Read-only until #64 enforces "a tenant always keeps at least one active owner" in the
# database; until then the admin must not be a way to remove the last owner.
@admin.register(Membership)
class MembershipAdmin(admin.ModelAdmin):
    list_display = ["user", "tenant", "role", "is_active"]
    list_filter = ["role", "is_active"]
    search_fields = ["user__email", "tenant__name"]
    ordering = ["tenant__name", "user__email"]
    list_select_related = ["user", "tenant"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
