# Baseliner Deployment

## Prerequisites
- Populate `.env` in the repo root with deployment values:
  - `BASELINER_HOST_ROLE` (`worker`, `control-plane`, or `app-runtime`)
  - `BASELINER_BYPASS_ROLE_GUARD=false` (keep disabled by default)
  - `BASELINER_UI_DOMAIN`
  - `BASELINER_DOMAIN`
  - `CERTBOT_EMAIL`
  - Optional Cloudflare DNS-01 mode:
    - `CERTBOT_DNS_PROVIDER=cloudflare`
    - `CERTBOT_WILDCARD_ENABLED=true`
    - `CERTBOT_DNS_PROPAGATION_SECONDS=60`
    - `CLOUDFLARE_API_TOKEN=<token with Zone:DNS Edit for baseliner.online>`
  - Secrets (e.g., `BASELINER_ADMIN_KEY`, `BASELINER_TOKEN_PEPPER`, database credentials)
  - Rate limiting (e.g., `RATE_LIMIT_BACKEND=redis`, `RATE_LIMIT_REDIS_URL=redis://redis:6379/0`)
- Docker access on the target host (docker compose v2).
- For multi-host operation, prefer role-specific overlays:
  - `deploy/role-env/control-plane.env.example`
  - `deploy/role-env/worker.env.example`

## Host role guard

`deploy_baseliner.sh` enforces host-role guardrails:

- `worker`: blocks deploy actions (prevents accidental standalone/control-plane runtime on worker nodes)
- `control-plane`: blocks `--mode standalone`
- `app-runtime`: blocks `--mode control-plane`

Read-only operations (`--status`, `--logs`) are still allowed on any role.

Emergency bypass (use intentionally, one-off):

```bash
BASELINER_BYPASS_ROLE_GUARD=true ./deploy_baseliner.sh --allow-role-bypass --mode standalone --status
```

## Deploying
- Deploy standalone mode (legacy shared API + UI):
  ```bash
  IMAGE_TAG=main ./deploy_baseliner.sh --mode standalone
  ```
- Deploy control-plane mode (control-plane + control-ui; no shared API):
  ```bash
  IMAGE_TAG=main ./deploy_baseliner.sh --mode control-plane
  ```
- Deploy a pinned image tag (e.g., a git SHA build):
  ```bash
  IMAGE_TAG=sha-xxxxxxx ./deploy_baseliner.sh --mode standalone
  ```
- Roll back to a prior pinned tag:
  ```bash
  IMAGE_TAG=sha-previous ./deploy_baseliner.sh --mode standalone
  ```

## Checking status and logs
- Service status:
  ```bash
  ./deploy_baseliner.sh --mode standalone --status
  ```
- Tail logs:
  ```bash
  ./deploy_baseliner.sh --mode control-plane --logs [service]
  ```

Readiness behavior by mode:

- `standalone`: runs API migrations and checks `http://127.0.0.1:8000/readyz`
- `control-plane`: runs control-plane migrations and checks `http://127.0.0.1:8100/readyz`

## Boot auto-start (no manual stack start after reboot)

Baseliner long-running services are configured with `restart: unless-stopped` so Docker restarts
them automatically when the host boots.

After pulling config changes, recreate the stack once so restart policies are applied:

```bash
# standalone mode
./deploy_baseliner.sh --mode standalone

# control-plane mode
./deploy_baseliner.sh --mode control-plane
```

Validate restart policy on running containers:

```bash
docker inspect --format '{{.Name}} restart={{.HostConfig.RestartPolicy.Name}}' \
  baseliner-db baseliner-redis baseliner-control-plane baseliner-control-ui-1
```

Expected: `restart=unless-stopped`.

## Multi-node operations

- Use host locks for multi-agent safety:

  ```bash
  scripts/ops/with-host-lock.sh worker-secondary -- ./deploy_baseliner.sh --status
  ```

- For cross-server Codex coordination, use the persistent coordination ledger:
  - `ops/coordination/hosts.yaml` (host ownership + allowed mutation classes)
  - `ops/coordination/locks/` (active hard locks)
  - `ops/coordination/runs/` (handoff journals)

- Acquire/release hard host locks for any mutating task:

  ```bash
  scripts/ops/agent-lock.sh acquire \
    --host worker-secondary \
    --agent codex-worker \
    --task "static site deploy"

  scripts/ops/agent-lock.sh heartbeat --host worker-secondary --agent codex-worker
  scripts/ops/agent-lock.sh release --host worker-secondary --agent codex-worker
  ```

- Force release only for stale sessions (requires reason):

  ```bash
  scripts/ops/agent-lock.sh force-release \
    --host worker-secondary \
    --by codex-primary \
    --reason "stale lock after terminated session"
  ```

- Validate expected node role and baseline state:

  ```bash
  scripts/ops/preflight-node.sh --expect-role worker
  ```

- `preflight-node.sh` now enforces role-based env validation by default.
  - Worker role checks include:
    - `CONTROL_NODE_AGENT_CONTROL_URL` URL format
    - `CONTROL_NODE_KUBECONFIG` path existence
  - Control-plane role checks include:
    - `CONTROL_K8S_KUBECONFIG` path existence
    - control-plane provisioning secret keys present

- Optional env validation bypass (diagnostics only):

  ```bash
  scripts/ops/preflight-node.sh --expect-role worker --skip-env-validation
  ```

## Monitoring memory tuning (control-plane host only)

Versioned tuning values live under `ops/k8s/monitoring/`.

Apply:

```bash
scripts/ops/apply-monitoring-tuning.sh
```

This requires `helm`, `kubectl`, and cluster-admin-equivalent permissions.

## Backups

This repo ships small operator helpers for Postgres:

- `deploy/backup_postgres.sh` — writes a timestamped SQL dump to `./backups/`
- `deploy/restore_postgres.sh <dump.sql>` — restores a dump into the running `db` container
- `deploy/drill_restore.sh <dump.sql>` — restores into a temporary Postgres and runs an Alembic sanity check using the API image

Examples:

```bash
./deploy/backup_postgres.sh

./deploy/restore_postgres.sh backups/baseliner-20240101-1200.sql

./deploy/drill_restore.sh backups/baseliner-20240101-1200.sql
```

Backup scope note:

- The dump includes both server tables and control-plane tables (`cp_*`) when both apps share the
  same Postgres database (default compose setup).
- During restore, stop both writers before loading a dump:
  `docker compose stop api control-plane`.
## Verification steps
- Confirm deployment config does not publish internal ports in deploy mode:
  ```bash
  docker compose --env-file .env \
    -f docker-compose.yml -f docker-compose.deploy.yml -f docker-compose.nginx-certbot.yml config | rg "^(\s*)ports:" -C1
  ```
- Verify the nginx config contains proxy headers, timeouts, body size limits, and (if enabled) HSTS:
  ```bash
  ./deploy_baseliner.sh --logs nginx | tail -n 20  # ensure nginx is running
  docker compose --env-file .env \
    -f docker-compose.yml -f docker-compose.deploy.yml -f docker-compose.nginx-certbot.yml exec nginx nginx -T | rg "client_max_body_size|proxy_connect_timeout|X-Forwarded|Strict-Transport-Security"
  ```
- Check certbot renewal loop is stable:
  ```bash
  docker compose --env-file .env \
    -f docker-compose.yml -f docker-compose.deploy.yml -f docker-compose.nginx-certbot.yml logs certbot | tail -n 20
  ```
- Use the deploy summary to confirm image tag, git SHA, container status, and API readiness:
  ```bash
  IMAGE_TAG=main ./deploy_baseliner.sh
  ```
