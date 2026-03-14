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

5. **Run dedicated workers when testing production topology**
   ```bash
   python -m baseliner_server.worker_runner --workers all
   ```
   Useful role groups:
   - `compliance,integration`
   - `remediation,dynamic-group,agent-rollout,device-command`
   - `webhook`

   In production, prefer `RUN_EMBEDDED_WORKERS=false` in the API service and run worker roles in
   dedicated processes/containers.

## Worker Fairness

- Shared worker queues are no longer strict global FIFO across tenants.
- Integration sync:
  - claims one head-of-line pending sync per tenant before taking a second job from the same tenant in the same batch
  - prefers tenants that do not already have a running sync job when other tenants are waiting
  - biases toward the least recently served tenant to reduce noisy-tenant starvation across polling cycles
- Compliance jobs:
  - claim one tenant head at a time instead of draining the oldest tenant's pending jobs back-to-back
  - prefer the least recently served tenant head across polling cycles
- Remediation playbook runs:
  - use a compare-and-swap claim on `updated_at` so concurrent remediation workers do not double-advance the same playbook run
  - prioritize tenants with no prior remediation service history before tenants that have already been advanced
  - prefer one active run per tenant in the first pass of a batch, then fall back to any available tenant instead of idling
  - prefer the least recently served tenant head across polling cycles, using tenant-level service history so an older queued sibling does not immediately reclaim priority after the same tenant was just advanced
  - de-prioritize `paused` heads so maintenance-window-suppressed work does not block newer runnable runs for the same tenant
- Fairness semantics are queue-specific, not identical:
  - integration sync and compliance both bias away from tenants that already have running work
  - remediation uses an `updated_at` claim on active runs and does not enforce a single running run per tenant
- Topology note:
  - integration sync and compliance use claim semantics intended to prevent duplicate processing of the same pending item across workers
  - remediation claim safety now prevents stale workers from double-advancing the same run, but noisy-tenant fairness under real multi-worker backlog still needs live validation before it should be treated as production-proven
- This is best-effort fairness, not a hard throughput SLA. Operators should still watch backlog age, pending depth, retry growth, and tenant-specific queue skew during production-like validation.

## Remediation Compatibility

- Legacy remediation `fix_params_json` / legacy fix-param payload paths are still supported for existing playbooks.
- Treat those paths as compatibility behavior, not the preferred long-term contract for new remediation actions.

## Reporting and Incident-Center Read Paths

- Compliance scorecard and device-posture trend reads are expected to use precomputed snapshot jobs in production-like environments.
- When matching snapshot data is missing, those endpoints now return `freshness_state=building` / `snapshot_source=null` and enqueue snapshot work instead of recomputing an unbounded live snapshot inline.
- Incident-center GET routes are read-only. They may synthesize transient incident views for display, but they do not persist `IncidentRecord` rows on every refresh.
- Stateful incident actions still materialize/update incident records on write paths.
- Proof-of-control list endpoints are passive by default:
  - `GET /api/v1/tenants/{tenant_id}/proof-of-control/records`
  - `GET /api/v1/tenants/{tenant_id}/proof-of-control/windows`
- Those proof list routes no longer trigger inline materialization on normal reads. Use `materialize=true` only for explicit one-off rebuilds, or rely on explicit export/materialization paths.

## Operational endpoints

- `GET /livez` — Always returns 200 while the process is running.
- `GET /readyz` — Returns 200 only when the DB responds to `SELECT 1` **and** the Alembic head is applied. Returns a 503 JSON payload that includes which checks failed otherwise.
- `GET /metrics` — Prometheus text output. Enable with `METRICS_ENABLED=true` (defaults to disabled).

Environment flags:
- `READYZ_REQUIRE_DB` (default: `true`)
- `READYZ_REQUIRE_ALEMBIC` (default: `true`)
- `METRICS_ENABLED` (default: `false`)
- `API_DOCS_ENABLED` (default: enabled only for `dev`/`development`/`test`/`local`)

## Production surface hardening

- `/docs` and `/redoc` are disabled by default when `ENV=production`.
- Set `API_DOCS_ENABLED=true` only for explicit troubleshooting windows.
- API responses emit baseline security headers, including HSTS on HTTPS responses.
- Keep ingress/edge headers aligned with app-layer defaults; do not assume one layer alone is sufficient.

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

### Authentication behavior

- Protected API routes require explicit credentials:
  - `X-Admin-Key` (admin key),
  - `Authorization: Bearer <oidc-jwt>` (OIDC user),
  - `baseliner_session` cookie (signed OIDC session).
- Unauthenticated requests to protected `/api/v1/admin/*` and `/api/v1/auth/*` routes return `401`.
- There is no implicit admin fallback when credentials are missing.
- Public auth discovery/login helper routes (for example `/auth/discover`) remain accessible without prior auth.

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

## Dynamic device groups

Dynamic device groups evaluate a JSON AST rule against device attributes and maintain membership
with explainable match traces. Endpoints live under `/api/v1/admin/tenants/{tenant_id}/device-groups`
and require admin auth.

### Sample rule AST
```json
{
  "op": "and",
  "clauses": [
    { "op": "=", "field": "os.name", "value": "windows" },
    { "op": "semver_gte", "field": "os.version", "value": "11.0.0" },
    { "op": "contains", "field": "tags", "value": "prod" }
  ]
}
```

### Key endpoints
- `POST /api/v1/admin/tenants/{tenant_id}/device-groups` — create a group (set `membership_mode` to `dynamic`).
- `GET /api/v1/admin/tenants/{tenant_id}/device-groups/{group_id}` — fetch group metadata.
- `PATCH /api/v1/admin/tenants/{tenant_id}/device-groups/{group_id}` — update group metadata or expression.
- `POST /api/v1/admin/tenants/{tenant_id}/device-groups/{group_id}/recompute` — full batch recompute.
- `GET /api/v1/admin/tenants/{tenant_id}/device-groups/{group_id}/memberships` — list membership rows.
- `GET /api/v1/admin/tenants/{tenant_id}/device-groups/{group_id}/memberships/{device_id}/why` — explainability trace.
- `POST /api/v1/admin/tenants/{tenant_id}/device-groups/preview` — preview count + sample device IDs.
- `POST /api/v1/admin/tenants/{tenant_id}/device-groups/devices/{device_id}/events` — simulate incremental update.

### Quick demo seed data
```bash
python server/scripts/seed_dynamic_groups.py
```

### Rule field mapping
The engine maps common fields (e.g., `os.name`, `os.version`, `device.hostname`) directly to
device columns and falls back to `device_attributes` JSON for custom fields. Unknown fields
are treated as missing/`null`, so comparisons are false unless you use `exists`/`not_exists`.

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
