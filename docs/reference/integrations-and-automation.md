# Integrations and Automation

This page documents the tenant-admin surfaces for provider connections, remediation handoff, and scheduled automation.

## Routes Covered

| Route | Purpose |
| --- | --- |
| `/ops/integrations` | Provider configuration, sync health, findings, insights, and ticket/remediation actions. |
| `/ops/operations` | Live intervention, application triage, raw update evidence, command history, and maintenance actions. |
| `/ops/workflows` | Update approval defaults, recurring automation schedules, and durable workflow configuration. |

## Integrations

Use `Ops > Integrations` to connect external providers and turn their data into actionable Baseliner workflows.

### What this surface supports

- Provider credential configuration.
- Connection validation and sync triggering.
- Sync-run review.
- Asset inspection.
- Finding and insight review.
- Directory-group and membership lookup.
- Ticket creation from findings.
- Remediation queueing from findings or insights.

### Integration dialogs

| Dialog | Purpose |
| --- | --- |
| `Asset details` | Shows the details for a synced provider asset. |
| `Remediate finding` / `Remediate insight` | Queues Baseliner action from an integration finding or insight. |
| `Create ticket from finding` | Creates a downstream ticket from the selected finding. |

## Operations

Use `Ops > Operations` for live operational actions, software update triage, and retention control.

### Primary functions

- Create temporary audit windows.
- Trigger update scans and installs.
- Group winget-backed offers into applications and decide whether they need policy ownership.
- Capture ad hoc offers into Software Library and immediately convert them into policy ownership.
- Attach library-backed offers to a new or existing policy without leaving Operations.
- Review raw update offers when you need device-level proof or Windows Update rows.
- Review update execution history.
- Run prune dry-runs and destructive prune operations.

### Operations dialogs

| Dialog | Purpose |
| --- | --- |
| `Run prune now?` | Confirms a destructive data-prune action after dry-run review. |

## Workflows

Use `Ops > Workflows` to define recurring automation instead of one-off manual action.

### What belongs here

- Default update approval policy.
- Source and classification defaults.
- Reboot policy defaults.
- Recurring automation schedules by tenant, group, or device scope.

### Difference between Operations and Workflows

- `Operations` is for live action, software triage, and retention work.
- `Workflows` is for standing policy, approvals, and scheduled automation.

## Recommended Admin Path

1. Connect and validate the required providers.
2. Run an initial sync and inspect assets plus findings.
3. Decide whether remediation should create tickets, Baseliner actions, or both.
4. Configure recurring update defaults and schedules in `Workflows`.
5. Use `Operations` for manual overrides, application ownership triage, audit windows, and retention events.
