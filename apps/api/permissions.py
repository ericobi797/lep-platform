"""Role-based permissions.

The class only decide which *roles* may use an endpoint or action.
"""

from rest_framework.permissions import BasePermission

from apps.accounts.access import get_role
from apps.accounts.models import Role


class HasRole(BasePermission):
    """Allows users whose role is in ``allowed_roles`` (default: any role)."""

    allowed_roles = frozenset(Role.values)
    message = "Your role does not allow this action."

    def has_permission(self, request, view):
        role = get_role(request.user)
        if role is None:
            self.message = "Your account has no role assigned."
            return False
        return role in self.allowed_roles


def roles(*allowed, name):
    return type(name, (HasRole,), {"allowed_roles": frozenset(allowed)})


IsLepAdmin = roles(Role.LEP_ADMIN, name="IsLepAdmin")
IsCountryAdmin = roles(Role.COUNTRY_ADMIN, name="IsCountryAdmin")
IsCountryStaff = roles(Role.COUNTRY_ADMIN, Role.COUNTRY_OFFICER, name="IsCountryStaff")
CanViewUsers = roles(Role.LEP_ADMIN, Role.COUNTRY_ADMIN, name="CanViewUsers")
