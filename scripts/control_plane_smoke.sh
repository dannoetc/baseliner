#!/usr/bin/env bash
set -euo pipefail

CONTROL_URL="${CONTROL_URL:-https://control.baseliner.online}"
ADMIN_KEY="${CONTROL_ADMIN_KEY:-${ADMIN_KEY:-}}"
REGION="${SMOKE_REGION:-us-west-sea}"
CHANNEL="${SMOKE_CHANNEL:-stable}"
ENVIRONMENT="${SMOKE_ENVIRONMENT:-prod}"
PROFILE="${SMOKE_PROFILE:-standard}"
DRY_RUN="${SMOKE_DRY_RUN:-false}"
CUSTOMER="${SMOKE_CUSTOMER:-Control Plane Smoke}"
SLEEP_SECONDS="${SMOKE_POLL_SECONDS:-2}"
TIMEOUT_SECONDS="${SMOKE_TIMEOUT_SECONDS:-300}"

if [[ -z "${ADMIN_KEY}" ]]; then
  echo "missing CONTROL_ADMIN_KEY (or ADMIN_KEY)" >&2
  exit 1
fi

slug="smoke$(date +%s)"
approval_ref="SMOKE-$(date +%Y%m%d%H%M%S)"
preferred_node_id=""
created_node_id=""
decommission_created_node="${SMOKE_DECOMMISSION_CREATED_NODE:-false}"

tmp_dir="$(mktemp -d)"
cleanup() {
  if [[ -n "${created_node_id:-}" && "${decommission_created_node}" == "true" ]]; then
    curl -sS -o /dev/null \
      -X POST \
      -H "Content-Type: application/json" \
      -H "X-Control-Admin-Key: ${ADMIN_KEY}" \
      --data '{"reason":"smoke cleanup"}' \
      "${CONTROL_URL}/nodes/${created_node_id}/decommission" || true
  fi
  rm -rf "${tmp_dir}"
}
trap cleanup EXIT

request() {
  local method="$1"
  local path="$2"
  local body="${3:-}"
  local out="$4"
  local code
  if [[ -n "${body}" ]]; then
    code="$(curl -sS -o "${out}" -w "%{http_code}" \
      -X "${method}" \
      -H "Content-Type: application/json" \
      -H "X-Control-Admin-Key: ${ADMIN_KEY}" \
      --data "${body}" \
      "${CONTROL_URL}${path}")"
  else
    code="$(curl -sS -o "${out}" -w "%{http_code}" \
      -X "${method}" \
      -H "Content-Type: application/json" \
      -H "X-Control-Admin-Key: ${ADMIN_KEY}" \
      "${CONTROL_URL}${path}")"
  fi
  if [[ "${code}" -lt 200 || "${code}" -ge 300 ]]; then
    echo "request failed: ${method} ${path} (HTTP ${code})" >&2
    cat "${out}" >&2
    exit 1
  fi
}

echo "[1/6] submit provisioning job (${slug})"
request GET "/nodes" "" "${tmp_dir}/nodes.json"
selection="$(python3 - <<'PY' "${tmp_dir}/nodes.json" "${REGION}"
import json,sys
nodes=json.load(open(sys.argv[1]))
preferred_region=sys.argv[2]
def schedulable(n):
    return n.get("status")=="active" and int(n.get("currentInstances",0)) < int(n.get("maxInstances",0))
preferred=[n for n in nodes if n.get("region")==preferred_region and schedulable(n)]
fallback=[n for n in nodes if schedulable(n)]
target=(preferred[0] if preferred else (fallback[0] if fallback else None))
if not target:
    print("||")
else:
    print(f'{target.get("id","")}|{target.get("region","")}')
PY
)"
preferred_node_id="${selection%%|*}"
selected_region="${selection##*|}"
if [[ -z "${preferred_node_id}" || -z "${selected_region}" ]]; then
  echo "no schedulable nodes found; ensuring persistent smoke bootstrap node"
  bootstrap_name="${SMOKE_BOOTSTRAP_NODE_NAME:-smoke-bootstrap-${REGION}}"
  bootstrap_address="${SMOKE_BOOTSTRAP_NODE_ADDRESS:-127.0.0.1}"
  request GET "/nodes" "" "${tmp_dir}/nodes-refresh.json"
  existing_bootstrap="$(python3 - <<'PY' "${tmp_dir}/nodes-refresh.json" "${bootstrap_name}" "${bootstrap_address}"
import json,sys
nodes=json.load(open(sys.argv[1]))
name=sys.argv[2]
address=sys.argv[3]
for node in nodes:
    if node.get("name")==name or node.get("address")==address:
        print(f'{node.get("id","")}|{node.get("status","")}|{node.get("region","")}')
        break
else:
    print("||")
PY
)"
  existing_id="${existing_bootstrap%%|*}"
  existing_rest="${existing_bootstrap#*|}"
  existing_status="${existing_rest%%|*}"
  existing_region="${existing_bootstrap##*|}"
  if [[ -n "${existing_id}" ]]; then
    if [[ "${existing_status}" != "active" ]]; then
      request POST "/nodes/${existing_id}/activate" '{"reason":"smoke bootstrap reactivation"}' "${tmp_dir}/node-activate.json"
    fi
    preferred_node_id="${existing_id}"
    selected_region="${existing_region:-$REGION}"
  else
    register_payload="$(cat <<JSON
{"name":"${bootstrap_name}","address":"${bootstrap_address}","region":"${REGION}","maxInstances":50,"labels":{"source":"smoke","role":"bootstrap"}}
JSON
)"
    request POST "/nodes/register" "${register_payload}" "${tmp_dir}/node-register.json"
    created_node_id="$(python3 - <<'PY' "${tmp_dir}/node-register.json"
import json,sys
print(json.load(open(sys.argv[1]))["id"])
PY
)"
    preferred_node_id="${created_node_id}"
    selected_region="${REGION}"
  fi
fi
echo "selected_node=${preferred_node_id} region=${selected_region}"

provision_payload="$(cat <<JSON
{"slug":"${slug}","customer":"${CUSTOMER}","environment":"${ENVIRONMENT}","region":"${selected_region}","channel":"${CHANNEL}","profile":"${PROFILE}","preferredNodeId":"${preferred_node_id}","dryRun":${DRY_RUN},"approvalRef":"${approval_ref}","idempotencyKey":"smoke-${slug}"}
JSON
)"
request POST "/instances/provision" "${provision_payload}" "${tmp_dir}/job-create.json"

job_id="$(python3 - <<'PY' "${tmp_dir}/job-create.json"
import json,sys
print(json.load(open(sys.argv[1]))["id"])
PY
)"
echo "job_id=${job_id}"

echo "[2/6] wait for job terminal status"
deadline=$(( $(date +%s) + TIMEOUT_SECONDS ))
status=""
while true; do
  request GET "/provisioning/jobs/${job_id}" "" "${tmp_dir}/job.json"
  status="$(python3 - <<'PY' "${tmp_dir}/job.json"
import json,sys
print(json.load(open(sys.argv[1]))["status"])
PY
)"
  echo "status=${status}"
  if [[ "${status}" == "succeeded" || "${status}" == "failed" ]]; then
    break
  fi
  if [[ $(date +%s) -ge ${deadline} ]]; then
    echo "timed out waiting for job ${job_id}" >&2
    exit 1
  fi
  sleep "${SLEEP_SECONDS}"
done

if [[ "${status}" != "succeeded" ]]; then
  echo "provisioning did not succeed; dumping job payload" >&2
  cat "${tmp_dir}/job.json" >&2
  exit 1
fi

instance_id="$(python3 - <<'PY' "${tmp_dir}/job.json"
import json,sys
payload=json.load(open(sys.argv[1]))
print(payload.get("instanceId") or "")
PY
)"
if [[ -z "${instance_id}" ]]; then
  echo "missing instanceId on succeeded job" >&2
  cat "${tmp_dir}/job.json" >&2
  exit 1
fi
echo "instance_id=${instance_id}"

echo "[3/6] verify instance record exists"
request GET "/instances?search=${slug}&page=1&pageSize=20" "" "${tmp_dir}/instances.json"
instance_count="$(python3 - <<'PY' "${tmp_dir}/instances.json"
import json,sys
print(len(json.load(open(sys.argv[1])).get("items", [])))
PY
)"
if [[ "${instance_count}" -lt 1 ]]; then
  echo "instance ${slug} not found in list" >&2
  cat "${tmp_dir}/instances.json" >&2
  exit 1
fi

echo "[4/6] verify database binding snapshot endpoint"
request GET "/database/instances?refresh=false" "" "${tmp_dir}/db.json"
db_seen="$(python3 - <<'PY' "${tmp_dir}/db.json" "${instance_id}"
import json,sys
items=json.load(open(sys.argv[1]))
instance_id=sys.argv[2]
print("1" if any(item.get("instanceId")==instance_id for item in items) else "0")
PY
)"
echo "database_binding_present=${db_seen}"

echo "[5/6] deprovision instance"
delete_payload='{"reason":"control-plane smoke cleanup","keepData":false,"keepDatabase":false,"keepDns":false}'
request DELETE "/instances/${instance_id}" "${delete_payload}" "${tmp_dir}/delete.json"

echo "[6/6] verify cleanup"
request GET "/instances?search=${slug}&page=1&pageSize=20" "" "${tmp_dir}/instances-after.json"
remaining="$(python3 - <<'PY' "${tmp_dir}/instances-after.json"
import json,sys
print(len(json.load(open(sys.argv[1])).get("items", [])))
PY
)"
if [[ "${remaining}" -ne 0 ]]; then
  echo "instance still present after delete" >&2
  cat "${tmp_dir}/instances-after.json" >&2
  exit 1
fi

echo "smoke passed for slug=${slug}"

if [[ -n "${created_node_id}" && "${decommission_created_node}" == "true" ]]; then
  echo "decommissioning temporary smoke node ${created_node_id}"
  request POST "/nodes/${created_node_id}/decommission" '{"reason":"smoke cleanup"}' "${tmp_dir}/node-decom.json"
  created_node_id=""
fi
