#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=tools/instance-ops/lib.sh
source "${SCRIPT_DIR}/lib.sh"

usage() {
  cat <<'USAGE'
Usage: tools/instance-ops/provision.sh --slug <customer-slug> [options]

Options:
  --slug <slug>               Customer slug (lowercase letters, numbers, hyphens)
  --base-url <url>            Public base URL (sets BASE_URL / PUBLIC_BASE_URL)
  --ui-api-base-url <url>     UI API base URL (default: same as BASE_URL when set)
  --image-tag <tag>           Image tag for deploy (default: main)
  --source                    Use source build mode (no deploy overlay)
  --skip-up                   Skip docker compose up (only scaffold files)
  --help                      Show this help
USAGE
}

slug=""
base_url=""
ui_api_base_url=""
image_tag=""
source_mode="false"
skip_up="false"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --slug)
      slug="$2"
      shift 2
      ;;
    --base-url)
      base_url="$2"
      shift 2
      ;;
    --ui-api-base-url)
      ui_api_base_url="$2"
      shift 2
      ;;
    --image-tag)
      image_tag="$2"
      shift 2
      ;;
    --source)
      source_mode="true"
      shift
      ;;
    --skip-up)
      skip_up="true"
      shift
      ;;
    --help)
      usage
      exit 0
      ;;
    *)
      die "Unknown argument: $1"
      ;;
  esac
done

if [[ -z "$slug" ]]; then
  usage
  die "--slug is required."
fi
require_slug "$slug"

require_cmd docker
require_cmd openssl
require_cmd curl

docker compose version >/dev/null 2>&1 || die "docker compose v2 is required."

mkdir -p "$INSTANCE_ROOT/$slug"

env_file="$INSTANCE_ROOT/$slug/.env"
compose_file="$INSTANCE_ROOT/$slug/docker-compose.instance.yml"

if [[ -f "$env_file" ]]; then
  log "Using existing env file: $env_file"
else
  log "Generating env file: $env_file"
  postgres_user="baseliner_${slug}"
  postgres_password="$(openssl rand -hex 24)"
  postgres_db="baseliner_${slug}"
  admin_key="$(openssl rand -hex 32)"
  token_pepper="$(openssl rand -hex 32)"
  service_pepper="$(openssl rand -hex 32)"
  session_secret="$(openssl rand -hex 32)"

  {
    echo "# Baseliner instance: ${slug}"
    echo "ENV=production"
    echo "POSTGRES_USER=${postgres_user}"
    echo "POSTGRES_PASSWORD=${postgres_password}"
    echo "POSTGRES_DB=${postgres_db}"
    echo "DATABASE_URL=postgresql+psycopg://${postgres_user}:${postgres_password}@db:5432/${postgres_db}"
    echo "BASELINER_ADMIN_KEY=${admin_key}"
    echo "BASELINER_TOKEN_PEPPER=${token_pepper}"
    echo "SERVICE_API_KEY_PEPPER=${service_pepper}"
    echo "BASELINER_SESSION_SECRET=${session_secret}"
    echo "RATE_LIMIT_BACKEND=redis"
    echo "RATE_LIMIT_REDIS_URL=redis://redis:6379/0"
    echo "RATE_LIMIT_REDIS_KEY_PREFIX=baseliner:rate_limit:${slug}:"
    if [[ -n "$base_url" ]]; then
      echo "BASE_URL=${base_url}"
    fi
    if [[ -n "$ui_api_base_url" ]]; then
      echo "UI_API_BASE_URL=${ui_api_base_url}"
    elif [[ -n "$base_url" ]]; then
      echo "UI_API_BASE_URL=${base_url}"
    fi
    if [[ -n "$image_tag" ]]; then
      echo "IMAGE_TAG=${image_tag}"
    fi
  } >"$env_file"
fi

if [[ -f "$compose_file" ]]; then
  log "Using existing compose override: $compose_file"
else
  log "Generating compose override: $compose_file"
  cat <<EOF_COMPOSE >"$compose_file"
services:
  db:
    container_name: baseliner-${slug}-db
    volumes:
      - baseliner_${slug}_pg:/var/lib/postgresql/data
  redis:
    container_name: baseliner-${slug}-redis
    volumes:
      - baseliner_${slug}_redis:/data
  api:
    container_name: baseliner-${slug}-api
  ui:
    container_name: baseliner-${slug}-ui

volumes:
  baseliner_${slug}_pg:
  baseliner_${slug}_redis:
EOF_COMPOSE
fi

if [[ "$skip_up" == "true" ]]; then
  log "Skipping docker compose up (--skip-up)."
  exit 0
fi

compose="$(compose_cmd "$slug" "$source_mode")"
log "Starting instance containers."
$compose up -d

log "Running database migrations."
$compose exec -T api bash -lc "cd /app/server && alembic upgrade head"

log "Running health checks (readyz, healthz)."
$compose exec -T api python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/readyz').read()"
$compose exec -T api python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz').read()"

cat <<EOF

Instance '${slug}' is up.

Base URL: ${base_url:-<configure BASE_URL>}
Admin key: stored in ${env_file}
Compose project: baseliner-${slug}
Logs:
  docker compose --env-file ${env_file} -p baseliner-${slug} \\
    -f docker-compose.yml -f docker-compose.deploy.yml -f ${compose_file} logs -f api

Next steps:
  - Configure ingress or publish ports via an explicit override.
  - Store ${env_file} in your secret manager.
EOF
