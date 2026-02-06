# Customer Instance Ops

Baseliner runs **one customer per instance**. The scripts under `tools/instance-ops/` automate
provisioning, upgrades, backups, and restores for dedicated customer deployments.

## Prerequisites

- Docker + docker compose v2
- `openssl`
- `curl`
- Linux host with access to the repo checkout

## Provision a customer instance

```bash
tools/instance-ops/provision.sh --slug acme --base-url https://api.acme.example.com
```

What this does:

- Creates `instances/<slug>/` with a `.env` file containing strong secrets.
- Generates `instances/<slug>/docker-compose.instance.yml` with unique container names + volumes.
- Runs `docker compose up -d` using `docker-compose.yml` + `docker-compose.deploy.yml` (no ports by default).
- Runs Alembic migrations.
- Verifies `/readyz` and `/healthz` from inside the API container.

### Enable external ingress / published ports

Deploy mode intentionally publishes **no ports**. Use an explicit override when you want host
ports or an edge proxy. Example publish override:

```yaml
# instances/acme/docker-compose.publish.yml
services:
  api:
    ports:
      - "8000:8000"
  ui:
    ports:
      - "8080:8080"
```

Then run:

```bash
docker compose --env-file instances/acme/.env -p baseliner-acme \
  -f docker-compose.yml -f docker-compose.deploy.yml \
  -f instances/acme/docker-compose.instance.yml \
  -f instances/acme/docker-compose.publish.yml up -d
```

## Upgrade an instance

```bash
tools/instance-ops/upgrade.sh --slug acme --image-tag main
```

The upgrade script:

- Pulls new images (or rebuilds locally with `--source`).
- Verifies DB connectivity and current Alembic heads.
- Runs migrations.
- Restarts API + UI containers.
- Rechecks `/readyz` and `/healthz`.

Dry run:

```bash
tools/instance-ops/upgrade.sh --slug acme --dry-run
```

## Backup & restore

```bash
tools/instance-ops/backup.sh --slug acme
```

Backups are written to `instances/<slug>/backups/YYYYmmdd-HHMMSS/` and include:

- `db.sql` (pg_dump, with clean + if-exists)
- `.env.redacted`
- `docker-compose.instance.yml`

Restore:

```bash
tools/instance-ops/restore.sh --slug acme --dump instances/acme/backups/<timestamp>/db.sql
```

## Destroy an instance

```bash
tools/instance-ops/destroy.sh --slug acme
```

Options:

- `--keep-data` to keep volumes
- `--backup` to back up before destroy

## Notes on container hardening

The upstream Postgres/Redis/UI/API images run as root by default; hardening them requires custom
images or additional entrypoint work. If your security posture requires non-root containers,
build hardened images and use `--source` (or a custom image tag) per instance.
