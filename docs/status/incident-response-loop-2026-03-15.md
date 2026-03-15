# Incident Response Loop Status

Date: `2026-03-15`
Owner: `codex`

## What changed

- Incident ownership is now member-backed in Dashboard and Incident Center.
  - API writes require `assignee_user_id`.
  - API reads return compatibility `assignee` labels plus `assignee_user_id`, `assignee_display_name`, and `assignee_email`.
- Dashboard Pulse now carries a shared `response_items` strip so Pulse and Incident Center point at the same active response state.
- Device Detail now exposes `active_response_items` and `recent_response_timeline`, so operators can see the linked incident/remediation state without leaving the device page.
- The shell notification bell now polls `/api/v1/admin/notifications`, backed by live incident and audit data, instead of relying on local browser-only notifications.
- Integration insight package recommendations now prefer executable update policies, including `software.library_item` resources that resolve to the target package with latest-version semantics.
- Insight and finding remediations now queue follow-up `force_full_sweep` commands for affected devices so update-policy application is followed by immediate device validation.

## Verification

- `ENV=test PYTHONPATH=/opt/baseliner/server/src /opt/baseliner/.venv/bin/pytest -q server/tests/test_incident_center_api.py server/tests/test_dashboard_triage_api.py server/tests/test_admin_integrations_api.py`
- `npm --prefix /opt/baseliner/ui run build`
- `cd ui && npx playwright test --config playwright.config.ts e2e/incident-center.visual.spec.ts e2e/device-detail.visual.spec.ts`
- `/opt/baseliner/.venv/bin/ruff check` on touched server files
- `python3 -m py_compile` on touched server files
- `git diff --check`

## Remaining gap

- Notification read-state and webhook parity are not complete yet.
  - The shell now shows server-backed events.
  - Read/unread persistence and full event-type webhook emission still need a dedicated follow-up.
