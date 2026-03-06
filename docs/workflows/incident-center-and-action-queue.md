# Incident Center and Action Queue

Incident Center is your primary response surface for repeated failure patterns.

The `Insights` tab also carries external integration signals such as Defender software exposure insights, with direct accept, dismiss, and policy-remediation actions.

## Triage board

Use severity, confidence, and priority score to rank incidents for operator action.

![Incident center triage](../assets/screenshots/workflow-incident-center-triage.png)

## Action queue

Use queue decisions to enforce human approval for sensitive remediation actions.

- Approve when blast radius and rollback are understood.
- Reject when prerequisites or context are missing.
- Dismiss only when incident condition is no longer valid.

![Incident center action queue](../assets/screenshots/workflow-incident-center-action-queue.png)

## External signals

Use the `Insights` tab to work third-party telemetry into the same response loop:

- review active integration signals by severity, provider, and blast radius
- inspect the impacted device roster directly from the signal feed and detail pane
- inspect matched remediation policies without leaving Incident Center
- launch policy-backed remediation for software update findings when a recommended policy exists
