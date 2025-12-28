#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="${ROOT_DIR}/.env"
DOCKER_CONFIG="${DOCKER_CONFIG:-${ROOT_DIR}/.docker}"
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
  compose exec api bash -lc "cd /app/server && alembic upgrade head"
}

echo "[STEP] Pulling images."
pull_core_images
pull_nginx_image

echo "[STEP] Starting services."
compose up -d --remove-orphans

run_migrations

GIT_SHA="$(git -C "${ROOT_DIR}" rev-parse HEAD)"
printf "IMAGE_TAG=%s\nGIT_SHA=%s\n" "${IMAGE_TAG}" "${GIT_SHA}" > "${ROOT_DIR}/.deployed_tag"
echo "[OK] Deploy complete. Tag info recorded in ${ROOT_DIR}/.deployed_tag"
