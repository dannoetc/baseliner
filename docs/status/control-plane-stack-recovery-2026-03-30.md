# Control-Plane Stack Recovery

- Timestamp: `2026-03-30 18:41 UTC`
- Host: `control-plane`
- Scope: `public control-plane edge, Keycloak OIDC, DB Check release workflow`

## Current State

- Running Docker services:
  - `baseliner-db`
  - `baseliner-control-plane`
  - `baseliner-control-ui-1`
  - `baseliner-control-node-agent`
  - `baseliner-nginx-1`
  - `baseliner-certbot-1`
  - `baseliner-keycloak`
- Public checks:
  - `https://baseliner.online/api/healthz` -> `200`
  - `https://keycloak.baseliner.online/realms/baseliner-control/.well-known/openid-configuration` -> `200`

## Repair Notes

- `deploy_baseliner.sh` now:
  - exports resolved `.env` defaults before compose actions
  - includes the `oidc` profile automatically when `CONTROL_OIDC_ENABLED=true`
  - keeps the control-plane service set limited to db, control-plane, control-ui, control-node-agent, nginx, certbot, and Keycloak when required
  - reads root-owned `_FILE` secrets through `sudo -n` when the caller cannot traverse `/etc/baseliner/secrets`
- `scripts/release_instance_images.sh` now retries `k3s` commands through `sudo -n` when direct access fails with `permission denied`

## DB Check Rollout

- Instance: `inst-783131dc`
- Namespace: `baseliner-dbcheck1771548489`
- Release time: `2026-03-30 18:40 UTC`
- Immutable images:
  - `baseliner-api:release-9e601440-20260330183747`
  - `baseliner-ui:release-9e601440-20260330183747`
- Control-plane verification:
  - `syncStatus: synced`
  - `lastSyncAt: 2026-03-30T18:40:24Z`
- k3s verification:
  - `baseliner-dbcheck1771548489-api` -> `baseliner-api:release-9e601440-20260330183747`
  - `baseliner-dbcheck1771548489-ui` -> `baseliner-ui:release-9e601440-20260330183747`
  - `baseliner-dbcheck1771548489-integration-worker` -> `baseliner-api:release-9e601440-20260330183747`

## Residual Notes

- `baseliner-keycloak` still uses the preexisting named volume `baseliner_baseliner_keycloak`, which Docker warns was not originally created by Compose.
- DB Check `/version` still reports `git_sha: null`; deployment verification for this host should continue to rely on the immutable k3s image tags plus control-plane sync state.
