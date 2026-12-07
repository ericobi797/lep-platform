from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.accounts.models import Role, UserProfile
from apps.countries.models import Country, CountryConfiguration, District, Program, RecordStatus as S
from apps.records.models import BeneficiaryRecord

PASSWORD = "a-long-test-password-123"


def make_country(code, name):
    country = Country.objects.create(code=code, name=name)
    CountryConfiguration.objects.create(country=country)  # default workflow, district required
    district = District.objects.create(country=country, name=f"{name} Central")
    program = Program.objects.create(country=country, code="cash", name="Cash Transfer")
    return country, district, program


def make_user(username, role=None, country=None):
    user = get_user_model().objects.create_user(username, password=PASSWORD)
    if role:
        UserProfile.objects.create(user=user, role=role, country=country)
    return user


class APITestBase(APITestCase):
    """Two countries, a user for each role, and a few records.

    Westeros (WES): 3 records (2 pending, 1 enrolled)
    Essos (ESS):    2 records (both pending)
    """

    @classmethod
    def setUpTestData(cls):
        cls.wes, cls.wes_district, cls.wes_program = make_country("WES", "Westeros")
        cls.ess, cls.ess_district, cls.ess_program = make_country("ESS", "Essos")

        cls.lep_admin = make_user("lep_admin", Role.LEP_ADMIN)
        cls.wes_admin = make_user("wes_admin", Role.COUNTRY_ADMIN, cls.wes)
        cls.wes_officer = make_user("wes_officer", Role.COUNTRY_OFFICER, cls.wes)
        cls.ess_admin = make_user("ess_admin", Role.COUNTRY_ADMIN, cls.ess)
        cls.ess_officer = make_user("ess_officer", Role.COUNTRY_OFFICER, cls.ess)

        today = timezone.localdate()
        cls.wes_records = [
            cls.make_record(cls.wes, "WES-00001", today, S.PENDING),
            cls.make_record(cls.wes, "WES-00002", today - timedelta(days=5), S.PENDING),
            cls.make_record(cls.wes, "WES-00003", today - timedelta(days=90), S.ENROLLED),
        ]
        cls.ess_records = [
            cls.make_record(cls.ess, "ESS-00001", today, S.PENDING),
            cls.make_record(cls.ess, "ESS-00002", today - timedelta(days=2), S.PENDING),
        ]

    @classmethod
    def make_record(cls, country, reference, date, status):
        district, program = (
            (cls.wes_district, cls.wes_program) if country == cls.wes else (cls.ess_district, cls.ess_program)
        )
        return BeneficiaryRecord.objects.create(
            country=country,
            beneficiary_reference=reference,
            district=district,
            program=program,
            status=status,
            registration_date=date,
        )

    def setUp(self):
        cache.clear()  # rate-limit counters must not leak between tests

    def login_as(self, user):
        self.client.force_authenticate(user)

    def results(self, response):
        return response.json()["results"]

    def assertError(self, response, status_code, code=None):
        self.assertEqual(response.status_code, status_code, response.content)
        body = response.json()
        self.assertIn("error", body)
        if code:
            self.assertEqual(body["error"]["code"], code)
        return body["error"]
