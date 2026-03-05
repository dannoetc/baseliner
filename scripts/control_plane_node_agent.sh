#!/usr/bin/env bash
set -euo pipefail

CONTROL_URL="${CONTROL_URL:-http://control-plane:8100}"
ADMIN_KEY="${CONTROL_ADMIN_KEY:-}"
NODE_NAME="${CONTROL_NODE_NAME:-k3s-localhost}"
NODE_ADDRESS="${CONTROL_NODE_ADDRESS:-127.0.0.1}"
NODE_REGION="${CONTROL_NODE_REGION:-us-east-1}"
NODE_MAX_INSTANCES="${CONTROL_NODE_MAX_INSTANCES:-200}"
HEARTBEAT_INTERVAL="${CONTROL_NODE_HEARTBEAT_INTERVAL_SECONDS:-20}"
KUBECONFIG_PATH="${CONTROL_NODE_KUBECONFIG:-/etc/rancher/k3s/k3s.yaml}"
K8S_NODE_NAME="${CONTROL_NODE_K8S_NODE_NAME:-localhost}"
K8S_API_SERVER="${CONTROL_NODE_K8S_API_SERVER:-}"
NS_PREFIX="${CONTROL_NODE_INSTANCE_NAMESPACE_PREFIX:-baseliner-}"
HOST_ROLE_FILE="${BASELINER_HOST_ROLE_FILE:-/etc/default/baseliner-host-role}"
HOST_ROLE="${BASELINER_HOST_ROLE:-}"

if [[ -z "${HOST_ROLE}" && -f "${HOST_ROLE_FILE}" ]]; then
  HOST_ROLE="$(awk -F= '/^BASELINER_HOST_ROLE=/{print $2}' "${HOST_ROLE_FILE}" | tail -n 1 | tr -d '"' | xargs)"
fi
HOST_ROLE="${HOST_ROLE,,}"

if [[ -n "${HOST_ROLE}" && "${HOST_ROLE}" != "worker" ]]; then
  echo "host role '${HOST_ROLE}' is not allowed to run control-node-agent (expected 'worker')" >&2
  exit 1
fi

if [[ -z "${ADMIN_KEY}" ]]; then
  echo "missing CONTROL_ADMIN_KEY" >&2
  exit 1
fi

api() {
  local method="$1"
  local path="$2"
  local body="${3:-}"
  local out
  out="$(mktemp)"
  local code
  if [[ -n "${body}" ]]; then
    code="$(curl -sS -o "${out}" -w "%{http_code}" \
      -X "${method}" \
      -H "X-Control-Admin-Key: ${ADMIN_KEY}" \
      -H "Content-Type: application/json" \
      --data "${body}" \
      "${CONTROL_URL}${path}")"
  else
    code="$(curl -sS -o "${out}" -w "%{http_code}" \
      -X "${method}" \
      -H "X-Control-Admin-Key: ${ADMIN_KEY}" \
      "${CONTROL_URL}${path}")"
  fi
  if [[ "${code}" -lt 200 || "${code}" -ge 300 ]]; then
    cat "${out}" >&2
    rm -f "${out}"
    return 1
  fi
  cat "${out}"
  rm -f "${out}"
}

to_millicores() {
  local value="$1"
  if [[ -z "${value}" ]]; then
    echo 0
    return
  fi
  if [[ "${value}" =~ m$ ]]; then
    echo "${value%m}"
    return
  fi
  if ! [[ "${value}" =~ ^[0-9]+$ ]]; then
    echo 0
    return
  fi
  echo "$(( value * 1000 ))"
}

to_megabytes() {
  local value="$1"
  if [[ -z "${value}" ]]; then
    echo 0
    return
  fi
  case "${value}" in
    *Ki) echo $(( ${value%Ki} / 1024 )) ;;
    *Mi) echo "${value%Mi}" ;;
    *Gi) echo $(( ${value%Gi} * 1024 )) ;;
    *Ti) echo $(( ${value%Ti} * 1024 * 1024 )) ;;
    *) echo 0 ;;
  esac
}

to_gigabytes() {
  local value="$1"
  if [[ -z "${value}" ]]; then
    echo 0
    return
  fi
  # Some k8s distributions report ephemeral-storage in raw bytes (no unit suffix).
  if [[ "${value}" =~ ^[0-9]+$ ]]; then
    bytes_to_gigabytes "${value}"
    return
  fi
  case "${value}" in
    *Ki) echo $(( ${value%Ki} / 1024 / 1024 )) ;;
    *Mi) echo $(( ${value%Mi} / 1024 )) ;;
    *Gi) echo "${value%Gi}" ;;
    *Ti) echo $(( ${value%Ti} * 1024 )) ;;
    *) echo 0 ;;
  esac
}

bytes_to_gigabytes() {
  local value="$1"
  if [[ -z "${value}" || ! "${value}" =~ ^[0-9]+$ ]]; then
    echo 0
    return
  fi
  echo $(( value / 1024 / 1024 / 1024 ))
}

kilobytes_to_gigabytes() {
  local value="$1"
  if [[ -z "${value}" || ! "${value}" =~ ^[0-9]+$ ]]; then
    echo 0
    return
  fi
  echo $(( value / 1024 / 1024 ))
}

collect_disk_used_gb() {
  local summary_json used_bytes summary_gb
  if summary_json="$(run_kubectl_json get --raw "/api/v1/nodes/${K8S_NODE_NAME}/proxy/stats/summary" 2>/dev/null)"; then
    used_bytes="$(echo "${summary_json}" | jq -r '.node.fs.usedBytes // 0' 2>/dev/null || true)"
    if [[ "${used_bytes}" =~ ^[0-9]+$ ]] && [[ "${used_bytes}" -gt 0 ]]; then
      summary_gb="$(bytes_to_gigabytes "${used_bytes}")"
      if [[ "${summary_gb}" =~ ^[0-9]+$ ]] && [[ "${summary_gb}" -gt 0 ]]; then
        echo "${summary_gb}"
        return
      fi
    fi
  fi

  local target used_kb
  for target in /var/lib/rancher/k3s /var/lib/kubelet /; do
    if [[ -d "${target}" ]]; then
      used_kb="$(df -k "${target}" 2>/dev/null | awk 'NR==2 {print $3}')"
      if [[ "${used_kb}" =~ ^[0-9]+$ ]]; then
        kilobytes_to_gigabytes "${used_kb}"
        return
      fi
    fi
  done

  echo 0
}

ensure_node() {
  local nodes node_match node_id payload
  while true; do
    if ! nodes="$(api GET "/nodes" "")"; then
      sleep 2
      continue
    fi
    node_match="$(echo "${nodes}" | jq -r --arg name "${NODE_NAME}" --arg addr "${NODE_ADDRESS}" '
      map(select(.name == $name or .address == $addr)) | first // empty
    ')"
    if [[ -z "${node_match}" ]]; then
      payload="$(jq -cn \
        --arg name "${NODE_NAME}" \
        --arg address "${NODE_ADDRESS}" \
        --arg region "${NODE_REGION}" \
        --argjson maxInstances "${NODE_MAX_INSTANCES}" \
        '{name:$name,address:$address,region:$region,maxInstances:$maxInstances,labels:{source:"control-node-agent",provider:"local"}}')"
      if ! api POST "/nodes/register" "${payload}" >/tmp/control-node-register.json; then
        sleep 2
        continue
      fi
      node_id="$(jq -r '.id // empty' /tmp/control-node-register.json)"
      rm -f /tmp/control-node-register.json
      if [[ -n "${node_id}" ]]; then
        echo "${node_id}"
        return
      fi
      sleep 2
      continue
    fi
    node_id="$(echo "${node_match}" | jq -r '.id // empty')"
    if [[ -n "${node_id}" ]]; then
      echo "${node_id}"
      return
    fi
    sleep 2
  done
}

run_kubectl_json() {
  local output
  if [[ -n "${K8S_API_SERVER}" ]]; then
    output="$(kubectl --kubeconfig "${KUBECONFIG_PATH}" --server "${K8S_API_SERVER}" "$@")"
  else
    output="$(kubectl --kubeconfig "${KUBECONFIG_PATH}" "$@")"
  fi
  echo "${output}"
}

collect_capacity_payload() {
  local node_json cpu_alloc mem_alloc disk_alloc disk_used
  node_json="$(run_kubectl_json get node "${K8S_NODE_NAME}" -o json)"
  cpu_alloc="$(to_millicores "$(echo "${node_json}" | jq -r '.status.allocatable.cpu // "0"')")"
  mem_alloc="$(to_megabytes "$(echo "${node_json}" | jq -r '.status.allocatable.memory // "0"')")"
  disk_alloc="$(to_gigabytes "$(echo "${node_json}" | jq -r '.status.allocatable["ephemeral-storage"] // "0"')")"
  disk_used="$(collect_disk_used_gb)"

  local top_cpu top_mem
  if top_line="$(run_kubectl_json top node "${K8S_NODE_NAME}" --no-headers 2>/dev/null)"; then
    top_cpu="$(to_millicores "$(echo "${top_line}" | awk '{print $2}')")"
    top_mem="$(to_megabytes "$(echo "${top_line}" | awk '{print $4}')")"
  else
    top_cpu=0
    top_mem=0
  fi

  local instance_count
  instance_count="$(run_kubectl_json get ns -o json | jq --arg prefix "${NS_PREFIX}" '
    [ .items[] | select(.status.phase == "Active") | .metadata.name | select(startswith($prefix)) ] | length
  ')"

  jq -cn \
    --argjson cpuAlloc "${cpu_alloc}" \
    --argjson cpuUsed "${top_cpu}" \
    --argjson memAlloc "${mem_alloc}" \
    --argjson memUsed "${top_mem}" \
    --argjson diskAlloc "${disk_alloc}" \
    --argjson diskUsed "${disk_used}" \
    --argjson instances "${instance_count}" \
    '{
      cpuAllocatableMillicores: $cpuAlloc,
      cpuUsedMillicores: $cpuUsed,
      memoryAllocatableMb: $memAlloc,
      memoryUsedMb: $memUsed,
      diskAllocatableGb: $diskAlloc,
      diskUsedGb: $diskUsed,
      instanceCount: $instances
    }'
}

NODE_ID="$(ensure_node)"
echo "[control-node-agent] node_id=${NODE_ID} region=${NODE_REGION}"

while true; do
  if ! payload="$(collect_capacity_payload)"; then
    echo "[control-node-agent] failed to collect capacity" >&2
    sleep "${HEARTBEAT_INTERVAL}"
    continue
  fi
  if ! api POST "/nodes/${NODE_ID}/heartbeat" "${payload}" >/dev/null; then
    NODE_ID="$(ensure_node)"
  fi
  sleep "${HEARTBEAT_INTERVAL}"
done
