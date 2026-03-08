# Baseliner Monorepo

Baseliner is a Windows-first baseline/compliance platform with:

- tenant API + agent execution pipeline (`server/`, `agent/`, `ui/`)
- control plane for multi-instance operations (`control-plane/`, `control-ui/`)
- deployment tooling for single-tenant customer instances (`scripts/`, `deploy/`, `docs/operations/`)

## Repository layout

- `server/` FastAPI backend + Alembic + policy/compliance/remediation services
- `agent/` Windows agent implementation and packaging
- `ui/` tenant-facing application UI
- `control-plane/` control-plane API (instance lifecycle, fleet ops, rollout orchestration)
- `control-ui/` control-plane UI
- `scripts/` operational scripts (smoke tests, image release, compliance pack generation)
- `scripts/ops/` multi-node operations helpers (host lock, preflight, monitoring tuning apply)
- `ops/` node inventory, SSH templates, and Kubernetes tuning values
- `docs/` architecture, operations, development, reference documentation
- `docs-site/` docs.baselinerops.com static site container build files (MkDocs Material)

## Local development quick start

```bash
docker compose up --build
```

Primary local endpoints:

- API: `http://localhost:8000`
- Tenant UI: `http://localhost:8080`
- Control-plane API: `http://localhost:8100`
- Postgres: `localhost:5432`

For detailed setup, see `docs/development/dev-setup.md`.

For production-like tenant API runtime separation, run the API with `RUN_EMBEDDED_WORKERS=false`
and start dedicated worker roles with:

```bash
cd server
python -m baseliner_server.worker_runner --workers all
```

## Control-plane-first operations

In production, this host should run the control plane and managed tenant instances via k3s.
Do not run ad-hoc local `ui`/`api` processes on the control-plane host unless explicitly debugging.

### Release + sync tenant images

Use the release script to build/tag/import images, update rollout defaults, and trigger environment sync:

```bash
scripts/release_instance_images.sh --environment prod --instance-id <instance-id>
```

See `docs/operations/instance-ops.md` for full flow and verification commands.

## Documentation index

Start at `docs/README.md`.

Docs site build config lives at `mkdocs.yml` (repo root), with content under `docs/`.

Key operational docs:

- `docs/operations/instance-ops.md`
- `docs/operations/runbook.md`
- `docs/operations/control-plane-smoke.md`
- `docs/operations/troubleshooting.md`
