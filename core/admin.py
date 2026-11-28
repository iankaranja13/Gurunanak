from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from core.models import AuditLog, Setting, User


@admin.register(User)
class KamilishaUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (("Kamilisha", {"fields": ("role",)}),)
    list_display = ("username", "get_full_name", "role", "is_active")
    list_filter = ("role",)


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("time", "who", "action", "object_type", "object_id")
    list_filter = ("action",)

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


admin.site.register(Setting)
