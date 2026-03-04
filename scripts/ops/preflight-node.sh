#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"

EXPECTED_ROLE=""
KUBECONFIG_PATH="${KUBECONFIG:-}"
ROLE_FILE="${BASELINER_HOST_ROLE_FILE:-/etc/default/baseliner-host-role}"
ENV_FILE="${BASELINER_ENV_FILE:-${REPO_ROOT}/.env}"
VALIDATE_ROLE_ENV=1

while [[ $# -gt 0 ]]; do
  case "$1" in
    --expect-role)
      EXPECTED_ROLE="${2:-}"
      shift 2
      ;;
    --kubeconfig)
      KUBECONFIG_PATH="${2:-}"
      shift 2
      ;;
    --env-file)
      ENV_FILE="${2:-}"
      shift 2
      ;;
    --skip-env-validation)
      VALIDATE_ROLE_ENV=0
      shift
      ;;
    *)
      echo "Unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

detect_role() {
  local role="${BASELINER_HOST_ROLE:-}"
  if [[ -z "${role}" && -f "${ROLE_FILE}" ]]; then
    role="$(awk -F= '/^BASELINER_HOST_ROLE=/{print $2}' "${ROLE_FILE}" | tail -n 1)"
  fi
  role="$(printf '%s' "${role}" | tr -d '"' | tr '[:upper:]' '[:lower:]' | xargs)"
  if [[ -z "${role}" ]]; then
    role="unknown"
  fi
  printf '%s\n' "${role}"
}

ROLE="$(detect_role)"
echo "[preflight] host=$(hostname -f 2>/dev/null || hostname) role=${ROLE}"

if [[ -n "${EXPECTED_ROLE}" ]]; then
  EXPECTED_ROLE="$(printf '%s' "${EXPECTED_ROLE}" | tr '[:upper:]' '[:lower:]' | xargs)"
  if [[ "${ROLE}" != "${EXPECTED_ROLE}" ]]; then
    echo "[preflight] role mismatch: expected=${EXPECTED_ROLE} actual=${ROLE}" >&2
    exit 1
  fi
fi

if command -v docker >/dev/null 2>&1; then
  forbidden_running="$(docker ps --format '{{.Names}}' | rg '^(baseliner-api|baseliner-ui|baseliner-control-plane)$' || true)"
  if [[ "${ROLE}" == "worker" && -n "${forbidden_running}" ]]; then
    echo "[preflight] worker host has disallowed runtime containers running:" >&2
    echo "${forbidden_running}" >&2
    exit 1
  fi
fi

if [[ "${ROLE}" == "worker" ]]; then
  if ! systemctl is-active --quiet baseliner-control-node-agent.service; then
    echo "[preflight] baseliner-control-node-agent.service is not active on worker node" >&2
    exit 1
  fi
  echo "[preflight] baseliner-control-node-agent.service is active"
fi

if [[ "${VALIDATE_ROLE_ENV}" -eq 1 ]]; then
  VALIDATOR="${SCRIPT_DIR}/validate-role-env.sh"
  if [[ -x "${VALIDATOR}" ]]; then
    "${VALIDATOR}" --role "${ROLE}" --env-file "${ENV_FILE}"
  else
    echo "[preflight] warning: validator script not executable: ${VALIDATOR}" >&2
  fi
fi

if [[ -n "${KUBECONFIG_PATH}" && -f "${KUBECONFIG_PATH}" ]] && command -v kubectl >/dev/null 2>&1; then
  echo "[preflight] kubectl can-i summary (${KUBECONFIG_PATH})"
  kubectl --kubeconfig "${KUBECONFIG_PATH}" auth can-i get pods -A || true
  kubectl --kubeconfig "${KUBECONFIG_PATH}" auth can-i get deployments -A || true
  kubectl --kubeconfig "${KUBECONFIG_PATH}" auth can-i list nodes || true
fi

echo "[preflight] PASS"
