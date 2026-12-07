import django_filters as filters
from django.contrib.auth import get_user_model

from apps.accounts.models import Role
from apps.countries.models import RecordStatus
from apps.records.models import BeneficiaryRecord


class RecordFilter(filters.FilterSet):
    country = filters.CharFilter(field_name="country__code", lookup_expr="iexact")
    status = filters.MultipleChoiceFilter(choices=RecordStatus.choices)
    program = filters.CharFilter(field_name="program__code", lookup_expr="iexact")
    district = filters.NumberFilter(field_name="district_id")
    registered_from = filters.DateFilter(field_name="registration_date", lookup_expr="gte")
    registered_to = filters.DateFilter(field_name="registration_date", lookup_expr="lte")
    reference = filters.CharFilter(field_name="beneficiary_reference", lookup_expr="istartswith")

    class Meta:
        model = BeneficiaryRecord
        fields = []


class UserFilter(filters.FilterSet):
    role = filters.ChoiceFilter(field_name="profile__role", choices=Role.choices)
    country = filters.CharFilter(field_name="profile__country__code", lookup_expr="iexact")
    is_active = filters.BooleanFilter()

    class Meta:
        model = get_user_model()
        fields = []
