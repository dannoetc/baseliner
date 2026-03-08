# Active Session Status

- **Date:** 2026-03-07
- **Session Focus:** Environment familiarization and documentation update.

## Completed Actions
- Created `GEMINI.md` with foundational mandates and environment awareness.
- Updated `docs/ops/environment-map.yaml` with notes about the second control plane and the dev instance on this host.
- Verified running containers via `docker compose ps`.
- Verified k3s pods via `kubectl get pods -A`.

## Key Environment Facts
- **Host Role:** Control Plane + Dev Instance host.
- **Control Plane API:** `localhost:8100` (container: `baseliner-control-plane`).
- **Tenant API (Dev):** `localhost:8000` (container: `baseliner-api` - currently stopped, use k3s instance `inst-783131dc`).
- **Tenant UI (Dev):** `localhost:8080` (container: `baseliner-ui` - currently stopped, use k3s instance `inst-783131dc`).
- **K3s Instance:** `baseliner-dbcheck1771548489` (`inst-783131dc`) is running in the `baseliner-dbcheck1771548489` namespace.

## Observed Issues
- `BUG-20260306-010`: `scripts/release_instance_images.sh` fails with `unauthorized` when calling control-plane API, likely due to `CONTROL_ADMIN_KEY` mismatch or BitWarden mapping issues.
- `baseliner-melissadev` pods in k3s are in `ImagePullBackOff`.

## Next Steps
- Follow `internal-docs/operations/runbook.md` for any operational tasks.
- Keep `BUGS.md` updated if new issues are found.
