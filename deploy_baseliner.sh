#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="${ROOT_DIR}/.env"
DOCKER_CONFIG="${DOCKER_CONFIG:-${ROOT_DIR}/.docker}"

mkdir -p "${DOCKER_CONFIG}"
IMAGE_TAG="${IMAGE_TAG:-main}"
MODE="${DEPLOY_MODE:-standalone}"

if [[ ! -f "${ENV_FILE}" ]]; then
  echo "[ERROR] Missing required env file at ${ENV_FILE}." >&2
  exit 1
fi

# ===== argument parsing =====
CLEAN_ONLY=0
REBUILD=0
WIPE_VOLUMES=0
STATUS_ONLY=0
LOGS_ONLY=0
LOG_SERVICE=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --mode)
      MODE="${2:-}"
      shift 2
      ;;
    --mode=*)
      MODE="${1#*=}"
      shift
      ;;
    --clean-only) CLEAN_ONLY=1; shift ;;
    --rebuild) REBUILD=1; shift ;;
    --wipe-volumes) WIPE_VOLUMES=1; shift ;;
    --status) STATUS_ONLY=1; shift ;;
    --logs)
      LOGS_ONLY=1
      LOG_SERVICE="${2:-}"
      if [[ -n "${LOG_SERVICE}" && "${LOG_SERVICE}" != --* ]]; then
        shift 2
      else
        shift
      fi
      ;;
    *)
      echo "[ERROR] Unknown argument: $1" >&2
      exit 1
      ;;
  esac
done

if [[ "${MODE}" != "standalone" && "${MODE}" != "control-plane" ]]; then
  echo "[ERROR] Unsupported mode '${MODE}'. Use --mode standalone|control-plane" >&2
  exit 1
fi

COMPOSE_FILES=(-f "${ROOT_DIR}/docker-compose.yml" -f "${ROOT_DIR}/docker-compose.deploy.yml")
if [[ "${MODE}" == "standalone" ]]; then
  COMPOSE_FILES+=(-f "${ROOT_DIR}/docker-compose.nginx-certbot.yml")
else
  COMPOSE_FILES+=(
    -f "${ROOT_DIR}/docker-compose.control-plane.yml"
    -f "${ROOT_DIR}/docker-compose.nginx-certbot.yml"
    -f "${ROOT_DIR}/docker-compose.nginx-certbot.control-plane.yml"
  )
fi

compose() {
  DOCKER_CONFIG="${DOCKER_CONFIG}" docker compose --env-file "${ENV_FILE}" "${COMPOSE_FILES[@]}" "$@"
}

# ===== small helpers =====
default_log_service() {
  if [[ "${MODE}" == "control-plane" ]]; then
    echo "control-plane"
  else
    echo "api"
  fi
}

if [[ "${STATUS_ONLY}" -eq 1 ]]; then
  compose ps
  exit 0
fi

if [[ "${LOGS_ONLY}" -eq 1 ]]; then
  SERVICE="${LOG_SERVICE:-$(default_log_service)}"
  compose logs --tail 200 -f "${SERVICE}"
  exit 0
fi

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

if [[ "${CLEAN_ONLY}" -eq 1 && "${REBUILD}" -eq 0 ]]; then
  clean_images
  exit 0
fi

if [[ "${REBUILD}" -eq 1 ]]; then
  rebuild_images
fi

pull_images_for_mode() {
  echo "[INFO] Pulling images for mode=${MODE} (IMAGE_TAG=${IMAGE_TAG})."
  if [[ "${MODE}" == "control-plane" ]]; then
    compose pull --ignore-pull-failures db control-plane control-ui certbot nginx
  else
    compose pull --ignore-pull-failures api ui keycloak certbot db nginx
  fi
}

build_images_for_mode() {
  echo "[INFO] Building local images for mode=${MODE}."
  if [[ "${MODE}" == "control-plane" ]]; then
    compose build control-plane control-ui nginx
  else
    compose build api ui nginx
  fi
}

run_migrations() {
  if [[ "${MODE}" == "control-plane" ]]; then
    echo "[INFO] Running control-plane migrations."
    compose exec -T control-plane bash -lc "cd /app/control-plane && alembic -c alembic.ini upgrade head"
  else
    echo "[INFO] Running API migrations."
    compose exec -T api bash -lc "cd /app/server && alembic upgrade head"
  fi
}

wait_for_readiness() {
  echo "[INFO] Waiting for readiness (mode=${MODE}, timeout: 60s)."
  local deadline=$((SECONDS + 60))

  while (( SECONDS < deadline )); do
    if [[ "${MODE}" == "control-plane" ]]; then
      if compose exec -T control-plane python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8100/readyz', timeout=2).read()" >/dev/null 2>&1; then
        echo "[OK] Control-plane is ready."
        return 0
      fi
    else
      if compose exec -T api python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/readyz', timeout=2).read()" >/dev/null 2>&1; then
        echo "[OK] API is ready."
        return 0
      fi
    fi
    sleep 2
  done

  echo "[ERROR] readiness check failed within 60s." >&2
  if [[ "${MODE}" == "control-plane" ]]; then
    echo "[INFO] Recent control-plane logs (last 50 lines):"
    compose logs --tail 50 control-plane || true
  else
    echo "[INFO] Recent api logs (last 50 lines):"
    compose logs --tail 50 api || true
  fi
  return 1
}

print_summary() {
  echo "[SUMMARY] Deployment artifacts"
  echo "  MODE=${MODE}"
  echo "  IMAGE_TAG=${IMAGE_TAG}"
  echo "  GIT_SHA=${GIT_SHA}"

  echo "[SUMMARY] Container status"
  compose ps

  if [[ "${MODE}" == "control-plane" ]]; then
    echo "[SUMMARY] Control-plane /readyz"
    if READYZ_OUTPUT=$(compose exec -T control-plane python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8100/readyz', timeout=2).read().decode())" 2>/dev/null); then
      echo "  readyz: OK"
      echo "  payload: ${READYZ_OUTPUT}"
    else
      echo "  readyz: FAILED"
    fi
  else
    echo "[SUMMARY] API /readyz"
    if READYZ_OUTPUT=$(compose exec -T api python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/readyz', timeout=2).read().decode())" 2>/dev/null); then
      echo "  readyz: OK"
      echo "  payload: ${READYZ_OUTPUT}"
    else
      echo "  readyz: FAILED"
    fi
  fi
}

if [[ "${REBUILD}" -eq 0 ]]; then
  echo "[STEP] Pulling images."
  pull_images_for_mode
  echo "[STEP] Building mode images."
  build_images_for_mode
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
