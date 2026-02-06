#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=tools/instance-ops/lib.sh
source "${SCRIPT_DIR}/lib.sh"

usage() {
  cat <<'USAGE'
Usage: tools/instance-ops/status.sh --slug <customer-slug> [options]

Options:
  --slug <slug>   Customer slug
  --source        Use source build mode (no deploy overlay)
  --help          Show this help
USAGE
}

slug=""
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

if [[ -z "$slug" ]]; then
  usage
  die "--slug is required."
fi
require_slug "$slug"

require_cmd docker

compose="$(compose_cmd "$slug" "$source_mode")"

log "Container status:"
$compose ps

log "Readiness:"
if $compose exec -T api python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/readyz').read()" >/dev/null; then
  log "readyz: OK"
else
  warn "readyz: failed"
fi

if $compose exec -T api python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz').read()" >/dev/null; then
  log "healthz: OK"
else
  warn "healthz: failed"
fi

log "Recent API logs:"
$compose logs --tail=50 api
