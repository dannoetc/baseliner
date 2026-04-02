# Control Plane Kubeconfig Recovery

- Date: `2026-04-02`
- Trigger: host churn / RAM exhaustion recovery check

## Symptoms

- `https://baseliner.online/api/healthz` returned `502`
- `docker ps` showed `baseliner-control-plane` restarting
- `baseliner-keycloak` stayed healthy and discovery still returned `200`

## Root Cause

- `/etc/rancher/k3s/k3s.yaml` had reverted to:
  - owner/group `root:10001`
  - mode `0600`
- `baseliner-control-plane` runs as `10001:10001`
- startup preflight could not read the mounted kubeconfig and crashed with:
  - `PermissionError: [Errno 13] Permission denied: '/etc/rancher/k3s/k3s.yaml'`

## Recovery

- Restored host kubeconfig read access:
  - `sudo -n chmod 640 /etc/rancher/k3s/k3s.yaml`
- Restarted the control-plane runtime:
  - `docker restart baseliner-control-plane`

## Verification

- `docker ps --format '{{.Names}}\t{{.Status}}'`
  - `baseliner-control-plane Up`
  - `baseliner-keycloak Up`
- `curl -sk https://baseliner.online/api/healthz` -> `200`
- `curl -sk https://keycloak.baseliner.online/realms/baseliner-control/.well-known/openid-configuration` -> `200`
- control-plane logs now end with:
  - `Application startup complete.`
  - `Uvicorn running on http://0.0.0.0:8100`

## Note

- This is the same kubeconfig-access failure class previously tracked in `BUG-20260315-002`, but it recurred after host churn. The immediate recovery remains the same: restore group-read access on the mounted kubeconfig before restarting the control-plane container.
