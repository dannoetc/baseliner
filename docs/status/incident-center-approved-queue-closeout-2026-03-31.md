## Incident Center Approved Queue Closeout

- Date: `2026-03-31`
- Scope: `incident center remediation queue reconciliation`
- Tenant evidence: `DB Check`, tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa`

### Summary

- Approved remediation queue items could remain visible as active work after the linked playbook run had already succeeded.
- The live reproduction was the queue row for playbook run `73b7849f-06a2-49b7-b816-8721609dbb0a`, which stayed `approved` even though the run had already reached `succeeded`.

### Root Cause

- `sync_queue_item_for_playbook_run(...)` only completed rows whose queue status was `pending`.
- After an operator approved a remediation, the queue status became `approved`, so the success reconciliation path stopped matching that row.

### Change

- `server/src/baseliner_server/services/incident_center.py`
  - successful playbook reconciliation now closes queue rows in `pending` or `approved`
- `server/tests/test_incident_center_api.py`
  - regression test covers approved queue item closeout after playbook success

### Verification

- `ENV=test PYTHONPATH=/opt/baseliner/server/src /opt/baseliner/.venv/bin/pytest -q server/tests/test_incident_center_api.py -k approved_queue_item_completes_after_playbook_success`

### Next Step

- Roll this server fix to DB Check so the live queue stops showing approved items as active after successful remediation completion.
