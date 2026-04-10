# DB Check Release Recovery

- Date: `2026-04-08`
- Instance: `inst-783131dc`
- Namespace: `baseliner-dbcheck1771548489`
- Status: `recovered`

## Summary

- DB Check went unavailable with `502` during the attempted rollout to `release-0a325e0d-20260408175411`.
- The immediate outage cause was kubelet `DiskPressure` on `baseliner-control`, triggered by local Docker cache and historical release image accumulation on the control-plane host.
- Melissa's UI work was preserved by rebuilding tenant `api` and `ui` images from the current local worktree and restoring the same immutable release tag into k3s containerd.

## Recovery Actions

- Pruned local Docker build cache and stale images on the control-plane host.
- Rebuilt:
  - `baseliner-api:latest`
  - `baseliner-ui:latest`
- Re-tagged rebuilt images as:
  - `baseliner-api:release-0a325e0d-20260408175411`
  - `baseliner-ui:release-0a325e0d-20260408175411`
- Imported those tags into k3s containerd.
- Restarted `k3s` to clear stale `DiskPressure` state.
- Patched `baseliner-dbcheck1771548489-agent-rollout-worker` from stale image `release-fc2ac3f4-20260402164034` to `release-0a325e0d-20260408175411`.
- Updated DB Check active agent release `f266c623-1fc7-4854-ad41-618675dcc168` to updater hash `4f476b6284aa4e83355464bd531918c55781eec5f692fc21428ec7db5f22d494` and size `17356`.

## Verification

- Node `baseliner-control` reports `DiskPressure=False`.
- Namespace deployment readiness:
  - `baseliner-dbcheck1771548489-api` -> `1/1`
  - `baseliner-dbcheck1771548489-ui` -> `1/1`
  - `baseliner-dbcheck1771548489-integration-worker` -> `1/1`
  - `baseliner-dbcheck1771548489-compliance-worker` -> `1/1`
  - `baseliner-dbcheck1771548489-remediation-worker` -> `1/1`
  - `baseliner-dbcheck1771548489-agent-rollout-worker` -> `1/1`
- Public checks:
  - `curl -skI https://dbcheck1771548489.baseliner.online/` -> `HTTP/2 200`
  - `curl -sk https://api-dbcheck1771548489.baseliner.online/version` -> JSON response

## Follow-up

- Cut a clean committed tenant release instead of relying on a dirty worktree rebuild.
- Add a hard dirty-worktree guard to `scripts/release_instance_images.sh`.
- Add host retention/cleanup for stale Docker release tags on the control-plane host.
