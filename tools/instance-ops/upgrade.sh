#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=tools/instance-ops/lib.sh
source "${SCRIPT_DIR}/lib.sh"

usage() {
  cat <<'USAGE'
Usage: tools/instance-ops/upgrade.sh --slug <customer-slug> [options]

Options:
  --slug <slug>       Customer slug
  --image-tag <tag>   Image tag to pull (deploy mode)
  --source            Use source build mode (rebuild locally)
  --dry-run           Print plan only
  --help              Show this help
USAGE
}

slug=""
image_tag=""
source_mode="false"
dry_run="false"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --slug)
      slug="$2"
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
    --dry-run)
      dry_run="true"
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

compose="$(compose_cmd "$slug" "$source_mode")"
load_instance_env "$slug"

log "Upgrade plan for ${slug}:"
if [[ -n "$image_tag" ]]; then
  log "  - Set IMAGE_TAG=${image_tag}"
fi
if [[ "$source_mode" == "true" ]]; then
  log "  - Build api/ui locally"
else
  log "  - Pull api/ui images"
fi
log "  - Preflight DB + migration checks"
log "  - Run alembic upgrade head"
log "  - Restart api/ui containers"
log "  - Verify readyz/healthz"

if [[ "$dry_run" == "true" ]]; then
  exit 0
fi

if [[ -n "$image_tag" ]]; then
  log "Updating IMAGE_TAG in env file."
  env_file="${INSTANCE_ROOT}/${slug}/.env"
  require_file "$env_file"
  if grep -q "^IMAGE_TAG=" "$env_file"; then
    sed -i.bak "s/^IMAGE_TAG=.*/IMAGE_TAG=${image_tag}/" "$env_file"
  else
    printf "\nIMAGE_TAG=%s\n" "$image_tag" >>"$env_file"
  fi
fi

if [[ "$source_mode" == "true" ]]; then
  log "Building images."
  $compose build api ui
else
  log "Pulling images."
  $compose pull api ui
fi

log "Preflight: DB reachable."
$compose exec -T db pg_isready -U "${POSTGRES_USER:-baseliner}" -d "${POSTGRES_DB:-baseliner}"

log "Preflight: current alembic state."
$compose exec -T api bash -lc "cd /app/server && alembic current && alembic heads"

log "Applying migrations."
$compose exec -T api bash -lc "cd /app/server && alembic upgrade head"

log "Restarting api/ui."
$compose up -d --no-deps --force-recreate api ui

log "Post-upgrade health checks."
$compose exec -T api python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/readyz').read()"
$compose exec -T api python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz').read()"

log "Upgrade complete."
