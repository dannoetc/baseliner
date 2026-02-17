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

## Auth

All non-health endpoints require:

```text
X-Control-Admin-Key: <CONTROL_ADMIN_KEY>
```

Default key in dev is `change-me-control`.

## UI integration

Run `control-ui` with:

```bash
VITE_CONTROL_API_ENABLED=true \
VITE_CONTROL_API_BASE_URL=http://localhost:8100 \
VITE_CONTROL_API_KEY=change-me-control \
npm run dev
```
