# Customer Instance Operations

This document describes the **single-tenant** operational model used by Baseliner: each customer
has its own API, DB, and UI stack. The tooling under `tools/instance-ops/` is designed for MSPs
running multiple, isolated customer instances from a shared codebase.

## Provisioning overview

The provisioning script:

- Generates strong secrets and a dedicated Postgres database per customer.
- Creates customer-scoped containers and volumes (no cross-customer collisions).
- Runs migrations and validates readiness (`/readyz`, `/healthz`).
- Defaults to **no published ports** (explicit overrides only).

See `deploy/INSTANCE_OPS.md` for step-by-step commands.

## Releasing updates to instances

Use the release script from repo root:

```bash
scripts/release_instance_images.sh --environment prod --instance-id <instance-id>
```

What it does:

1. `docker compose build api ui`
2. tags immutable images (`baseliner-api:release-*`, `baseliner-ui:release-*`)
3. imports images into k3s containerd
4. updates control-plane rollout defaults (`stable` and `beta`)
5. triggers `/instances/sync`

Recommended verification after sync:

```bash
curl -sS https://api-<slug>.baseliner.online/version
curl -sS -H "X-Control-Admin-Key: $CONTROL_ADMIN_KEY" \
  "$CONTROL_API/instances/<instance-id>"
```

Expected:

- API version reflects the release
- `syncStatus` is `synced`
- latest instance event shows release/sync reason

UI rollout note:

- Verify tenant UI changes in a fresh tab or incognito window when possible.
- Already-open tenant tabs can keep the previous SPA shell and request old hashed `/assets/*` chunks until a full hard refresh is performed.
- Restarting the edge nginx proxy does not clear an operator's in-browser SPA shell state.

## Single-tenant guidance

### Admin key bootstrap + rotation

- `BASELINER_ADMIN_KEY` is the **bootstrap superadmin** key for the instance.
- Store it in a secrets manager and restrict access to MSP operators.
- Use it to issue tenant-scoped admin keys for the customer and rotate as needed.
- Rotate by updating the `.env` value, then reissuing a tenant-admin key via the admin API.

### Tenant management endpoints

Baseliner supports tenant-aware admin endpoints. In single-tenant mode:

- Keep the bootstrap superadmin key with the MSP.
- Use a tenant-admin key for customer operations to avoid cross-tenant access.
- Avoid exposing tenant creation endpoints in the UI for customer operators (keep the
  superadmin key private and use tenant-admin keys).

### OIDC configuration (per instance)

OIDC is configured per instance via environment variables in `instances/<slug>/.env`:

```bash
OIDC_ENABLED=true
OIDC_AUDIENCE=<audience>
OIDC_ISSUER=<issuer>
OIDC_DISCOVERY_URL=<discovery-url>
OIDC_SECRET_KEY=<fernet-secret>
OIDC_REQUIRED_FOR_ADMIN=true
ALLOW_ADMIN_KEYS_WITH_OIDC=false
```

When OIDC is enabled:

- `OIDC_AUDIENCE` and `OIDC_ISSUER`/`OIDC_DISCOVERY_URL` are required.
- Admin keys are disabled by default unless explicitly allowed.
- Use the bootstrap admin key only for break-glass scenarios.

## Agent installer base URL

Set the instance `BASE_URL` (aka `PUBLIC_BASE_URL`) so installer bundles and agents report back to
the correct endpoint:

```bash
BASE_URL=https://api.acme.example.com
```

## Safety gate (production defaults)

For production instances (`ENV=production`), the server refuses to start if placeholder secrets
or sqlite are configured. Ensure each instance `.env` includes strong values for:

- `BASELINER_ADMIN_KEY`
- `BASELINER_TOKEN_PEPPER`
- `SERVICE_API_KEY_PEPPER`
- `BASELINER_SESSION_SECRET`
- `DATABASE_URL` pointing at Postgres
