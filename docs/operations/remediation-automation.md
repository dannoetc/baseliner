# Remediation Automation

This guide documents Baseliner's workflow automation and self-healing playbooks.

## What It Does

Baseliner can automatically react when a resource keeps failing on the same device:

- Heuristic trigger: same `resource_type + resource_id` fails repeatedly on one device.
- Default threshold: `3` failures within `24` hours.
- Action: queue a remediation playbook run for that device/resource pair.
- Guardrail: if a maintenance/audit window is active, automation is suppressed (playbook is paused).

## Trigger Path

1. Device posts a run report (`POST /api/v1/device/reports`).
2. Server stores run + run items.
3. Server evaluates repeated-failure heuristic (`enqueue_playbook_for_repeated_failures`).
4. If threshold is met and no active playbook is already running for that resource/device:
   - create `RemediationPlaybookRun` (`queued`, or `paused` if automation window is active)
   - create ordered `RemediationPlaybookStep` rows.

Notes:

- Trigger reason currently records as `heuristic_3x_24h` (name is static today).
- Automation scope is per-tenant and per-device.

## Playbook Sequence

Each playbook run executes these steps in order:

1. `retry_run` (enqueue `trigger_run` command)
2. `run_fix_script` (enqueue `run_library_script` command if configured)
3. `retry_run_validate` (enqueue second `trigger_run` command)
4. `collect_diagnostics` (enqueue `one_off` command with `op=preflight_summary`)
5. `emit_webhook` (enqueue/send `remediation.playbook` webhook event)

Step and run statuses are recorded continuously; you can inspect each step's command/run IDs and payload metadata.

## Terminal Outcomes

Common terminal reasons:

- `resource_recovered_after_retry`
- `resource_recovered_after_fix`
- `resource_still_non_compliant_after_retry`
- `resource_still_non_compliant_after_fix`
- `fix_script_not_configured`
- `fix_script_failed`
- `retry_run_command_failed`
- `post_fix_validation_command_failed`
- `retry_run_timed_out`
- `post_fix_validation_timed_out`
- `command_not_found`
- `suppressed_by_maintenance_window`
- `playbook_failed`

If remediation cannot resolve automatically, run sets:

- `human_action_required=true`
- `human_action_hint` with operator guidance.

## Data Model

Primary tables:

- `remediation_playbooks`: rule/config per resource (`fix_script_id`, `fix_params_json`, `enabled`).
- `remediation_playbook_runs`: each automation attempt.
- `remediation_playbook_steps`: ordered step execution detail.
- `automation_windows`: maintenance/audit suppression windows.
- `automation_schedules`: optional scheduled automation actions.

## API Surfaces

Policy-scoped operations:

- `GET /api/v1/admin/policies/{policy_id}/operations`
- `PUT /api/v1/admin/policies/{policy_id}/operations/resources/{resource_key}/rule`

Automation windows:

- `GET|POST /api/v1/admin/automation/windows`
- `PATCH|DELETE /api/v1/admin/automation/windows/{window_id}`

Automation schedules:

- `GET|POST /api/v1/admin/automation/schedules`
- `PATCH|DELETE /api/v1/admin/automation/schedules/{schedule_id}`

Playbooks and run control:

- `GET|POST /api/v1/admin/remediation/playbooks`
- `PATCH|DELETE /api/v1/admin/remediation/playbooks/{playbook_id}`
- `GET /api/v1/admin/remediation/playbooks/runs`
- `GET /api/v1/admin/remediation/playbooks/runs/{playbook_run_id}`
- `POST /api/v1/admin/remediation/playbooks/runs/{playbook_run_id}/resume`
- `POST /api/v1/admin/remediation/playbooks/runs/{playbook_run_id}/cancel`
- `POST /api/v1/admin/remediation/playbooks/runs/{playbook_run_id}/retry`

## UI Surfaces

Instance UI:

- `Policies -> Policy details -> Operations`:
  - resource-level auto-remediation rule management
  - playbook run history/timeline
- `Runs & Logs -> Run detail`:
  - automation suppression indicator when maintenance window is active

Admin dashboard:

- `Maintenance` panel:
  - maintenance/audit windows
  - automation schedules
  - playbook run stream and actions

## Worker Runtime

Worker class: `RemediationAutomationWorker`

Lifecycle:

- starts with app startup when `remediation_worker_enabled=true`
- each cycle:
  - processes due schedules
  - advances queued/running/paused playbook runs

Config keys (defaults):

- `REMEDIATION_WORKER_ENABLED=true`
- `REMEDIATION_WORKER_POLL_INTERVAL_SECONDS=20`
- `REMEDIATION_WORKER_BATCH_SIZE=8`
- `REMEDIATION_HEURISTIC_WINDOW_HOURS=24`
- `REMEDIATION_HEURISTIC_FAILURE_THRESHOLD=3`
- `REMEDIATION_STEP_TIMEOUT_SECONDS=900`
- `REMEDIATION_SCHEDULER_MAX_ENQUEUES_PER_CYCLE=100`

## Webhooks and Evidence

On playbook completion, Baseliner emits `remediation.playbook`.

Payload includes:

- playbook run status and terminal reason
- ordered step statuses (with step command/run references)
- diagnostics metadata (`diagnostic_meta_json`)
- run/device linkage for evidence export workflows

Related doc: `docs/operations/WEBHOOKS.md`.

## Operator Runbook (Quick)

Create/update resource rule:

```bash
curl -sS -X PUT "$BASE/api/v1/admin/policies/$POLICY_ID/operations/resources/$RESOURCE_KEY/rule" \
  -H "X-Admin-Key: $ADMIN_KEY" \
  -H "Content-Type: application/json" \
  -d '{"enabled":true,"fix_script_id":"<script-uuid>","fix_params_json":{"arg":"value"}}'
```

List recent playbook runs:

```bash
curl -sS "$BASE/api/v1/admin/remediation/playbooks/runs?limit=50" \
  -H "X-Admin-Key: $ADMIN_KEY"
```

Retry a failed playbook run:

```bash
curl -sS -X POST "$BASE/api/v1/admin/remediation/playbooks/runs/$PLAYBOOK_RUN_ID/retry" \
  -H "X-Admin-Key: $ADMIN_KEY"
```

Pause automation during maintenance:

```bash
curl -sS -X POST "$BASE/api/v1/admin/automation/windows" \
  -H "X-Admin-Key: $ADMIN_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "scope_type":"tenant",
    "mode":"audit_only",
    "starts_at":"2026-02-25T20:00:00Z",
    "ends_at":"2026-02-25T22:00:00Z",
    "reason":"maintenance",
    "is_active":true
  }'
```

## Production Hardening Checklist

- Configure and test at least one tenant webhook receiver for `remediation.playbook`.
- Keep fix scripts versioned in script library; avoid mutable ad-hoc script bodies.
- Add maintenance windows before large rollout, schema migration, or mass policy edits.
- Alert on repeated terminal outcomes: `fix_script_failed`, `*_timed_out`, `playbook_failed`.
- Review and tune heuristic thresholds per tenant maturity and noise profile.
