from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role
from apps.api.tests.base import PASSWORD, make_country, make_user
from apps.records.models import BeneficiaryRecord


class HealthEndpointTests(TestCase):
    def test_health_endpoint_returns_ok(self):
        response = self.client.get(reverse("health"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})


class WebPageTestBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.wes, wes_district, wes_program = make_country("WES", "Westeros")
        cls.ess, ess_district, ess_program = make_country("ESS", "Essos")
        today = timezone.localdate()
        for n in range(3):
            BeneficiaryRecord.objects.create(
                country=cls.wes, beneficiary_reference=f"WES-0000{n}", district=wes_district,
                program=wes_program, status="pending", registration_date=today - timedelta(days=n),
            )
        for n in range(2):
            BeneficiaryRecord.objects.create(
                country=cls.ess, beneficiary_reference=f"ESS-0000{n}", district=ess_district,
                program=ess_program, status="pending", registration_date=today,
            )
        cls.lep_admin = make_user("lep_admin", Role.LEP_ADMIN)
        cls.wes_admin = make_user("wes_admin", Role.COUNTRY_ADMIN, cls.wes)
        cls.ess_officer = make_user("ess_officer", Role.COUNTRY_OFFICER, cls.ess)
        cls.no_role = make_user("no_role")


class DashboardPageTests(WebPageTestBase):
    def test_anonymous_user_is_sent_to_login(self):
        response = self.client.get(reverse("dashboard"))
        self.assertRedirects(response, f"{reverse('login')}?next=/")

    def test_lep_admin_sees_consolidated_dashboard(self):
        self.client.force_login(self.lep_admin)
        response = self.client.get(reverse("dashboard"))
        self.assertTemplateUsed(response, "core/dashboard.html")
        self.assertEqual(response.context["data"]["totals"]["beneficiaries"], 5)
        self.assertContains(response, "Westeros")
        self.assertContains(response, "Essos")

    def test_country_user_sees_only_own_country(self):
        self.client.force_login(self.wes_admin)
        response = self.client.get(reverse("dashboard"))
        self.assertTemplateUsed(response, "core/country_dashboard.html")
        self.assertEqual(response.context["data"]["country"]["code"], "WES")
        self.assertEqual(response.context["data"]["totals"]["beneficiaries"], 3)
        self.assertNotContains(response, "Essos")

    def test_country_user_cannot_open_other_country(self):
        self.client.force_login(self.wes_admin)
        response = self.client.get(reverse("country-dashboard", args=[self.ess.pk]))
        self.assertEqual(response.status_code, 404)

    def test_lep_admin_can_open_any_country(self):
        self.client.force_login(self.lep_admin)
        response = self.client.get(reverse("country-dashboard", args=[self.ess.pk]))
        self.assertEqual(response.context["data"]["totals"]["beneficiaries"], 2)

    def test_user_without_role_gets_no_access_page(self):
        self.client.force_login(self.no_role)
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.status_code, 403)
        self.assertTemplateUsed(response, "core/no_access.html")


class RecordPageTests(WebPageTestBase):
    def references(self, response):
        return sorted(r.beneficiary_reference for r in response.context["page"])

    def test_country_user_sees_only_own_records(self):
        self.client.force_login(self.ess_officer)
        response = self.client.get(reverse("record-list"))
        self.assertEqual(self.references(response), ["ESS-00000", "ESS-00001"])
        self.assertNotContains(response, "WES-")

    def test_lep_admin_sees_all_and_can_filter(self):
        self.client.force_login(self.lep_admin)
        self.assertEqual(self.client.get(reverse("record-list")).context["page"].paginator.count, 5)
        response = self.client.get(reverse("record-list"), {"country": "WES", "status": ""})
        self.assertEqual(response.context["page"].paginator.count, 3)

    def test_country_filter_cannot_widen_access(self):
        self.client.force_login(self.ess_officer)
        response = self.client.get(reverse("record-list"), {"country": "WES"})
        self.assertEqual(response.context["page"].paginator.count, 0)

    def test_invalid_filter_shows_warning(self):
        self.client.force_login(self.lep_admin)
        response = self.client.get(reverse("record-list"), {"status": "archived"})
        self.assertContains(response, "Some filter values are invalid")
        self.assertEqual(response.context["page"].paginator.count, 0)


class LoginRateLimitTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = make_user("someone")

    def setUp(self):
        cache.clear()  # rate-limit counters must not leak between tests

    def attempt(self, password="wrong-password"):
        return self.client.post(reverse("login"), {"username": "someone", "password": password})

    def test_valid_login_still_works(self):
        self.assertRedirects(self.attempt(PASSWORD), reverse("dashboard"), fetch_redirect_response=False)

    def test_repeated_attempts_are_blocked(self):
        for _ in range(5):
            self.assertEqual(self.attempt().status_code, 200)  # form shown again with an error
        response = self.attempt(PASSWORD)  # even the right password is refused now
        self.assertEqual(response.status_code, 429)
        self.assertIn("Retry-After", response)
        self.assertContains(response, "Too many sign-in attempts", status_code=429)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_web_and_api_logins_share_one_limit(self):
        for _ in range(3):
            self.attempt()
        for _ in range(2):
            self.client.post("/api/v1/auth/token/", {"username": "someone", "password": "bad"})
        self.assertEqual(self.attempt().status_code, 429)
