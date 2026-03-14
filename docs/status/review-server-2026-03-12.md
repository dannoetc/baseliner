# Server Review — 2026-03-12

- Packet: `ops/coordination/review-packets/2026-03-12-server.md`
- Reviewers:
  - `claude`: `ops/coordination/review-results/2026-03-12-server-claude.md`
  - `gemini`: `ops/coordination/review-results/2026-03-12-server-gemini.md`
- `codex synthesis`: `ops/coordination/review-results/2026-03-12-server-synthesis.md`
- Signoff state: `reviewed_pending_fix`

## Progress Since Review

- Non-interactive Gemini review completed and produced actionable findings.
- Non-interactive Claude review completed on `2026-03-13`, and the net-new findings were merged into the server synthesis.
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
- Local fairness mitigation is now in place for the integration sync queue:
  - pending claims are tenant-aware instead of strict FIFO
  - worker batches claim at most one head-of-line job per tenant before repeating
  - tenants that already have a running sync job are deprioritized when others are waiting
  - claim ordering now prefers the least recently served tenant to reduce noisy-tenant starvation
- Focused regression coverage now exists for:
  - cross-tenant claim preference when one tenant already has a running job
  - least-recently-served tenant ordering
  - round-robin batch behavior across tenants
- Claude merge added two high-signal follow-ups:
  - `BUG-20260313-001`: proof-of-control records/windows endpoints still materialize inline on normal reads
  - `BUG-20260313-002`: manual integration sync claim-by-id previously left jobs in `pending`; that bug is now fixed and regression-covered
- Local follow-up fixes are now in place for both Claude-discovered code issues:
  - `BUG-20260313-001` proof list endpoints are passive by default unless `materialize=true` is requested explicitly
  - `BUG-20260313-002` manual claim-by-id now transitions jobs into `running` state before processing
- Live DB Check state is now back on the intended proof-read build:
  - DB Check API/UI/integration-worker are running `release-f4e6c947-20260313213337`
  - `GET /version` reports `server_version: 0.11.0`
  - passive proof list endpoint smoke now passes on the default tenant, but non-empty tenant-history verification is still pending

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
  - `server/tests/test_integration_sync_fairness.py`
- Existing status/docs:
  - `server/README.md`
  - `docs/status/open-risks.md`
  - `BUGS.md`
  - `TODO.md`

## Accepted Findings

- `S2`: compliance scorecard/trend reads could fall back to unbounded live snapshot computation on the request path, tracked and now resolved in `BUG-20260312-006`
- `S2`: incident-center GET routes performed write-on-read synthesis, UPSERTs, and commits, tracked and now resolved in `BUG-20260312-007`
- `S2`: integration sync fairness is now locally mitigated via tenant-aware claiming, but live backlog evidence is still missing and compliance/remediation workers do not yet have equivalent tenant-aware fairness
- `S2`: tenant startup migrations are not yet privilege-safe for production databases where the runtime app user does not own existing tables, tracked in `BUG-20260312-010`
- `S2`: proof-of-control records/windows endpoints were still triggering inline proof materialization on the normal read path; the local fix is deployed to DB Check, default-tenant live smoke passes, and the remaining gap is non-empty tenant-history verification tracked in `BUG-20260313-001`
- `S3`: manual `claim_sync_job_by_id(...)` previously left jobs in `pending`; that fast-path bug is now resolved in `BUG-20260313-002`
- `S3`: policy cache freshness and policy invalidation previously relied on expensive DB joins and JSON document scans; targeted dependency refs plus generation-based invalidation are now in place and regression-covered
- `S3`: legacy compatibility paths remain on hot auth/remediation/integration-secret surfaces without a time-bounded removal deadline or strong operator-visible fallback signals

## Documentation Completeness

- Server operator docs are incomplete:
  - proof-of-control read-path materialization behavior is not documented
  - no worker topology guidance explains which worker roles are safe to co-locate vs isolate
  - no time-bounded policy exists for legacy device-token/remediation compatibility paths or the integration-secret decrypt fallback
- `docs/status/open-risks.md` now reflects the completed integration-sync fairness mitigation, but the remaining non-integration worker fairness gap still needs durable launch framing.

## Required Next Actions

1. Live-verify the new passive proof-of-control read behavior on a tenant with existing proof/run history and decide whether separate freshness semantics are needed before launch.
2. Validate the new integration sync fairness controls under noisy-tenant load and decide whether compliance/remediation workers need the same treatment before launch.
3. Verify the migration-safe path on a tenant that has not already been manually upgraded to `c2d3e4f5a6b7`.
4. Audit and retire server legacy compatibility code that no longer has live value, especially integration-secret and device-auth fallbacks.

## Residual Verification Gaps

- Local cross-tenant fairness regressions now exist for integration sync claiming, but no live production-like backlog evidence exists yet.
- Default-tenant live smoke now passes for the passive proof routes, but no production-like evidence exists yet on a tenant with existing proof/run history after the passive-read fix.
- No live production-like measurement exists yet for the new dependency-ref invalidation path under large tenant cardinality, even though regression tests and migration validation now pass.
- DB Check has now verified the migration-safe build on an already-upgraded tenant; a pre-head tenant still needs to prove the no-DDL-owner path end to end.
