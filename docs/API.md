# API

Base URL: `/api/v1/`. All requests and responses are JSON.

## Contents
- [Authentication](#authentication)
- [Roles and access](#roles-and-access)
- [Errors](#errors)
- [Rate limits](#rate-limits)
- [Pagination, filtering and ordering](#pagination-filtering-and-ordering)
- [Endpoints](#endpoints)
- [Design decisions](#design-decisions)

## Authentication

Clients log in with a username and password and receive a token. The token is sent for every request:

```
Authorization: Token <token>
```

- A token is valid for **8 hours** (`API_TOKEN_TTL_HOURS`). After that the API answers `401` and the client logs in again.
- Logging in again will generate a new token and replace old one.
- `POST /api/v1/auth/logout/` deletes the token immediately.

### `POST /auth/token/`
Limited to 5 attempts per minute per IP address.

```http
POST /api/v1/auth/token/
Content-Type: application/json

{"username": "<username>", "password": "<passwd>"}
```
```json
200 OK
{
  "token": "9944b09199c62bcf9418ad846dd0e4bbdfc6ee4b",
  "expires_at": "2026-12-07T06:40:00Z",
  "user": {"id": 6, "username": "westeros_officer", "full_name": "", "email": "westeros_officer@example.org",
           "role": "country_officer", "country": "WES", "is_active": true}
}
```
A wrong password,unknown user and an inactive account all get the same answer, so the response does not reveal which accounts exist:
```json
400 Bad Request
{"error": {"code": "validation_error", "message": "The request contains invalid data.",
           "details": {"non_field_errors": ["Unable to log in with provided credentials."]}}}
```

### `POST /auth/logout/` → `204 No Content`

### `GET /me/`
Returns the logged-in user in the same shape as `user` above.

## Roles and access

| | LEP Admin | Country Admin | Country Officer |
|---|---|---|---|
| Countries visible | all | own | own |
| `GET /countries/`, `/countries/{id}/`, `/countries/{id}/dashboard/` | ✓ | ✓ own | ✓ own |
| `GET /dashboard/` (consolidated) | ✓ | ✗ 403 | ✗ 403 |
| `GET /records/`, `/records/{id}/` | ✓ all | ✓ own country | ✓ own country |
| `POST /records/` | ✗ 403 | ✓ own country | ✓ own country |
| `POST /records/{id}/transition/` | ✗ 403 | ✓ own country | ✗ 403 |
| `GET /users/` | ✓ all | ✓ own country | ✗ 403 |

Access is checked in two layers:
1. **Role**: permission classes (`apps/api/permissions.py`) decide whether a role may use an endpoint at all. If not, the API returns `403`.
2. **Country**: every query is built with `for_user(user)` (`apps/countries/scoping.py`), so data from other countries is never loaded. Asking for another country's country, record or dashboard returns **`404`, not `403`**. A 403 would confirm that the item exists.

A user with no role assigned gets `403` on every endpoint except `/me/`. A Django superuser is treated as an LEP Administrator.

## Errors

Every error response has the same shape:

```json
{"error": {"code": "not_found", "message": "Not found."}}
```

Validation errors add per-field `details`:

```json
{"error": {"code": "validation_error", "message": "The request contains invalid data.",
           "details": {"registration_date": ["Registration date cannot be in the future."]}}}
```

| Status | `code` | When |
|---|---|---|
| 400 | `validation_error` | Invalid body, filter value or workflow transition |
| 401 | `not_authenticated`, `authentication_failed` | No token, or an invalid or expired token |
| 403 | `permission_denied` | Role not allowed, or no role assigned |
| 404 | `not_found` | Item doesn't exist **or belongs to another country** |
| 405 | `method_not_allowed` | e.g. `POST /countries/` |
| 429 | `throttled` | Rate limit exceeded; includes `retry_after_seconds` |
| 500 | `server_error` | Unexpected error. The details are logged on the server, never returned to the client |

## Rate limits

| Limit | Default | Applies to | Env variable |
|---|---|---|---|
| Anonymous | 30/min per IP | requests without credentials | `API_RATE_ANON` |
| Authenticated | 120/min per user | every endpoint | `API_RATE_USER` |
| Writes | 30/min per user | `POST` on records | `API_RATE_WRITE` |
| Login | 5/min per IP | `POST /auth/token/` and the web login page (one shared counter) | `API_RATE_LOGIN` |

When a limit is exceeded the API returns `429` with a `Retry-After` header:
```json
{"error": {"code": "throttled", "message": "Request was throttled. Expected available in 42 seconds.",
           "retry_after_seconds": 42}}
```

Two notes on how the limits work:
- **Client IP:** by default the IP is taken from the connection itself (`API_NUM_PROXIES=0`), so a client cannot get around per-IP limits by sending a fake `X-Forwarded-For` header. Behind a load balancer, set `API_NUM_PROXIES` to the number of proxies in front of the app.
- **Counter storage:** counters are kept in Django's cache. The default in-memory cache works for one server process; production should use Redis so the limits hold across all servers.

Other abuse protections:
- `page_size` is capped at 100.
- Database IDs are never exposed for records: records use UUIDs.
- Responses never include password hashes or tokens other than the caller's own.

## Pagination, filtering and ordering

List endpoints are paginated:

```json
{"count": 120, "next": "http://.../api/v1/records/?page=2", "previous": null, "results": [...]}
```

`?page=2&page_size=50` (25 per page by default, 100 maximum). Ordering uses `?ordering=field` or `?ordering=-field` (descending).

## Endpoints

### `GET /countries/`
Countries the user can see. Ordering: `name`, `code`.

```json
200 OK
{"count": 1, "next": null, "previous": null,
 "results": [{"id": 1, "code": "WES", "name": "Westeros", "is_active": true, "timezone": "Africa/Nairobi"}]}
```

### `GET /countries/{id}/`
One country, including its configuration, districts and programs. Returns `404` if the user can't see the country.

```json
200 OK
{
  "id": 1, "code": "WES", "name": "Westeros", "is_active": true, "timezone": "Africa/Nairobi",
  "data_region": "region-a",
  "configuration": {
    "require_district": true,
    "initial_status": "pending",
    "statuses": ["pending", "verified", "enrolled", "suspended", "exited"],
    "transitions": {"pending": ["verified"], "verified": ["enrolled"], "enrolled": ["suspended", "exited"],
                    "suspended": ["enrolled", "exited"], "exited": []},
    "feature_flags": {"sms_notifications": true}
  },
  "districts": [{"id": 1, "name": "Highgarden"}, {"id": 2, "name": "King's Landing"}],
  "programs": [{"code": "cash-transfer", "name": "Cash Transfer", "is_active": true}]
}
```

### `GET /countries/{id}/dashboard/`
Statistics for one country. `registered_recently` counts records registered in the last `recent_period_days` days.

```json
200 OK
{
  "country": {"id": 1, "code": "WES", "name": "Westeros"},
  "generated_at": "2026-12-06T18:30:00Z",
  "recent_period_days": 30,
  "totals": {"beneficiaries": 120, "registered_recently": 11},
  "by_status": {"pending": 25, "verified": 22, "enrolled": 27, "suspended": 21, "exited": 25},
  "by_program": [{"code": "school-feeding", "name": "School Feeding", "total": 63},
                 {"code": "cash-transfer", "name": "Cash Transfer", "total": 57}],
  "by_district": [{"id": 3, "name": "Riverrun", "total": 34}, {"id": 1, "name": "Highgarden", "total": 31}]
}
```

### `GET /dashboard/`
Combined statistics across all countries. LEP Administrators only.

```json
200 OK
{
  "generated_at": "2026-12-06T18:30:00Z",
  "recent_period_days": 30,
  "totals": {"countries": 3, "beneficiaries": 300, "registered_recently": 26},
  "by_status": {"pending": 81, "verified": 47, "enrolled": 98, "suspended": 21, "exited": 53},
  "countries": [
    {"id": 2, "code": "ESS", "name": "Essos", "is_active": true, "beneficiaries": 85, "registered_recently": 7,
     "by_status": {"pending": 30, "verified": 0, "enrolled": 28, "suspended": 0, "exited": 27}},
    {"id": 3, "code": "ULT", "name": "Ulthos", "...": "..."},
    {"id": 1, "code": "WES", "name": "Westeros", "...": "..."}
  ]
}
```

### `GET /records/`
Records in the user's countries.

| Filter | Example | Notes |
|---|---|---|
| `country` | `?country=WES` | country code; only narrows results within what the user can see |
| `status` | `?status=pending&status=verified` | repeat the parameter for several statuses |
| `program` | `?program=cash-transfer` | program code |
| `district` | `?district=3` | district id |
| `registered_from`, `registered_to` | `?registered_from=2026-01-01` | inclusive dates |
| `reference` | `?reference=WES-001` | prefix match |

Ordering fields: `registration_date` (default: newest first), `created_at`, `beneficiary_reference`, `status`.

```json
200 OK
{"count": 120, "next": "http://127.0.0.1:8000/api/v1/records/?page=2", "previous": null,
 "results": [{
   "id": "0b8f3c2e-5d9a-4c51-9a77-2f1f1e0c9b44",
   "beneficiary_reference": "WES-00042",
   "country": "WES",
   "district": {"id": 2, "name": "King's Landing"},
   "program": {"code": "cash-transfer", "name": "Cash Transfer"},
   "status": "enrolled",
   "registration_date": "2026-11-30",
   "created_by": "westeros_admin",
   "created_at": "2026-12-06T09:12:44Z",
   "updated_at": "2026-12-06T09:12:44Z"
 }]}
```
An invalid filter value (for example `?status=archived`) returns `400`.

### `GET /records/{id}/`
One record, by its UUID. Returns `404` if it belongs to another country.

### `POST /records/`
Country Administrators and Officers only. The record is always created in **the caller's own country**:
- Any `country` value in the body is ignored.
- `status` is set to the country's initial workflow status.

```http
POST /api/v1/records/
Authorization: Token ...
Content-Type: application/json

{"beneficiary_reference": "WES-00121", "district": 2, "program": "cash-transfer", "registration_date": "2026-12-01"}
```
```json
201 Created
{"id": "6a1e...", "beneficiary_reference": "WES-00121", "country": "WES",
 "district": {"id": 2, "name": "King's Landing"}, "program": {"code": "cash-transfer", "name": "Cash Transfer"},
 "status": "pending", "registration_date": "2026-12-01", "created_by": "westeros_officer", "...": "..."}
```

Validation:

| Rule | Error field |
|---|---|
| `beneficiary_reference`, `program`, `registration_date` are required | that field |
| `district` and `program` must belong to the caller's country. An ID from another country is reported as "does not exist" | `district` / `program` |
| `district` is required if the country's configuration says so | `district` |
| `registration_date` cannot be in the future | `registration_date` |
| reference must be unique within the country | `non_field_errors` |

```json
400 Bad Request
{"error": {"code": "validation_error", "message": "The request contains invalid data.",
           "details": {"district": ["Invalid pk \"7\" - object does not exist."]}}}
```

### `POST /records/{id}/transition/`
Country Administrators only. Moves a record to a new status if the country's workflow allows that transition.

```http
POST /api/v1/records/6a1e.../transition/
{"status": "verified"}
```
`200 OK` returns the updated record. A transition the workflow doesn't allow returns:
```json
400 Bad Request
{"error": {"code": "validation_error", "message": "The request contains invalid data.",
           "details": {"status": ["Cannot change status from 'pending' to 'exited' in Westeros."]}}}
```
The record row is locked while it changes, so two simultaneous requests cannot both apply.

### `GET /users/`
LEP Administrators see every user. Country Administrators see users in their own country. Officers get `403`.
Filters: `role`, `country` (code), `is_active`. Ordering: `username`, `date_joined`.

```json
200 OK
{"count": 2, "next": null, "previous": null,
 "results": [{"id": 4, "username": "westeros_admin", "full_name": "", "email": "westeros_admin@example.org",
              "role": "country_admin", "country": "WES", "is_active": true}, "..."]}
```

## Design decisions

- **URL versioning (`/api/v1/`).** This is the simplest scheme for country systems to pin to. A breaking change would ship as `/api/v2/` while v1 keeps running.
- **Token authentication with expiry, instead of JWT.** Tokens are stored in the database, so logging out and admin revocation take effect immediately, which JWTs can't do without a deny-list. The cost is a database lookup per request. A short lifetime reduces the risk of a stolen token. In production, tokens should be stored hashed (for example with `django-rest-knox`), because DRF's built-in tokens are stored in plain text.
- **404 for other countries' data.** It avoids revealing that an item exists. The query layer already excludes the data, so there is no separate per-item check that could be forgotten.
- **Server sets the record's country.** Clients can't choose a country, so a country user can't write into another country.
- **LEP Administrators are read-only for records.** Headquarters monitors operations, and country teams register beneficiaries. This can change by updating one permission class if LEP needs to correct data centrally.
- **Officers can't change status.** Moving a beneficiary through the workflow (verification, enrolment, exit) is an approval step, so it is limited to Country Administrators.
- **Dashboards are computed live** with a fixed number of `GROUP BY` queries. At much higher volumes, they would read from a summary table refreshed in the background.
