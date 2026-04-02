# Feed Sync Winget Source Hardening

Date: `2026-04-02`
Owner: `codex`
Status: `live_verified`

## Trigger

- DB Check tenant feed refresh still returned `500` on every release sync.
- Live `GET /api/v1/admin/feed/status` showed the real cause: a published stable bundle item for `Mozilla Firefox` had `source_type = winget` but `winget_source = null`, which violated the tenant database constraint during feed apply.

## What Changed

- `server/src/baseliner_server/services/feed_sync.py`
  - feed sync now defaults missing or blank `winget_source` to `"winget"` for `source_type = winget`
  - non-winget payloads still normalize `winget_source` to `None`
- `server/tests/test_feed_sync.py`
  - adds a regression for updating an existing global software item from a feed payload with `winget_source = null`

## Verification

- `ENV=test PYTHONPATH=/opt/baseliner/server/src /opt/baseliner/.venv/bin/pytest -q server/tests/test_feed_sync.py`
- DB Check release from clean detached worktree commit `5c549b46`
  - `baseliner-api:release-5c549b46-20260402181839`
  - `baseliner-ui:release-5c549b46-20260402181839`
- `POST https://api-dbcheck1771548489.baseliner.online/api/v1/admin/feed/sync-now`
  - tenant: `b1002faf-9dae-4f94-a233-e9d51224d0aa`
  - result: `200`, `applied: true`
- `GET https://api-dbcheck1771548489.baseliner.online/api/v1/admin/feed/status`
  - result after sync: `last_error: null`
  - `last_applied_at: 2026-04-02T18:23:30.195893Z`

## Rollout Notes

- The first post-release verification still reached an old draining API pod and reproduced the stale constraint failure.
- Once the deployment converged to the new API pod only, the same live tenant sync succeeded without additional changes.

## Notes

- This hardens tenant feed apply against malformed published bundle fields.
- It matches the existing admin software-library write path, which already defaults missing `winget_source` to `"winget"`.
