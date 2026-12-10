"""Admin is for support staff debugging an account — not for reading cards.

Fields that identify a patient are deliberately kept out of the list view.
"""

from django.contrib import admin

from .models import EmergencyCard, EmergencyContact, ScanEvent


class EmergencyContactInline(admin.TabularInline):
    model = EmergencyContact
    extra = 0
    fields = ("name", "relationship", "phone", "show_publicly", "order")


@admin.register(EmergencyCard)
class EmergencyCardAdmin(admin.ModelAdmin):
    list_display = ("__str__", "blood_group", "is_public", "scan_count", "updated_at")
    list_filter = ("is_public", "blood_group", "organ_donor")
    search_fields = ("display_name", "user__username", "user__email")
    readonly_fields = ("public_id", "scan_count", "last_scanned_at", "created_at", "updated_at")
    exclude = ("pin_hash",)
    inlines = [EmergencyContactInline]
    date_hierarchy = "updated_at"


@admin.register(ScanEvent)
class ScanEventAdmin(admin.ModelAdmin):
    list_display = ("card", "scanned_at", "region_hint")
    list_filter = ("scanned_at",)
    readonly_fields = ("card", "scanned_at", "region_hint")

    def has_add_permission(self, request) -> bool:  # scans are system-generated
        return False
