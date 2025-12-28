# Baseliner Deployment

## Prerequisites
- Populate `.env` in the repo root with deployment values:
  - `BASELINER_UI_DOMAIN`
  - `BASELINER_DOMAIN`
  - `CERTBOT_EMAIL`
  - Secrets (e.g., `BASELINER_ADMIN_KEY`, `BASELINER_TOKEN_PEPPER`, database credentials)
- Docker access on the target host (docker compose v2).

## Deploying
- Deploy main branch images:
  ```bash
  IMAGE_TAG=main ./deploy_baseliner.sh
  ```
- Deploy a pinned image tag (e.g., a git SHA build):
  ```bash
  IMAGE_TAG=sha-xxxxxxx ./deploy_baseliner.sh
  ```
- Roll back to a prior pinned tag:
  ```bash
  IMAGE_TAG=sha-previous ./deploy_baseliner.sh
  ```

## Checking status and logs
- Service status:
  ```bash
  ./deploy_baseliner.sh --status
  ```
- Tail logs (default service is `api`):
  ```bash
  ./deploy_baseliner.sh --logs [service]
  ```

The deploy script runs database migrations and then polls `http://127.0.0.1:8000/readyz` for up to 60 seconds, failing the deploy (and printing the last 50 lines of API logs) if readiness is not achieved.
