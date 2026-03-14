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

## DB Check Rollout Handoff
- Fold in the local command-progress cleanup from this branch before the next DB Check rebuild:
  - agent-side duplicate `lease` progress post removed in `agent/src/baseliner_agent/device_commands.py`
  - server-side event sequencing/order cleanup added in:
    - `server/src/baseliner_server/services/device_commands.py`
    - `server/src/baseliner_server/api/v1/admin/devices.py`
- Rebuild/redeploy the DB Check tenant API after pulling those changes.
- Verify on DB Check with a fresh `update_scan` that:
  - the command event feed shows a single `lease` event, not a duplicate pair
  - event ordering is stable in the admin event feed
  - command completes successfully and history still records the expected lifecycle state

## 2026-03-11 Incident Center UI Follow-up

- Reviewed the Incident Center visual refactor note in `docs/status/ui-polish-2026-03-11.md`.
- Confirmed the refactor direction is sound, but the prior note was release-oriented rather than a real follow-up plan.
- Added a concrete follow-up plan and acceptance criteria to `docs/status/ui-polish-2026-03-11.md`.
- Added backlog follow-up in `TODO.md`:
  - `Finish Incident Center post-refactor hardening`
- Recorded verified regression in `BUGS.md`:
  - `BUG-20260311-001`

### Current Focus
- Incident Center post-refactor hardening executed locally on `2026-03-11`.
- Verification completed:
  - `npm --prefix /opt/baseliner/ui test -- --run src/pages/IncidentCenterPage.test.tsx`
  - `npm --prefix /opt/baseliner/ui run build`
- Remaining step if desired:
  - deploy the updated UI bundle to the target tenant environment and re-run visual/operator validation there.
