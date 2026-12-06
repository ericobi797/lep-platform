from datetime import timedelta
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import Role, UserProfile
from apps.countries.models import Country, CountryConfiguration, District, Program, RecordStatus as S

from .models import BeneficiaryRecord


def make_country(code, name, **config):
    country = Country.objects.create(code=code, name=name)
    CountryConfiguration.objects.create(country=country, **config)
    district = District.objects.create(country=country, name=f"{name} Central")
    program = Program.objects.create(country=country, code="cash", name="Cash Transfer")
    return country, district, program


def make_user(username, role, country=None):
    user = get_user_model().objects.create_user(username)
    UserProfile.objects.create(user=user, role=role, country=country)
    return user


class RecordTestBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.wes, cls.wes_district, cls.wes_program = make_country("WES", "Westeros")
        cls.ess, cls.ess_district, cls.ess_program = make_country("ESS", "Essos")

    def record(self, country=None, reference=None, **kwargs):
        country = country or self.wes
        district, program = (
            (self.wes_district, self.wes_program) if country == self.wes else (self.ess_district, self.ess_program)
        )
        values = {
            "country": country,
            "beneficiary_reference": reference or f"{country.code}-00001",
            "district": district,
            "program": program,
            "status": S.PENDING,
            "registration_date": timezone.localdate(),
        }
        values.update(kwargs)
        return BeneficiaryRecord(**values)


class RecordIntegrityTests(RecordTestBase):
    def test_valid_record_passes_validation(self):
        record = self.record()
        record.full_clean()
        record.save()
        self.assertIsNotNone(record.public_id)

    def test_reference_unique_within_a_country(self):
        self.record().save()
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.record().save()

    def test_same_reference_allowed_in_different_countries(self):
        self.record(reference="X-1").save()
        self.record(country=self.ess, reference="X-1").save()
        self.assertEqual(BeneficiaryRecord.objects.filter(beneficiary_reference="X-1").count(), 2)

    def test_district_from_another_country_is_rejected_on_save(self):
        with self.assertRaises(ValidationError):
            self.record(district=self.ess_district).save()

    def test_program_from_another_country_is_rejected_on_save(self):
        with self.assertRaises(ValidationError):
            self.record(program=self.ess_program).save()

    def test_status_outside_allowed_values_is_rejected_by_database(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.record(status="archived").save()

    def test_registration_date_cannot_be_in_future(self):
        with self.assertRaises(ValidationError) as ctx:
            self.record(registration_date=timezone.localdate() + timedelta(days=1)).full_clean()
        self.assertIn("registration_date", ctx.exception.message_dict)

    def test_district_required_when_country_says_so(self):
        with self.assertRaises(ValidationError) as ctx:
            self.record(district=None).full_clean()
        self.assertIn("district", ctx.exception.message_dict)

    def test_district_optional_when_country_allows(self):
        config = self.wes.configuration
        config.require_district = False
        config.save()
        self.record(district=None).full_clean()

    def test_status_must_be_in_country_workflow(self):
        config = self.wes.configuration
        config.workflow = {"initial_status": "pending", "transitions": {"pending": ["enrolled"], "enrolled": []}}
        config.save()
        with self.assertRaises(ValidationError) as ctx:
            self.record(status=S.VERIFIED).full_clean()
        self.assertIn("status", ctx.exception.message_dict)


class CountryScopingTests(RecordTestBase):
    def setUp(self):
        self.record().save()
        self.record(country=self.ess, reference="ESS-00001").save()

    def visible(self, user):
        return set(BeneficiaryRecord.objects.for_user(user).values_list("country__code", flat=True))

    def test_lep_admin_sees_all_countries(self):
        self.assertEqual(self.visible(make_user("lep", Role.LEP_ADMIN)), {"WES", "ESS"})

    def test_country_admin_sees_only_own_country(self):
        self.assertEqual(self.visible(make_user("wa", Role.COUNTRY_ADMIN, self.wes)), {"WES"})

    def test_country_officer_sees_only_own_country(self):
        self.assertEqual(self.visible(make_user("eo", Role.COUNTRY_OFFICER, self.ess)), {"ESS"})

    def test_country_list_is_scoped_too(self):
        user = make_user("wo", Role.COUNTRY_OFFICER, self.wes)
        self.assertEqual(list(Country.objects.for_user(user)), [self.wes])

    def test_anonymous_user_sees_nothing(self):
        self.assertFalse(BeneficiaryRecord.objects.for_user(AnonymousUser()).exists())

    def test_user_without_profile_sees_nothing(self):
        user = get_user_model().objects.create_user("nobody")
        self.assertFalse(BeneficiaryRecord.objects.for_user(user).exists())

    def test_inactive_user_sees_nothing(self):
        user = make_user("gone", Role.LEP_ADMIN)
        user.is_active = False
        self.assertFalse(BeneficiaryRecord.objects.for_user(user).exists())

    def test_summary_by_country_counts_in_database(self):
        rows = list(BeneficiaryRecord.objects.summary_by_country())
        self.assertEqual({(r["country__code"], r["total"]) for r in rows}, {("WES", 1), ("ESS", 1)})


class SeedDemoTests(TestCase):
    @mock.patch.dict("os.environ", {"SEED_USER_PASSWORD": "test-password-123"})
    def test_seed_creates_expected_counts_and_is_repeatable(self):
        call_command("seed_demo", stdout=StringIO())
        call_command("seed_demo", stdout=StringIO())

        counts = {c.code: c.records.count() for c in Country.objects.all()}
        self.assertEqual(counts, {"WES": 120, "ESS": 85, "ULT": 95})
        self.assertEqual(UserProfile.objects.count(), 7)
        for record in BeneficiaryRecord.objects.select_related("country__configuration", "district", "program"):
            record.full_clean()

    @mock.patch.dict("os.environ", {"SEED_USER_PASSWORD": ""})
    def test_seed_requires_password_setting(self):
        from django.core.management.base import CommandError

        with self.assertRaises(CommandError):
            call_command("seed_demo", stdout=StringIO())
