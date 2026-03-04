# Baseliner Deployment

## Prerequisites
- Populate `.env` in the repo root with deployment values:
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
