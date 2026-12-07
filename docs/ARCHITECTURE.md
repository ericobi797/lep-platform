# Architecture

## 1. Overview

The prototype is a single Django application. It serves every country from one PostgreSQL database and keeps each country's data separate inside the application. LEP headquarters sees all countries through the central dashboard. Country teams see and work only on their own country's data, through the same web pages and the same REST API.

![alt text](architecture.png)

| Part | Responsibility |
|---|---|
| `apps/countries` | The tenant (`Country`), its per-country settings (`CountryConfiguration`), its districts and programs, and **`scoping.py`**, the single rule for which rows a user may see. |
| `apps/accounts` | `UserProfile` (one role, at most one country) and `access.py` (`get_role`, `get_country`), shared by the web pages and the API. |
| `apps/records` | `BeneficiaryRecord`, the `seed_demo` command, and `stats.py`, which computes the dashboard figures in the database. |
| `apps/api` | The REST API: token authentication, role permissions, rate limits, filters, pagination and the error format. |
| `core` | The web pages (central dashboard, country dashboard, records list), login and the health check. |


## 2. Request flow

Every request, from the web or the API, passes through the same three checks:

1. **Who are you?** A token (API) or session (web). Tokens expire after 8 hours.
2. **May your role do this?** For example, only LEP admins see the consolidated dashboard, and only country staff create records.
3. **Which rows may you see?** Every query starts from `Model.objects.for_user(user)`.

## 3. Multi-tenancy

**Model: shared database, shared schema, row-level isolation.** Every country-owned table has a `country_id` column, and data is separated by filtering on it.

How the isolation is enforced:
- **One rule, in one place.** `CountryScopedQuerySet.for_user()` (`apps/countries/scoping.py`) decides which countries' rows a user sees. Records, districts, programs, countries and user profiles all use it. Views never write their own country filters.
- **Fail closed.** Anonymous users, inactive users and users with no profile get an empty result, not everything.
- **The client never chooses the country on writes.** A new record is created in the caller's own country. District and program choices are limited to that country, so an ID from another country is reported as "does not exist".
- **The database blocks invalid combinations.** CHECK and unique constraints reject, for example, an officer with no country or a duplicate reference within a country. The model's `save()` rejects a district or program from another country.
- **No information leaks.** Another country's item returns **404**, not 403, so a user can't confirm that it exists. Records are exposed by UUID, not by sequential ID.
- **Tested.** Every endpoint and page has tests showing a user from one country cannot read or write another country's data.

Why this model instead of a schema or a database per country: see [TECHNICAL_DECISIONS.md](TECHNICAL_DECISIONS.md#1-multi-tenancy-model). In short, it keeps one codebase and one migration path, and the central dashboard becomes a single `GROUP BY`. The cost is that isolation depends on application code, which is why that code is in one place and heavily tested.

## 4. Country customization

Countries differ in **configuration, not code**. Each country has a `CountryConfiguration` row:

| Setting | Example | Effect |
|---|---|---|
| `workflow` | Essos: `pending → enrolled → exited` (no verification step) | Which statuses the country uses, its initial status, and the allowed transitions. Checked when records are created (`clean()`) and when their status changes (`/transition/`). |
| `require_district` | Ulthos: `false` | Whether a record must have a district. |
| `feature_flags` | Ulthos: `{"offline_registration": true}` | On/off switches for optional, country-specific features. |
| Districts, programs | Westeros has School Feeding; Ulthos has Health Outreach | Separate tables, so records reference them with real foreign keys. |

Statuses come from one **shared list** (`RecordStatus`). Each country chooses a subset and its own transitions. This keeps cross-country reporting meaningful, because "enrolled" means the same thing everywhere.

Adding a country means adding data: a `Country` row, its configuration, districts and programs. It needs no code change, migration or deployment.

For a country whose process differs too much for configuration to cover, see [TECHNICAL_DECISIONS.md, question 2](TECHNICAL_DECISIONS.md#q2-how-would-you-accommodate-a-country-introducing-a-substantially-different-operational-workflow).

## 5. Central aggregation

The central dashboard (`/` for LEP admins, `GET /api/v1/dashboard/`) is computed **live from the records table**, using database aggregation (`apps/records/stats.py`):
- `COUNT(*) … GROUP BY country_id` for each country's totals and recent registrations;
- `GROUP BY country_id, status` for the status breakdown;
- every visible country is listed, including countries with zero records.

The number of queries is **fixed (three)**: it doesn't grow with the number of countries or records. The inputs are querysets already filtered by `for_user()`, so the statistics code cannot include data the user may not see. The country dashboard uses the same module with one country's records.

At larger volumes, the dashboard would read from a summary table, refreshed periodically or on change, instead of counting the records table on every request. If a country later moves to its own deployment (proposed in section 6, not built), the central dashboard would collect that country's summary through the country dashboard API, which already returns aggregated figures only.

## 6. Deployment and maintenance

### Recommended setup (next step): one shared deployment, with a separate deployment per country where required

> **Status: proposed, not built.** The prototype runs as **one deployment with one shared database** for all three countries.
>
> - **Already in place:**
>   - `GET /api/v1/countries/{id}/dashboard/` returns aggregated figures only.
>   - Token authentication.
>   - `Country.data_region` records where a country's data must live.
>   - The app is configured entirely through environment variables, so the same code can run as a second deployment.
> - **Still needed:**
>   - Deployment tooling (a production Dockerfile and infrastructure).
>   - A way to mark a country as remote (its URL and credentials).
>   - A statistics-only service account role. An LEP Admin token can also read records, so it isn't suitable.
>   - Central dashboard code that fetches and merges remote countries' figures.

 - Data Residency & Routing: Default traffic from LEP HQ routes to the central region example (Westeros + Essos), while regulated data (Ulthos) stays isolated in an in-country cell.
 - Cross-Region Sync: Only aggregated statistics cross boundaries from regulated region to central region using a service token over HTTPS.
 - Deployment Consistency: A single CI/CD pipeline builds once and deploys the identical container image across both environments.

- **By default, all countries share one deployment.** This is the current design. It's the simplest to run, and the central dashboard is a local query.
- **A country whose law requires its data to stay in-country** would get its own deployment of the **same image** with its own database (`Country.data_region` records the requirement). The central platform would ask that deployment for **aggregated statistics only**, never beneficiary-level data, through the country dashboard API, using a statistics-only service account. Moving a country out would need a data export and configuration, plus the central fetch described above, but not a separate copy of the code.
- **Every deployment runs the same code and migrations.** CI builds one container image, runs the tests and `makemigrations --check`, then deploys to staging. It deploys to production in stages: one pilot country first, then the rest. `migrate` runs as a release step before new code serves traffic, and schema changes are made in backward-compatible steps (see [DATABASE.md](DATABASE.md#6-migrations-across-environments)).

Production essentials, configured through environment variables (see README):
- `DJANGO_DEBUG=False` and a real `DJANGO_SECRET_KEY`. Settings refuse to start without the key.
- HTTPS with secure cookies and HSTS.
- Managed PostgreSQL with automated backups.
- Redis as the cache, so rate limits hold across all servers.
- `API_NUM_PROXIES` set to match the load balancer.

## 7. Changes to the starter application

| Change | Why |
|---|---|
| Domain code split into `apps/countries`, `apps/accounts`, `apps/records`, `apps/api` | Each app has one responsibility. `core` keeps only the web pages. |
| SQLite → PostgreSQL by default, plus `docker-compose.yml` | Constraints, indexes and JSON fields behave the same in development, tests and production. |
| `.env` loading (`python-dotenv`) | Configuration lives outside the code, and real environment variables take precedence. |
| Django REST Framework and `django-filter` added | To handle authentication, throttling, filtering and pagination. |
| Security settings | Secure cookies, HSTS and an HTTPS redirect when `DEBUG` is off. Settings refuse to start with the development secret key in production. |
