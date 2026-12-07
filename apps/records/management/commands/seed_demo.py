"""Load demo countries, configuration, users and beneficiary records.

Safe to run more than once: existing rows are reused and records are only
added until each country reaches its target count.

    python manage.py seed_demo
"""

import os
import random
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Role, UserProfile
from apps.countries.models import Country, CountryConfiguration, District, Program, RecordStatus
from apps.records.models import BeneficiaryRecord

S = RecordStatus

# Each country differs on purpose, to show configuration-driven behaviour:
# - Westeros uses the full default workflow.
# - Essos skips verification (pending -> enrolled) and has no suspension.
# - Ulthos does not require districts and uses a stricter reference format.
COUNTRIES = [
    {
        "code": "WES",
        "name": "Westeros",
        "timezone": "Africa/Nairobi",
        "data_region": "region-a",
        "target_records": 120,
        "districts": ["King's Landing", "Winterfell", "Riverrun", "Highgarden"],
        "programs": [("cash-transfer", "Cash Transfer"), ("school-feeding", "School Feeding")],
        "config": {
            "require_district": True,
            "workflow": {
                "initial_status": S.PENDING,
                "transitions": {
                    S.PENDING: [S.VERIFIED],
                    S.VERIFIED: [S.ENROLLED],
                    S.ENROLLED: [S.SUSPENDED, S.EXITED],
                    S.SUSPENDED: [S.ENROLLED, S.EXITED],
                    S.EXITED: [],
                },
            },
            "feature_flags": {"sms_notifications": True},
        },
    },
    {
        "code": "ESS",
        "name": "Essos",
        "timezone": "Africa/Lagos",
        "data_region": "region-b",
        "target_records": 85,
        "districts": ["Meereen", "Braavos", "Pentos"],
        "programs": [("livelihoods", "Livelihoods"), ("cash-transfer", "Cash Transfer")],
        "config": {
            "require_district": True,
            "workflow": {
                "initial_status": S.PENDING,
                "transitions": {
                    S.PENDING: [S.ENROLLED],
                    S.ENROLLED: [S.EXITED],
                    S.EXITED: [],
                },
            },
            "feature_flags": {},
        },
    },
    {
        "code": "ULT",
        "name": "Ulthos",
        "timezone": "Asia/Manila",
        "data_region": "region-c",
        "target_records": 95,
        "districts": ["Northern Forest", "Coastal Plains"],
        "programs": [("health-outreach", "Health Outreach")],
        "config": {
            "require_district": False,
            "workflow": {
                "initial_status": S.PENDING,
                "transitions": {
                    S.PENDING: [S.VERIFIED],
                    S.VERIFIED: [S.ENROLLED],
                    S.ENROLLED: [S.EXITED],
                    S.EXITED: [],
                },
            },
            "feature_flags": {"offline_registration": True},
        },
    },
]


def make_reference(code, n, rng):
    if code == "ULT":
        return f"ULT-{rng.choice(['NF', 'CP'])}{n:04d}"
    return f"{code}-{n:05d}"


class Command(BaseCommand):
    help = "Create demo countries, configuration, users and beneficiary records."

    def add_arguments(self, parser):
        parser.add_argument("--seed", type=int, default=42, help="Random seed, for repeatable data.")

    @transaction.atomic
    def handle(self, *args, **options):
        password = os.environ.get("SEED_USER_PASSWORD")
        if not password:
            raise CommandError("Set SEED_USER_PASSWORD to the password the demo users should get.")

        rng = random.Random(options["seed"])
        today = timezone.localdate()

        self._user("lep_admin", password, Role.LEP_ADMIN, None)

        for spec in COUNTRIES:
            country, _ = Country.objects.update_or_create(
                code=spec["code"],
                defaults={"name": spec["name"], "timezone": spec["timezone"], "data_region": spec["data_region"]},
            )
            config, _ = CountryConfiguration.objects.update_or_create(country=country, defaults=spec["config"])
            config.full_clean()

            districts = [District.objects.get_or_create(country=country, name=name)[0] for name in spec["districts"]]
            programs = [
                Program.objects.update_or_create(country=country, code=code, defaults={"name": name})[0]
                for code, name in spec["programs"]
            ]

            slug = spec["name"].lower()
            admin = self._user(f"{slug}_admin", password, Role.COUNTRY_ADMIN, country)
            self._user(f"{slug}_officer", password, Role.COUNTRY_OFFICER, country)

            existing = BeneficiaryRecord.objects.filter(country=country).count()
            statuses = config.statuses
            created = 0
            n = existing
            while existing + created < spec["target_records"]:
                n += 1
                reference = make_reference(spec["code"], n, rng)
                if BeneficiaryRecord.objects.filter(country=country, beneficiary_reference=reference).exists():
                    continue
                record = BeneficiaryRecord(
                    country=country,
                    beneficiary_reference=reference,
                    district=rng.choice(districts) if config.require_district or rng.random() < 0.7 else None,
                    program=rng.choice(programs),
                    status=rng.choice(statuses),
                    registration_date=today - timedelta(days=rng.randint(0, 365)),
                    created_by=admin,
                )
                record.full_clean()
                record.save()
                created += 1

            self.stdout.write(f"{country.name}: {existing + created} records ({created} new)")

        self.stdout.write(self.style.SUCCESS("Demo data ready. Users: lep_admin, <country>_admin, <country>_officer."))

    def _user(self, username, password, role, country):
        User = get_user_model()
        user, created = User.objects.get_or_create(username=username, defaults={"email": f"{username}@example.org"})
        if created:
            user.set_password(password)
            user.save()
        UserProfile.objects.update_or_create(user=user, defaults={"role": role, "country": country})
        return user
