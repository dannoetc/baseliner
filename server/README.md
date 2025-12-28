# Baseliner Server

FastAPI-based API that handles device enrollment, policy management, effective policy compilation, and run reporting for the Baseliner ecosystem.

## Requirements
- Python 3.12
- Postgres 16 (local install or Docker)

## Docker compose

From repo root:
```bash
docker compose up --build
```

This starts Postgres + the API and runs migrations automatically.

## Local development

1. **Create a virtual environment and install dependencies**
   ```bash
   cd server
   python -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

2. **Configure environment**
   Copy `server/.env.example` to `server/.env` and adjust:
   ```
   DATABASE_URL=postgresql+psycopg://baseliner:baseliner@localhost:5432/baseliner
   BASELINER_TOKEN_PEPPER=<random-string>
   BASELINER_ADMIN_KEY=<admin-api-key>
   ```

3. **Run database migrations**
   ```bash
   alembic upgrade head
   ```

4. **Start the API**
   ```bash
   uvicorn baseliner_server.main:app --reload
   ```
   The service exposes `/health` plus the `api/v1` routes defined under `baseliner_server.api`.

## Operational endpoints

- `GET /livez` — Always returns 200 while the process is running.
- `GET /readyz` — Returns 200 only when the DB responds to `SELECT 1` **and** the Alembic head is applied. Returns a 503 JSON payload that includes which checks failed otherwise.
- `GET /metrics` — Prometheus text output. Enable with `METRICS_ENABLED=true` (defaults to disabled).

Environment flags:
- `READYZ_REQUIRE_DB` (default: `true`)
- `READYZ_REQUIRE_ALEMBIC` (default: `true`)
- `METRICS_ENABLED` (default: `false`)

## OIDC user authentication

When enabled, Baseliner can accept `Authorization: Bearer <JWT>` requests and map them to a user identity + tenant memberships.

Environment flags:
- `OIDC_ENABLED` (default: `false`)
- `OIDC_REQUIRED_FOR_ADMIN` (default: `false`) — when `true`, admin-key auth is rejected.
- `OIDC_ISSUER` / `OIDC_DISCOVERY_URL` — at least one required when `OIDC_ENABLED=true`.
- `OIDC_AUDIENCE` — required when `OIDC_ENABLED=true`.
- `OIDC_JWKS_URL` — optional override for the JWKS endpoint.
- `OIDC_TENANT_HEADER` (default: `X-Baseliner-Tenant`) — header used for tenant selection when a user has multiple memberships.
- `OIDC_JWKS_CACHE_SECONDS` (default: `3600`) — JWKS/discovery cache TTL.
- `OIDC_CLOCK_SKEW_SECONDS` (default: `60`) — allowed clock skew when validating `exp/iat`.

## Tenant membership management

Tenant membership administration is available under `/api/v1/admin/tenants/{tenant_id}` for superadmin/tenant-admin keys and for
user principals with owner/admin roles in the selected tenant. Key endpoints:

- `GET /members` — list tenant members with email/display name, role, created_at, and OIDC issuer/subject metadata when present.
- `POST /members` — create or update a membership using `user_id`, `email` (case-insensitive), or `issuer`+`subject` lookup. Roles:
  `owner`, `admin`, or `member`.
- `POST /members/{user_id}/role` — update a member's role with last-owner protection.
- `DELETE /members/{user_id}` — remove a membership (also guarded by last-owner protection).

User principals with multiple memberships must include the tenant selection header (`OIDC_TENANT_HEADER`) on these requests so the
API can enforce tenant-safe RBAC.

## Project layout
- `src/baseliner_server/` — FastAPI app, routers, schemas, and services
- `alembic/` — migration environment and revision scripts
- `baseliner-debug/` — sample debug payloads used during development

## Running tests
```bash
pytest
```

## Request hardening (Issue #23)

The server includes basic, configurable protections:

### Request body size limits (413)

Controlled by:
- `MAX_REQUEST_BODY_BYTES_DEFAULT` (default: ~1MB)
- `MAX_REQUEST_BODY_BYTES_DEVICE_REPORTS` (default: ~10MB)

### Rate limiting for device report ingestion (429)

Controlled by:
- `RATE_LIMIT_ENABLED` (default: true)
- `RATE_LIMIT_REPORTS_PER_MINUTE` + `RATE_LIMIT_REPORTS_BURST` (device key)
- `RATE_LIMIT_REPORTS_IP_PER_MINUTE` + `RATE_LIMIT_REPORTS_IP_BURST` (fallback)

Notes:
- App-layer rate limiting is **in-memory** (per process). For production, consider adding an nginx/edge rate limit as well.
