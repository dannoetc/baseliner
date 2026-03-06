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
- Insight remediation now defaults to matched affected Baseliner devices when that evidence exists.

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
- `ui` production build passes with the new insights workflow.

## Remaining Gaps

- Live tenant validation against Defender production APIs is still required outside stub mode.
- Current insight recommendations prefer existing policies; automatic suggested-policy creation is not implemented yet.
- Posture/misconfiguration insights such as tamper protection or ASR gaps are not implemented in this slice.
