from django.contrib import admin

from .models import BeneficiaryRecord


@admin.register(BeneficiaryRecord)
class BeneficiaryRecordAdmin(admin.ModelAdmin):
    list_display = ("beneficiary_reference", "country", "district", "program", "status", "registration_date")
    list_filter = ("country", "status", "program")
    search_fields = ("beneficiary_reference",)
    date_hierarchy = "registration_date"
    list_select_related = ("country", "district", "program")
    readonly_fields = ("public_id", "created_by", "created_at", "updated_at")
