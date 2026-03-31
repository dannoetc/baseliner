## DB Check Queue And Agent Release Rollout

- Date: `2026-03-31`
- Instance: `inst-783131dc`
- Tenant: `b1002faf-9dae-4f94-a233-e9d51224d0aa`

### Included Fixes

- Incident Center remediation queue items now close out after success even when the operator previously approved the row.
- Devices `Upgrade agent` now prefers the active release instead of retaining an inactive stale selection such as `0.18.3`.
- The release also carries the already-validated feed publish permission fix and remediation retry-evidence fix so DB Check does not regress those paths.

### Verification Basis

- Server regressions:
  - `server/tests/test_prepare_agent_release_script.py`
  - `server/tests/test_remediation_automation.py`
  - `server/tests/test_incident_center_api.py -k approved_queue_item_completes_after_playbook_success`
- UI regressions:
  - `ui/src/pages/DevicesPage.test.ts`
  - `npm --prefix /opt/baseliner/ui run build`

### Live Follow-Up

- After rollout, reconcile the already-stuck approved queue row for playbook run `73b7849f-06a2-49b7-b816-8721609dbb0a` because successful historical rows will not self-close retroactively.
- Validate the Devices `Upgrade agent` picker on DB Check now defaults to the active `0.19.1` release.
