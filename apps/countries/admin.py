from django.contrib import admin

from .models import Country, CountryConfiguration, District, Program


class CountryConfigurationInline(admin.StackedInline):
    model = CountryConfiguration
    can_delete = False


@admin.register(Country)
class CountryAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "is_active", "data_region")
    list_filter = ("is_active",)
    search_fields = ("code", "name")
    inlines = [CountryConfigurationInline]


@admin.register(District)
class DistrictAdmin(admin.ModelAdmin):
    list_display = ("name", "country")
    list_filter = ("country",)
    search_fields = ("name",)


@admin.register(Program)
class ProgramAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "country", "is_active")
    list_filter = ("country", "is_active")
    search_fields = ("code", "name")
