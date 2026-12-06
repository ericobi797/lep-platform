"""Country-level data isolation, applied at the query layer.

Every queryset of country-owned data goes through ``for_user(user)``. This is
the single place that decides which countries a user can see, so views, APIs
and dashboards cannot each implement (and get wrong) their own filtering.
"""

from django.db import models


class CountryScopedQuerySet(models.QuerySet):
    #: Lookup path from this model to the Country primary key.
    country_field = "country"

    def for_user(self, user):
        """Return only rows the user is allowed to see

        returns none for anonymous users, inactive users and users without a
        profile get an empty queryset.
        """
        if user is None or not user.is_authenticated or not user.is_active:
            return self.none()
        if user.is_superuser:
            return self

        profile = getattr(user, "profile", None)
        if profile is None:
            return self.none()
        if profile.has_global_access:
            return self
        if profile.country_id is None:
            return self.none()
        return self.filter(**{self.country_field: profile.country_id})

    def for_country(self, country):
        """Filters based on country"""
        return self.filter(**{self.country_field: getattr(country, "pk", country)})
