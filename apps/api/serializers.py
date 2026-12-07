from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from rest_framework import serializers

from apps.accounts.access import get_role
from apps.countries.models import Country, CountryConfiguration, District, Program, RecordStatus
from apps.records.models import BeneficiaryRecord

from .errors import django_validation_detail


# countries
class CountrySerializer(serializers.ModelSerializer):
    class Meta:
        model = Country
        fields = ["id", "code", "name", "is_active", "timezone"]


class CountryConfigurationSerializer(serializers.ModelSerializer):
    initial_status = serializers.CharField(read_only=True)
    statuses = serializers.ListField(child=serializers.CharField(), read_only=True)
    transitions = serializers.SerializerMethodField()

    class Meta:
        model = CountryConfiguration
        fields = ["require_district", "initial_status", "statuses", "transitions", "feature_flags"]

    def get_transitions(self, obj):
        return obj.workflow.get("transitions", {})


class DistrictSerializer(serializers.ModelSerializer):
    class Meta:
        model = District
        fields = ["id", "name"]


class ProgramSerializer(serializers.ModelSerializer):
    class Meta:
        model = Program
        fields = ["code", "name", "is_active"]


class CountryDetailSerializer(CountrySerializer):
    configuration = CountryConfigurationSerializer(read_only=True)
    districts = DistrictSerializer(many=True, read_only=True)
    programs = ProgramSerializer(many=True, read_only=True)

    class Meta(CountrySerializer.Meta):
        fields = CountrySerializer.Meta.fields + ["data_region", "configuration", "districts", "programs"]


# records
class RecordSerializer(serializers.ModelSerializer):
    """Reads and creates beneficiary records.

    The country is never taken from the request: the view passes the user's
    own country in the serializer context. District and program choices are
    limited to that country, so an ID from another country is reported as
    "does not exist".
    """

    id = serializers.UUIDField(source="public_id", read_only=True)
    country = serializers.CharField(source="country.code", read_only=True)
    district = serializers.PrimaryKeyRelatedField(queryset=District.objects.none(), required=False, allow_null=True)
    program = serializers.SlugRelatedField(slug_field="code", queryset=Program.objects.none())
    created_by = serializers.SerializerMethodField()

    class Meta:
        model = BeneficiaryRecord
        fields = [
            "id",
            "beneficiary_reference",
            "country",
            "district",
            "program",
            "status",
            "registration_date",
            "created_by",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["status", "created_at", "updated_at"]
        validators = []

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        country = self.context.get("country")
        if country is not None:
            self.fields["district"].queryset = District.objects.filter(country=country)
            self.fields["program"].queryset = Program.objects.filter(country=country, is_active=True)

    def get_created_by(self, obj):
        return obj.created_by.username if obj.created_by_id else None

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["district"] = {"id": instance.district_id, "name": instance.district.name} if instance.district_id else None
        data["program"] = {"code": instance.program.code, "name": instance.program.name}
        return data

    @staticmethod
    def _initial_status(country):
        config = getattr(country, "configuration", None)
        return config.initial_status if config else RecordStatus.PENDING

    def validate(self, attrs):
        country = self.context["country"]
        record = BeneficiaryRecord(country=country, status=self._initial_status(country), **attrs)
        try:
            record.full_clean()
        except DjangoValidationError as exc:
            raise serializers.ValidationError(django_validation_detail(exc))
        return attrs

    def create(self, validated_data):
        country = self.context["country"]
        try:
            with transaction.atomic():
                return BeneficiaryRecord.objects.create(
                    country=country,
                    status=self._initial_status(country),
                    created_by=self.context["request"].user,
                    **validated_data,
                )
        except IntegrityError:
            raise serializers.ValidationError(
                {"beneficiary_reference": ["A record with this reference already exists in this country."]}
            )


class StatusTransitionSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=RecordStatus.choices)


class UserSerializer(serializers.ModelSerializer):
    full_name = serializers.SerializerMethodField()
    role = serializers.SerializerMethodField()
    country = serializers.SerializerMethodField()

    class Meta:
        model = get_user_model()
        fields = ["id", "username", "full_name", "email", "role", "country", "is_active"]

    def get_full_name(self, obj):
        return obj.get_full_name()

    def _profile(self, obj):
        return getattr(obj, "profile", None)

    def get_role(self, obj):
        profile = self._profile(obj)
        return profile.role if profile else None

    def get_country(self, obj):
        profile = self._profile(obj)
        return profile.country.code if profile and profile.country_id else None


class CurrentUserSerializer(UserSerializer):
    """The logged-in user. Superusers without a profile have role as LEP admins."""

    def get_role(self, obj):
        return get_role(obj)
