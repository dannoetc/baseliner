#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
COORD_DIR="${BASELINER_COORDINATION_DIR:-${REPO_ROOT}/ops/coordination}"
LOCK_DIR="${COORD_DIR}/locks"
HISTORY_DIR="${LOCK_DIR}/history"
DEFAULT_TTL="${BASELINER_AGENT_LOCK_TTL_SECONDS:-900}"

usage() {
  cat <<'EOF'
Usage:
  agent-lock.sh acquire --host <id> --agent <id> --task <summary> [--run-id <id>] [--ttl-seconds <n>]
  agent-lock.sh heartbeat --host <id> --agent <id> [--ttl-seconds <n>]
  agent-lock.sh release --host <id> --agent <id>
  agent-lock.sh force-release --host <id> --by <id> --reason <text>
  agent-lock.sh status [--host <id>]
EOF
}

require_cmd() {
  if ! command -v "$1" >/dev/null 2>&1; then
    echo "missing required command: $1" >&2
    exit 127
  fi
}

require_cmd jq
require_cmd flock

mkdir -p "${LOCK_DIR}" "${HISTORY_DIR}"

cmd="${1:-}"
if [[ -z "${cmd}" ]]; then
  usage
  exit 2
fi
shift || true

host=""
agent=""
task=""
run_id=""
ttl="${DEFAULT_TTL}"
reason=""
forced_by=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --host) host="${2:-}"; shift 2 ;;
    --agent) agent="${2:-}"; shift 2 ;;
    --task) task="${2:-}"; shift 2 ;;
    --run-id) run_id="${2:-}"; shift 2 ;;
    --ttl-seconds) ttl="${2:-}"; shift 2 ;;
    --reason) reason="${2:-}"; shift 2 ;;
    --by) forced_by="${2:-}"; shift 2 ;;
    *)
      echo "unknown argument: $1" >&2
      usage
      exit 2
      ;;
  esac
done

if [[ -n "${host}" && ! "${host}" =~ ^[a-zA-Z0-9._-]+$ ]]; then
  echo "invalid --host '${host}' (allowed: [a-zA-Z0-9._-])" >&2
  exit 2
fi

if [[ -n "${agent}" && ! "${agent}" =~ ^[a-zA-Z0-9._-]+$ ]]; then
  echo "invalid --agent '${agent}' (allowed: [a-zA-Z0-9._-])" >&2
  exit 2
fi

if [[ -n "${run_id}" && ! "${run_id}" =~ ^[a-zA-Z0-9._:-]+$ ]]; then
  echo "invalid --run-id '${run_id}' (allowed: [a-zA-Z0-9._:-])" >&2
  exit 2
fi

if [[ -n "${ttl}" && ! "${ttl}" =~ ^[0-9]+$ ]]; then
  echo "invalid --ttl-seconds '${ttl}' (expected integer)" >&2
  exit 2
fi

now_epoch() {
  date -u +%s
}

now_iso() {
  date -u +"%Y-%m-%dT%H:%M:%SZ"
}

mk_lock_paths() {
  local host_id="$1"
  lock_path="${LOCK_DIR}/${host_id}.lock.json"
  mutex_path="${LOCK_DIR}/${host_id}.lock.mutex"
}

write_lock_json() {
  local path="$1"
  local started_epoch="$2"
  local started_iso="$3"
  local run="$4"
  local now_e now_i expires_e expires_i tmp
  now_e="$(now_epoch)"
  now_i="$(now_iso)"
  expires_e=$(( now_e + ttl ))
  expires_i="$(date -u -d "@${expires_e}" +"%Y-%m-%dT%H:%M:%SZ")"
  tmp="$(mktemp)"

  jq -n \
    --arg host "${host}" \
    --arg agent "${agent}" \
    --arg task "${task}" \
    --arg run_id "${run}" \
    --arg started_at "${started_iso}" \
    --arg updated_at "${now_i}" \
    --arg expires_at "${expires_i}" \
    --arg state "active" \
    --argjson started_epoch "${started_epoch}" \
    --argjson updated_epoch "${now_e}" \
    --argjson expires_epoch "${expires_e}" \
    --argjson ttl_seconds "${ttl}" \
    '{
      version: 1,
      host: $host,
      agent_id: $agent,
      task: $task,
      run_id: $run_id,
      state: $state,
      started_at: $started_at,
      started_at_epoch: $started_epoch,
      updated_at: $updated_at,
      updated_at_epoch: $updated_epoch,
      expires_at: $expires_at,
      expires_at_epoch: $expires_epoch,
      ttl_seconds: $ttl_seconds
    }' >"${tmp}"

  mv "${tmp}" "${path}"
}

print_status_row() {
  local file="$1"
  local now_e expires_e status line_host line_agent line_task line_run
  now_e="$(now_epoch)"
  line_host="$(jq -r '.host // "unknown"' "${file}")"
  line_agent="$(jq -r '.agent_id // "unknown"' "${file}")"
  line_task="$(jq -r '.task // ""' "${file}")"
  line_run="$(jq -r '.run_id // ""' "${file}")"
  expires_e="$(jq -r '.expires_at_epoch // 0' "${file}")"
  status="active"
  if [[ "${expires_e}" -le "${now_e}" ]]; then
    status="stale"
  fi
  printf "%-22s %-16s %-8s %-20s %s\n" "${line_host}" "${line_agent}" "${status}" "${line_run}" "${line_task}"
}

case "${cmd}" in
  acquire)
    [[ -n "${host}" && -n "${agent}" && -n "${task}" ]] || {
      echo "acquire requires --host, --agent, --task" >&2
      exit 2
    }
    mk_lock_paths "${host}"
    exec 9>"${mutex_path}"
    flock -x 9

    existing_started_epoch="$(now_epoch)"
    existing_started_iso="$(now_iso)"
    if [[ -f "${lock_path}" ]]; then
      existing_agent="$(jq -r '.agent_id // ""' "${lock_path}")"
      existing_expires="$(jq -r '.expires_at_epoch // 0' "${lock_path}")"
      existing_started_epoch="$(jq -r '.started_at_epoch // 0' "${lock_path}")"
      existing_started_iso="$(jq -r '.started_at // ""' "${lock_path}")"
      now_e="$(now_epoch)"

      if [[ "${existing_expires}" -gt "${now_e}" && "${existing_agent}" != "${agent}" ]]; then
        echo "lock already held for host '${host}' by '${existing_agent}' until epoch ${existing_expires}" >&2
        jq '.' "${lock_path}" >&2
        exit 73
      fi
      if [[ -z "${existing_started_iso}" || "${existing_started_iso}" == "null" ]]; then
        existing_started_iso="$(now_iso)"
      fi
      if [[ "${existing_started_epoch}" -le 0 ]]; then
        existing_started_epoch="$(now_epoch)"
      fi
    fi

    if [[ -z "${run_id}" ]]; then
      run_id="run-$(date -u +%Y%m%dT%H%M%SZ)-${agent}"
    fi
    write_lock_json "${lock_path}" "${existing_started_epoch}" "${existing_started_iso}" "${run_id}"
    echo "[agent-lock] acquired ${lock_path}"
    jq '.' "${lock_path}"
    ;;

  heartbeat)
    [[ -n "${host}" && -n "${agent}" ]] || {
      echo "heartbeat requires --host and --agent" >&2
      exit 2
    }
    mk_lock_paths "${host}"
    exec 9>"${mutex_path}"
    flock -x 9

    [[ -f "${lock_path}" ]] || {
      echo "no lock exists for host '${host}'" >&2
      exit 44
    }
    current_agent="$(jq -r '.agent_id // ""' "${lock_path}")"
    [[ "${current_agent}" == "${agent}" ]] || {
      echo "lock for host '${host}' is owned by '${current_agent}', not '${agent}'" >&2
      exit 73
    }

    task="$(jq -r '.task // ""' "${lock_path}")"
    run_id="$(jq -r '.run_id // ""' "${lock_path}")"
    started_epoch="$(jq -r '.started_at_epoch // 0' "${lock_path}")"
    started_iso="$(jq -r '.started_at // ""' "${lock_path}")"
    [[ "${started_epoch}" -gt 0 ]] || started_epoch="$(now_epoch)"
    [[ -n "${started_iso}" && "${started_iso}" != "null" ]] || started_iso="$(now_iso)"

    write_lock_json "${lock_path}" "${started_epoch}" "${started_iso}" "${run_id}"
    echo "[agent-lock] heartbeat ${lock_path}"
    jq '.' "${lock_path}"
    ;;

  release)
    [[ -n "${host}" && -n "${agent}" ]] || {
      echo "release requires --host and --agent" >&2
      exit 2
    }
    mk_lock_paths "${host}"
    exec 9>"${mutex_path}"
    flock -x 9

    if [[ ! -f "${lock_path}" ]]; then
      echo "[agent-lock] no active lock for host '${host}'"
      exit 0
    fi

    current_agent="$(jq -r '.agent_id // ""' "${lock_path}")"
    [[ "${current_agent}" == "${agent}" ]] || {
      echo "lock for host '${host}' is owned by '${current_agent}', not '${agent}'" >&2
      exit 73
    }

    release_stamp="$(date -u +%Y%m%dT%H%M%SZ)"
    history_path="${HISTORY_DIR}/${host}.${release_stamp}.released.json"
    jq --arg released_by "${agent}" --arg released_at "$(now_iso)" '. + {released_by:$released_by,released_at:$released_at,state:"released"}' \
      "${lock_path}" >"${history_path}"
    rm -f "${lock_path}"
    echo "[agent-lock] released ${host} (history: ${history_path})"
    ;;

  force-release)
    [[ -n "${host}" && -n "${forced_by}" && -n "${reason}" ]] || {
      echo "force-release requires --host, --by, --reason" >&2
      exit 2
    }
    mk_lock_paths "${host}"
    exec 9>"${mutex_path}"
    flock -x 9

    if [[ ! -f "${lock_path}" ]]; then
      echo "[agent-lock] no active lock for host '${host}'"
      exit 0
    fi
    release_stamp="$(date -u +%Y%m%dT%H%M%SZ)"
    history_path="${HISTORY_DIR}/${host}.${release_stamp}.force-released.json"
    jq \
      --arg released_by "${forced_by}" \
      --arg release_reason "${reason}" \
      --arg released_at "$(now_iso)" \
      '. + {released_by:$released_by,release_reason:$release_reason,released_at:$released_at,state:"force_released"}' \
      "${lock_path}" >"${history_path}"
    rm -f "${lock_path}"
    echo "[agent-lock] force-released ${host} (history: ${history_path})"
    ;;

  status)
    if [[ -n "${host}" ]]; then
      mk_lock_paths "${host}"
      if [[ ! -f "${lock_path}" ]]; then
        echo "no active lock for host '${host}'"
        exit 0
      fi
      jq '.' "${lock_path}"
      exit 0
    fi

    printf "%-22s %-16s %-8s %-20s %s\n" "HOST" "AGENT" "STATE" "RUN_ID" "TASK"
    shopt -s nullglob
    files=("${LOCK_DIR}"/*.lock.json)
    if [[ ${#files[@]} -eq 0 ]]; then
      echo "(no active locks)"
      exit 0
    fi
    for file in "${files[@]}"; do
      print_status_row "${file}"
    done
    ;;

  *)
    echo "unknown command: ${cmd}" >&2
    usage
    exit 2
    ;;
esac
