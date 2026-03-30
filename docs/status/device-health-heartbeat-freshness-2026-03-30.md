# Device Health Heartbeat Freshness Fix

Date: `2026-03-30`
Owner: `codex`
Status: `rolled_pending_agent_uptake`

## Trigger

- Live DB Check validation showed fresh successful quick heartbeats, but device health still regressed to `stale apply` once the last full `apply` run aged past the 30-minute stale threshold.

## What Changed

- `agent/src/baseliner_agent/agent.py` now emits an explicit `summary.policy_fresh` marker on heartbeat reports that prove the currently applied policy is still current.
- `server/src/baseliner_server/api/v1/admin/devices.py` now prefers that explicit marker when deciding whether a heartbeat suppresses `stale apply`.
- Legacy checks against `summary.reason` and `summary.policy_cache` remain in place as fallback compatibility.
- Local `main` was rebased onto `origin/main` first so the change sits on the latest agent/UI baseline.

## Verification

- `PYTHONPATH=/opt/baseliner/agent/src /opt/baseliner/.venv/bin/pytest -q agent/tests/test_agent_fast_path.py`
- `ENV=test PYTHONPATH=/opt/baseliner/server/src /opt/baseliner/.venv/bin/pytest -q server/tests/test_admin_devices_health.py`
- DB Check rollout from clean `main` commit `2d718e6a`
  - `baseliner-api:release-2d718e6a-20260330204435`
  - `baseliner-ui:release-2d718e6a-20260330204435`
- k8s rollout success for:
  - `baseliner-dbcheck1771548489-api`
  - `baseliner-dbcheck1771548489-ui`
- Control-plane `syncStatus: synced` at `2026-03-30T20:46:23Z`
- Live tenant recheck still shows `stale apply` because the latest reported heartbeat payloads do not yet include `summary.policy_fresh`.

## Next Step

- Wait for or trigger endpoint agent uptake of the new heartbeat payload contract, then re-verify that fresh quick heartbeats keep both tenant devices out of `stale apply`.
