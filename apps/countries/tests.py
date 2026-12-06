from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.test import TestCase

from .models import Country, CountryConfiguration, District, RecordStatus as S


class CountryModelTests(TestCase):
    def test_code_must_be_three_upper_case_letters(self):
        with self.assertRaises(ValidationError):
            Country(code="we", name="Westeros").full_clean()

    def test_name_is_unique_ignoring_case(self):
        Country.objects.create(code="WES", name="Westeros")
        with self.assertRaises(IntegrityError):
            Country.objects.create(code="WE2", name="westeros")

    def test_district_name_unique_per_country_but_reusable_across_countries(self):
        wes = Country.objects.create(code="WES", name="Westeros")
        ess = Country.objects.create(code="ESS", name="Essos")
        District.objects.create(country=wes, name="Riverside")
        District.objects.create(country=ess, name="Riverside")
        with self.assertRaises(IntegrityError):
            District.objects.create(country=wes, name="RIVERSIDE")


class CountryConfigurationTests(TestCase):
    def setUp(self):
        self.country = Country.objects.create(code="WES", name="Westeros")

    def test_default_workflow_is_valid(self):
        config = CountryConfiguration(country=self.country)
        config.full_clean()
        self.assertEqual(config.initial_status, S.PENDING)
        self.assertTrue(config.can_transition(S.PENDING, S.VERIFIED))
        self.assertFalse(config.can_transition(S.PENDING, S.EXITED))

    def test_rejects_unknown_status_in_workflow(self):
        workflow = {"initial_status": "pending", "transitions": {"pending": ["archived"], "archived": []}}
        with self.assertRaises(ValidationError) as ctx:
            CountryConfiguration(country=self.country, workflow=workflow).full_clean()
        self.assertIn("workflow", ctx.exception.message_dict)

    def test_rejects_transition_to_status_outside_workflow(self):
        workflow = {"initial_status": "pending", "transitions": {"pending": ["enrolled"]}}
        with self.assertRaises(ValidationError):
            CountryConfiguration(country=self.country, workflow=workflow).full_clean()

    def test_rejects_initial_status_outside_workflow(self):
        workflow = {"initial_status": "verified", "transitions": {"pending": []}}
        with self.assertRaises(ValidationError):
            CountryConfiguration(country=self.country, workflow=workflow).full_clean()
