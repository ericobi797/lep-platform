from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.countries.models import Country

from .models import Role, UserProfile


class UserProfileConstraintTests(TestCase):
    def setUp(self):
        self.country = Country.objects.create(code="WES", name="Westeros")
        self.user = get_user_model().objects.create_user("someone")

    def test_country_role_requires_a_country(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            UserProfile.objects.create(user=self.user, role=Role.COUNTRY_OFFICER, country=None)

    def test_lep_admin_cannot_be_tied_to_a_country(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            UserProfile.objects.create(user=self.user, role=Role.LEP_ADMIN, country=self.country)

    def test_valid_profiles_are_accepted(self):
        profile = UserProfile.objects.create(user=self.user, role=Role.COUNTRY_ADMIN, country=self.country)
        self.assertTrue(profile.can_access_country(self.country))
        self.assertFalse(profile.has_global_access)

    def test_lep_admin_can_access_any_country(self):
        profile = UserProfile.objects.create(user=self.user, role=Role.LEP_ADMIN)
        self.assertTrue(profile.can_access_country(self.country))
