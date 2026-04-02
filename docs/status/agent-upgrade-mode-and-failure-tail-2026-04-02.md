# Agent Upgrade Mode And Failure Tail

- Date: `2026-04-02`
- Commit used for clean release: `fc2ac3f4`
- Tenant: `b1002faf-9dae-4f94-a233-e9d51224d0aa`
- Instance: `inst-783131dc`

## Delivered

- `scripts/agent/Update-BaselinerAgent.ps1`
  - now accepts explicit `-SkipEnroll`
  - rejects the invalid `-SkipEnroll + -ReEnroll` combination
- `server/src/baseliner_server/services/agent_rollouts.py`
  - now emits `-SkipEnroll` for rollout-generated `agent_update` payloads
- `ui/src/pages/DeviceDetailPage.tsx`
  - now surfaces the last few failure lines inline in `Recent update activity`

## Clean-Tree Verification

- `PYTHONPATH=/tmp/baseliner-release-20260402/agent/src /opt/baseliner/.venv/bin/pytest -q agent/tests/test_packaging_scripts.py`
- `ENV=test PYTHONPATH=/tmp/baseliner-release-20260402/server/src /opt/baseliner/.venv/bin/pytest -q server/tests/test_agent_release_rollouts_api.py -k rollout_batch_creates_agent_update_command_history`
- `cd /tmp/baseliner-release-20260402/ui && npx vitest run src/pages/DeviceDetailPage.test.ts --reporter=basic`
- `cd /tmp/baseliner-release-20260402/ui && npm run build`

## Feed / Release State

- Republished `0.19.1` updater script hash:
  - `6386478f6e3c048f04b859497bfbeb62e0a87af5671ccb437301269fd83fa5c1`
- Public feed verification:
  - `https://feed.baseliner.online/agent/latest/Update-BaselinerAgent.ps1`
  - `https://feed.baseliner.online/agent/releases/0.19.1/Update-BaselinerAgent.ps1`
  - both serve the new hash
- Active DB Check tenant release row:
  - release id `96c3269d-a091-488b-80ee-b9033c6a3580`
  - version `0.19.1`
  - `sha256 = 6386478f6e3c048f04b859497bfbeb62e0a87af5671ccb437301269fd83fa5c1`
  - `size_bytes = 11504`

## DB Check Rollout

- Released from clean tree with:
  - `baseliner-api:release-fc2ac3f4-20260402164034`
  - `baseliner-ui:release-fc2ac3f4-20260402164034`
- Control-plane sync result:
  - `updated = 1`
  - `failed = 0`
  - `syncStatus = synced`
  - `lastSyncAt = 2026-04-02T16:42:51Z`

## Live Verification

- Initial live rollout verification exposed a release-path gap:
  - `agent-rollout-worker` was still on `baseliner-api:release-ade35f7e-20260321043032`
  - stale command `30692d1b-c99d-4623-bb63-9bf904cb537b` used the new updater hash but still omitted `-SkipEnroll`
- Manual tenant correction:
  - updated `baseliner-dbcheck1771548489-agent-rollout-worker` to `baseliner-api:release-fc2ac3f4-20260402164034`
- Post-correction live proof:
  - rollout `888b1031-21bf-432d-9982-3af58e698a7d`
  - command `9b6db714-9810-45ff-b5a0-7788632aad4a`
  - `install_args` include `-SkipEnroll`

## Remaining Follow-Up

- Open bug: `BUG-20260402-005`
- The control-plane tenant release/sync path still needs to update and verify `agent-rollout-worker` automatically instead of requiring manual `kubectl set image`.
