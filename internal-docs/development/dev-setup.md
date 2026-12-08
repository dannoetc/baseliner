# Development setup

## Requirements

- Python **3.12** (server + agent tooling)
- Docker + Docker Compose (recommended for API + Postgres + UI)
- Node.js **22.12.0** (UI and control-ui development)

## Quick start (Docker, recommended)

From repo root:

```bash
docker compose up --build
```

This starts:

- API: `http://localhost:8000`
- UI: `http://localhost:8080`
- Postgres: `localhost:5432`

Windows convenience wrapper:

```powershell
.\tools\dev-scripts\Dev-Up.ps1
```

## Local server (without Docker API)

1. Start Postgres only:

   ```bash
   docker compose up -d db
   ```

2. Create a virtual environment + install dependencies:

   ```bash
   cd server
   python -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

3. Copy config:

   ```bash
   cp .env.example .env
   ```

4. Apply migrations + run the API:

   ```bash
   alembic upgrade head
   uvicorn baseliner_server.main:app --reload
   ```

## UI development (Vite)

```bash
cd ui
npm install
UI_API_BASE_URL=http://localhost:8000 npm run dev
```

Vite serves the UI at `http://localhost:5173`.

## Control UI development (Vite)

```bash
cd control-ui
npm install
npm run dev
```

This previews the control UI with sample data. To connect it to a live API and sign
in with Keycloak, follow the [Control Plane UI setup](../../control-plane/README.md#ui-integration).

## Agent development (Windows)

```powershell
cd agent
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# Enroll once
python -m baseliner_agent enroll --server http://localhost:8000 --enroll-token <TOKEN> --device-key MY-DEVICE

# Apply policy once
python -m baseliner_agent run-once --server http://localhost:8000
```

## Seed data (dev)

```bash
python server/scripts/seed_dev.py seed --create-token --policy-file policies/baseliner-windows-core.json
```

PowerShell wrapper:

```powershell
.\tools\dev-scripts\Seed-Dev.ps1
```
