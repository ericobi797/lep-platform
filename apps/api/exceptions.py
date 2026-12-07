"""One error format for every API response.

    {"error": {"code": "not_found", "message": "Not found."}}
    {"error": {"code": "validation_error", "message": "...", "details": {"field": ["..."]}}}

Unexpected exceptions are not formatted here: they propagate to Django, which
logs them and returns ``server_error`` below, so stack traces and internal
messages never reach the client.
"""

import math

from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import JsonResponse
from django.views import defaults
from rest_framework import exceptions
from rest_framework.views import exception_handler

from .errors import django_validation_detail


def api_exception_handler(exc, context):
    # Model validation raises ValidationError; report it
    # as a 400 rather than a 500.
    if isinstance(exc, DjangoValidationError):
        exc = exceptions.ValidationError(django_validation_detail(exc))

    response = exception_handler(exc, context)
    if response is None:
        return None

    if isinstance(exc, exceptions.ValidationError):
        error = {
            "code": "validation_error",
            "message": "The request contains invalid data.",
            "details": response.data,
        }
    else:
        detail = response.data.get("detail", "") if isinstance(response.data, dict) else response.data
        error = {
            "code": getattr(detail, "code", None) or getattr(exc, "default_code", "error"),
            "message": str(detail),
        }
        if isinstance(exc, exceptions.Throttled) and exc.wait is not None:
            error["retry_after_seconds"] = math.ceil(exc.wait)

    response.data = {"error": error}
    return response


def _is_api(request):
    return request.path.startswith("/api/")


def not_found(request, exception=None):
    if _is_api(request):
        return JsonResponse({"error": {"code": "not_found", "message": "Not found."}}, status=404)
    return defaults.page_not_found(request, exception)


def server_error(request):
    if _is_api(request):
        return JsonResponse(
            {"error": {"code": "server_error", "message": "An unexpected error occurred."}},
            status=500,
        )
    return defaults.server_error(request)
