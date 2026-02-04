#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=tools/instance-ops/lib.sh
source "${SCRIPT_DIR}/lib.sh"

usage() {
  cat <<'USAGE'
Usage: tools/instance-ops/restore.sh --slug <customer-slug> --dump <path> [options]

Options:
  --slug <slug>     Customer slug
  --dump <path>     Path to pg_dump SQL file
  --yes             Skip confirmation prompt
  --source          Use source build mode (no deploy overlay)
  --help            Show this help
USAGE
}

slug=""
dump_file=""
assume_yes="false"
source_mode="false"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --slug)
      slug="$2"
      shift 2
      ;;
    --dump)
      dump_file="$2"
      shift 2
      ;;
    --yes)
      assume_yes="true"
      shift
      ;;
    --source)
      source_mode="true"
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

if [[ -z "$slug" || -z "$dump_file" ]]; then
  usage
  die "--slug and --dump are required."
fi
require_slug "$slug"
require_file "$dump_file"

require_cmd docker

confirm_or_exit "Restore instance '${slug}' from ${dump_file}?" "$assume_yes"

compose="$(compose_cmd "$slug" "$source_mode")"
load_instance_env "$slug"

log "Stopping api/ui."
$compose stop api ui

log "Restoring database."
$compose exec -T db psql -U "${POSTGRES_USER:-baseliner}" -d "${POSTGRES_DB:-baseliner}" <"$dump_file"

log "Applying migrations."
$compose exec -T api bash -lc "cd /app/server && alembic upgrade head"

log "Starting api/ui."
$compose up -d --no-deps api ui

log "Post-restore health checks."
$compose exec -T api python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/readyz').read()"
$compose exec -T api python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz').read()"

log "Restore complete."
