#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=tools/instance-ops/lib.sh
source "${SCRIPT_DIR}/lib.sh"

usage() {
  cat <<'USAGE'
Usage: tools/instance-ops/destroy.sh --slug <customer-slug> [options]

Options:
  --slug <slug>       Customer slug
  --keep-data         Keep instance volumes
  --backup            Run backup before destroy
  --yes               Skip confirmation prompt
  --source            Use source build mode (no deploy overlay)
  --help              Show this help
USAGE
}

slug=""
keep_data="false"
backup_first="false"
assume_yes="false"
source_mode="false"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --slug)
      slug="$2"
      shift 2
      ;;
    --keep-data)
      keep_data="true"
      shift
      ;;
    --backup)
      backup_first="true"
      shift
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

if [[ -z "$slug" ]]; then
  usage
  die "--slug is required."
fi
require_slug "$slug"

require_cmd docker

compose="$(compose_cmd "$slug" "$source_mode")"

if [[ "$backup_first" == "true" ]]; then
  log "Running backup before destroy."
  "${SCRIPT_DIR}/backup.sh" --slug "$slug" --yes
fi

confirm_or_exit "Destroy instance '${slug}'?" "$assume_yes"

log "Stopping containers."
if [[ "$keep_data" == "true" ]]; then
  $compose down --remove-orphans
else
  $compose down --remove-orphans --volumes
fi

log "Destroy completed for ${slug}."
