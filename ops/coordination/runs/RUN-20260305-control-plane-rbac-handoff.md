# Run Handoff: Control-Plane Metrics RBAC + Node Agent Finalization

Timestamp (UTC): 2026-03-05T23:07:43Z
Prepared by: codex on worker host `172-234-239-26.ip.linodeusercontent.com`

## Host Reality Check

- Current host (this session): external `172.234.239.26`, Kubernetes node `linode-172-234-239-26`, internal `10.0.0.2`
- Control-plane Kubernetes node: `localhost`, internal `10.0.0.3` (role `control-plane`)

So yes: this session is **not** on the control-plane host.

## Completed Here (Worker Host)

1. Bitwarden migration tooling added and pushed:
   - `scripts/secrets/sync_env_to_bitwarden.py`
   - `scripts/secrets/rewrite_env_for_bitwarden.py`
   - `scripts/secrets/bitwarden-control-plane.map`
2. Secrets offloaded to Bitwarden project `baseliner-control-plane`.
3. Worker `.env` switched to Bitwarden prerunner (`CONTROL_BITWARDEN_*` enabled).
4. `control-node-agent` can now reach k8s API via:
   - `CONTROL_NODE_K8S_API_SERVER=https://10.0.0.3:6443`
5. Node agent heartbeat is active again.
6. Parser fix added for raw-byte ephemeral storage values:
   - `scripts/control_plane_node_agent.sh`

## Remaining Problem (Needs Control-Plane Agent)

`cpuUsedMillicores` and `memoryUsedMb` remain `0` because node agent identity cannot read metrics API:

- Error:
  - `User "system:k3s-controller" cannot get resource "nodes" in API group "metrics.k8s.io"`

## Required Actions on Control-Plane Host

1. Grant metrics read RBAC to the identity used by `/etc/rancher/k3s/k3s.yaml/k3s-controller.kubeconfig`
   - Minimum needed: `get/list/watch` on `nodes.metrics.k8s.io` (cluster scope).
2. Restart worker node-agent (or wait for next heartbeat cycle) after RBAC is applied.
3. Verify non-zero node usage fields:
   - `cpuUsedMillicores > 0`
   - `memoryUsedMb > 0`

## Verification Commands

### On control-plane host (as identity from `k3s-controller.kubeconfig`)

```bash
kubectl --kubeconfig /etc/rancher/k3s/k3s.yaml/k3s-controller.kubeconfig \
  --server https://10.0.0.3:6443 top node localhost --no-headers
```

Expected: returns CPU and memory usage, not Forbidden.

### Against control API

```bash
# Requires CONTROL_ADMIN_KEY value
curl -ksS -H "X-Control-Admin-Key: <CONTROL_ADMIN_KEY>" \
  https://control.baseliner.online/nodes | jq -c '.[] | select(.name=="k3s-localhost") | .latestCapacity'
```

Expected:
- `cpuUsedMillicores` non-zero
- `memoryUsedMb` non-zero
- `diskAllocatableGb` non-zero (already fixed by parser patch)

## Suggested Prompt for Control-Plane Agent

```text
Apply RBAC so the kube identity used by /etc/rancher/k3s/k3s.yaml/k3s-controller.kubeconfig can read node metrics (metrics.k8s.io), verify kubectl top node localhost works with that kubeconfig, then verify control API /nodes reports non-zero cpuUsedMillicores and memoryUsedMb for node k3s-localhost. Use ops/coordination/runs/RUN-20260305-control-plane-rbac-handoff.md as source of truth.
```
