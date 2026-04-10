# Compliance Engine Current-State Spec

Last updated: `2026-04-09`
Owner: `codex`
Status: `current_state`

## Purpose

This document compiles Baseliner's currently implemented compliance engine.

It is a current-state spec, not a roadmap. It describes what the repo does today across:

- baseline pack control mapping
- live compliance snapshot computation
- exception and waiver handling
- reporting jobs and cached report families
- proof-of-control materialization and export

Sections marked as limits or not-yet behavior describe current product boundaries. Confirmed defects belong in `BUGS.md`.

## Product Definition

Baseliner's compliance engine is a control-oriented layer built on top of desired-state policy runs.

Today it consists of four linked capabilities:

1. Control mapping
   - Baseline packs map policy resources to one or more framework controls.
   - Control metadata is normalized and indexed so the system can answer control-level questions from run/resource results.

2. Control posture computation
   - The server derives control and device posture from the latest relevant `RunItem` for each mapped resource.
   - This powers the Compliance page and the live/fallback reporting paths.

3. Exception-aware reporting
   - Approved compliance exceptions can override device/control posture to `waived`.
   - Background jobs materialize reusable report snapshots and monthly audit/export artifacts.

4. Proof-of-control timeline
   - Historical run outcomes are transformed into immutable proof records and exposure windows.
   - Proof exports package that timeline into ZIP artifacts for audit review.

## What Is In Scope Today

- Baseline packs implemented as `Policy` documents with resource-level `controls`
- Normalized `PolicyResourceControl` mappings
- Seeded control catalog and starter/generated baseline packs
- Tenant-scoped compliance snapshots by baseline pack
- Control filtering by framework and severity
- Device scoping by explicit device list or dynamic/static device group
- Exception creation, approval, and revocation
- Background compliance snapshot jobs
- Background monthly audit export jobs
- Scorecard, trend, and waiver-aging report families
- Proof-of-control record and exposure-window APIs
- Proof-of-control export bundles
- Compliance UI drilldown, remediation queueing, exception workflow, and proof window view

## What Is Explicitly Not In Scope Yet

- Native external-assessor workflow management
- Multi-step evidence review/attestation workflow
- Ingest-time proof materialization during run write path
- Rich audit-package authoring beyond the current bundle layout
- First-class framework-specific scoring models beyond the current pass-rate and status aggregation

## Capability Model

### 1. Baseline Pack and Control Mapping

Baseline packs are regular policies that carry control metadata on resources.

Current behaviors:

- `controls` are declared per policy resource in the policy document.
- Each control item is normalized to:
  - `framework`
  - `control_id`
  - `title`
  - `severity`
- Valid controls are indexed into `PolicyResourceControl`.
- Snapshot and proof code resolve controls from:
  - the stored mapping index
  - the policy snapshot attached to a run
  - reported control payloads on run items

Primary modules:

- `server/src/baseliner_server/services/compliance_controls.py`
- `server/src/baseliner_server/core/policy_validation.py`
- `server/src/baseliner_server/services/policy_dependencies.py`

### 2. Live Compliance Snapshot

The compliance snapshot answers:

- which controls are compliant, noncompliant, waived, or unknown
- which devices are at risk for each control
- what the latest evidence id and evidence timestamp are per device/control
- how far each control has progressed through closure stages

Current computation model:

- Resolve all resources mapped to the selected baseline pack.
- Resolve the controls attached to those resources.
- Load the latest qualifying `RunItem` per device/resource before `as_of`.
- Fold resource state into device-control state:
  - `noncompliant` if any mapped resource is noncompliant
  - `compliant` if all observed mapped resources are compliant
  - `unknown` otherwise
- Apply approved exceptions when `include_exceptions=true`.
- Aggregate control and device summaries plus totals.

Freshness model:

- `/compliance` snapshot requests compute directly from run history.
- Report-family endpoints use precomputed snapshots when available and fall back to placeholder or live-fallback behavior depending on the report family and environment.

Primary module:

- `server/src/baseliner_server/services/compliance.py`

### 3. Exceptions and Waivers

Exceptions are device- or baseline-pack-scoped override records used to mark otherwise noncompliant controls as waived.

Current behaviors:

- Exceptions are created against:
  - a baseline pack
  - framework/control id
  - either all devices or a specific device
- Operators can approve or revoke exceptions.
- Approved, unexpired exceptions participate in snapshot evaluation.
- Waiver-aging reporting summarizes active approved exceptions by age bucket and control.

Primary data model:

- `ComplianceException`

### 4. Reporting Jobs and Cached Report Families

Baseliner separates the interactive Compliance page from longer-lived report artifacts.

Current jobs:

- `snapshot`
  - materializes a filtered compliance snapshot into a `ComplianceJob.result_payload`
- `monthly_export`
  - builds a ZIP audit bundle and persists an `EvidenceExport`

Worker/runtime model:

- `ComplianceJobWorker` polls for pending jobs.
- Claiming is tenant-head based and biased toward least-recently-served tenants.
- Daily reporting backfill can enqueue missing snapshots.

Primary modules:

- `server/src/baseliner_server/services/compliance_jobs.py`
- `server/src/baseliner_server/services/compliance_worker.py`
- `server/src/baseliner_server/services/compliance_reports.py`
- `server/src/baseliner_server/services/report_materialization.py`
- `server/src/baseliner_server/services/report_cache.py`

### 5. Proof of Control

Proof of control preserves historical closure evidence beyond the current live snapshot.

Current model:

- `ProofRecord`
  - immutable audit event derived from a control-mapped run item
- `ExposureWindow`
  - interval representing time between first observed noncompliance and remediation/closure

Materialization rules:

- Noncompliant items open or extend exposure windows.
- Closing items close an existing open window when present.
- Same-run detect-and-remediate items now synthesize a remediated exposure window even if no prior open window exists.
- Existing remediated proof records without exposure windows are backfilled on the next materialization/export call.

Important current behavior:

- Proof materialization is lazy.
- The normal proof list endpoints are passive by default.
- Materialization happens when:
  - `materialize=true` is passed to proof list endpoints
  - proof export creation runs

Primary module:

- `server/src/baseliner_server/services/proof_of_control.py`

## Architecture

### Server Modules

Primary API surface:

- `server/src/baseliner_server/api/v1/compliance.py`

Primary engine modules:

- `server/src/baseliner_server/services/compliance.py`
- `server/src/baseliner_server/services/compliance_controls.py`
- `server/src/baseliner_server/services/compliance_jobs.py`
- `server/src/baseliner_server/services/compliance_reports.py`
- `server/src/baseliner_server/services/compliance_worker.py`
- `server/src/baseliner_server/services/proof_of_control.py`

Supporting shared modules:

- `server/src/baseliner_server/services/report_export_storage.py`
- `server/src/baseliner_server/services/report_materialization.py`
- `server/src/baseliner_server/services/report_cache.py`
- `server/src/baseliner_server/services/evidence.py`

### UI Modules

Primary UI surfaces:

- `ui/src/pages/CompliancePage.tsx`
- `ui/src/lib/api.ts`

The current Compliance UI supports:

- baseline-pack selection
- framework/severity filtering
- control summary table
- control drilldown with mapped resources and device evidence
- exception request/approval/revocation
- remediation queueing through `trigger_run`
- proof-of-control window inspection
- ad hoc proof export generation

## Data Model

### `Control`

Curated control catalog row used for seeding and reusable metadata.

### `PolicyResourceControl`

Normalized index of which resource in a policy maps to which framework/control id.

### `ComplianceException`

Approved or pending waiver/exception record used to override snapshot posture.

Key behaviors:

- scoped to baseline pack + control
- optionally device-specific
- supports expiry and revocation

### `ComplianceJob`

Queued background work item for compliance reporting.

Current types:

- `snapshot`
- `monthly_export`

### `EvidenceExport`

Stored export artifact metadata.

Current compliance-related uses:

- monthly audit pack export
- proof-of-control export

### `ProofRecord`

Immutable control event derived from run history.

Stored fields include:

- run and run-item linkage
- device and baseline-pack identity
- framework/control metadata
- resource scope
- event timestamp
- pre/post/remediation/validation payloads
- raw evidence snapshot

### `ExposureWindow`

Interval summary for a control/resource/device scope.

Stored fields include:

- opening and closing timestamps
- latest linked proof record
- open/remediated/waived status
- derived duration seconds

## Runtime Flows

### Flow 1: Author and Index a Baseline Pack

1. A policy document is created or updated with resource-level `controls`.
2. Policy validation normalizes the document.
3. `sync_policy_resource_controls(...)` updates the control/resource index.
4. Compliance snapshot and proof services can now resolve control mappings efficiently.

### Flow 2: Produce Control Posture from Runs

1. The agent reports `Run` and `RunItem` results.
2. Compliance snapshot selects the latest relevant run item per device/resource.
3. Resource state folds into device-control posture.
4. Device-control posture folds into control summary counts.
5. Approved exceptions convert matching results to `waived`.

### Flow 3: Materialize Reporting

1. A snapshot or export job is enqueued.
2. The compliance worker claims work with tenant-aware fairness.
3. The worker computes snapshot or export output.
4. The result is stored on the job row or in `EvidenceExport` storage.

### Flow 4: Materialize Proof of Control

1. Proof service scans historical `Run` and `RunItem` rows for `Run.kind='apply'`.
2. Controls are resolved for each run item.
3. A proof record is created when the item represents:
   - noncompliance
   - remediation closure
   - validation closure
4. Exposure windows are opened, extended, closed, or backfilled.
5. Proof export packages:
   - `proof_of_control.csv`
   - `proof_records.json`
   - `manifest.json`

## API Surface

### Live Snapshot and Exceptions

- `GET /api/v1/tenants/{tenant_id}/baseline-packs/{baseline_pack_id}/compliance-snapshot`
- `POST /api/v1/tenants/{tenant_id}/baseline-packs/{baseline_pack_id}/exceptions`
- `GET /api/v1/tenants/{tenant_id}/baseline-packs/{baseline_pack_id}/exceptions`
- `POST /api/v1/tenants/{tenant_id}/baseline-packs/{baseline_pack_id}/exceptions/{exception_id}/approve`
- `POST /api/v1/tenants/{tenant_id}/baseline-packs/{baseline_pack_id}/exceptions/{exception_id}/revoke`

### Jobs

- `POST /api/v1/tenants/{tenant_id}/compliance/jobs/snapshot`
- `POST /api/v1/tenants/{tenant_id}/compliance/jobs/monthly-export`
- `GET /api/v1/tenants/{tenant_id}/compliance/jobs`
- `GET /api/v1/tenants/{tenant_id}/compliance/jobs/{job_id}`
- `POST /api/v1/tenants/{tenant_id}/compliance/jobs/{job_id}/retry`

### Report Families

- `GET /api/v1/tenants/{tenant_id}/reports/compliance/scorecard`
- `GET /api/v1/tenants/{tenant_id}/reports/compliance/device-posture-trend`
- `GET /api/v1/tenants/{tenant_id}/reports/compliance/waiver-aging`
- `GET /api/v1/tenants/{tenant_id}/reports/summary`

### Proof of Control

- `GET /api/v1/tenants/{tenant_id}/proof-of-control/records`
- `GET /api/v1/tenants/{tenant_id}/proof-of-control/windows`
- `GET /api/v1/tenants/{tenant_id}/proof-of-control/records/{proof_record_id}`
- `POST /api/v1/tenants/{tenant_id}/proof-of-control/exports`
- `GET /api/v1/tenants/{tenant_id}/proof-of-control/exports`
- `GET /api/v1/tenants/{tenant_id}/proof-of-control/exports/{export_id}`
- `GET /api/v1/tenants/{tenant_id}/proof-of-control/exports/{export_id}/download`

## Freshness and Read-Path Semantics

Current read-path rules are intentionally mixed:

- Compliance snapshot:
  - computed from current run history on request
- Compliance report families:
  - prefer precomputed job output
  - may return `building`, `cached`, `precomputed`, or `live_fallback` states depending on report family and environment
- Proof list endpoints:
  - passive by default
  - only materialize when explicitly requested
- Proof export creation:
  - always materializes before building the bundle

This split exists to keep the interactive page responsive while preserving heavier report/export work as explicit background or export operations.

## Export Shapes

### Monthly Audit Pack

Monthly export jobs build an audit ZIP through `build_monthly_audit_pack(...)` and persist artifact metadata in `EvidenceExport`.

### Proof-of-Control Export

Proof export bundles currently contain:

- `proof_of_control.csv`
  - exposure-window-oriented audit summary
- `proof_records.json`
  - detailed immutable proof events
- `manifest.json`
  - bundle metadata and filter context

## Current Limits

- Proof materialization still happens lazily instead of at run-ingest time.
- Exposure timing is bounded by Baseliner's observed run history, not absolute real-world drift start.
- Compliance scoring is status-aggregation based, not framework-native scoring.
- Report freshness differs by surface and must be interpreted from response metadata.
- The Compliance UI exposes proof windows and exports, but report-history management is still lighter than the other reporting surfaces.

## Verification Anchors

Useful regression anchors for the current implementation:

- `server/tests/test_compliance_reports_api.py`
- `server/tests/test_compliance_jobs_and_policy_validation.py`
- `server/tests/test_compliance_reporting_scheduler.py`
- `server/tests/test_compliance_api.py`
- `server/tests/test_generate_baseline_compliance_packs.py`

Useful operational references:

- `docs/status/proof-of-control-v1.md`
- `docs/status/compliance-ui-2026-03-10.md`
- `docs/status/review-server-2026-03-12.md`
- `BUGS.md`
