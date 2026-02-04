#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
INSTANCE_ROOT="${ROOT_DIR}/instances"

log() {
  printf "==> %s\n" "$*"
}

warn() {
  printf "WARN: %s\n" "$*" >&2
}

die() {
  printf "ERROR: %s\n" "$*" >&2
  exit 1
}

require_cmd() {
  command -v "$1" >/dev/null 2>&1 || die "Missing required command: $1"
}

require_file() {
  [[ -f "$1" ]] || die "Missing required file: $1"
}

require_dir() {
  [[ -d "$1" ]] || die "Missing required directory: $1"
}

load_instance_env() {
  local slug="$1"
  local env_file="${INSTANCE_ROOT}/${slug}/.env"
  require_file "$env_file"
  set -a
  # shellcheck disable=SC1090
  source "$env_file"
  set +a
}

timestamp() {
  date +"%Y%m%d-%H%M%S"
}

require_slug() {
  local slug="$1"
  if [[ ! "$slug" =~ ^[a-z0-9][a-z0-9-]{2,62}$ ]]; then
    die "Invalid slug '$slug' (use 3-63 chars: lowercase letters, numbers, hyphens)."
  fi
}

compose_cmd() {
  local slug="$1"
  local source_mode="$2"
  local env_file="${INSTANCE_ROOT}/${slug}/.env"
  local instance_compose="${INSTANCE_ROOT}/${slug}/docker-compose.instance.yml"

  require_file "$env_file"
  require_file "$instance_compose"

  local -a files
  files=("${ROOT_DIR}/docker-compose.yml")
  if [[ "$source_mode" != "true" ]]; then
    files+=("${ROOT_DIR}/docker-compose.deploy.yml")
  fi
  files+=("${instance_compose}")

  local -a cmd
  cmd=(docker compose --env-file "$env_file" -p "baseliner-${slug}")
  for f in "${files[@]}"; do
    cmd+=( -f "$f" )
  done

  printf "%s\n" "${cmd[@]}"
}

confirm_or_exit() {
  local prompt="$1"
  local assume_yes="$2"
  if [[ "$assume_yes" == "true" ]]; then
    return 0
  fi
  if [[ ! -t 0 ]]; then
    die "Confirmation required for '$prompt' but no TTY. Re-run with --yes."
  fi
  read -r -p "$prompt [y/N]: " reply
  case "$reply" in
    y|Y|yes|YES)
      return 0
      ;;
    *)
      die "Aborted."
      ;;
  esac
}
