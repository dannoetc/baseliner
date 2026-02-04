#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=tools/instance-ops/lib.sh
source "${SCRIPT_DIR}/lib.sh"

usage() {
  cat <<'USAGE'
Usage: tools/instance-ops/smoke-test.sh [options]

Options:
  --slug <slug>   Use a specific slug (default: smoke-<timestamp>)
  --source        Use source build mode (no deploy overlay)
  --help          Show this help
USAGE
}

slug="smoke-$(timestamp)"
source_mode="false"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --slug)
      slug="$2"
      shift 2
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

require_slug "$slug"

log "Provisioning smoke-test instance: ${slug}"
"${SCRIPT_DIR}/provision.sh" --slug "$slug" --skip-up

compose="$(compose_cmd "$slug" "$source_mode")"
log "Starting containers."
$compose up -d

log "Running migrations."
$compose exec -T api bash -lc "cd /app/server && alembic upgrade head"

log "Health check."
$compose exec -T api python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/readyz').read()"

log "Tearing down smoke-test instance."
"${SCRIPT_DIR}/destroy.sh" --slug "$slug" --yes

log "Smoke test completed."
