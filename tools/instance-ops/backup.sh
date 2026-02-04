#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=tools/instance-ops/lib.sh
source "${SCRIPT_DIR}/lib.sh"

usage() {
  cat <<'USAGE'
Usage: tools/instance-ops/backup.sh --slug <customer-slug> [options]

Options:
  --slug <slug>   Customer slug
  --yes           Skip confirmation prompt
  --source        Use source build mode (no deploy overlay)
  --help          Show this help
USAGE
}

slug=""
assume_yes="false"
source_mode="false"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --slug)
      slug="$2"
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

if [[ -z "$slug" ]]; then
  usage
  die "--slug is required."
fi
require_slug "$slug"

require_cmd docker

confirm_or_exit "Back up instance '${slug}'?" "$assume_yes"

compose="$(compose_cmd "$slug" "$source_mode")"
load_instance_env "$slug"
backup_dir="${INSTANCE_ROOT}/${slug}/backups/$(timestamp)"
mkdir -p "$backup_dir"

log "Creating Postgres dump."
dump_file="${backup_dir}/db.sql"
$compose exec -T db pg_dump -U "${POSTGRES_USER:-baseliner}" -d "${POSTGRES_DB:-baseliner}" \
  --clean --if-exists --no-owner --no-privileges >"$dump_file"

log "Capturing instance config."
env_file="${INSTANCE_ROOT}/${slug}/.env"
compose_file="${INSTANCE_ROOT}/${slug}/docker-compose.instance.yml"
require_file "$env_file"
require_file "$compose_file"

redacted_env="${backup_dir}/.env.redacted"
sed -E \
  -e 's/(PASSWORD=).+/\\1[REDACTED]/' \
  -e 's/(POSTGRES_PASSWORD=).+/\\1[REDACTED]/' \
  -e 's/(BASELINER_ADMIN_KEY=).+/\\1[REDACTED]/' \
  -e 's/(BASELINER_TOKEN_PEPPER=).+/\\1[REDACTED]/' \
  -e 's/(SERVICE_API_KEY_PEPPER=).+/\\1[REDACTED]/' \
  -e 's/(BASELINER_SESSION_SECRET=).+/\\1[REDACTED]/' \
  -e 's/(DATABASE_URL=).+/\\1[REDACTED]/' \
  "$env_file" >"$redacted_env"

cp "$compose_file" "${backup_dir}/docker-compose.instance.yml"

log "Backup complete: ${backup_dir}"
