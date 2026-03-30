# Device Health Heartbeat Freshness Fix

Date: `2026-03-30`
Owner: `codex`
Status: `local_verified`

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

## Next Step

- Roll the fix to DB Check and verify that recent quick heartbeats keep both tenant devices out of `stale apply`.
