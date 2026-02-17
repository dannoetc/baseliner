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

## Auth

All non-health endpoints require:

```text
X-Control-Admin-Key: <CONTROL_ADMIN_KEY>
```

Default key in dev is `change-me-control`.

## New control endpoints (v0.1)

- Nodes:
  - `GET /nodes`
  - `GET /nodes/{node_id}`
  - `POST /nodes/register`
  - `POST /nodes/{node_id}/drain`
  - `POST /nodes/{node_id}/activate`
  - `POST /nodes/{node_id}/decommission`
- Provisioning:
  - `POST /instances/provision`
  - `GET /instances/{instance_id}/placement`
  - `POST /instances/{instance_id}/move`
  - `GET /provisioning/jobs`
  - `GET /provisioning/jobs/{job_id}`
  - `GET /provisioning/jobs/{job_id}/steps`
  - `POST /provisioning/jobs/{job_id}/retry`

`POST /instances/provision` uses hostname pattern:

- `https://<slug>.<CONTROL_BASE_DOMAIN>`

For local bootstrap this defaults to `https://<slug>.baseliner.online`.

Provisioning dry-run behavior:

- default: simulated success without running `tools/instance-ops/provision.sh`
- set `CONTROL_PROVISION_DRY_RUN_MODE=script` to execute the script in dry-run mode (`--skip-up`)

Provisioning rollback hook:

- `CONTROL_PROVISION_ROLLBACK_HOOK=none` (default)
- `CONTROL_PROVISION_ROLLBACK_HOOK=destroy-keep-data` to run `tools/instance-ops/destroy.sh --keep-data --yes` on failed real provisioning runs (non-dry-run).

Move orchestration hook:

- `CONTROL_MOVE_HOOK=none` (default)
- `CONTROL_MOVE_HOOK=drain-source` to mark source node as `draining` after successful cross-node moves.

## UI integration

Run `control-ui` with:

```bash
VITE_CONTROL_API_ENABLED=true \
VITE_CONTROL_API_BASE_URL=http://localhost:8100 \
VITE_CONTROL_API_KEY=change-me-control \
npm run dev
```
