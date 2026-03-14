# Remediation Recommendation Relevance - 2026-03-14

- Component: `server remediation recommendation synthesis`
- Scope:
  - `server/src/baseliner_server/api/v1/admin/integrations.py`
  - `server/src/baseliner_server/services/incident_center.py`
  - `ui/src/components/admin/TenantIntegrationsPanel.tsx`

## Problem

- Insight and incident remediation suggestions could fall back to unrelated recent policies/playbooks when no direct match existed.
- This made operator-facing recommendations look authoritative even when they were effectively guesses.
- Concrete failure mode:
  - a package-specific failure such as `Cisco.Webex` uninstall could surface an unrelated remediation suggestion like `Mozilla.Firefox` if Firefox happened to be a recent policy/playbook.

## Direction

- Stop returning low-confidence fallback recommendations for:
  - integration insight recommended policies
  - incident-center remediation recommendations
- Keep only direct match paths:
  - package match
  - explicit control match where the signal is not already software-specific
  - explicit incident binding/resource match
- Stop auto-selecting the first “recommended” policy in the integrations remediation modal.

## Verification

- `ENV=test PYTHONPATH=/opt/baseliner/server/src /opt/baseliner/.venv/bin/pytest -q server/tests/test_admin_integrations_api.py server/tests/test_incident_center_api.py`
- Named regression coverage:
  - `test_defender_insight_recommended_policies_and_remediation`
  - `test_integration_remediation_modal_requires_explicit_selection_when_no_match_exists`
- `/opt/baseliner/.venv/bin/ruff check server/src/baseliner_server/api/v1/admin/integrations.py server/src/baseliner_server/services/incident_center.py server/tests/test_admin_integrations_api.py server/tests/test_incident_center_api.py`
- `python3 -m py_compile server/src/baseliner_server/api/v1/admin/integrations.py server/src/baseliner_server/services/incident_center.py server/tests/test_admin_integrations_api.py server/tests/test_incident_center_api.py`
- `npm --prefix /opt/baseliner/ui run build`
- `npm --prefix /opt/baseliner/ui run test -- --run src/components/admin/TenantIntegrationsPanel.test.tsx`

## Result

- Integration insights now return no recommendation when the system cannot justify a direct policy match.
- Incident Center no longer suggests unrelated recent remediation playbooks for failed-run incidents.
- The integrations remediation modal requires explicit operator selection instead of preselecting the first suggestion.
- When no direct recommendation exists, the integrations remediation modal now says so explicitly before offering manual policy selection.

## Review Loop Outcome

- Claude’s remaining launch-critical callout was the silent no-match remediation modal state. That is now fixed in `ui/src/components/admin/TenantIntegrationsPanel.tsx` and covered by `test_integration_remediation_modal_requires_explicit_selection_when_no_match_exists`.
- Gemini surfaced one separate real blocker that was not part of the original fallback-removal fix:
  - insight remediation currently falls back to all active tenant devices when the operator leaves the target list empty and the insight has no `matched_device_ids` evidence, even though the UI promises affected-device targeting
- Current state for this batch:
  - fallback-removal correctness is improved
  - no-match operator transparency is improved
  - insight remediation now fails closed with `400 Insight has no matched devices; select target devices explicitly.` when neither explicit targets nor evidence-backed matched devices exist
  - finding remediation still keeps the explicit “empty means all active devices” behavior
  - the new helper logic also avoids widening to all active devices when a target list is present but every supplied ID is invalid

## Follow-up Fix

- `BUG-20260314-003` fix:
  - `_apply_policy_remediation(...)` now distinguishes between:
    - explicit/derived target scope present
    - no target scope present but “all devices” is allowed
    - no target scope present and the caller must fail closed
  - `remediate_integration_insight(...)` now passes `allow_all_devices_if_empty=False`
  - `remediate_integration_finding(...)` still passes `allow_all_devices_if_empty=True`
  - regression added:
    - `test_defender_insight_remediation_requires_matched_or_explicit_target_devices`

## Verification Addendum

- Passed after the insight-targeting fix:
  - `/opt/baseliner/.venv/bin/ruff check server/src/baseliner_server/api/v1/admin/integrations.py server/tests/test_admin_integrations_api.py server/tests/test_incident_center_api.py`
  - `python3 -m py_compile server/src/baseliner_server/api/v1/admin/integrations.py server/tests/test_admin_integrations_api.py server/tests/test_incident_center_api.py`
  - `git diff --check -- server/src/baseliner_server/api/v1/admin/integrations.py server/tests/test_admin_integrations_api.py BUGS.md TODO.md docs/status/remediation-recommendation-relevance-2026-03-14.md ops/coordination/review-results/2026-03-14-remediation-recommendation-relevance-gemini.md ops/coordination/review-results/2026-03-14-remediation-recommendation-relevance-synthesis.md`
- Still pending in this shell:
  - clean pytest completion for the new server regression slice; the local harness repeatedly duplicated long-running pytest invocations
