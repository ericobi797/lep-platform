"""Who a user is for access-control purposes.

"""

from .models import Role


def get_role(user):
    """The user's role, or None if they have no usable role.

    Superusers are treated as LEP Administrators so the platform can be
    operated before any profiles exist.
    """
    if user is None or not user.is_authenticated or not user.is_active:
        return None
    if user.is_superuser:
        return Role.LEP_ADMIN
    profile = getattr(user, "profile", None)
    return profile.role if profile else None


def get_country(user):
    """The country a country-level user belongs to, or None."""
    profile = getattr(user, "profile", None)
    return profile.country if profile and profile.country_id else None
