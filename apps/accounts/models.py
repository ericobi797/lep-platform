"""User roles and country assignment.

Each user has one profile holding their role and, for country roles, the one
country they belong to. A database check constraint makes it impossible to
store a country role without a country, or a global role with one.
"""

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.countries.models import Country, TimeStampedModel
from apps.countries.scoping import CountryScopedQuerySet


class Role(models.TextChoices):
    LEP_ADMIN = "lep_admin", "LEP Administrator"
    COUNTRY_ADMIN = "country_admin", "Country Administrator"
    COUNTRY_OFFICER = "country_officer", "Country Officer"


GLOBAL_ROLES = {Role.LEP_ADMIN}


class UserProfile(TimeStampedModel):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    role = models.CharField(max_length=20, choices=Role.choices)
    country = models.ForeignKey(
        Country,
        on_delete=models.PROTECT,
        related_name="user_profiles",
        null=True,
        blank=True,
        help_text="Required for country roles; must be empty for LEP Administrators.",
    )

    # Country users see profiles in their own country only. LEP admin profiles
    # have no country hence visible to LEP admins only.
    objects = CountryScopedQuerySet.as_manager()

    class Meta:
        ordering = ["user__username"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    (Q(role=Role.LEP_ADMIN) & Q(country__isnull=True))
                    | (Q(role__in=[Role.COUNTRY_ADMIN, Role.COUNTRY_OFFICER]) & Q(country__isnull=False))
                ),
                name="profile_role_matches_country",
            ),
        ]
        indexes = [
            models.Index(fields=["country", "role"], name="profile_country_role_idx"),
        ]

    def __str__(self):
        return f"{self.user} - {self.get_role_display()}"

    @property
    def has_global_access(self):
        return self.role in GLOBAL_ROLES

    @property
    def is_country_admin(self):
        return self.role == Role.COUNTRY_ADMIN

    def can_access_country(self, country):
        country_id = getattr(country, "pk", country)
        return self.has_global_access or self.country_id == country_id
