#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"

ENV_FILE="${REPO_ROOT}/.env"
ROLE="${BASELINER_HOST_ROLE:-}"

usage() {
  cat <<'EOF'
Usage:
  validate-role-env.sh [--role <worker|control-plane|app-runtime>] [--env-file <path>]
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --role)
      ROLE="${2:-}"
      shift 2
      ;;
    --env-file)
      ENV_FILE="${2:-}"
      shift 2
      ;;
    *)
      echo "unknown argument: $1" >&2
      usage
      exit 2
      ;;
  esac
done

ROLE="$(printf '%s' "${ROLE}" | tr '[:upper:]' '[:lower:]' | xargs)"
if [[ -z "${ROLE}" ]]; then
  echo "[validate-role-env] missing role (set BASELINER_HOST_ROLE or pass --role)" >&2
  exit 2
fi

if [[ ! -f "${ENV_FILE}" ]]; then
  echo "[validate-role-env] env file not found: ${ENV_FILE}" >&2
  exit 2
fi

get_env_value() {
  local key="$1"
  local line
  if [[ -n "${!key-}" ]]; then
    printf '%s' "${!key-}"
    return
  fi
  line="$(grep -E "^${key}=" "${ENV_FILE}" | tail -n 1 | cut -d= -f2- || true)"
  line="${line%$'\r'}"
  # Trim one matching quote pair.
  if [[ "${line}" =~ ^\".*\"$ ]]; then
    line="${line:1:${#line}-2}"
  elif [[ "${line}" =~ ^\'.*\'$ ]]; then
    line="${line:1:${#line}-2}"
  fi
  printf '%s' "${line}"
}

require_nonempty() {
  local key="$1"
  local value
  value="$(get_env_value "${key}")"
  if [[ -z "${value}" ]]; then
    echo "[validate-role-env] required key is empty: ${key}" >&2
    exit 1
  fi
}

validate_kubeconfig_path() {
  local key="$1"
  local value
  value="$(get_env_value "${key}")"
  if [[ -z "${value}" ]]; then
    echo "[validate-role-env] required key is empty: ${key}" >&2
    exit 1
  fi
  if [[ ! -f "${value}" ]]; then
    echo "[validate-role-env] kubeconfig file not found for ${key}: ${value}" >&2
    exit 1
  fi
}

validate_url() {
  local key="$1"
  local value
  value="$(get_env_value "${key}")"
  if [[ -z "${value}" ]]; then
    echo "[validate-role-env] required key is empty: ${key}" >&2
    exit 1
  fi
  if [[ ! "${value}" =~ ^https?:// ]]; then
    echo "[validate-role-env] expected URL for ${key}, got: ${value}" >&2
    exit 1
  fi
}

role_in_env="$(printf '%s' "$(get_env_value BASELINER_HOST_ROLE)" | tr '[:upper:]' '[:lower:]' | xargs)"
if [[ -n "${role_in_env}" && "${role_in_env}" != "${ROLE}" ]]; then
  echo "[validate-role-env] BASELINER_HOST_ROLE mismatch: env=${role_in_env} expected=${ROLE}" >&2
  exit 1
fi
if [[ -z "${role_in_env}" ]]; then
  echo "[validate-role-env] warning: BASELINER_HOST_ROLE not set in ${ENV_FILE}; using --role=${ROLE}"
fi

case "${ROLE}" in
  control-plane)
    require_nonempty CONTROL_ADMIN_KEY
    require_nonempty CONTROL_K8S_BASELINER_ADMIN_KEY
    require_nonempty CONTROL_K8S_BASELINER_TOKEN_PEPPER
    require_nonempty CONTROL_K8S_SERVICE_API_KEY_PEPPER
    require_nonempty CONTROL_K8S_BASELINER_SESSION_SECRET
    validate_kubeconfig_path CONTROL_K8S_KUBECONFIG
    ;;
  worker)
    require_nonempty CONTROL_ADMIN_KEY
    validate_url CONTROL_NODE_AGENT_CONTROL_URL
    validate_kubeconfig_path CONTROL_NODE_KUBECONFIG
    ;;
  app-runtime|tenant-runtime)
    require_nonempty BASELINER_UI_DOMAIN
    require_nonempty BASELINER_DOMAIN
    ;;
  *)
    echo "[validate-role-env] unsupported role '${ROLE}'" >&2
    exit 2
    ;;
esac

echo "[validate-role-env] PASS role=${ROLE} env_file=${ENV_FILE}"
