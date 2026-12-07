# Database design

## Entity-relationship diagram

![alt text](schema.png)

Every table also has `created_at` and `updated_at`.

## Main design decisions

### 1. Shared schema, with a `country` column on every country-owned row

All countries live in one database and one schema. Each country-owned table (districts, programs, records, user profiles) has a `country_id` foreign key, and every query goes through `for_user(user)` (`apps/countries/scoping.py`), which limits results to the countries the user may see.

### 2. Roles are stored on a profile, and the database enforces the role/country rule

`UserProfile` has one `role` and at most one `country`. A CHECK constraint (`profile_role_matches_country`) makes sure that:
- an LEP Admin has **no** country, because they have global access, and
- a Country Admin or Country Officer **always** has a country.

An invalid combination therefore cannot be saved, even by a script that skips application validation.

### 3. Country customization is stored as data, not code

`CountryConfiguration` holds the settings that vary by country:
- `require_district`: whether a district is mandatory.
- `workflow`: the statuses the country uses and the allowed transitions between them, validated in `clean()`.
- `feature_flags`: on/off switches for optional country features.

The seed data gives each country a different setup. Essos skips verification, and Ulthos makes districts optional. This shows country-specific behaviour.

Statuses come from one RecordStatus. Each country picks a subset of that list and defines its own transitions.

### 4. Data integrity

| Rule | Where it is enforced |
|---|---|
| Reference is unique within a country | DB unique constraint `(country, beneficiary_reference)` |
| Status is a known value | DB CHECK constraint |
| Role and country combination is valid | DB CHECK constraint |
| District and program names/codes are unique per country | DB unique constraints |
| Country names are unique, ignoring case | DB unique index on `LOWER(name)` |
| A record's district and program belong to the record's country | `BeneficiaryRecord.save()`, so it runs on every save path |
| District is present where required; status is in the country's workflow; registration date is not in the future | `BeneficiaryRecord.clean()`, called by the API serializer on create |
| Countries, districts and programs that have records cannot be deleted | `on_delete=PROTECT` |

The cross-country district/program check is done in Python because a Django foreign key cannot express "same country as the parent row". The stronger fix in PostgreSQL is a composite foreign key `(district_id, country_id) → district(id, country_id)`, which could be added with a raw-SQL migration. I've listed it as a future improvement.

Records also have a random `public_id` (UUID) for use in URLs and API responses. Sequential IDs would let someone guess other records' IDs and estimate how many records other countries hold.

### 5. Indexes

Almost every query filters by country first, so the composite indexes start with `country_id`:

| Index | Serves |
|---|---|
| `(country, status)` | dashboard counts by status; status filter on record lists |
| `(country, registration_date DESC)` | default ordering of record lists; date-range filters |
| `(country, program)` | per-program statistics and filtering |
| `(country, beneficiary_reference)` unique | lookup by reference; duplicate prevention |
| `(country, role)` on profiles | the user list for a country |

Dashboard figures are computed in the database with `COUNT ... GROUP BY` (`apps/records/stats.py`), not by loading rows into Python. When the amount of data is expected to increase, the next steps would be a summary table refreshed periodically or a Postgres materialized view, another option is partitioning the table per country.

### 6. Migrations across environments

- PostgreSQL is used in every environment, including tests, so constraints and indexes behave the same everywhere.
- Schema changes go only through Django migrations committed to git. The db is never edited by hand.
- Each environment (local → staging → each production deployment) runs `python manage.py migrate` as a release step before the new code starts serving.
- Changes that could break a running app are split into stages: add a nullable column → backfill it in a data migration → make it required in a later release. This keeps the old and new code working against the same schema during a rollout. Next step is to also gate this changes behind a feature flag.
- CI runs `makemigrations --check` so a model change can't be merged without its migration.
- If countries later run separate databases, the same migration files run on each one, so their schemas stay identical.

## Seed data

`python manage.py seed_demo` (requires `SEED_USER_PASSWORD`) creates:
- the three countries, each with its own configuration, districts and programs;
- 120 Westeros, 85 Essos and 95 Ulthos records, which the dashboards calculate from the database;
- the users `lep_admin`, `westeros_admin`, `westeros_officer`, `essos_admin`, `essos_officer`, `ulthos_admin` and `ulthos_officer`.

The command can be run more than once without creating duplicates.
