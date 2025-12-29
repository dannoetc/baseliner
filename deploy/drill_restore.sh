#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="${PROJECT_ROOT}/.env"

if [[ -f "${ENV_FILE}" ]]; then
  set -a
  # shellcheck disable=SC1090
  source "${ENV_FILE}"
  set +a
fi

DB_USER=${POSTGRES_USER:-baseliner}
DB_PASS=${POSTGRES_PASSWORD:-baseliner}
DB_NAME=${POSTGRES_DB:-baseliner}

if [[ $# -lt 1 ]]; then
  echo "Usage: $0 <dump.sql>" >&2
  exit 2
fi

DUMP_PATH="$1"
if [[ ! -f "${DUMP_PATH}" ]]; then
  echo "Dump file not found: ${DUMP_PATH}" >&2
  exit 2
fi

TS="$(date +%Y%m%d-%H%M%S)"
NET="baseliner-drill-${TS}"
DB_CONT="baseliner-db-drill-${TS}"

cleanup() {
  if [[ "${KEEP_DRILL:-0}" == "1" ]]; then
    echo "[drill] KEEP_DRILL=1; leaving ${DB_CONT} and network ${NET}" >&2
    return
  fi
  docker rm -f "${DB_CONT}" >/dev/null 2>&1 || true
  docker network rm "${NET}" >/dev/null 2>&1 || true
}
trap cleanup EXIT

echo "[drill] Creating network ${NET}" >&2
docker network create "${NET}" >/dev/null

echo "[drill] Starting temp Postgres ${DB_CONT}" >&2
docker run -d --name "${DB_CONT}" --network "${NET}"   -e POSTGRES_USER="${DB_USER}"   -e POSTGRES_PASSWORD="${DB_PASS}"   -e POSTGRES_DB="${DB_NAME}"   postgres:16 >/dev/null

echo "[drill] Waiting for Postgres..." >&2
for _ in $(seq 1 60); do
  if docker exec "${DB_CONT}" pg_isready -U "${DB_USER}" -d "${DB_NAME}" >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

if ! docker exec "${DB_CONT}" pg_isready -U "${DB_USER}" -d "${DB_NAME}" >/dev/null 2>&1; then
  echo "[drill] Postgres failed to become ready" >&2
  exit 1
fi

echo "[drill] Restoring dump into temp Postgres..." >&2
docker exec -i "${DB_CONT}" psql -U "${DB_USER}" -d "${DB_NAME}" < "${DUMP_PATH}" >/dev/null

echo "[drill] Sanity: tenants table row count" >&2
docker exec "${DB_CONT}" psql -U "${DB_USER}" -d "${DB_NAME}" -tAc "select count(*) from tenants;" || true

API_IMAGE="${API_IMAGE:-ghcr.io/dannoetc/baseliner-api:main}"
DATABASE_URL="postgresql+psycopg://${DB_USER}:${DB_PASS}@${DB_CONT}:5432/${DB_NAME}"

echo "[drill] Alembic sanity in API image (${API_IMAGE})" >&2
docker run --rm --network "${NET}"   -e DATABASE_URL="${DATABASE_URL}"   -e BASELINER_TOKEN_PEPPER="${BASELINER_TOKEN_PEPPER:-drill-pepper}"   -e BASELINER_ADMIN_KEY="${BASELINER_ADMIN_KEY:-drill-admin-key}"   "${API_IMAGE}"   bash -lc "cd /app/server && alembic current && alembic heads" >/dev/null

echo "[drill] OK: restore + alembic sanity passed." >&2
