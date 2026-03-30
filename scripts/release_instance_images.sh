#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT_DIR}"

usage() {
  cat <<'EOF'
Usage:
  scripts/release_instance_images.sh [options]

Builds api+ui images, tags immutably, imports into k3s containerd,
updates control-plane rollout defaults, and triggers environment sync.

Options:
  --environment <prod|dev>    Sync target environment (default: prod)
  --instance-id <id>          Limit sync to specific instance (repeatable)
  --reason <text>             Sync reason text
  --tag-suffix <suffix>       Override generated immutable suffix
  --control-url <url>         Control API base URL (default from env/.env)
  --admin-key <key>           Control admin key (default from env/.env)
  --skip-build                Skip docker compose build
  --skip-import               Skip k3s image import
  --skip-sync                 Skip /instances/sync trigger
  --dry-run                   Print planned actions only
  -h, --help                  Show this help

Examples:
  scripts/release_instance_images.sh
  scripts/release_instance_images.sh --instance-id inst-783131dc
  scripts/release_instance_images.sh --environment dev --skip-sync
EOF
}

need_cmd() {
  command -v "$1" >/dev/null 2>&1 || {
    echo "missing required command: $1" >&2
    exit 1
  }
}

env_from_file() {
  local key="$1"
  local file="${2:-.env}"
  if [[ ! -f "${file}" ]]; then
    return 1
  fi
  local line
  line="$(grep -E "^${key}=" "${file}" | tail -n 1 || true)"
  [[ -n "${line}" ]] || return 1
  printf '%s\n' "${line#*=}"
}

json_array_from_lines() {
  if [[ "$#" -eq 0 ]]; then
    printf '[]\n'
    return 0
  fi
  printf '%s\n' "$@" | jq -R . | jq -s .
}

control_api_request() {
  local method="$1"
  local path="$2"
  local payload="$3"
  local label="$4"
  local body_file
  local http_code
  body_file="$(mktemp)"

  if ! http_code="$(
    curl -sS -o "${body_file}" -w "%{http_code}" -X "${method}" \
      -H "X-Control-Admin-Key: ${ADMIN_KEY}" \
      -H "Content-Type: application/json" \
      "${CONTROL_URL}${path}" \
      -d "${payload}"
  )"; then
    cat "${body_file}" >&2 || true
    rm -f "${body_file}"
    return 1
  fi

  if [[ ! "${http_code}" =~ ^2[0-9][0-9]$ ]]; then
    echo "${label} failed (http ${http_code})" >&2
    cat "${body_file}" >&2 || true
    rm -f "${body_file}"
    return 1
  fi

  cat "${body_file}"
  rm -f "${body_file}"
}

k3s_image_present() {
  local image="$1"
  run_k3s ctr images ls -q | grep -Fx "${image}" >/dev/null 2>&1 \
    || run_k3s ctr images ls -q | grep -Fx "docker.io/library/${image}" >/dev/null 2>&1
}

docker_image_id() {
  local image="$1"
  docker image inspect "${image}" --format '{{.Id}}' 2>/dev/null || true
}

run_k3s() {
  local stderr_file status
  stderr_file="$(mktemp)"

  if k3s "$@" 2>"${stderr_file}"; then
    rm -f "${stderr_file}"
    return 0
  fi
  status=$?

  if grep -qi "permission denied" "${stderr_file}" && sudo -n true >/dev/null 2>&1; then
    rm -f "${stderr_file}"
    sudo -n k3s "$@"
    return $?
  fi

  cat "${stderr_file}" >&2 || true
  rm -f "${stderr_file}"
  return "${status}"
}

ENVIRONMENT="prod"
REASON=""
TAG_SUFFIX=""
TAG_SUFFIX_PROVIDED=false
CONTROL_URL="${CONTROL_BASE_URL:-}"
ADMIN_KEY="${CONTROL_ADMIN_KEY:-}"
SKIP_BUILD=false
SKIP_IMPORT=false
SKIP_SYNC=false
DRY_RUN=false
INSTANCE_IDS=()

while [[ $# -gt 0 ]]; do
  case "$1" in
    --environment)
      ENVIRONMENT="${2:-}"
      shift 2
      ;;
    --instance-id)
      INSTANCE_IDS+=("${2:-}")
      shift 2
      ;;
    --reason)
      REASON="${2:-}"
      shift 2
      ;;
    --tag-suffix)
      TAG_SUFFIX="${2:-}"
      TAG_SUFFIX_PROVIDED=true
      shift 2
      ;;
    --control-url)
      CONTROL_URL="${2:-}"
      shift 2
      ;;
    --admin-key)
      ADMIN_KEY="${2:-}"
      shift 2
      ;;
    --skip-build)
      SKIP_BUILD=true
      shift
      ;;
    --skip-import)
      SKIP_IMPORT=true
      shift
      ;;
    --skip-sync)
      SKIP_SYNC=true
      shift
      ;;
    --dry-run)
      DRY_RUN=true
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "unknown option: $1" >&2
      usage
      exit 1
      ;;
  esac
done

if [[ "${ENVIRONMENT}" != "prod" && "${ENVIRONMENT}" != "dev" ]]; then
  echo "--environment must be prod or dev" >&2
  exit 1
fi

need_cmd docker
need_cmd jq
need_cmd curl
if [[ "${SKIP_IMPORT}" == "false" ]]; then
  need_cmd k3s
fi

if [[ -z "${CONTROL_URL}" ]]; then
  CONTROL_URL="$(env_from_file VITE_CONTROL_API_BASE_URL .env || true)"
fi
if [[ -z "${CONTROL_URL}" ]]; then
  CONTROL_URL="https://baseliner.online/api"
fi

if [[ -z "${ADMIN_KEY}" ]]; then
  ADMIN_KEY="$(env_from_file CONTROL_ADMIN_KEY .env || true)"
fi
if [[ -z "${ADMIN_KEY}" ]]; then
  echo "missing CONTROL_ADMIN_KEY (pass --admin-key or set in env/.env)" >&2
  exit 1
fi

if [[ -z "${TAG_SUFFIX}" ]]; then
  git_sha="$(git rev-parse --short HEAD 2>/dev/null || echo nosha)"
  ts="$(date -u +%Y%m%d%H%M%S)"
  TAG_SUFFIX="${git_sha}-${ts}"
fi

API_RELEASE_TAG="baseliner-api:release-${TAG_SUFFIX}"
UI_RELEASE_TAG="baseliner-ui:release-${TAG_SUFFIX}"
API_BUILD_IMAGE_ID=""
UI_BUILD_IMAGE_ID=""
COMPOSE_PROJECT_NAME=""
API_BUILD_IMAGE=""
UI_BUILD_IMAGE=""

if [[ -z "${REASON}" ]]; then
  REASON="Release ${TAG_SUFFIX}: rollout api/ui images"
fi

if [[ "${SKIP_IMPORT}" == "true" && "${DRY_RUN}" == "false" ]]; then
  need_cmd k3s
  if [[ "${TAG_SUFFIX_PROVIDED}" != "true" ]]; then
    echo "--tag-suffix is required when using --skip-import to avoid generating an unimported immutable rollout tag" >&2
    exit 1
  fi
fi

compose_project_json="$(docker compose config --format json)"
COMPOSE_PROJECT_NAME="$(printf '%s\n' "${compose_project_json}" | jq -r '.name')"
API_BUILD_IMAGE="$(printf '%s\n' "${compose_project_json}" | jq -r '.services.api.image // empty')"
UI_BUILD_IMAGE="$(printf '%s\n' "${compose_project_json}" | jq -r '.services.ui.image // empty')"
if [[ -z "${API_BUILD_IMAGE}" ]]; then
  API_BUILD_IMAGE="${COMPOSE_PROJECT_NAME}-api"
fi
if [[ -z "${UI_BUILD_IMAGE}" ]]; then
  UI_BUILD_IMAGE="${COMPOSE_PROJECT_NAME}-ui"
fi
API_BUILD_IMAGE_ID="$(docker_image_id "${API_BUILD_IMAGE}")"
UI_BUILD_IMAGE_ID="$(docker_image_id "${UI_BUILD_IMAGE}")"

instance_ids_json="$(json_array_from_lines "${INSTANCE_IDS[@]}")"
rollout_payload="$(
  jq -n \
    --arg api "${API_RELEASE_TAG}" \
    --arg ui "${UI_RELEASE_TAG}" \
    '{stable:{apiImage:$api,uiImage:$ui},beta:{apiImage:$api,uiImage:$ui}}'
)"
sync_payload="$(
  jq -n \
    --arg env "${ENVIRONMENT}" \
    --arg reason "${REASON}" \
    --argjson ids "${instance_ids_json}" \
    '{environment:$env,reason:$reason,force:true,includeInstanceIds:$ids}'
)"

echo "Release plan"
echo "  control_url: ${CONTROL_URL}"
echo "  environment: ${ENVIRONMENT}"
echo "  compose_api: ${API_BUILD_IMAGE}"
echo "  compose_ui:  ${UI_BUILD_IMAGE}"
echo "  api_tag:     ${API_RELEASE_TAG}"
echo "  ui_tag:      ${UI_RELEASE_TAG}"
if [[ "${#INSTANCE_IDS[@]}" -gt 0 ]]; then
  echo "  instance_ids:${INSTANCE_IDS[*]}"
else
  echo "  instance_ids:(all in environment)"
fi

if [[ "${DRY_RUN}" == "true" ]]; then
  echo
  echo "Rollout payload:"
  echo "${rollout_payload}" | jq .
  if [[ "${SKIP_SYNC}" == "false" ]]; then
    echo
    echo "Sync payload:"
    echo "${sync_payload}" | jq .
  fi
  exit 0
fi

if [[ "${SKIP_BUILD}" == "false" ]]; then
  echo "[1/5] Building api + ui images"
  docker compose build api ui
  API_BUILD_IMAGE_ID="$(docker_image_id "${API_BUILD_IMAGE}")"
  UI_BUILD_IMAGE_ID="$(docker_image_id "${UI_BUILD_IMAGE}")"
else
  echo "[1/5] Skipping build"
fi

if [[ "${SKIP_BUILD}" == "false" || "${SKIP_IMPORT}" == "false" ]]; then
  if [[ -z "${API_BUILD_IMAGE_ID}" ]]; then
    echo "missing compose api image ${API_BUILD_IMAGE}; rerun from the same compose project or rebuild without --skip-build" >&2
    exit 1
  fi
  if [[ -z "${UI_BUILD_IMAGE_ID}" ]]; then
    echo "missing compose ui image ${UI_BUILD_IMAGE}; rerun from the same compose project or rebuild without --skip-build" >&2
    exit 1
  fi
fi

if [[ "${SKIP_BUILD}" == "true" && "${SKIP_IMPORT}" == "true" ]]; then
  echo "[2/5] Reusing existing immutable release images"
else
  echo "[2/5] Tagging immutable release images"
  docker tag "${API_BUILD_IMAGE_ID}" "${API_RELEASE_TAG}"
  docker tag "${UI_BUILD_IMAGE_ID}" "${UI_RELEASE_TAG}"
fi

if [[ "${SKIP_IMPORT}" == "false" ]]; then
  echo "[3/5] Importing images into k3s containerd"
  docker save "${API_RELEASE_TAG}" | run_k3s ctr images import -
  docker save "${UI_RELEASE_TAG}" | run_k3s ctr images import -
else
  if ! k3s_image_present "${API_RELEASE_TAG}"; then
    echo "k3s image not found for ${API_RELEASE_TAG}; import it or use a known-good --tag-suffix before updating rollout defaults" >&2
    exit 1
  fi
  if ! k3s_image_present "${UI_RELEASE_TAG}"; then
    echo "k3s image not found for ${UI_RELEASE_TAG}; import it or use a known-good --tag-suffix before updating rollout defaults" >&2
    exit 1
  fi
  echo "[3/5] Skipping k3s import"
fi

echo "[4/5] Updating rollout defaults (stable + beta)"
rollout_resp="$(control_api_request "PUT" "/settings/rollout" "${rollout_payload}" "rollout defaults update")"
echo "${rollout_resp}" | jq .

if [[ "${SKIP_SYNC}" == "false" ]]; then
  echo "[5/5] Triggering environment sync"
  sync_resp="$(control_api_request "POST" "/instances/sync" "${sync_payload}" "environment sync")"
  echo "${sync_resp}" | jq .
  sync_failed="$(printf '%s\n' "${sync_resp}" | jq -r '.failed // 0')"
  if [[ "${sync_failed}" != "0" ]]; then
    echo "environment sync reported failed=${sync_failed}" >&2
    exit 1
  fi
else
  echo "[5/5] Skipping sync trigger"
fi

echo "Release complete:"
echo "  api=${API_RELEASE_TAG}"
echo "  ui=${UI_RELEASE_TAG}"
