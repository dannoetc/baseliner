#!/usr/bin/env bash
set -euo pipefail

if [[ $# -lt 3 ]]; then
  echo "Usage: $0 <lock-name> -- <command> [args...]" >&2
  exit 2
fi

LOCK_NAME="$1"
shift

if [[ "$1" != "--" ]]; then
  echo "Usage: $0 <lock-name> -- <command> [args...]" >&2
  exit 2
fi
shift

if [[ -z "${LOCK_NAME}" || ! "${LOCK_NAME}" =~ ^[a-zA-Z0-9._-]+$ ]]; then
  echo "Invalid lock-name '${LOCK_NAME}'. Allowed: [a-zA-Z0-9._-]" >&2
  exit 2
fi

LOCK_DIR="${BASELINER_LOCK_DIR:-/var/lock/baseliner-ops}"
if ! mkdir -p "${LOCK_DIR}" 2>/dev/null; then
  LOCK_DIR="/tmp/baseliner-locks"
  mkdir -p "${LOCK_DIR}"
fi

LOCK_FILE="${LOCK_DIR}/${LOCK_NAME}.lock"
exec 9>"${LOCK_FILE}"
if ! flock -n 9; then
  echo "Lock '${LOCK_NAME}' is already held: ${LOCK_FILE}" >&2
  exit 73
fi

echo "[lock] acquired ${LOCK_FILE}"
"$@"
