# Update Scan Dedupe And Workflows Schedule Controls

Date: `2026-04-02`
Owner: `codex`
Status: `live_verified`

## Trigger

- Operators reported two workflow-management gaps:
  - offline devices could accumulate duplicate queued `update_scan` commands
  - `/ops/workflows` exposed schedule creation only, with no route-level edit or delete controls

## What Changed

- `server/src/baseliner_server/services/updates.py`
  - `enqueue_update_command(...)` now dedupes against any active pending/leased update command with the same `op`, not just the single newest queued command
- `server/tests/test_updates_api.py`
  - adds the regression where a newer `update_install` used to hide an older active `update_scan`
- `ui/src/lib/adminApi.ts`
  - adds `updateAutomationSchedule(...)`
  - adds `deleteAutomationSchedule(...)`
- `ui/src/components/admin/WorkflowsPanel.tsx`
  - adds schedule edit mode on the routed workflows page
  - adds destructive delete confirmation
  - supports in-place updates for `name`, `interval`, `enabled`, and update payload fields
  - explicitly notes that changing action or scope still requires delete + recreate under the current backend patch contract
- `ui/src/components/admin/WorkflowsPanel.test.tsx`
  - covers schedule update and delete flows

## Verification

- `ENV=test PYTHONPATH=/opt/baseliner/server/src /opt/baseliner/.venv/bin/pytest -q server/tests/test_updates_api.py -k "manual_update_queue_deduplicates_active_command or deduplicates_scan_even_when_newer_install_is_pending or scheduler_update_scan_skips_unsupported_or_duplicate"`
- `cd /opt/baseliner/ui && npx vitest run src/components/admin/WorkflowsPanel.test.tsx --reporter=basic`
- `npm --prefix /opt/baseliner/ui run build`
- clean release workspace commit:
  - `3088ca75` `Improve update scan dedupe and workflow schedule controls`
- DB Check release:
  - `baseliner-api:release-3088ca75-20260402180851`
  - `baseliner-ui:release-3088ca75-20260402180851`
- control-plane instance state:
  - `inst-783131dc`
  - `syncStatus = synced`
  - `lastSyncAt = 2026-04-02T18:11:09Z`
- kubernetes rollout:
  - `baseliner-dbcheck1771548489-api` successfully rolled out
  - `baseliner-dbcheck1771548489-ui` successfully rolled out
- live API readiness:
  - `https://api-dbcheck1771548489.baseliner.online/readyz` -> `{"status":"ok"}`
- live UI asset verification:
  - `https://dbcheck1771548489.baseliner.online/` serves `index-DRNPG6iH.js`
  - live workflows chunk `OpsWorkflowsPage-M2aWhbja.js` contains:
    - `Save changes`
    - `Cancel edit`
    - `Delete automation schedule`

## Notes

- Rolled to DB Check from a clean detached worktree because the main repo still contains unrelated dirty dashboard files.
- The clean release workspace kept only this slice before building and syncing DB Check.
- The workflows page now closes the operator gap you called out, but full schedule reshaping is still constrained by the backend patch model:
  - `action_type`
  - `scope_type`
  - `scope_id`
