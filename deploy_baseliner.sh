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

# ===== small helpers / existing behavior for status/logs =====
if [[ ${1-} == "--status" ]]; then
  compose ps
  exit 0
fi

if [[ ${1-} == "--logs" ]]; then
  SERVICE="${2:-api}"
  compose logs --tail 200 -f "${SERVICE}"
  exit 0
fi

# ===== new: argument parsing for clean / rebuild =====
CLEAN_ONLY=0
REBUILD=0
WIPE_VOLUMES=0

# Support combined flags, e.g. ./deploy_baseliner.sh --rebuild --wipe-volumes
while [[ $# -gt 0 ]]; do
  case "$1" in
    --clean-only) CLEAN_ONLY=1; shift ;;
    --rebuild)    REBUILD=1; shift ;;
    --wipe-volumes) WIPE_VOLUMES=1; shift ;;
    --status|--logs)
      # handled above; break so we don't consume them
      break
      ;;
    *) 
      # unknown/positional; break so main flow can proceed
      break
      ;;
  esac
done

# ===== new functions for cleaning / rebuilding =====
clean_images() {
  echo "[INFO] Stopping and removing compose-managed containers and images."
  if [[ "${WIPE_VOLUMES}" -eq 1 ]]; then
    echo "[WARN] --wipe-volumes specified: volumes WILL be removed (this may delete DB/data)."
    compose down --rmi all --volumes --remove-orphans || true
  else
    compose down --rmi all --remove-orphans || true
  fi

  echo "[INFO] Pruning builder cache (may free many GBs)."
  docker builder prune --all --force || true

  echo "[INFO] Pruning dangling images."
  docker image prune -f || true

  echo "[OK] Clean step complete."
}

rebuild_images() {
  echo "[INFO] Performing clean rebuild (remove images + build --no-cache)."
  clean_images

  echo "[INFO] Building images (no cache) for api, ui, and nginx."
  # build explicitly the app images; keep the same compose set so overrides apply
  compose build --no-cache api ui nginx
  echo "[OK] Build complete."
}

# If user just wanted to clean, do it and exit
if [[ "${CLEAN_ONLY}" -eq 1 && "${REBUILD}" -eq 0 ]]; then
  clean_images
  exit 0
fi

# If rebuild requested, perform it (and then proceed to start/migrate/readiness below)
if [[ "${REBUILD}" -eq 1 ]]; then
  rebuild_images
fi

# ===== existing script flow (pull/start/migrate/readiness) =====
pull_core_images() {
  echo "[INFO] Pulling application images (IMAGE_TAG=${IMAGE_TAG})."
  compose pull api ui keycloak certbot db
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
    if compose exec -T api python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/readyz', timeout=2).read()" >/dev/null 2>&1; then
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

print_summary() {
  echo "[SUMMARY] Deployment artifacts"
  echo "  IMAGE_TAG=${IMAGE_TAG}"
  echo "  GIT_SHA=${GIT_SHA}"

  echo "[SUMMARY] Container status"
  compose ps

  echo "[SUMMARY] API /readyz"
  if READYZ_OUTPUT=$(compose exec -T api python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/readyz', timeout=2).read().decode())" 2>/dev/null); then
    echo "  readyz: OK"
    echo "  payload: ${READYZ_OUTPUT}"
  else
    echo "  readyz: FAILED"
  fi
}

# If we did a rebuild earlier we already built; otherwise pull as before
if [[ "${REBUILD}" -eq 0 ]]; then
  echo "[STEP] Pulling images."
  pull_core_images
  pull_nginx_image
else
  echo "[STEP] Using images built by --rebuild."
fi

echo "[STEP] Starting services."
compose up -d --remove-orphans

run_migrations
wait_for_readiness

GIT_SHA="$(git -C "${ROOT_DIR}" rev-parse HEAD)"
printf "IMAGE_TAG=%s\nGIT_SHA=%s\n" "${IMAGE_TAG}" "${GIT_SHA}" > "${ROOT_DIR}/.deployed_tag"
echo "[OK] Deploy complete. Tag info recorded in ${ROOT_DIR}/.deployed_tag"

print_summary
