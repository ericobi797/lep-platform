"""Rate limits on top of the global per-user and per-IP limits.

Rates are set in settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"].
"""

from rest_framework.permissions import SAFE_METHODS
from rest_framework.throttling import AnonRateThrottle, UserRateThrottle


class LoginRateThrottle(AnonRateThrottle):
    """Limits login attempts per client IP."""

    scope = "login"


class WriteRateThrottle(UserRateThrottle):
    """A lower per-user limit for requests that change data."""

    scope = "write"

    def allow_request(self, request, view):
        if request.method in SAFE_METHODS:
            return True
        return super().allow_request(request, view)
