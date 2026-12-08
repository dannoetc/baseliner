# Baseliner Control Plane

Standalone operator API for multi-instance control-plane workflows used by `control-ui/`.

## Local run

```bash
cd control-plane
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn baseliner_control_plane.main:app --reload --host 0.0.0.0 --port 8100
```

Set `CONTROL_DATABASE_URL` if you want Postgres backing. Default is local sqlite:

```bash
export CONTROL_DATABASE_URL=postgresql+psycopg://baseliner:baseliner@localhost:5432/baseliner
```

Alembic migrations:

```bash
cd control-plane
CONTROL_DATABASE_URL=postgresql+psycopg://baseliner:baseliner@localhost:5432/baseliner \
  alembic -c alembic.ini upgrade head
```

Seed deterministic local/dev fixtures:

```bash
cd control-plane
python -m baseliner_control_plane.seed --reset
```

## Auth

All non-health endpoints require:

```text
X-Control-Admin-Key: <CONTROL_ADMIN_KEY>
```

Default key in dev is `change-me-control`.

Secret file env support:

- For sensitive values, set `<NAME>_FILE` instead of `<NAME>`.
- Supported examples:
  - `CONTROL_ADMIN_KEY_FILE`
  - `CONTROL_SESSION_SECRET_FILE`
  - `CONTROL_OIDC_CLIENT_SECRET_FILE`
  - `CONTROL_TENANT_ADMIN_KEY_FILE`
  - `CONTROL_K8S_BASELINER_ADMIN_KEY_FILE`
  - `CONTROL_K8S_REGISTRY_USERNAME_FILE`
  - `CONTROL_K8S_REGISTRY_PASSWORD_FILE`
  - `CONTROL_K8S_REGISTRY_EMAIL_FILE`
  - `CONTROL_DNS_CLOUDFLARE_API_TOKEN_FILE`

OIDC compose note:

- When `CONTROL_OIDC_ENABLED=true` in the repo docker-compose stack, Keycloak must be running under the `oidc` profile.
- Bring it up with:
  - `docker compose --profile oidc up -d keycloak`
- `./deploy_baseliner.sh --mode control-plane` now includes the `oidc` profile automatically when `CONTROL_OIDC_ENABLED=true`.
- If Keycloak is down, control-plane login will fail with `oidc discovery failed`.

Deploy env note:

- `deploy_baseliner.sh` resolves `.env` into the shell before compose actions so derived values such as `https://${BASELINER_DOMAIN}/...` are available during pull/build/up.

Feed mount note:

- The nginx/certbot compose stack should mount the public feed from `BASELINER_FEED_DATA_ROOT`.
- Set it to the canonical host path:
  - `BASELINER_FEED_DATA_ROOT=/opt/baseliner/feed-data`
- Do not rely on relative `./feed-data` paths when launching from alternate worktrees; that can make `feed.baseliner.online` serve stale or incomplete artifacts from the wrong directory.
- `feed.baseliner.online/feed/...` is now served from GCS through nginx, while `/agent/...` still reads from the local host path.

Feed publish note:

- Control-plane feed publishing requires:
  - `CONTROL_FEED_BASE_URL`
  - `CONTROL_FEED_LOCAL_EXPORT_DIR`
  - `CONTROL_FEED_PRIVATE_KEY_FILE`
  - `CONTROL_FEED_GCS_BUCKET`
  - `CONTROL_FEED_GCS_PROJECT`
  - `CONTROL_FEED_GCS_IMPERSONATE_SERVICE_ACCOUNT`
- On this host, the supported publish identity is ADC plus service-account impersonation for `baseliner-feed-105@baseliner-489523.iam.gserviceaccount.com`.
- The public GCS bucket origin must remain readable for published `/feed/v1/...` objects because nginx proxies that path directly to `storage.googleapis.com`.

Operator env note:

- `CONTROL_ACTION_MODE` controls whether release/sync flows stop at control-plane state changes or also fan out to tenant APIs.
- `CONTROL_TENANT_ADMIN_KEY` must be present when tenant-admin fanout is expected.
- `CONTROL_INTEGRATIONS_STUB_MODE` must match the intended environment semantics; do not leave it enabled in production-like integration validation unless synthetic behavior is explicitly desired.
- If Cloudflare DNS automation is enabled, `CONTROL_DNS_CLOUDFLARE_API_TOKEN` must be set alongside the configured zone values.

Metrics endpoint:

- `GET /metrics` (Prometheus text format, no auth)

Production surface hardening:

- `/docs` and `/redoc` are disabled by default when `CONTROL_ENVIRONMENT=production`.
- Set `CONTROL_API_DOCS_ENABLED=true` only for explicit troubleshooting windows.
- Control-plane responses emit baseline security headers, including HSTS on HTTPS responses.

## New control endpoints (v0.2)

- Nodes:
  - `GET /nodes`
  - `GET /nodes/{node_id}`
  - `POST /nodes/register`
  - `POST /nodes/{node_id}/drain`
  - `POST /nodes/{node_id}/activate`
  - `POST /nodes/{node_id}/decommission`
  - `POST /nodes/{node_id}/heartbeat`
- Provisioning:
  - `POST /instances/provision`
  - `DELETE /instances/{instance_id}`
  - `GET /instances/{instance_id}/placement`
  - `POST /instances/{instance_id}/move`
  - `GET /provisioning/jobs`
  - `GET /provisioning/jobs/{job_id}`
  - `GET /provisioning/jobs/{job_id}/steps`
  - `POST /provisioning/jobs/{job_id}/retry`
- Rollout settings:
  - `GET /settings/rollout`
  - `PUT /settings/rollout`

`POST /instances/provision` uses hostname pattern:

- `https://<slug>.<CONTROL_BASE_DOMAIN>` (tenant UI ingress host)
- `https://api.<slug>.<CONTROL_BASE_DOMAIN>` (tenant API ingress host)

For local bootstrap this defaults to `https://<slug>.baseliner.online`.

Fixture seeding:

- `CONTROL_SEED_FIXTURES=false` (default) keeps new databases empty.
- `CONTROL_SEED_FIXTURES=true` seeds deterministic demo fixtures when DB is empty.

Provisioning dry-run behavior:

- default: simulated success without running `tools/instance-ops/provision.sh`
- set `CONTROL_PROVISION_DRY_RUN_MODE=script` to execute the script in dry-run mode (`--skip-up`)

Provisioning backend:

- `CONTROL_PROVISION_BACKEND=script` (default): runs `tools/instance-ops/provision.sh`.
- `CONTROL_PROVISION_BACKEND=kubernetes`: applies namespace/deployment/service/ingress for each slug.

Kubernetes backend config:

- `CONTROL_K8S_KUBECTL_PATH=kubectl`
- `CONTROL_K8S_KUBECONFIG=/path/to/kubeconfig` (optional)
  - When running under the repo `docker-compose.yml`, the configured path is also the bind-mounted path for the container.
  - The file must be readable by the control-plane container user (`uid/gid 10001`) or point at a readable shadow copy.
- `CONTROL_K8S_API_SERVER=https://<reachable-k8s-api-host>:6443` (optional kubeconfig server override)
- `CONTROL_K8S_DATABASE_URL_TEMPLATE=postgresql+psycopg://.../{slug}` (required)
- `CONTROL_K8S_NAMESPACE_PREFIX=baseliner`
- `CONTROL_K8S_INSTANCE_IMAGE=ghcr.io/dannoetc/baseliner-api:main`
- `CONTROL_K8S_INSTANCE_IMAGE_STABLE=` (optional override for `channel=stable`)
- `CONTROL_K8S_INSTANCE_IMAGE_BETA=` (optional override for `channel=beta`)
- `CONTROL_K8S_IMAGE_PULL_POLICY=IfNotPresent`
- `CONTROL_K8S_UI_IMAGE=ghcr.io/dannoetc/baseliner-ui:main`
- `CONTROL_K8S_UI_IMAGE_STABLE=` (optional override for `channel=stable`)
- `CONTROL_K8S_UI_IMAGE_BETA=` (optional override for `channel=beta`)
- `CONTROL_K8S_UI_IMAGE_PULL_POLICY=IfNotPresent`
- `CONTROL_K8S_INGRESS_CLASS=nginx`
- `CONTROL_K8S_DRY_RUN_MODE=client` (`client` recommended; `server` may fail on namespace-first applies)
- `CONTROL_K8S_API_HOST_PREFIX=api`
- `CONTROL_K8S_ROUTE_ROOT_TO_API=false` (recommended; routes `<slug>.<domain>` to UI)
- `CONTROL_K8S_INSTANCE_CORS_EXTRA_ORIGINS=` (optional comma-separated additions for API CORS)
- Optional instance secret values:
  - `CONTROL_K8S_BASELINER_ADMIN_KEY`
  - `CONTROL_K8S_BASELINER_TOKEN_PEPPER`
  - `CONTROL_K8S_SERVICE_API_KEY_PEPPER`
  - `CONTROL_K8S_BASELINER_SESSION_SECRET`
- Optional registry auth for private images:
  - `CONTROL_K8S_REGISTRY_SERVER` (example: `ghcr.io`)
  - `CONTROL_K8S_REGISTRY_USERNAME`
  - `CONTROL_K8S_REGISTRY_PASSWORD`
  - `CONTROL_K8S_REGISTRY_EMAIL`
  - `CONTROL_K8S_IMAGE_PULL_SECRET_NAME` (default auto: `baseliner-regcred` when registry creds set)

Provisioning rollback hook:

- `CONTROL_PROVISION_ROLLBACK_HOOK=none` (default)
- `CONTROL_PROVISION_ROLLBACK_HOOK=destroy-keep-data` to run `tools/instance-ops/destroy.sh --keep-data --yes` on failed real provisioning runs (non-dry-run).

Move orchestration hook:

- `CONTROL_MOVE_HOOK=none` (default)
- `CONTROL_MOVE_HOOK=drain-source` to mark source node as `draining` after successful cross-node moves.

Placement and node-health controls:

- `CONTROL_PLACEMENT_POLICY=binpack|spread` (default: `binpack`)
- `CONTROL_PLACEMENT_HEADROOM_SLOTS=0` keeps N free instance slots per node.
- `CONTROL_NODE_STALE_HEARTBEAT_SECONDS=300` marks `active`/`draining` nodes `offline` when heartbeat is stale.

Kubernetes tenant topology:

- `RUN_EMBEDDED_WORKERS=false` means the control-plane provisions dedicated worker deployments for:
  - `integration-worker`
  - `compliance-worker`
  - `remediation-worker`
- Those deployments run `python -m baseliner_server.worker_runner --workers <role>` against the tenant API image.
- Existing tenants need one refresh/provisioning rollout to pick up newly added worker deployments.

`POST /nodes/{node_id}/heartbeat` can include capacity snapshot fields:

- `cpuAllocatableMillicores`, `cpuUsedMillicores`
- `memoryAllocatableMb`, `memoryUsedMb`
- `diskAllocatableGb`, `diskUsedGb`
- `instanceCount`

Node list/detail responses expose:

- `latestCapacity` on each node summary
- `capacitySnapshots` (latest 20) on node detail

## UI integration

For a local UI preview with sample data, run `npm run dev` in `control-ui`.
To connect to a live Control Plane configured for Keycloak, use:

```bash
VITE_CONTROL_API_ENABLED=true \
VITE_CONTROL_API_BASE_URL=http://localhost:8100 \
npm run dev
```

Set the Control Plane's CORS origin and Keycloak callback to match your development
URLs. The browser signs in with Keycloak and uses the Control Plane session
cookie. Keep `CONTROL_ADMIN_KEY` on trusted servers or in CLI environments.
