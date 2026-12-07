"""Country (tenant) models.

Multi-tenancy model: a single shared database and schema, with every
country-owned row carrying a ``country`` foreign key (row-level isolation).
See docs/DATABASE.md for the reasoning and the alternatives considered.
"""

from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.db.models.functions import Lower

from .scoping import CountryScopedQuerySet


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class RecordStatus(models.TextChoices):
    """List of record status shared across the countries

    Countries can choose whch of the record status they use
    """

    PENDING = "pending", "Pending"
    VERIFIED = "verified", "Verified"
    ENROLLED = "enrolled", "Enrolled"
    SUSPENDED = "suspended", "Suspended"
    EXITED = "exited", "Exited"


country_code_validator = RegexValidator(
    regex=r"^[A-Z]{3}$",
    message="Country code must be three upper-case letters.",
)


class CountryQuerySet(CountryScopedQuerySet):
    country_field = "pk"


class Country(TimeStampedModel):
    """A country LEP operates in."""

    code = models.CharField(max_length=3, unique=True, validators=[country_code_validator])
    name = models.CharField(max_length=100)
    is_active = models.BooleanField(default=True)
    timezone = models.CharField(max_length=64, default="UTC")
    # Where the country data must be hosted due to regulation,
    # this is currently informational for this prototype.
    data_region = models.CharField(max_length=50, blank=True)

    objects = CountryQuerySet.as_manager()

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "countries"
        constraints = [
            models.UniqueConstraint(Lower("name"), name="country_name_ci_unique"),
        ]

    def __str__(self):
        return self.name


def default_workflow():
    return {
        "initial_status": RecordStatus.PENDING,
        "transitions": {
            RecordStatus.PENDING: [RecordStatus.VERIFIED],
            RecordStatus.VERIFIED: [RecordStatus.ENROLLED],
            RecordStatus.ENROLLED: [RecordStatus.SUSPENDED, RecordStatus.EXITED],
            RecordStatus.SUSPENDED: [RecordStatus.ENROLLED, RecordStatus.EXITED],
            RecordStatus.EXITED: [],
        },
    }


class CountryConfiguration(TimeStampedModel):
    """Per-country settings that change behaviour without code changes.

    One row per country. Structured settings with a fixed meaning get their own
    columns; the workflow and feature flags vary by country, so they are JSON,
    validated in ``clean()``.
    """

    country = models.OneToOneField(Country, on_delete=models.CASCADE, related_name="configuration")
    # Whether a district is mandatory on records in this country.
    require_district = models.BooleanField(default=True)
    # Statuses used and the allowed transitions between them.
    workflow = models.JSONField(default=default_workflow)
    # Optional switches for country-specific features, e.g. {"sms_notifications": true}.
    feature_flags = models.JSONField(default=dict, blank=True)

    def __str__(self):
        return f"Configuration for {self.country}"

    # -- workflow helpers -------------------------------------------------
    @property
    def statuses(self):
        return list(self.workflow.get("transitions", {}).keys())

    @property
    def initial_status(self):
        return self.workflow.get("initial_status", RecordStatus.PENDING)

    def can_transition(self, from_status, to_status):
        return to_status in self.workflow.get("transitions", {}).get(from_status, [])

    # -- validation -------------------------------------------------------
    def clean(self):
        errors = {}
        workflow_errors = self._workflow_errors(self.workflow)
        if workflow_errors:
            errors["workflow"] = workflow_errors

        if not isinstance(self.feature_flags, dict):
            errors["feature_flags"] = "Feature flags must be a JSON object."

        if errors:
            raise ValidationError(errors)

    @staticmethod
    def _workflow_errors(workflow):
        valid = set(RecordStatus.values)
        if not isinstance(workflow, dict):
            return ["Workflow must be a JSON object."]
        transitions = workflow.get("transitions")
        if not isinstance(transitions, dict) or not transitions:
            return ["Workflow needs a non-empty 'transitions' object."]

        problems = []
        for source, targets in transitions.items():
            if source not in valid:
                problems.append(f"Unknown status '{source}'.")
            if not isinstance(targets, list):
                problems.append(f"Transitions from '{source}' must be a list.")
                continue
            for target in targets:
                if target not in transitions:
                    problems.append(f"Transition '{source}' -> '{target}' targets a status not in this workflow.")
        if workflow.get("initial_status") not in transitions:
            problems.append("'initial_status' must be one of the workflow's statuses.")
        return problems


class District(TimeStampedModel):
    country = models.ForeignKey(Country, on_delete=models.PROTECT, related_name="districts")
    name = models.CharField(max_length=100)

    objects = CountryScopedQuerySet.as_manager()

    class Meta:
        ordering = ["country__name", "name"]
        constraints = [
            models.UniqueConstraint("country", Lower("name"), name="district_name_unique_per_country"),
        ]

    def __str__(self):
        return f"{self.name} ({self.country.code})"


class Program(TimeStampedModel):
    country = models.ForeignKey(Country, on_delete=models.PROTECT, related_name="programs")
    code = models.SlugField(max_length=50)
    name = models.CharField(max_length=150)
    is_active = models.BooleanField(default=True)

    objects = CountryScopedQuerySet.as_manager()

    class Meta:
        ordering = ["country__name", "name"]
        constraints = [
            models.UniqueConstraint(fields=["country", "code"], name="program_code_unique_per_country"),
        ]

    def __str__(self):
        return f"{self.name} ({self.country.code})"
