# LEP Multi-Country Platform

A Django platform for Let's End Poverty (LEP) to run operations in Westeros, Essos and Ulthos. Each country team works only with its own data. LEP headquarters sees consolidated figures for all countries.

- **Country-level separation:** every query is filtered to the user's country (`for_user()`). Another country's data returns 404.
- **Country-specific configuration:** each country has its own workflow (statuses and transitions), district requirement and feature flags, stored as data.
- **Central and country dashboards:** figures are computed from the records in the database, in the browser and through the API.
- **REST API (`/api/v1/`):** expiring token authentication, role permissions, rate limiting, filtering, pagination and one error format.
- **PostgreSQL:** constraints and indexes that protect data integrity and isolation.

## Documentation

| Document | Contents |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Architecture diagram, multi-tenancy, country customization, central aggregation, deployment, changes to the starter |
| [docs/TECHNICAL_DECISIONS.md](docs/TECHNICAL_DECISIONS.md) | Decisions, alternatives and trade-offs; answers to the reflection questions |
| [docs/API.md](docs/API.md) | Endpoints, authentication, permissions, examples, errors, rate limits |
| [docs/DATABASE.md](docs/DATABASE.md) | ER diagram, schema decisions, integrity rules, indexes, migrations |

## Project structure

```
apps/
  countries/   Country, CountryConfiguration, District, Program; scoping.py (country isolation)
  accounts/    UserProfile (role + country); access.py (role helpers)
  records/     BeneficiaryRecord; stats.py (dashboards); seed_demo command
  api/         REST API: views, serializers, permissions, throttling, errors, tests
core/          Web pages: dashboards, records list, login, health check
ve_platform/   Django settings and URLs
docs/          Documentation
```

## Requirements

- Python 3.10+
- pip
- PostgreSQL 14+ (the quickest way is Docker: `docker compose up -d db` uses the included `docker-compose.yml`)

## Run locally

```bash
python -m venv .venv

# Windows
.venv\Scripts\activate

# macOS/Linux
source .venv/bin/activate

pip install -r requirements.txt

# Configuration: copy the example and adjust if needed
cp .env.example .env

# Start PostgreSQL (or point the DB_* variables at your own server)
docker compose up -d db

python manage.py migrate
python manage.py seed_demo          # demo countries, users and records
python manage.py createsuperuser    # optional, for /admin/
python manage.py runserver
```

Open http://127.0.0.1:8000/

## Environment variables

`settings.py` loads `.env` automatically. Variables set in the real environment take precedence.

| Variable | Default | Purpose |
|---|---|---|
| `DJANGO_SECRET_KEY` | development key | Must be set to a secret value outside local development |
| `DJANGO_DEBUG` | `True` | Set `False` outside local development |
| `DJANGO_ALLOWED_HOSTS` | `127.0.0.1,localhost` | Comma-separated host names |
| `DB_ENGINE` | `postgres` | `postgres`, or `sqlite` for a quick throwaway run |
| `DB_NAME` | `lep_platform` | Database name |
| `DB_USER` | `lep` | Database user (needs CREATEDB to run tests) |
| `DB_PASSWORD` | empty | Database password |
| `DB_HOST` | `localhost` | Database host |
| `DB_PORT` | `5432` | Database port |
| `DB_CONN_MAX_AGE` | `60` | Seconds to keep database connections open |
| `SEED_USER_PASSWORD` | none | Password for the demo users created by `seed_demo` |
| `API_TOKEN_TTL_HOURS` | `8` | How long an API token stays valid |
| `API_RATE_ANON` / `API_RATE_USER` | `30/min` / `120/min` | Request limits per IP (no login) and per user |
| `API_RATE_WRITE` / `API_RATE_LOGIN` | `30/min` / `5/min` | Limits for record writes, and for login attempts per IP (API and web login share this limit) |
| `API_NUM_PROXIES` | `0` | Trusted proxies in front of the app, used to find the client IP |
| `DJANGO_SECURE_SSL_REDIRECT`, `DJANGO_HSTS_SECONDS`, `DJANGO_BEHIND_TLS_PROXY` | see settings | HTTPS settings applied when `DJANGO_DEBUG=False` |

## API

The REST API lives under `/api/v1/`. See [docs/API.md](docs/API.md) for authentication, permissions, endpoints, examples and rate limits.

## Tests

```bash
python manage.py test
```

Tests run against PostgreSQL: Django creates and drops a `test_<DB_NAME>` database, so the database user needs permission to create databases (the Docker setup's user has it).

## Demo users

`python manage.py seed_demo` creates three countries with their own configuration and 120 / 85 / 95 records. It also creates these users, all with the password set in `SEED_USER_PASSWORD`:

| Username | Role | Sees |
|---|---|---|
| `lep_admin` | LEP Administrator | All countries, central dashboard, all users |
| `westeros_admin`, `essos_admin`, `ulthos_admin` | Country Administrator | Own country; can create records, change status, list users |
| `westeros_officer`, `essos_officer`, `ulthos_officer` | Country Officer | Own country; can view and create records |

Try the API:

```bash
TOKEN=$(curl -s -X POST localhost:8000/api/v1/auth/token/ -H "Content-Type: application/json" \
  -d '{"username":"lep_admin","password":"<SEED_USER_PASSWORD>"}' | python -c "import sys,json;print(json.load(sys.stdin)['token'])")
curl -s localhost:8000/api/v1/dashboard/ -H "Authorization: Token $TOKEN"
```

## Deployment considerations

See [ARCHITECTURE.md §6](docs/ARCHITECTURE.md#6-deployment-and-maintenance) for the full design. In short:

- Set `DJANGO_DEBUG=False`, a strong `DJANGO_SECRET_KEY` and `DJANGO_ALLOWED_HOSTS`. The settings refuse to start with the development key.
- Serve over HTTPS. With `DEBUG` off the app sets secure cookies, HSTS and an HTTPS redirect. Behind a TLS-terminating proxy, set `DJANGO_BEHIND_TLS_PROXY=True` and `API_NUM_PROXIES`.
- Use managed PostgreSQL with backups. Run `python manage.py migrate` as a release step before new code serves traffic.
- Replace the in-memory cache with Redis so rate limits apply across all app servers.
- Run with a production WSGI server (e.g. gunicorn) and set `STATIC_ROOT`, run `collectstatic`, and serve the files from the web server or a CDN.
