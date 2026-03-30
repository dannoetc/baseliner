#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="${ROOT_DIR}/.env"
DOCKER_CONFIG="${DOCKER_CONFIG:-${ROOT_DIR}/.docker}"
ROLE_CONFIG_FILE="${BASELINER_HOST_ROLE_FILE:-/etc/default/baseliner-host-role}"
ROLE_GUARD_BYPASS="${BASELINER_BYPASS_ROLE_GUARD:-false}"

mkdir -p "${DOCKER_CONFIG}"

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
ALLOW_ROLE_BYPASS=0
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
    --allow-role-bypass) ALLOW_ROLE_BYPASS=1; shift ;;
    *)
      echo "[ERROR] Unknown argument: $1" >&2
      exit 1
      ;;
  esac
done

is_true() {
  local value="${1:-}"
  case "${value,,}" in
    1|true|yes|on) return 0 ;;
    *) return 1 ;;
  esac
}

env_file_keys() {
  awk -F= '
    /^[[:space:]]*#/ { next }
    /^[[:space:]]*$/ { next }
    {
      key = $1
      sub(/^[[:space:]]*export[[:space:]]+/, "", key)
      gsub(/^[[:space:]]+|[[:space:]]+$/, "", key)
      if (key != "") print key
    }
  ' "${ENV_FILE}"
}

load_env_defaults() {
  local keys=()
  local entry key value

  mapfile -t keys < <(env_file_keys)
  if [[ "${#keys[@]}" -eq 0 ]]; then
    return 0
  fi

  while IFS= read -r -d '' entry; do
    key="${entry%%=*}"
    value="${entry#*=}"
    if [[ -z "${!key+x}" ]]; then
      export "${key}=${value}"
    fi
  done < <(
    ENV_FILE="${ENV_FILE}" bash -lc '
      set -a
      # shellcheck disable=SC1090
      source "${ENV_FILE}"
      set +a
      for key in "$@"; do
        printf "%s=%s\0" "${key}" "${!key-}"
      done
    ' bash "${keys[@]}"
  )
}

read_host_role() {
  local role="${BASELINER_HOST_ROLE:-}"
  if [[ -z "${role}" && -f "${ROLE_CONFIG_FILE}" ]]; then
    role="$(awk -F= '/^BASELINER_HOST_ROLE=/{print $2}' "${ROLE_CONFIG_FILE}" | tail -n 1)"
  fi
  role="$(printf '%s' "${role}" | tr '[:upper:]' '[:lower:]' | tr -d '"' | xargs)"
  if [[ -z "${role}" ]]; then
    role="unknown"
  fi
  printf '%s\n' "${role}"
}

load_env_defaults

IMAGE_TAG="${IMAGE_TAG:-main}"
MODE="${MODE:-${DEPLOY_MODE:-}}"

HOST_ROLE="$(read_host_role)"
if [[ -z "${MODE}" ]]; then
  if [[ "${HOST_ROLE}" == "control-plane" ]]; then
    MODE="control-plane"
  else
    MODE="standalone"
  fi
fi

if [[ "${MODE}" != "standalone" && "${MODE}" != "control-plane" ]]; then
  echo "[ERROR] Unsupported mode '${MODE}'. Use --mode standalone|control-plane" >&2
  exit 1
fi

enforce_role_guard() {
  local role="$1"
  local mode="$2"
  local read_only=0
  if [[ "${STATUS_ONLY}" -eq 1 || "${LOGS_ONLY}" -eq 1 ]]; then
    read_only=1
  fi

  if [[ "${ALLOW_ROLE_BYPASS}" -eq 1 ]] || is_true "${ROLE_GUARD_BYPASS}"; then
    echo "[WARN] Role guard bypass enabled. role=${role} mode=${mode}"
    return 0
  fi

  case "${role}" in
    worker)
      if [[ "${read_only}" -eq 0 ]]; then
        echo "[ERROR] Host role is 'worker'; deployment actions are blocked on this node." >&2
        echo "[HINT] Run deployments from the control-plane host." >&2
        echo "[HINT] One-time override: BASELINER_BYPASS_ROLE_GUARD=true ./deploy_baseliner.sh --allow-role-bypass ..." >&2
        exit 1
      fi
      ;;
    control-plane)
      if [[ "${mode}" == "standalone" && "${read_only}" -eq 0 ]]; then
        echo "[ERROR] Host role is 'control-plane'; standalone mode is blocked." >&2
        echo "[HINT] Use --mode control-plane." >&2
        echo "[HINT] Override only if intentional: BASELINER_BYPASS_ROLE_GUARD=true ./deploy_baseliner.sh --allow-role-bypass ..." >&2
        exit 1
      fi
      ;;
    app-runtime|tenant-runtime)
      if [[ "${mode}" == "control-plane" && "${read_only}" -eq 0 ]]; then
        echo "[ERROR] Host role is '${role}'; control-plane mode is blocked." >&2
        echo "[HINT] Use --mode standalone." >&2
        exit 1
      fi
      ;;
    unknown)
      echo "[WARN] BASELINER_HOST_ROLE is not set; no role guard enforced."
      ;;
    *)
      echo "[WARN] Unrecognized BASELINER_HOST_ROLE='${role}'; no role guard enforced."
      ;;
  esac
}

enforce_role_guard "${HOST_ROLE}" "${MODE}"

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

compose_profile_args() {
  local enabled="${CONTROL_OIDC_ENABLED:-$(read_env_file_var CONTROL_OIDC_ENABLED)}"
  if [[ "${MODE}" == "control-plane" ]] && is_true "${enabled}"; then
    printf '%s\n' --profile oidc
  fi
}

compose() {
  local profile_args=()
  mapfile -t profile_args < <(compose_profile_args)
  DOCKER_CONFIG="${DOCKER_CONFIG}" docker compose --env-file "${ENV_FILE}" "${COMPOSE_FILES[@]}" "${profile_args[@]}" "$@"
}

read_env_file_var() {
  local key="$1"
  awk -F= -v key="${key}" '
    /^[[:space:]]*#/ { next }
    /^[[:space:]]*$/ { next }
    {
      k = $1
      gsub(/^[[:space:]]+|[[:space:]]+$/, "", k)
      if (k != key) next
      v = substr($0, index($0, "=") + 1)
      sub(/\r$/, "", v)
      print v
      exit
    }
  ' "${ENV_FILE}"
}

read_secret_token() {
  local name="$1"
  local raw file_var file_path contents
  raw="${!name-}"
  file_var="${name}_FILE"
  file_path="${!file_var-}"
  if [[ -n "${raw}" && -n "${file_path}" ]]; then
    echo "[ERROR] Set either ${name} or ${name}_FILE, not both." >&2
    exit 1
  fi
  if [[ -n "${raw}" ]]; then
    printf '%s' "${raw}"
    return
  fi
  if [[ -n "${file_path}" ]]; then
    if [[ -r "${file_path}" ]]; then
      contents="$(cat "${file_path}")"
    elif sudo -n test -f "${file_path}" >/dev/null 2>&1; then
      if ! contents="$(sudo -n cat "${file_path}" 2>/dev/null)"; then
        echo "[ERROR] ${name}_FILE path exists but is not readable via current user or sudo: ${file_path}" >&2
        exit 1
      fi
    elif [[ ! -f "${file_path}" ]]; then
      echo "[ERROR] Missing ${name}_FILE path: ${file_path}" >&2
      exit 1
    else
      echo "[ERROR] ${name}_FILE path exists but is not readable by $(id -un): ${file_path}" >&2
      exit 1
    fi
    printf '%s' "${contents}" | tr -d '\r' | sed -e '1s/^[[:space:]]*//' -e '${s/[[:space:]]*$//}'
    return
  fi
  printf ''
}

resolve_bitwarden_env() {
  local enabled map_file bws_bin api_url access_token resolved_count
  enabled="${CONTROL_BITWARDEN_ENABLED:-$(read_env_file_var CONTROL_BITWARDEN_ENABLED)}"
  enabled="${enabled,,}"
  if [[ "${enabled}" != "1" && "${enabled}" != "true" && "${enabled}" != "yes" && "${enabled}" != "on" ]]; then
    return
  fi

  bws_bin="${CONTROL_BITWARDEN_CLI_BIN:-$(read_env_file_var CONTROL_BITWARDEN_CLI_BIN)}"
  bws_bin="${bws_bin:-bws}"
  api_url="${CONTROL_BITWARDEN_API_URL:-$(read_env_file_var CONTROL_BITWARDEN_API_URL)}"
  map_file="${CONTROL_BITWARDEN_MAP_FILE:-$(read_env_file_var CONTROL_BITWARDEN_MAP_FILE)}"
  map_file="${map_file:-${ROOT_DIR}/scripts/secrets/bitwarden-control-plane.map}"

  if ! command -v "${bws_bin}" >/dev/null 2>&1; then
    echo "[ERROR] Bitwarden CLI not found: ${bws_bin}" >&2
    exit 1
  fi
  if ! command -v jq >/dev/null 2>&1; then
    echo "[ERROR] jq is required for Bitwarden secret export." >&2
    exit 1
  fi
  if [[ ! -f "${map_file}" ]]; then
    echo "[ERROR] Bitwarden map file not found: ${map_file}" >&2
    exit 1
  fi

  access_token="$(read_secret_token CONTROL_BITWARDEN_ACCESS_TOKEN)"
  if [[ -z "${access_token}" ]]; then
    access_token="$(read_secret_token BWS_ACCESS_TOKEN)"
  fi
  if [[ -z "${access_token}" ]]; then
    access_token="${CONTROL_BITWARDEN_ACCESS_TOKEN:-$(read_env_file_var CONTROL_BITWARDEN_ACCESS_TOKEN)}"
  fi
  if [[ -z "${access_token}" ]]; then
    access_token="${BWS_ACCESS_TOKEN:-$(read_env_file_var BWS_ACCESS_TOKEN)}"
  fi
  if [[ -z "${access_token}" ]]; then
    local token_file
    token_file="${CONTROL_BITWARDEN_ACCESS_TOKEN_FILE:-$(read_env_file_var CONTROL_BITWARDEN_ACCESS_TOKEN_FILE)}"
    if [[ -n "${token_file}" ]]; then
      CONTROL_BITWARDEN_ACCESS_TOKEN_FILE="${token_file}"
      access_token="$(read_secret_token CONTROL_BITWARDEN_ACCESS_TOKEN)"
    fi
  fi
  if [[ -z "${access_token}" ]]; then
    local bws_token_file
    bws_token_file="${BWS_ACCESS_TOKEN_FILE:-$(read_env_file_var BWS_ACCESS_TOKEN_FILE)}"
    if [[ -n "${bws_token_file}" ]]; then
      BWS_ACCESS_TOKEN_FILE="${bws_token_file}"
      access_token="$(read_secret_token BWS_ACCESS_TOKEN)"
    fi
  fi
  if [[ -z "${access_token}" ]]; then
    echo "[ERROR] Missing Bitwarden access token (CONTROL_BITWARDEN_ACCESS_TOKEN[_FILE] or BWS_ACCESS_TOKEN[_FILE])." >&2
    exit 1
  fi

  echo "[STEP] Resolving secrets from Bitwarden map: ${map_file}"
  resolved_count=0
  while IFS= read -r line || [[ -n "${line}" ]]; do
    line="${line%$'\r'}"
    [[ -z "${line//[[:space:]]/}" ]] && continue
    [[ "${line}" =~ ^[[:space:]]*# ]] && continue
    [[ "${line}" == *=* ]] || continue

    local env_name secret_id payload value
    env_name="${line%%=*}"
    secret_id="${line#*=}"
    env_name="$(printf '%s' "${env_name}" | xargs)"
    secret_id="$(printf '%s' "${secret_id}" | xargs)"
    [[ -z "${env_name}" || -z "${secret_id}" ]] && continue

    if [[ -n "${api_url}" ]]; then
      payload="$(env BWS_API_URL="${api_url}" "${bws_bin}" secret get "${secret_id}" --access-token "${access_token}" --output json 2>/dev/null || true)"
    else
      payload="$("${bws_bin}" secret get "${secret_id}" --access-token "${access_token}" --output json 2>/dev/null || true)"
    fi
    if [[ -z "${payload}" ]]; then
      echo "[ERROR] Failed to fetch Bitwarden secret id ${secret_id} for ${env_name}" >&2
      exit 1
    fi

    value="$(jq -r '.value // .data.value // .secret.value // empty' <<<"${payload}")"
    if [[ -z "${value}" ]]; then
      echo "[ERROR] Bitwarden secret ${secret_id} for ${env_name} returned empty value." >&2
      exit 1
    fi
    export "${env_name}=${value}"
    resolved_count=$((resolved_count + 1))
  done < "${map_file}"

  echo "[OK] Bitwarden secrets resolved (${resolved_count} entries)."
}

# ===== small helpers =====
default_log_service() {
  if [[ "${MODE}" == "control-plane" ]]; then
    echo "control-plane"
  else
    echo "api"
  fi
}

mode_services() {
  if [[ "${MODE}" == "control-plane" ]]; then
    local services=(db control-plane control-ui control-node-agent nginx certbot)
    local enabled="${CONTROL_OIDC_ENABLED:-$(read_env_file_var CONTROL_OIDC_ENABLED)}"
    if is_true "${enabled}"; then
      services+=(keycloak)
    fi
    printf '%s\n' "${services[@]}"
  else
    printf '%s\n' api ui db nginx certbot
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

  echo "[INFO] Building images (no cache) for api, ui, baselinerops-site, baseliner-leads-worker, baseliner-docs-site, and nginx."
  # build explicitly the app images; keep the same compose set so overrides apply
  compose build --no-cache api ui baselinerops-site baseliner-leads-worker baseliner-docs-site nginx
  echo "[OK] Build complete."
}

if [[ "${CLEAN_ONLY}" -eq 1 && "${REBUILD}" -eq 0 ]]; then
  clean_images
  exit 0
fi

if [[ "${REBUILD}" -eq 1 ]]; then
  rebuild_images
fi

resolve_bitwarden_env

pull_images_for_mode() {
  echo "[INFO] Pulling images for mode=${MODE} (IMAGE_TAG=${IMAGE_TAG})."
  local services=()
  mapfile -t services < <(mode_services)
  compose pull --ignore-pull-failures "${services[@]}"
}

build_images_for_mode() {
  echo "[INFO] Building local images for mode=${MODE}."
  if [[ "${MODE}" == "control-plane" ]]; then
    compose build control-plane control-ui nginx
  else
    compose build api ui baselinerops-site baseliner-leads-worker baseliner-docs-site nginx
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
  echo "  HOST_ROLE=${HOST_ROLE}"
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
mapfile -t RUN_SERVICES < <(mode_services)
compose up -d --remove-orphans "${RUN_SERVICES[@]}"

run_migrations
wait_for_readiness

GIT_SHA="$(git -C "${ROOT_DIR}" rev-parse HEAD)"
printf "IMAGE_TAG=%s\nGIT_SHA=%s\n" "${IMAGE_TAG}" "${GIT_SHA}" > "${ROOT_DIR}/.deployed_tag"
echo "[OK] Deploy complete. Tag info recorded in ${ROOT_DIR}/.deployed_tag"

print_summary
