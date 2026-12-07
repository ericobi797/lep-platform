"""Dashboard statistics.

Both functions take querysets that the caller is already scoped for(for_user),
so they never see data the user may not have access.
"""

from collections import defaultdict
from datetime import timedelta

from django.db.models import Count, Q
from django.utils import timezone

from apps.countries.models import RecordStatus

RECENT_PERIOD_DAYS = 30


def _recent_since():
    return timezone.localdate() - timedelta(days=RECENT_PERIOD_DAYS)


def _status_counts(rows):
    """Return [{"status": "", "total": ""}] into a dict covering every status."""
    counts = {status: 0 for status in RecordStatus.values}
    for row in rows:
        counts[row["status"]] = row["total"]
    return counts


def _country_ref(country):
    return {"id": country.pk, "code": country.code, "name": country.name}


def country_dashboard(country, records):
    """Operational statistics for one country."""
    records = records.order_by()  # drop default ordering so GROUP BY is exact
    totals = records.aggregate(
        beneficiaries=Count("id"),
        recent=Count("id", filter=Q(registration_date__gte=_recent_since())),
    )
    by_program = records.values("program__code", "program__name").annotate(total=Count("id"))
    by_district = records.values("district_id", "district__name").annotate(total=Count("id"))

    return {
        "country": _country_ref(country),
        "generated_at": timezone.now(),
        "recent_period_days": RECENT_PERIOD_DAYS,
        "totals": {
            "beneficiaries": totals["beneficiaries"],
            "registered_recently": totals["recent"],
        },
        "by_status": _status_counts(records.values("status").annotate(total=Count("id"))),
        "by_program": sorted(
            ({"code": r["program__code"], "name": r["program__name"], "total": r["total"]} for r in by_program),
            key=lambda r: (-r["total"], r["code"]),
        ),
        "by_district": sorted(
            (
                {"id": r["district_id"], "name": r["district__name"] or "Unassigned", "total": r["total"]}
                for r in by_district
            ),
            key=lambda r: (-r["total"], r["name"]),
        ),
    }


def consolidated_dashboard(countries, records):
    """Statistics across every country the user can see (central LEP view)."""
    records = records.order_by()
    per_country = {
        row["country_id"]: row
        for row in records.values("country_id").annotate(
            total=Count("id"),
            recent=Count("id", filter=Q(registration_date__gte=_recent_since())),
        )
    }
    status_rows = defaultdict(list)
    for row in records.values("country_id", "status").annotate(total=Count("id")):
        status_rows[row["country_id"]].append(row)

    items = []
    for country in countries.order_by("name"):
        row = per_country.get(country.pk, {})
        items.append(
            {
                **_country_ref(country),
                "is_active": country.is_active,
                "beneficiaries": row.get("total", 0),
                "registered_recently": row.get("recent", 0),
                "by_status": _status_counts(status_rows[country.pk]),
            }
        )

    overall_status = {status: sum(item["by_status"][status] for item in items) for status in RecordStatus.values}
    return {
        "generated_at": timezone.now(),
        "recent_period_days": RECENT_PERIOD_DAYS,
        "totals": {
            "countries": len(items),
            "beneficiaries": sum(item["beneficiaries"] for item in items),
            "registered_recently": sum(item["registered_recently"] for item in items),
        },
        "by_status": overall_status,
        "countries": items,
    }
