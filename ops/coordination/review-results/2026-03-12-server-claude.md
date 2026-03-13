# Reviewer Output

- Reviewer: `claude`
- Date: `2026-03-13`
- Component: `server`
- Packet: `ops/coordination/review-packets/2026-03-12-server.md`

## Findings

| ID | Type | Severity | Summary | Evidence | Recommended next action |
|---|---|---|---|---|---|
| F-01 | `bug` | `S2` | Proof-of-control list/exposure endpoints trigger full `materialize_proof_of_control` on every read request | `proof_of_control.py:469-470` — `list_proof_records` calls `materialize_proof_of_control(db, ...)` by default with `materialize=True`. This scans every `Run`/`RunItem` row for the tenant ordered by `started_at` ASC on every GET. `list_exposure_windows` at line 553 does the same. `create_proof_export` at line 696 materializes a third time. | Move proof materialization to the compliance worker or a dedicated background job. Make the read endpoints `materialize=False` by default, or cache a "last materialized at" marker and skip re-materialization within a TTL. |
| F-02 | `risk` | `S2` | `materialize_proof_of_control` loads all existing `ProofRecord` rows into an in-memory set and all open `ExposureWindow` rows into a dict before scanning all runs | `proof_of_control.py:221-244` — `existing_keys` is built from `select(ProofRecord).where(...)` without pagination. At launch scale this is an unbounded full-table scan per tenant per read call. | Add incremental materialization using a high-water mark (e.g., `last_materialized_run_id`) so subsequent calls only process new runs. |
| F-03 | `risk` | `S2` | `integration_worker_stub_mode` remains a global config toggle with no per-connection or per-tenant gating | `config.py:183` — `integration_worker_stub_mode: bool = False`. `integration_sync.py:1578,1602` branch on this single flag. A misconfigured env var silently disables all live provider ingestion across all tenants. | Replace the global bool with a per-connection `force_stub` flag or a launch allowlist. Add startup log warning when `stub_mode=True` in production-like `ENV`. |
| F-04 | `risk` | `S2` | `OIDC_SECRET_KEY` legacy decrypt fallback is still active on the hot path with no deprecation signal | `integration_secrets.py:57-58` — `_candidate_keys()` silently tries `oidc_secret_key` when `integration_secret_key` fails. No log, metric, or operator visibility when the fallback fires. Operators can't tell when secrets still depend on the old key. | Emit a structured log warning and increment a metric counter when decrypt succeeds via `oidc_secret_key`. Add a config option or migration command to re-encrypt secrets under the current key. |
| F-05 | `bug` | `S3` | `invalidate_devices` in `PolicySnapshotCache` is O(n) scan of entire cache per device | `policy_cache.py:72-80` — `invalidate_device` iterates all `_entries.keys()` under lock to find matching `(tenant_id, device_id)` entries. At `max_size=5000` this is fine, but the loop is called per-device inside `invalidate_devices` at line 82-86, giving O(devices × cache_size). | Index cache entries by `(tenant_id, device_id)` in a secondary lookup dict to make invalidation O(1) per device. |
| F-06 | `risk` | `S3` | `_exposure_record_lookup` loads all `ExposureWindow` rows for the entire tenant on every single-record proof fetch | `proof_of_control.py:409-420,521` — `get_proof_record` calls `_exposure_record_lookup(db, tenant_id=...)` which is a full table scan. Same for `list_run_proof_records` at line 659. | Accept an optional `device_id`/`framework` filter to scope the lookup, or join directly in the query. |
| F-07 | `risk` | `S3` | No per-tenant or per-worker concurrency limit on compliance or remediation workers | `compliance_worker.py` and `remediation_worker.py` process batches without tenant-aware fairness. Integration sync has fairness, but compliance/remediation do not. | Apply the same head-of-line-per-tenant claiming pattern used in integration sync to compliance and remediation workers, or document the gap in `open-risks.md`. |
| F-08 | `risk` | `S2` | `claim_sync_job_by_id` sets `lease_owner` and `lease_expires_at` but does NOT set `status="running"` or `started_at` | `integration_sync.py:446-467` — Unlike `claim_next_pending_sync_job`, `claim_sync_job_by_id` only updates lease fields. The job remains `status="pending"` after claiming. If used in a manual-claim flow, the job could be double-claimed. | Set `status="running"` and `started_at=now` in the `claim_sync_job_by_id` UPDATE, matching `claim_next_pending_sync_job`. |
| F-09 | `risk` | `S3` | Device auth legacy fallback creates `DeviceAuthToken` rows inside a read-path dependency | `deps.py:886-919` — `get_current_device` does a write (`db.add(tok); db.flush()`) inside a GET-eligible auth path for devices with legacy `auth_token_hash` columns. Under load this adds latency and contention on every first request from a legacy device. | Gate the lazy token-history migration behind a `POST`-only check or move it to a background migration task. |
| F-10 | `risk` | `S3` | `list_control_mappings` issues N+1 queries for sample assets | `integration_sync.py:1930-1943` — After the grouped query, each `control_id` runs a separate `SELECT ... LIMIT 3` for sample assets. With many control_ids, this is an N+1 pattern. | Use a window function or lateral join to fetch sample assets in a single query. |

## Improvements

| ID | Summary | Evidence | Recommended next action |
|---|---|---|---|
| I-01 | Add `database_statement_timeout_ms` enforcement for report materialization and proof-of-control paths | `config.py:45-47` — the setting exists but is nullable and not enforced in the most expensive query paths (`materialize_proof_of_control`, compliance report builders). | Apply `SET statement_timeout` in session scope before heavy materialization functions to prevent runaway queries from holding connections. |
| I-02 | Gate or label non-GA stub/synthetic integration surfaces with a startup audit log line | `integration_sync.py:773-883` — `_synthetic_inventory()` and `_synthetic_defender_inventory()` are always compiled in. `open-risks.md` calls this out but no runtime guard exists. | Add an `ENV=production` guard that refuses to start if `stub_mode` is true, or emit a clear `WARN` at startup. |
| I-03 | Make `report_materialization.materialize_report_family` idempotent via cache-aware short-circuit | `report_materialization.py:95-196` — the function always runs the full builder, then calls `store_cached_report`. If a fresh cache entry exists within TTL, the expensive build is unnecessary. | Check `report_cache` before invoking the builder; return the cached payload if fresh. |
| I-04 | Add request-scoped DB session timeout for proof export generation | `proof_of_control.py:685-845` — `create_proof_export` materializes proof, lists up to 5000 exposure windows and 10000 proof records, builds a ZIP, and stores it — all in a single synchronous request with no timeout guard. | Run export generation in a background task (compliance worker or dedicated export worker) and return a 202 with a poll URL. |
| I-05 | Consolidate `_utcnow()` / `utcnow()` / `_utc_now()` helper proliferation | `integration_sync.py:45`, `device_commands.py` uses `core.time.utcnow`, `proof_of_control.py:43`, `deps.py:40` each define their own. | Not blocking but worth a cleanup pass to use `baseliner_server.core.time.utcnow` everywhere. |

## Documentation Gaps

| ID | Gap | Evidence | Recommended next action |
|---|---|---|---|
| D-01 | `server/README.md` does not document proof-of-control read-path materialization behavior or its cost | README discusses compliance read paths returning `freshness_state=building`, but proof-of-control endpoints silently materialize inline. | Add a section describing proof-of-control materialization semantics and their performance implications. |
| D-02 | No documentation of the `OIDC_SECRET_KEY` → `INTEGRATION_SECRET_KEY` migration path for existing tenants | `open-risks.md` and `BUG-20260310-009` reference the compatibility branch but there is no runbook for rotating secrets off the old key. | Write a short ops runbook under `docs/ops/` for identifying and re-encrypting secrets still using the old key. |
| D-03 | `open-risks.md` last updated 2026-03-06; worker fairness entry does not reflect the completed integration-sync fairness work | Integration sync fairness was shipped and tested (`test_integration_sync_fairness.py`) but `open-risks.md` still says "partially unverified." | Update the entry to reflect what's been verified and narrow the residual risk to compliance/remediation workers. |
| D-04 | No documented expected behavior when `claim_sync_job_by_id` is used vs. `claim_next_pending_sync_job` | The two functions have subtly different update semantics (F-08). No doc or test clarifies which paths call which. | Document the intended use case for each claim function and add a test for `claim_sync_job_by_id`'s post-claim state. |
| D-05 | `server/README.md` lists `RUN_EMBEDDED_WORKERS=false` as the production recommendation but doesn't document which worker roles are safe to co-locate and which must be isolated | Workers have different resource profiles (integration sync does external HTTP, compliance does heavy DB queries). | Add a topology recommendation section mapping worker roles to deployment concerns. |

## Test Gaps

| ID | Gap | Evidence | Recommended next action |
|---|---|---|---|
| T-01 | No test exercises `materialize_proof_of_control` at scale or measures its query count | The function does unbounded scans; no test validates that it's idempotent or efficient with >100 runs/items. | Add a test with a populated dataset that asserts idempotency (second call creates zero new records) and check query count with SQLAlchemy event listeners. |
| T-02 | No test for `claim_sync_job_by_id` verifying post-claim job state (status, started_at) | `test_integration_sync_fairness.py` only exercises `claim_next_pending_sync_job`. | Add a unit test asserting the claimed job's status, started_at, and lease fields after `claim_sync_job_by_id`. |
| T-03 | No test verifying compliance/remediation worker fairness under multi-tenant load | Fairness tests exist only for integration sync. Compliance and remediation workers use simple `process_pending_jobs` without tenant-round-robin. | Add a fairness test or document the known gap. |
| T-04 | No test verifying that `list_proof_records` / `list_exposure_windows` with `materialize=True` handles concurrent calls safely | The materialize-on-read pattern could produce duplicate rows under concurrent requests. The `IntegrityError` catch exists but is untested. | Add a test that calls `list_proof_records` concurrently from two threads and asserts no unhandled exceptions or duplicate records. |
| T-05 | No test for the legacy device auth token migration path in `get_current_device` | `deps.py:886-919` lazily creates `DeviceAuthToken` rows for legacy devices, but no test exercises this path or verifies the created token's state. | Add a test with a device that has only `auth_token_hash` set (no `DeviceAuthToken` row) and verify the lazy migration behavior. |

## Launch Judgment

- Overall judgment: `risky`
- Highest-risk unresolved issue: Proof-of-control read endpoints trigger unbounded full-table materialization on every GET (F-01, F-02). At launch tenant scale with even moderate run history, this will cause visible latency spikes and DB pressure on the API process.
- Confidence level: High for the findings above; medium for scale-dependent risk severity (depends on actual tenant run/item volume at launch).

## Reviewer Notes

- Integration sync fairness is well-implemented and tested — the round-robin claiming with `excluded_tenant_ids` and least-recently-served bias is solid. The gap is that compliance and remediation workers don't have equivalent fairness.
- The `claim_sync_job_by_id` status inconsistency (F-08) could cause a subtle double-claim race in manual trigger flows. This should be a quick fix.
- The OIDC_SECRET_KEY fallback (F-04) is security-adjacent: it works correctly but makes key rotation unverifiable. Operators can't tell whether all secrets have been migrated.
