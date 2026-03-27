# Incident Center Queue Convergence

Date: `2026-03-27`
Owner: `codex`

## What changed

- Incident cards on the triage board are now selectable with checkbox-based bulk actions for acknowledge, assign, suppress, and resolve.
- The triage view now includes an `Action State` rail that keeps approval, failed, queued/running, and recently closed queue items visible beside the selected incident context.
- Queue cards now explain:
  - what action is being requested
  - which target is affected
  - who requested it
  - why it needs operator attention
- Resource and workflow labels are normalized for operator readability.
  - Examples: `device.health -> Device Health`, `in_progress -> In Progress`
- `New Remediation` now starts from selected incident or recommendation context when available, instead of forcing raw resource entry in the common path.

## Files

- `server/src/baseliner_server/api/v1/admin/incident_center.py`
- `server/src/baseliner_server/schemas/incident_center.py`
- `server/tests/test_incident_center_api.py`
- `ui/src/lib/api.ts`
- `ui/src/pages/IncidentCenterPage.tsx`
- `ui/src/pages/IncidentCenterPage.module.css`
- `ui/src/pages/IncidentCenterPage.test.tsx`

## Verification

- `ENV=test PYTHONPATH=/opt/baseliner/server/src /opt/baseliner/.venv/bin/pytest -q server/tests/test_incident_center_api.py`
- `cd /opt/baseliner/ui && npx vitest run src/pages/IncidentCenterPage.test.tsx --reporter=basic`
- `cd /opt/baseliner/ui && npx tsc --noEmit --pretty false`
- `git diff --check`

## Remaining follow-up

- Approval items still derive some wording from queue item type rather than a fully typed remediation-intent model, so deeper approval-language cleanup can build on this without changing the new structure.
