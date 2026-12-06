"""Country-owned operational records."""

import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from apps.countries.models import Country, District, Program, RecordStatus, TimeStampedModel
from apps.countries.scoping import CountryScopedQuerySet


class BeneficiaryRecordQuerySet(CountryScopedQuerySet):
    def summary_by_country(self):
        """Beneficiary counts per country and status, aggregated in the database."""
        return (
            self.values("country_id", "country__code", "country__name", "status")
            .annotate(total=models.Count("id"))
            .order_by("country__name", "status")
        )


class BeneficiaryRecord(TimeStampedModel):
    # Public, non-guessable identifier for URLs and APIs, so sequential primary
    # keys never reveal how many records other countries hold.
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    country = models.ForeignKey(Country, on_delete=models.PROTECT, related_name="records")
    beneficiary_reference = models.CharField(max_length=50)
    district = models.ForeignKey(District, on_delete=models.PROTECT, related_name="records", null=True, blank=True)
    program = models.ForeignKey(Program, on_delete=models.PROTECT, related_name="records")
    status = models.CharField(max_length=20, choices=RecordStatus.choices, default=RecordStatus.PENDING)
    registration_date = models.DateField()
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_records",
    )

    objects = BeneficiaryRecordQuerySet.as_manager()

    class Meta:
        ordering = ["-registration_date", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["country", "beneficiary_reference"],
                name="record_reference_unique_per_country",
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=RecordStatus.values),
                name="record_status_valid",
            ),
        ]
        indexes = [
            # Shapes of the expected queries: every list is filtered by country
            # first, then by status, date or program.
            models.Index(fields=["country", "status"], name="record_country_status_idx"),
            models.Index(fields=["country", "-registration_date"], name="record_country_regdate_idx"),
            models.Index(fields=["country", "program"], name="record_country_program_idx"),
        ]

    def __str__(self):
        return f"{self.beneficiary_reference} ({self.country.code})"

    def clean(self):
        errors = {}
        country_id = self.country_id

        # Integrity across tables that a single-column foreign key cannot
        # express: the district and program must belong to the record's country.
        if country_id and self.district_id and self.district.country_id != country_id:
            errors["district"] = "District does not belong to this record's country."
        if country_id and self.program_id and self.program.country_id != country_id:
            errors["program"] = "Program does not belong to this record's country."

        if self.registration_date and self.registration_date > timezone.localdate():
            errors["registration_date"] = "Registration date cannot be in the future."

        config = getattr(self.country, "configuration", None) if country_id else None
        if config is not None:
            if config.require_district and not self.district_id:
                errors["district"] = "A district is required in this country."
            if self.status and self.status not in config.statuses:
                errors["status"] = "This status is not used in this country's workflow."

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        # The cross-country checks protect tenant isolation, so they run on every
        # save, not only when a form or serializer calls full_clean().
        if self.district_id and self.district.country_id != self.country_id:
            raise ValidationError({"district": "District does not belong to this record's country."})
        if self.program_id and self.program.country_id != self.country_id:
            raise ValidationError({"program": "Program does not belong to this record's country."})
        super().save(*args, **kwargs)
