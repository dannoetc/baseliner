# Server Review — 2026-03-12

- Packet: `ops/coordination/review-packets/2026-03-12-server.md`
- Reviewers:
  - `claude`: `ops/coordination/review-results/2026-03-12-server-claude.md`
  - `gemini`: `ops/coordination/review-results/2026-03-12-server-gemini.md`
- `codex synthesis`: `ops/coordination/review-results/2026-03-12-server-synthesis.md`
- Signoff state: `reviewed_pending_fix`

## Progress Since Review

- Non-interactive Gemini review completed and produced actionable findings.
- Non-interactive Claude review was attempted against the same packet but stopped at the CLI usage limit (`resets 10pm UTC`), so this wave currently uses Gemini plus Codex code validation instead of a full three-model reconciliation.
- Local fixes landed for the two `S2` read-path blockers:
  - `BUG-20260312-006` compliance scorecard/trend live recompute on read
  - `BUG-20260312-007` incident-center write-on-read materialization
- Local fixes also landed for the main `S3` scale risk:
  - policy invalidation now uses explicit dependency refs instead of global active-policy JSON scans
  - device policy cache freshness now keys off `policy_cache_generation` instead of join-heavy fingerprint queries on every device-policy fetch
- Codex validated the highest-signal findings directly in server source and reran targeted regression coverage:
  - `ENV=test PYTHONPATH=/opt/baseliner/server/src /opt/baseliner/.venv/bin/pytest -q server/tests/test_device_policy_snapshot_cache.py server/tests/test_policy_invalidation.py server/tests/test_compliance_reports_api.py server/tests/test_worker_runtime.py server/tests/test_incident_center_api.py`
  - Result: `28 passed`
  - `cd server && DATABASE_URL=sqlite:////tmp/baseliner_migrate_validation.db /opt/baseliner/.venv/bin/alembic upgrade head`
  - Result: `pass`
- Live DB Check rollout of commit `a60f769c` uncovered an additional launch blocker:
  - tenant startup-time migration for `c2d3e4f5a6b7` failed under the runtime DB user with `must be owner of table devices`
  - DB Check required a manual admin migration via `CONTROL_K8S_DATABASE_ADMIN_URL` before the new `api` and `integration-worker` pods became healthy
- Local follow-up fix is now in place for that blocker:
  - the runtime no longer depends on a new `devices.policy_cache_generation` column
  - migration `c2d3e4f5a6b7` now treats the dependency-index table as optional when tenant DB ownership does not permit DDL
  - script/software invalidation falls back to legacy document scans when the optional dependency-index table is absent
- Live DB Check re-roll of commit `3dbce94d` succeeded:
  - control-plane sync completed with `failed=0`
  - tenant `api`, `ui`, and `integration-worker` deployments all rolled out cleanly
  - tenant `/healthz` and `/readyz` returned `200`

## Evidence Used

- Runtime code under `server/src/baseliner_server/`, especially:
  - `services/compliance_reports.py`
  - `api/v1/admin/incident_center.py`
  - `services/incident_center.py`
  - `services/incidents.py`
  - `services/policy_cache.py`
  - `api/v1/admin/_common.py`
  - `services/integration_sync.py`
  - `api/deps.py`
- Existing tests:
  - `server/tests/test_device_policy_snapshot_cache.py`
  - `server/tests/test_policy_invalidation.py`
  - `server/tests/test_compliance_reports_api.py`
  - `server/tests/test_worker_runtime.py`
- Existing status/docs:
  - `server/README.md`
  - `docs/status/open-risks.md`
  - `BUGS.md`
  - `TODO.md`

## Accepted Findings

- `S2`: compliance scorecard/trend reads could fall back to unbounded live snapshot computation on the request path, tracked and now resolved in `BUG-20260312-006`
- `S2`: incident-center GET routes performed write-on-read synthesis, UPSERTs, and commits, tracked and now resolved in `BUG-20260312-007`
- `S2`: integration sync fairness remains unproven because claim order is strict FIFO rather than tenant-aware
- `S2`: tenant startup migrations are not yet privilege-safe for production databases where the runtime app user does not own existing tables, tracked in `BUG-20260312-010`
- `S3`: policy cache freshness and policy invalidation previously relied on expensive DB joins and JSON document scans; targeted dependency refs plus generation-based invalidation are now in place and regression-covered
- `S3`: legacy compatibility paths remain on hot auth/remediation surfaces without a removal deadline

## Documentation Completeness

- Server operator docs are incomplete:
  - no documented fairness guarantees or limitations for integration sync workers
  - no explicit documentation for reporting freshness behavior when snapshot jobs are missing
  - no time-bounded policy for legacy device-token/remediation compatibility paths
- `docs/status/open-risks.md` already names fairness/stub concerns, but it does not yet capture the newly confirmed read-path materialization risks.

## Required Next Actions

1. Add a concrete fairness plan for integration sync workers and validate it under noisy-tenant load.
2. Verify the migration-safe path on a tenant that has not already been manually upgraded to `c2d3e4f5a6b7`.
3. Audit and retire server legacy compatibility code that no longer has live value.
4. Re-run the Claude server review after the quota reset and merge any net-new findings.

## Residual Verification Gaps

- No cross-tenant fairness test evidence exists yet for integration sync workers.
- No live production-like measurement exists yet for the new dependency-ref invalidation path under large tenant cardinality, even though regression tests and migration validation now pass.
- DB Check has now verified the migration-safe build on an already-upgraded tenant; a pre-head tenant still needs to prove the no-DDL-owner path end to end.
