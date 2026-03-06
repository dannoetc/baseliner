# Defender Deep Integration Status

- Date: 2026-03-06 UTC
- Scope: tenant-side Defender software insights

## Implemented

- Added a first-class tenant `defender` sync branch using Microsoft Defender for Endpoint app-only credentials.
- Added Defender machine and software-vulnerability normalization into:
  - `tenant_integration_assets`
  - `tenant_integration_findings`
  - new `tenant_integration_insights`
- Added actionable insight APIs for:
  - listing insights
  - recommended policies
  - accept
  - dismiss
  - remediate
- Added tenant UI support for reviewing and remediating insights.
- Added Incident Center `Insights` coverage for integration-backed external signals so operators can triage Defender telemetry from the command deck.
- Insight remediation now defaults to matched affected Baseliner devices when that evidence exists.
- Manual tenant sync requests now self-execute inline when the requested job is still pending, so `Sync now` does not depend on a separate integration worker being present.
- Tenant Kubernetes provisioning and image refresh now materialize a dedicated `integration-worker` deployment so scheduled/background sync does not depend on embedded API workers.

## Current Behavior

- Defender focuses on software update/vulnerability insights first.
- Known software such as Google Chrome, Microsoft Edge, Mozilla Firefox, 7-Zip, and Notepad++ can map to `winget.package` recommendations.
- Recommendation quality is best when the tenant already has active policies managing the mapped package.

## Validation Evidence

- `server/tests/test_admin_integrations_api.py` covers:
  - stub Defender sync producing Chrome insight
  - recommended-policy lookup for insight remediation
  - insight remediation
  - accept/dismiss lifecycle
- manual sync endpoint now returning completed sync state for stub-backed providers
- `ui/src/pages/IncidentCenterPage.test.tsx` covers the Incident Center external-signal render path.
- `control-plane/tests/test_kubernetes_provisioning.py` covers integration-worker provisioning and refresh rollout.
- `ui` typecheck/build passes with the new insights workflow.

## Remaining Gaps

- Live tenant validation against Defender production APIs is still required outside stub mode.
- Current insight recommendations prefer existing policies; automatic suggested-policy creation is not implemented yet.
- Posture/misconfiguration insights such as tamper protection or ASR gaps are not implemented in this slice.
- Existing production tenants need one refreshed rollout to materialize the new `integration-worker` deployment if they were provisioned before this change.
