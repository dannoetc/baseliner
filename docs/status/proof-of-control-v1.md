# Proof of Control V1

- Date: `2026-03-08`
- Status: `implemented in backend + admin UI, pending broader operational rollout`
- Owner: `codex`

## Current Shape

- Added immutable proof records and exposure windows to preserve control-failure history beyond live device or policy lifecycle.
- Added tenant-scoped proof APIs under `/api/v1/tenants/{tenant_id}/proof-of-control/*`.
- Enriched existing admin surfaces:
  - Compliance page now shows exposure windows and proof export actions.
  - Run detail now shows proof records for the selected run.
  - Incident Center now shows exposure timing and proof context in incident detail.

## Data Flow

- Proof records are materialized lazily from historical `Run` and `RunItem` data.
- A noncompliant run item opens or extends an exposure window.
- A subsequent compliant validation/remediation closes the active exposure window and records the duration.
- Proof exports reuse the existing export storage path and emit a ZIP containing CSV + JSON evidence.

## Known Constraints

- Proof materialization currently happens on read/export, not during run ingestion.
- Exposure windows are derived from observed run history, so intervals are exact only when the relevant noncompliant and closing runs exist in Baseliner.
- Backend verification in this environment used static compilation and service/UI smoke coverage; the repo-local pytest executable is not currently runnable from the checked-in `.ci-venv` wrapper path.
