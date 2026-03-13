# Component Review Synthesis

- Synthesized by: `codex`
- Date: `2026-03-12`
- Component: `server`
- Source packet: `ops/coordination/review-packets/2026-03-12-server.md`
- Inputs:
  - Claude review: `ops/coordination/review-results/2026-03-12-server-claude.md`
  - Gemini review: `ops/coordination/review-results/2026-03-12-server-gemini.md`
  - Codex local validation:
    - `server/src/baseliner_server/services/compliance_reports.py`
    - `server/src/baseliner_server/api/v1/admin/incident_center.py`
    - `server/src/baseliner_server/services/incident_center.py`
    - `server/src/baseliner_server/services/incidents.py`
    - `server/src/baseliner_server/services/policy_cache.py`
    - `server/src/baseliner_server/api/v1/admin/_common.py`
    - `server/src/baseliner_server/services/integration_sync.py`
    - `server/src/baseliner_server/api/deps.py`

## Accepted Findings

| ID | Type | Severity | Summary | Owner artifact |
|---|---|---|---|---|
| A-01 | `bug` | `S2` | Compliance scorecard/trend read paths can fall back to unbounded live snapshot computation (`per_page=100000`) when precomputed reporting data is missing. | `BUG-20260312-006` |
| A-02 | `bug` | `S2` | Incident-center GET paths perform write-on-read synthesis and UPSERTs before returning data. | `BUG-20260312-007` |
| A-03 | `risk` | `S2` | Worker fairness is still only partially solved: integration sync now has tenant-aware claim ordering, but live backlog proof is still missing and compliance/remediation workers do not yet have equivalent tenant-aware fairness. | `TODO.md` |
| A-04 | `risk` | `S3` | Policy cache freshness and invalidation previously relied on expensive DB joins and JSON document scans; dependency refs and invalidation timestamps are now in place, but large-tenant live evidence is still missing and cache invalidation remains structurally expensive in some paths. | `TODO.md` |
| A-05 | `improvement` | `S3` | Legacy compatibility branches remain on hot auth/remediation/integration-secret surfaces without a time-bounded removal plan or full operator visibility when fallback paths are still in use. | `TODO.md` |
| A-06 | `bug` | `S2` | Proof-of-control records/windows endpoints were still triggering inline proof materialization on normal reads; the local passive-read fix is now in place, but live verification is still pending. | `BUG-20260313-001` |
| A-07 | `bug` | `S3` | Manual integration sync claims previously leased jobs without transitioning them to `running`, creating a claim-state mismatch on the tenant-admin fast path. | `BUG-20260313-002` |

## Rejected / Merged Items

| Input ID | Disposition | Reason |
|---|---|---|
| C-00 | `obsolete` | Claude review completed on `2026-03-13`, so the earlier quota-reset process gap no longer applies. |
| F-04 | `merged` | Merged into `A-04` with the policy invalidation scan issue because both point to the same scaling problem: expensive invalidation/freshness mechanics. |
| F-05 | `merged` | Merged into `A-04` for the same reason. |
| D-01 | `accepted` | Tracked as a must-document launch gap in the server status snapshot and `TODO.md`. |
| T-01 | `accepted` | Folded into the explicit fairness validation backlog item in `TODO.md`. |
| Claude F-02 | `merged` | Merged into `A-06` because the materializer's unbounded proof/exposure scans are part of the same proof read-path problem. |
| Claude F-03 | `merged` | Merged into `A-05`; global stub-mode scope is a launch-risky compatibility/gating issue rather than a distinct correctness bug in the current code path. |
| Claude F-04 | `merged` | Merged into `A-05`; legacy integration-secret fallback remains intentionally supported but still lacks strong operator-visible deprecation signals. |
| Claude F-05 | `merged` | Folded into `A-04` as a lower-severity cache invalidation scalability follow-up. |
| Claude F-06 | `merged` | Folded into `A-06`; single-record exposure lookups are another manifestation of proof read-path overfetch. |
| Claude F-08 | `accepted` | Tracked and fixed as `BUG-20260313-002`. |
| Claude F-09 | `merged` | Merged into `A-05`; legacy device auth migration still writes on an auth hot path and should be time-bounded or removed. |
| Claude F-10 | `rejected_for_now` | Credible but lower-priority than the accepted launch and scale findings already tracked; keep out of the primary synthesis until it becomes operationally relevant. |
| Claude D-03 | `obsolete` | `docs/status/open-risks.md` was updated during the fairness implementation work to reflect the completed integration-sync mitigation and remaining verification gap. |

## Documentation Completeness

- Operator docs:
  - `server/README.md` now explains current integration-sync fairness behavior, but it still does not document proof-of-control read-path materialization cost, worker topology guidance by role, or legacy integration-secret fallback visibility.
- Workflow/runbook coverage:
  - No durable runbook explains what operators should expect when proof materialization is stale, delayed, or intentionally backgrounded.
- Architecture context:
  - Legacy compatibility layers (`devices.auth_token_hash` fallback, remediation legacy payload merging, integration legacy-fallback key state) are observable in code but not time-bounded in docs or surfaced well enough to operators.
- Known-gap tracking:
  - queue starvation and stub-mode concerns remain tracked in `docs/status/open-risks.md`; the merged review adds the proof-specific read-path issue and narrows residual fairness risk to non-integration workers plus live validation.

## Signoff State

- Status: `reviewed_pending_fix`
- Required next actions:
  - remove or bound the live compliance fallback on admin/report read paths
  - remove incident-center write-on-read materialization
  - live-verify the new passive proof-of-control read behavior and decide whether separate freshness semantics are needed before launch
  - validate the new tenant-aware integration-worker claim ordering under production-like noisy-tenant load and decide whether compliance/remediation workers need the same treatment before launch
  - replace global policy document scans with explicit dependency tracking or lighter invalidation signals
  - time-bound and instrument the remaining integration/device auth compatibility fallbacks
- Live verification still required:
  - production-like latency and DB-load checks for compliance scorecard/trend paths with missing snapshot jobs
  - production-like incident-center load checks with realistic incident volumes
  - production-like proof-of-control route latency under existing tenant run history
  - multi-tenant fairness validation for integration worker throughput and backlog age

## Roadmap Placement

- Must fix before launch:
  - `A-01`
  - `A-02`
  - `A-06`
- Must document before launch:
  - worker fairness limitations
  - reporting freshness/pending behavior
  - compatibility/fallback surfaces that remain intentionally supported
- Should improve before scale:
  - `A-03`
  - `A-04`
  - `A-05`
- Post-launch candidates:
  - none from this review wave yet
