from apps.accounts.access import get_country, get_role
from apps.accounts.models import Role


def access(request):
    """Expose the user's role and country to every template (for the nav bar)."""
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {}
    role = get_role(user)
    country = get_country(user)
    return {
        "user_role": role,
        "user_role_label": Role(role).label if role else "No role",
        "user_country": country,
    }
