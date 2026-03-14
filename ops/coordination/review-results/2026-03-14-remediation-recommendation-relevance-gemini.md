# Reviewer Output

- Reviewer: `gemini`
- Date: `2026-03-14`
- Component: `server remediation recommendation synthesis`
- Packet: `ops/coordination/review-packets/2026-03-14-remediation-recommendation-relevance.md`

## Findings

| ID | Type | Severity | Summary | Evidence | Recommended next action |
|---|---|---|---|---|---|
| F-01 | `bug` | `S2` | Insight remediation can widen from “affected devices” to all active tenant devices when `matched_device_ids` evidence is empty. | `integrations.py:1455-1466` falls back to an unfiltered active-device query when both `requested_target_device_ids` and `default_target_device_ids` are empty; the UI says “Leave empty to target the affected matched devices from this insight.” in `TenantIntegrationsPanel.tsx:1377-1383`. | Guard insight remediation so empty evidence yields zero targets or a validation error instead of tenant-wide assignment. |
| F-02 | `efficiency` | `S3` | `_recommended_policies_for_package` still has an unbounded O(N*M) policy scan. | `integrations.py:744-771` loads every active policy and scans each `resources[]` list in Python. | Move package filtering to SQL/JSONB or a denormalized policy-resource mapping. |
| F-03 | `correctness` | `S3` | Insight recommendations stop at the first matching finding, which hides additional direct matches for aggregate insights. | `_recommended_policies_for_insight` returns on the first matched finding in `integrations.py:842-850`. | Aggregate and de-duplicate matches across all insight findings, or document and hard-limit insight scope to single-resource signals. |
| F-04 | `efficiency` | `S3` | `infer_resource_for_incident` still loads all run items to find the first failure. | `incident_center.py:194-203` reads the full ordered run-item set and filters in Python. | Add SQL failure filtering and `LIMIT 1`. |
| F-05 | `correctness` | `S4` | The software guard in `_recommended_policies_for_finding` may suppress valid control-mapping remediations for non-package findings that still carry `product_name`. | `integrations.py:783-787` returns `[]` for any finding with `package_id` or `product_name`. | Revisit whether `product_name` alone should block control-based recommendations, or document the signal contract more explicitly. |
| F-06 | `ops` | `S4` | The system emits no telemetry or audit evidence when a recommendation path returns empty. | No server-side audit/logging is added on the empty recommendation paths in `integrations.py` or `incident_center.py`. | Add bounded telemetry so operators can distinguish “no direct match exists” from broken inventory mapping. |
| F-07 | `reliability` | `S4` | Finding remediation updates have no concurrency guard; concurrent remediation requests can race on the same finding evidence/status fields. | `integrations.py:2348-2372` updates the insight and linked findings without a CAS/version guard. | If this path becomes noisy in practice, add a compare-and-swap or idempotency key around the finding update block. |
| F-08 | `architecture` | `S4` | Recommendation synthesis is tightly coupled to provider-specific JSON evidence shapes with no stable normalized signal abstraction. | Matching logic depends on ad hoc `recommended_package_id`, `product_name`, `finding_ids`, and `matched_device_ids` evidence keys in `integrations.py`. | Track a longer-term normalization pass so upstream provider schema changes do not silently break recommendation relevance. |

## Improvements

| ID | Summary | Evidence | Recommended next action |
|---|---|---|---|
| I-01 | Block tenant-wide fallback for insight remediation when matched-device evidence is missing. | F-01 | Return `400` or zero-target remediation when an insight has neither explicit target devices nor usable `matched_device_ids`. |
| I-02 | Push package recommendation matching into indexed DB structures. | F-02 | Introduce JSONB indexing or a denormalized policy-resource table. |
| I-03 | Flatten multi-finding recommendations for aggregate insights. | F-03 | Aggregate and de-duplicate recommendations across all matched findings. |
| I-04 | Optimize incident resource inference to stop loading full run histories. | F-04 | Add SQL failure filtering and `LIMIT 1` to `infer_resource_for_incident`. |

## Documentation Gaps

| ID | Gap | Evidence | Recommended next action |
|---|---|---|---|
| D-01 | Operator docs do not explain that recommendation lists now fail closed and may legitimately be empty. | `docs/status/remediation-recommendation-relevance-2026-03-14.md` describes the change, but not the expected operator-facing “no match” frequency or support guidance. | Add a short operator-facing note explaining the shift from guess-based to evidence-based remediation suggestions. |

## Test Gaps

| ID | Gap | Evidence | Recommended next action |
|---|---|---|---|
| T-01 | No regression proves that an insight with empty `matched_device_ids` does not fan out to every active device. | Existing admin integration tests cover matched-device insight remediation, but not the empty-evidence case. | Add a remediation test where the insight has `matched_device_ids: []` and assert zero targeting or a validation error. |
| T-02 | No regression covers aggregate insight recommendations with multiple findings/packages. | Existing tests use a single package path or empty `finding_ids`. | Add an insight with multiple finding IDs and verify either aggregate recommendations or the explicitly documented single-match behavior. |

## Launch Judgment

- Overall judgment: `risky`
- Highest-risk unresolved issue: F-01 — the UI promises “affected matched devices,” but the backend can still select all active devices when that evidence is missing.
- Confidence level: High

## Reviewer Notes

- The no-match remediation alert added after Claude’s review fixes the prior UI truthfulness gap.
- The blast-radius problem in F-01 is independent of that UI fix and should be triaged as a separate launch blocker.
- The remaining items are mostly scale and architecture follow-ups rather than proof that the fallback-removal change itself regressed.
