#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="${PROJECT_ROOT}/.env"
BACKUP_DIR="${PROJECT_ROOT}/backups"

if [[ -f "${ENV_FILE}" ]]; then
  set -a
  # shellcheck disable=SC1090
  source "${ENV_FILE}"
  set +a
fi

COMPOSE_PROJECT=${COMPOSE_PROJECT:-baseliner}
DB_USER=${POSTGRES_USER:-baseliner}
DB_NAME=${POSTGRES_DB:-baseliner}

if [[ $# -lt 1 ]]; then
  echo "Usage: $0 <dump.sql>" >&2
  echo "Example: $0 ${BACKUP_DIR}/baseliner-YYYYMMDD-HHMM.sql" >&2
  exit 2
fi

DUMP_PATH="$1"
if [[ ! -f "${DUMP_PATH}" ]]; then
  echo "Dump file not found: ${DUMP_PATH}" >&2
  exit 2
fi

echo "Restoring ${DUMP_PATH} into ${COMPOSE_PROJECT}/db (${DB_NAME})..." >&2
docker compose -p "${COMPOSE_PROJECT}" exec -T db psql -U "${DB_USER}" -d "${DB_NAME}" < "${DUMP_PATH}"
echo "Restore complete." >&2
