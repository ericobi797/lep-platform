from django.contrib.auth import get_user_model
from django.db import transaction
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.authtoken.models import Token
from rest_framework.authtoken.serializers import AuthTokenSerializer
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.settings import api_settings
from rest_framework.views import APIView

from apps.accounts.models import UserProfile
from apps.countries.models import Country
from apps.records import stats
from apps.records.models import BeneficiaryRecord

from .authentication import token_expires_at
from .filters import RecordFilter, UserFilter
from .permissions import CanViewUsers, HasRole, IsCountryAdmin, IsCountryStaff, IsLepAdmin
from .serializers import (
    CountryDetailSerializer,
    CountrySerializer,
    CurrentUserSerializer,
    RecordSerializer,
    StatusTransitionSerializer,
    UserSerializer,
)
from .throttling import LoginRateThrottle, WriteRateThrottle


# authentication
class ObtainTokenView(APIView):
    """POST username + password, get a new token. Older token is revoked."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [LoginRateThrottle]

    def post(self, request):
        serializer = AuthTokenSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data["user"]

        Token.objects.filter(user=user).delete()
        token = Token.objects.create(user=user)
        return Response(
            {
                "token": token.key,
                "expires_at": token_expires_at(token),
                "user": CurrentUserSerializer(user).data,
            }
        )


class RevokeTokenView(APIView):
    """POST to log out: deletes the token used for this request."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        if isinstance(request.auth, Token):
            request.auth.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class CurrentUserView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(CurrentUserSerializer(request.user).data)


# dashboards
class DashboardView(APIView):
    """Consolidated statistics across all countries. LEP Administrators only."""

    permission_classes = [IsAuthenticated, IsLepAdmin]

    def get(self, request):
        user = request.user
        return Response(
            stats.consolidated_dashboard(
                Country.objects.for_user(user),
                BeneficiaryRecord.objects.for_user(user),
            )
        )


# countries
class CountryViewSet(viewsets.ReadOnlyModelViewSet):
    lookup_value_regex = r"\d+"
    ordering_fields = ["name", "code"]

    def get_queryset(self):
        queryset = Country.objects.for_user(self.request.user).select_related("configuration")
        if self.action == "retrieve":
            queryset = queryset.prefetch_related("districts", "programs")
        return queryset

    def get_serializer_class(self):
        return CountryDetailSerializer if self.action == "retrieve" else CountrySerializer

    @action(detail=True, methods=["get"])
    def dashboard(self, request, pk=None):
        country = self.get_object()  # 404 if the user cannot see this country
        records = BeneficiaryRecord.objects.for_user(request.user).for_country(country)
        return Response(stats.country_dashboard(country, records))


# records
class RecordViewSet(mixins.ListModelMixin, mixins.CreateModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """List, create and view records; move a record through its country's workflow.

    Read: every role (scoped to the user's countries).
    Create: Country Administrators and Officers, always in their own country.
    Status transitions: Country Administrators.
    """

    serializer_class = RecordSerializer
    lookup_field = "public_id"
    lookup_value_regex = r"[0-9a-fA-F-]{36}"
    filterset_class = RecordFilter
    ordering_fields = ["registration_date", "created_at", "beneficiary_reference", "status"]
    throttle_classes = [*api_settings.DEFAULT_THROTTLE_CLASSES, WriteRateThrottle]

    def get_permissions(self):
        role_permission = {"create": IsCountryStaff, "transition": IsCountryAdmin}.get(self.action, HasRole)
        return [IsAuthenticated(), role_permission()]

    def get_queryset(self):
        return BeneficiaryRecord.objects.for_user(self.request.user).select_related(
            "country", "district", "program", "created_by"
        )

    def get_serializer_context(self):
        context = super().get_serializer_context()
        if self.action == "create":
            context["country"] = self.request.user.profile.country
        return context

    @action(detail=True, methods=["post"])
    def transition(self, request, public_id=None):
        record = self.get_object()  # 404 if outside the user's country
        payload = StatusTransitionSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        new_status = payload.validated_data["status"]

        with transaction.atomic():
            record = BeneficiaryRecord.objects.select_for_update().get(pk=record.pk)
            config = getattr(record.country, "configuration", None)
            if config is None or not config.can_transition(record.status, new_status):
                raise serializers.ValidationError(
                    {"status": [f"Cannot change status from '{record.status}' to '{new_status}' in {record.country.name}."]}
                )
            record.status = new_status
            record.save(update_fields=["status", "updated_at"])

        return Response(self.get_serializer(record).data)


# users
class UserViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """LEP Administrators see every user; Country Administrators see their country's users."""

    serializer_class = UserSerializer
    permission_classes = [IsAuthenticated, CanViewUsers]
    filterset_class = UserFilter
    ordering_fields = ["username", "date_joined"]

    def get_queryset(self):
        visible_profiles = UserProfile.objects.for_user(self.request.user)
        return (
            get_user_model()
            .objects.filter(profile__in=visible_profiles)
            .select_related("profile__country")
            .order_by("username")
        )
