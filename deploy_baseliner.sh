#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="${ROOT_DIR}/.env"
DOCKER_CONFIG="${DOCKER_CONFIG:-${ROOT_DIR}/.docker}"

mkdir -p "${DOCKER_CONFIG}"
IMAGE_TAG="${IMAGE_TAG:-main}"

if [[ ! -f "${ENV_FILE}" ]]; then
  echo "[ERROR] Missing required env file at ${ENV_FILE}." >&2
  exit 1
fi

COMPOSE_FILES=(
  -f "${ROOT_DIR}/docker-compose.yml"
  -f "${ROOT_DIR}/docker-compose.deploy.yml"
  -f "${ROOT_DIR}/docker-compose.nginx-certbot.yml"
)

compose() {
  DOCKER_CONFIG="${DOCKER_CONFIG}" docker compose --env-file "${ENV_FILE}" "${COMPOSE_FILES[@]}" "$@"
}

if [[ ${1-} == "--status" ]]; then
  compose ps
  exit 0
fi

if [[ ${1-} == "--logs" ]]; then
  SERVICE="${2:-api}"
  compose logs --tail 200 -f "${SERVICE}"
  exit 0
fi

pull_core_images() {
  echo "[INFO] Pulling application images (IMAGE_TAG=${IMAGE_TAG})."
  compose pull api ui certbot db
}

pull_nginx_image() {
  if ! compose pull nginx; then
    echo "[WARN] Failed to pull baseliner-nginx image; building locally instead."
    compose build nginx
  fi
}

run_migrations() {
  echo "[INFO] Running database migrations."
  compose exec -T api bash -lc "cd /app/server && alembic upgrade head"
}

wait_for_readiness() {
  echo "[INFO] Waiting for API readiness (timeout: 60s)."
  local deadline=$((SECONDS + 60))

  while (( SECONDS < deadline )); do
    if compose exec -T api bash -lc "python -c \"import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/readyz', timeout=2).read()\"" >/dev/null 2>&1; then
      echo "[OK] API is ready."
      return 0
    fi
    sleep 2
  done

  echo "[ERROR] API failed readiness check within 60s." >&2
  echo "[INFO] Recent api logs (last 50 lines):"
  compose logs --tail 50 api || true
  return 1
}

wait_for_readiness() {
  echo "[INFO] Waiting for API readiness (timeout: 60s)."
  local deadline=$((SECONDS + 60))

  while (( SECONDS < deadline )); do
    if compose exec api bash -lc "curl -fsS http://127.0.0.1:8000/readyz" >/dev/null 2>&1; then
      echo "[OK] API is ready."
      return 0
    fi
    sleep 2
  done

  echo "[ERROR] API failed readiness check within 60s." >&2
  echo "[INFO] Recent api logs (last 50 lines):"
  compose logs --tail 50 api || true
  return 1
}

wait_for_readiness() {
  echo "[INFO] Waiting for API readiness (timeout: 60s)."
  local deadline=$((SECONDS + 60))

  while (( SECONDS < deadline )); do
    if compose exec api bash -lc "curl -fsS http://127.0.0.1:8000/readyz" >/dev/null 2>&1; then
      echo "[OK] API is ready."
      return 0
    fi
    sleep 2
  done

  echo "[ERROR] API failed readiness check within 60s." >&2
  echo "[INFO] Recent api logs (last 50 lines):"
  compose logs --tail 50 api || true
  return 1
}

echo "[STEP] Pulling images."
pull_core_images
pull_nginx_image

echo "[STEP] Starting services."
compose up -d --remove-orphans

run_migrations
wait_for_readiness

GIT_SHA="$(git -C "${ROOT_DIR}" rev-parse HEAD)"
printf "IMAGE_TAG=%s\nGIT_SHA=%s\n" "${IMAGE_TAG}" "${GIT_SHA}" > "${ROOT_DIR}/.deployed_tag"
echo "[OK] Deploy complete. Tag info recorded in ${ROOT_DIR}/.deployed_tag"
