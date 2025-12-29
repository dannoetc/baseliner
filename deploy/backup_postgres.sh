#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="${PROJECT_ROOT}/.env"
BACKUP_DIR="${PROJECT_ROOT}/backups"
TIMESTAMP="$(date +%Y%m%d-%H%M)"
BACKUP_PATH="${BACKUP_DIR}/baseliner-${TIMESTAMP}.sql"

if [[ -f "${ENV_FILE}" ]]; then
  set -a
  # shellcheck disable=SC1090
  source "${ENV_FILE}"
  set +a
fi

mkdir -p "${BACKUP_DIR}"

COMPOSE_PROJECT=${COMPOSE_PROJECT_NAME:-baseliner}
DB_USER=${POSTGRES_USER:-baseliner}
DB_NAME=${POSTGRES_DB:-baseliner}

echo "Starting backup to ${BACKUP_PATH}" >&2
if docker compose -p "${COMPOSE_PROJECT}" ps db >/dev/null 2>&1; then
  docker compose -p "${COMPOSE_PROJECT}" exec -T db pg_dump -U "${DB_USER}" -d "${DB_NAME}" > "${BACKUP_PATH}"
else
  echo "Database container 'db' is not running under project ${COMPOSE_PROJECT}." >&2
  exit 1
fi

echo "Backup complete: ${BACKUP_PATH}" >&2
echo "To restore, run:"
echo "  docker compose -p ${COMPOSE_PROJECT} exec -T db psql -U ${DB_USER} -d ${DB_NAME} < ${BACKUP_PATH}" >&2
