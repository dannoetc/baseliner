# Update Management V1 Status

- Date: 2026-03-09 UTC
- Scope: approval-gated local update orchestration plus Intune posture ingestion

## Implemented

- Added tenant-scoped update approvals with `approved` / `paused` state for `tenant`, `group`, or `device` scope.
- Added per-device update offer persistence for local `winget` and local Windows Update scans.
- Added admin update APIs for:
  - summary
  - approvals
  - detected offers
  - manual scan/install queueing
  - update command history
- Extended automation schedules with:
  - `update_scan`
  - `update_install`
- Scheduled update installs now require an active approval; automation windows still suppress scheduled execution.
- Extended the Windows agent one-off command surface with:
  - `update_scan`
  - `update_install`
- Extended agent preflight summary with a `windows_update` block.
- Added server-side command completion parsing that upserts detected update offers from device command output.
- Hardened update queueing so devices must support update commands (reported capability or agent version fallback) before commands are enqueued.
- Added duplicate suppression for active `update_scan` / `update_install` commands so one device does not accumulate parallel update jobs for the same operation.
- Enriched update command history with derived lifecycle states and failure classes so operators can distinguish queued, scanning/installing, scan success, reboot-pending installs, partial installs, and failed executions without parsing raw command output.
- Added step-complete agent progress reporting for `one_off`, `run_library_script`, `agent_update`, `update_scan`, and `update_install` execution paths so active commands can report meaningful progress before terminal completion.
- Reworked the command-execution UI into a unified horizontal phase timeline with recent checkpoints and step details, replacing the old split between execution timeline and transport diagnostics for active command inspection.
- Extended Microsoft Graph `microsoft365` ingestion with Intune Windows Update for Business configuration collection.
- Added Microsoft 365 update-focused insights for:
  - Windows devices with non-compliant Intune update posture
  - tenants where no Windows Update for Business configuration was observed
- Added an admin UI update panel inside maintenance/admin surfaces for:
  - summary counters
  - approval policy editing
  - scoped manual scan/install queueing
  - reboot-policy selection
  - detected offers
  - recent update command history
- Added device-detail update controls so operators can queue scan/install from a single endpoint context.
- Refined Device Detail so update controls live in a dedicated `Updates` tab while overview surfaces only compact patch posture/status.
- Tightened Device Detail overview so patch posture matches the surrounding surface treatment and queue posture is folded into the recent-activity card instead of living in a separate queue-summary card.
- Added maintenance schedule form support for `update_scan` / `update_install` payloads without raw JSON editing.

## Validation

- Server tests:
  - `server/tests/test_updates_api.py`
  - targeted `server/tests/test_admin_integrations_api.py` slice
- Agent tests:
  - targeted `agent/tests/test_device_commands.py` preflight/update-scan slice
- Alembic:
  - `alembic upgrade heads` succeeded against a SQLite verification database with the new update tables
- UI:
  - `cd /opt/baseliner/ui && npm run build`
  - `cd /opt/baseliner/ui && npm test -- --run src/pages/logs/__tests__/CommandExecutionModal.test.tsx`

## DB Check Rollout

- Date: `2026-03-09 22:35 UTC`
- Tenant: `inst-783131dc` (`baseliner-dbcheck1771548489`)
- Release tag:
  - `baseliner-api:release-3fae7f6c-20260309222815`
  - `baseliner-ui:release-52434c47-20260309002725`
- Rollout order:
  - integration worker first
  - API after worker readiness
  - UI unchanged for this slice
- Live verification:
  - `/readyz` returned `{"status":"ok"}`
  - `/version` returned `server_version: 0.8.0`
  - `/openapi.json` now publishes `lifecycle_state`, `failure_class`, and `summary` in update history
  - `GET /api/v1/admin/updates/history` returned `200`
  - repaired DB Check `alembic_version` state by removing stale ancestor revision `a1c2e3f4b5d6` after confirming descendant head `4a5b6c7d8e9f` was already applied

## DB Check UI Refresh

- Date: `2026-03-10 00:36 UTC`
- Tenant: `inst-783131dc` (`baseliner-dbcheck1771548489`)
- UI image:
  - `baseliner-ui:release-1bbc28a8-20260310003346`
- Deployment:
  - `baseliner-dbcheck1771548489-ui`
- Live verification:
  - public root serves `/assets/index-gN9PCf9Z.js`
  - device detail chunk serves the new patch-lane strings:
    - `Patch posture`
    - `Patch lane`
    - `Open Updates`
    - `Refresh inventory context`
  - rollout completed with pod `baseliner-dbcheck1771548489-ui-569db6db89-k5fcw` in `Running`

## DB Check Command Ordering Rollout

- Date: `2026-03-10 00:59 UTC`
- Tenant: `inst-783131dc` (`baseliner-dbcheck1771548489`)
- API image:
  - `baseliner-api:release-38ded453-20260310005520`
- Deployments:
  - `baseliner-dbcheck1771548489-integration-worker`
  - `baseliner-dbcheck1771548489-api`
- Scope:
  - agent-side duplicate `lease` progress post removed
  - server-side command event ordering stabilized with command-row locking and deterministic event-feed ordering
- Live verification:
  - `/version` returned `server_version: 0.8.0`
  - fresh `update_scan` queued for device `DESKTOP-FTVVO4A` (`8a587fe2-0f87-46f5-a6cd-1fdd3bddbca4`)
  - command `ab3a0a8e-ff36-4d13-85ec-57bb583d10ff` emitted exactly one `lease` event
  - event feed ordering was stable end-to-end:
    - `lease`
    - `prepare`
    - `prepare`
    - `execute`
    - `collect`
    - `execute`
    - `collect`
    - `collect`
    - `upload`
    - `complete`
  - command completed `succeeded` and reported `4` available updates

## Current Constraints

- Windows Update scope is limited to quality/security software updates and reboot state.
- Manual update installs remain allowed even when scheduled installs are paused.
- Intune update reporting is currently posture/configuration-oriented; it does not yet model the full WUfB lifecycle.
- DB Check tenant server/UI/worker are rolled, but endpoint agents still need a freshly rebuilt Windows payload published through the tenant agent-release flow before devices can execute the new `update_scan` / `update_install` operations.

## Next Likely Expansions

- richer reboot orchestration and post-reboot verification
- install-plan confirmation tied to concrete package/KB selections before execution
- feature update and driver update handling
- deeper Intune/WUfB policy correlation beyond update-ring presence and device compliance posture
