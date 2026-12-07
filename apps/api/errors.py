from django.core.exceptions import NON_FIELD_ERRORS
from rest_framework.serializers import as_serializer_error
from rest_framework.settings import api_settings


def django_validation_detail(exc):
    """Convert a Django ValidationError into rest framework error format.
    """
    detail = as_serializer_error(exc)
    if NON_FIELD_ERRORS in detail:
        detail[api_settings.NON_FIELD_ERRORS_KEY] = detail.pop(NON_FIELD_ERRORS)
    return detail
