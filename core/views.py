"""Web pages: dashboards and record list.

The pages use the same building blocks as the API: ``for_user()`` for country
isolation and ``apps.records.stats`` for the figures, so the web UI and the
API always agree.
"""

import math

from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render

from apps.accounts.access import get_country, get_role
from apps.accounts.models import Role
from apps.api.filters import RecordFilter
from apps.api.throttling import LoginRateThrottle
from apps.countries.models import Country, RecordStatus
from apps.records import stats
from apps.records.models import BeneficiaryRecord

STATUSES = RecordStatus.choices


def _no_access(request):
    return render(request, "core/no_access.html", status=403)


@login_required
def dashboard(request):
    """LEP admins get the consolidated view; country users their own country."""
    role = get_role(request.user)
    if role is None:
        return _no_access(request)

    if role == Role.LEP_ADMIN:
        data = stats.consolidated_dashboard(
            Country.objects.for_user(request.user),
            BeneficiaryRecord.objects.for_user(request.user),
        )
        return render(request, "core/dashboard.html", {"data": data, "statuses": STATUSES})

    return _render_country(request, get_country(request.user))


@login_required
def country_dashboard(request, pk):
    """One country's dashboard. 404 for a country the user cannot see."""
    if get_role(request.user) is None:
        return _no_access(request)
    country = get_object_or_404(Country.objects.for_user(request.user), pk=pk)
    return _render_country(request, country)


def _render_country(request, country):
    records = BeneficiaryRecord.objects.for_user(request.user).for_country(country)
    data = stats.country_dashboard(country, records)
    return render(request, "core/country_dashboard.html", {"data": data, "statuses": STATUSES})


@login_required
def record_list(request):
    """Records in the user's countries, with the same filters as the API."""
    if get_role(request.user) is None:
        return _no_access(request)

    # Drop empty form values ("All" options) so they don't count as filters.
    params = request.GET.copy()
    for key in list(params):
        values = [v for v in params.getlist(key) if v]
        if values:
            params.setlist(key, values)
        else:
            del params[key]

    queryset = BeneficiaryRecord.objects.for_user(request.user).select_related("country", "district", "program")
    record_filter = RecordFilter(params, queryset=queryset)
    records = record_filter.qs if record_filter.is_valid() else queryset.none()
    page = Paginator(records, 25).get_page(request.GET.get("page"))

    query = params.copy()
    query.pop("page", None)
    return render(
        request,
        "core/records.html",
        {
            "page": page,
            "filter_errors": record_filter.errors,
            "countries": Country.objects.for_user(request.user),
            "statuses": STATUSES,
            "selected": {"country": params.get("country", ""), "status": params.getlist("status")},
            "query": query.urlencode(),
        },
    )


class RateLimitedLoginView(auth_views.LoginView):
    """Django's login page with the same per-IP attempt limit as the API login.

    Both login paths share one counter (the "login" throttle scope), so an
    attacker cannot double their attempts by alternating between them.
    """

    template_name = "registration/login.html"

    def post(self, request, *args, **kwargs):
        throttle = LoginRateThrottle()
        if not throttle.allow_request(request, self):
            retry_after = math.ceil(throttle.wait() or 0)
            response = render(
                request,
                self.template_name,
                {"form": self.get_form_class()(request=request), "throttled": True, "retry_after": retry_after},
                status=429,
            )
            response["Retry-After"] = str(retry_after)
            return response
        return super().post(request, *args, **kwargs)


def health(request):
    return JsonResponse({"status": "ok"})
