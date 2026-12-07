# Technical decisions

This document records the main decisions, the alternatives considered and the trade-offs, then answers the assessment's reflection questions. More detail on the database and the API is in [DATABASE.md](DATABASE.md) and [API.md](API.md).

## Decisions

### 1. Multi-tenancy model

**Chosen:** one database, one schema, and a `country_id` column on every country-owned row. All filtering goes through `for_user()` check.

| Option | For | Against |
|---|---|---|
| Shared schema (chosen) | One codebase and one migration path; the central dashboard is a simple `GROUP BY`; a new country is just new rows | Isolation depends on application code; all countries share one database |
| Schema per country | Stronger separation inside PostgreSQL | Each migration runs once per country; cross-country reporting needs a query per schema |
| Database or deployment per country | Strongest isolation; meets data-residency laws | The central dashboard needs an API or a data pipeline; several deployments to run |

With three countries and a headquarters that needs combined figures, the shared schema is the simplest design that works. Its main risk, a missing filter, is contained by putting the filter in one function that fails closed and testing every endpoint against it. If a country legally requires its own deployment, the same code can be deployed separately for it. The central dashboard would then need a small addition to fetch that country's aggregated figures. This is proposed, not built (see [ARCHITECTURE.md §6](ARCHITECTURE.md#6-deployment-and-maintenance)).

### 2. Role model

**Chosen:** one `UserProfile` per user, holding one role and at most one country, with a database CHECK constraint on the combination.

- The brief's three roles are mutually exclusive, and each country user works in one country. A single row per user is the simplest model that fits this.
- **Alternatives:**
  - Django groups and permissions: these handle *what* a user may do, but not *which country*. A country link would still be needed.
  - A `CountryMembership(user, country, role)` table: this supports users working in several countries, currently not implemented in this implementation.
- **Changing later:** only `for_user()` and `access.py` read the profile. Moving to memberships would change those two places.
- **Role adjustments to the brief:**
  - LEP Admins can read everything but can't create records. Headquarters monitors and country teams operate.
  - Only Country Admins can change a record's status, because a status change is an approval step.
  - Superusers are treated as LEP Admins, so the platform can be run before any profiles exist.

### 3. Country customization as data

**Chosen:** `CountryConfiguration` holds the workflow (statuses and transitions), `require_district` and feature flags. Districts and programs are tables. Statuses come from one shared list.

- **Alternative: per-country code** (`if country == "ESS"` checks, or per-country subclasses). This is flexible, but every new country or rule change needs a deployment, and the behaviour gets scattered across the code.
- **Alternative: fully free-form statuses per country.** This is the most flexible, but the central dashboard could no longer compare countries without a mapping between their statuses.
- **Trade-off:** configuration covers *variations* of one process. A process that's fundamentally different needs a code extension.

### 4. Integrity in the database, not only in Python

Uniqueness, valid statuses and valid role/country combinations are **database constraints**, so scripts, the admin and concurrent requests can't get around them. Rules that span tables or depend on configuration are enforced in Python:
- the district must belong to the record's country;
- the status must belong to the country's workflow.

The cross-country check runs in `save()` so it applies on every save path. A composite foreign key would enforce it in PostgreSQL itself. That would be done with a raw-SQL migration, and it's listed as an improvement below.

### 5. API authentication: expiring database tokens

**Chosen:** DRF's token, extended with an 8-hour expiry. Logging in again replaces the old token, and logout deletes it.

- **Alternative: JWT.** No database lookup per request.
- **Trade-off:** one database query per request, accepted in exchange for instant revocation. **Known weakness:** DRF stores token keys in plain text. Hashed tokens would be the production choice.

### 6. 404 rather than 403 for other countries' data

Querysets are filtered before the lookup, so another country's record simply isn't found. A 403 would confirm that the ID exists. This also means there's no separate per-item permission check that someone could forget to add.

### 7. The server sets the country and status on new records

The client can't set `country` or `status` when creating a record. The country comes from the user's profile, and the status is the country's initial workflow status. This removes a whole class of cross-country writes.

### 8. Rate limiting

**Chosen:** DRF throttles at four levels: anonymous 30/min per IP, authenticated 120/min per user, writes 30/min per user, and login 5/min per IP. All are configurable through environment variables.
- The web login page uses the same login limit and the same counter as the API login, so alternating between the two doesn't give an attacker extra attempts.
- The client IP comes from the connection unless `API_NUM_PROXIES` is set, so a forged `X-Forwarded-For` header can't get around the per-IP limits.
- The counters are stored in Django's cache. The in-memory cache is per process, so production needs in-memory distributed cache (i.e Redis) for the limits to hold across servers.
- **Alternative:** rate limiting at the gateway (nginx). That would be added in production as a first line of defence. It doesn't know about users and roles, so the application-level limits stay.

### 9. Dashboards computed live

`stats.py` uses a fixed number of `GROUP BY` queries over querysets already filtered by `for_user()`.
- **Alternative:** summary tables or materialized views. These are faster at scale, but they add a refresh mechanism and stale figures.
- At a few hundred to a few hundred thousand rows, with the composite indexes, live queries are fast enough. Summary tables are the next step when they aren't.

### 10. One error format and production safeguards

Every API error is `{"error": {"code", "message", "details?"}}`. Model validation errors are converted into 400 responses. Unexpected errors return a generic 500 and are logged on the server, never returned to the client. With `DEBUG` off, settings refuse to start with the development secret key and turn on secure cookies, an HTTPS redirect and HSTS.

### 11. Shared domain layer for the web pages and the API

The web pages and the API both call `for_user()`, `access.get_role()` and `stats.py`. There is no second copy of the access rules or the figures that could drift out of step.

### 12. PostgreSQL everywhere, including tests

Unique constraints on expressions, CHECK constraints, JSON fields and `SELECT … FOR UPDATE` (used for status transitions) behave differently, or not at all, in SQLite. Testing against PostgreSQL means the tests exercise what production runs. `DB_ENGINE=sqlite` still exists for a quick throwaway run.

## Engineering reflection

### Q1. How would you deploy and maintain this application across Westeros, Essos and Ulthos?

**One shared deployment by default, plus a separate deployment for any country whose law requires its data to stay in-country.** 

- **Build once, run everywhere.**
  - CI builds one container image and runs the tests and `makemigrations --check`.
  - That image is deployed to staging, then to production in stages: a pilot country first, then the others.
  - Configuration comes only from environment variables (secret key, database, rate limits, proxies), so the same image runs in every environment.
- **Infrastructure.**
  - Containers behind a TLS load balancer.
  - Managed PostgreSQL with automated backups and point-in-time restore.
  - Redis for the cache and rate limits.
  - Secrets in the platform's secret manager.
- **Separate country deployments (next step, not built).** These would run the same image and migrations with their own database. The central platform would pull only aggregated statistics from them, using a statistics-only service account over HTTPS, so beneficiary-level data never leaves the country. The aggregate endpoint (`/countries/{id}/dashboard/`) already exists. The remote fetch, the service account role and the deployment tooling do not.
- **Migrations.** `migrate` runs as a release step. Breaking changes are split into backward-compatible steps (add a nullable column, backfill it, then make it required) so old and new code can run side by side during a rollout.

### Q2. How would you accommodate a country introducing a substantially different operational workflow?

In increasing order of cost, using the cheapest step that covers the need:

1. **Configuration (works today).** Different statuses, transitions, initial status, required district or feature flags. This needs no code change.
2. **Country-specific fields.** Add an `attributes` JSON field on the record, Country fields live in validated JSON, so there's no migration per country.
3. **A workflow handler per country.** For logic that configuration can't express, such as multi-step approvals:
   - Define a small interface, for example `validate_new_record(record)`.
   - Keep a registry of handlers in CountryConfiguration.
   - The shared models, API and dashboards don't change, and the handler is tested on its own.
4. **A separate service, as a last resort.** If the country's process shares almost nothing with the others, it runs as its own application. It reports to the central platform through the API, mapping its statuses onto the shared status list so the central dashboard can still compare countries.

At every step the **shared status list** is kept, or a mapping onto it, so HQ can still compare countries.

### Q3. What are the biggest architectural or technical risks in your implementation?

| Risk | Why it matters | Current mitigation | Next step |
|---|---|---|---|
| **Isolation depends on application code** | A new view that skips `for_user()` could leak another country's data | One central function that fails closed; per-endpoint tests that try cross-country access | PostgreSQL Row-Level Security as a second layer, so the database itself enforces the country filter |
| **One shared database** | A heavy query or an outage affects every country; data-residency laws may forbid it | Indexes that start with `country_id`; a fixed number of dashboard queries | Separate country deployments; read replicas for reporting |
| **Tokens stored in plain text** | A database leak would expose live tokens | 8-hour expiry; one token per user; logout revokes | Hashed tokens |
| **In-memory rate-limit counters** | With several servers, each counts separately, so the real limit is several times higher | Documented | Redis cache; gateway rate limiting |
| **Workflow JSON only validated in `clean()`** | A direct database or ORM update can store an invalid workflow | The seed command call `full_clean()` | Validate in `save()`, or store transitions in a table |
| **Cross-table rule (district must belong to the record's country) enforced in Python** | Raw SQL could get around it | `save()` checks on every ORM save | Composite foreign key in PostgreSQL |
| **Superuser treated as LEP Admin** | A superuser account is a global-access account | Expected to be rare and for operations only | Require an explicit profile; alert on superuser use |

### Q4. If you had another week to work on this solution, what would you improve and why?

1. **Separate country deployments.** To meet data-residency rules (such as the EU's GDPR), with only aggregated statistics sent to the central application. This needs a statistics-only service account role, a remote URL and credentials on `Country`, a central dashboard that fetches and merges remote figures (with tests that fake the remote calls), and the deployment tooling.
2. **PostgreSQL Row-Level Security.** Adds a database-level guarantee behind `for_user()`, removing the largest risk.
3. **User management for Country Admins.** The brief says they "manage users". Today the API only lists users, and accounts are created through the admin site. I'd add endpoints to create and deactivate users in the admin's own country, with roles limited to Country Officer.
4. **Audit log.** Who created or changed each record, and from which status to which. In a beneficiary programme, every change needs a record of who made it.
5. **Hashed, refreshable tokens and Redis.** Fixes the token and rate-limit risks above.
6. **CI pipeline.** Tests with a coverage threshold, `makemigrations --check`, linting, and a Docker image build on every push.
7. **OpenAPI schema** Generated, always-current API documentation.
8. **Database-level integrity.** A composite foreign key for district/program and country, and validation of the workflow on save.
9. **Load test the dashboards** with realistic volumes, then add summary tables only if the numbers show they're needed.

## Not implemented

These are documented above as next steps:
- Country Admins can't yet create or edit users through the app.
- There is no audit log.
- Separate country deployments are designed but not built. The prototype is one deployment and one database. The aggregate country dashboard endpoint they would use already exists.
- There is no CI pipeline or production Dockerfile; only a `docker-compose.yml` for local PostgreSQL.
