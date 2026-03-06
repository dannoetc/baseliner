# Defender Software Insights

- Status: accepted
- Date: 2026-03-06
- Owners: engineering

## Context

Baseliner already had raw integration findings and a real Microsoft 365 tenant sync path, but the separate `defender` provider was not a first-class tenant integration. That meant Defender-specific telemetry could not produce normalized, operator-actionable remediation recommendations in Baseliner.

The first concrete user need is software remediation. Example: Microsoft Defender for Endpoint reports that Google Chrome is out of date, and Baseliner should turn that into a ranked recommendation with device targeting and policy assignment.

## Decision

Defender remains a separate provider from `microsoft365`.

The first Defender implementation slice is software-first:
- ingest Defender machine and machine-vulnerability telemetry
- normalize raw rows into Baseliner integration assets and findings
- aggregate those findings into a new `tenant_integration_insights` layer
- drive operator actions from insights, not from raw telemetry rows alone

Insights store:
- affected asset/finding counts
- software identity and recommended version
- recommended action metadata such as `winget.package` mappings
- matched Baseliner device IDs for targeted remediation

The initial actionable path is:
- recommend existing policies that already manage the mapped package
- allow tenant admins to accept, dismiss, or remediate the insight
- default insight remediation to the matched affected devices instead of all active devices

## Consequences

Positive:
- Defender telemetry is now operator-focused instead of raw-row-focused.
- Software issues like outdated Chrome can map directly to Baseliner remediation workflows.
- Findings remain available for drill-down, while insights provide the top-level work queue.

Tradeoffs:
- The first phase is intentionally narrower than full Defender posture/incident parity.
- Recommendation quality depends on curated software mappings and existing policy inventory.
- Live Defender API behavior still needs tenant-by-tenant verification outside stub mode.

## Alternatives Considered

Fold Defender into `microsoft365`:
- rejected because Graph/Intune inventory and Defender TVM telemetry have different API surfaces, auth expectations, and operator workflows.

Keep only raw findings:
- rejected because raw rows do not give Baseliner an opinionated remediation surface.

Create generic cross-provider insights first:
- deferred because Defender software remediation is the highest-value concrete path and establishes the insight model.

## Revisit Trigger

Revisit this ADR when:
- Defender posture or misconfiguration telemetry is added
- Baseliner starts generating new remediation policies instead of only recommending existing ones
- `microsoft365` and `defender` need unified Microsoft operator workflows at the UI level
