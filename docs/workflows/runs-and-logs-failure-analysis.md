# Runs and Logs Failure Analysis

Runs and Logs provide execution-level truth for every rollout decision.

## What to check first

- Failure clusters by device and resource.
- Repeat failures on the same resource in a short window.
- Validation-stage errors versus remediation-stage errors.

## Analysis loop

1. Filter by failure status and time window.
2. Open run detail for resource-level status.
3. Identify if issue is policy design, environment drift, or installer/script behavior.
4. Route next step: policy change, playbook action, or manual escalation.

![Runs and logs](../assets/screenshots/workflow-runs-and-logs.png)
