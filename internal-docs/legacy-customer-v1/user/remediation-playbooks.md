# Remediation Playbooks

Remediation playbooks close repeated-failure loops without losing operator control.

## Where playbooks live in workflow

1. Repeated failures appear in Incident Center.
2. Suggested or bound actions appear in Action Queue.
3. Operators approve, reject, or reroute execution.
4. Runs and Compliance confirm closure.

![Incident center triage](../assets/screenshots/workflow-incident-center-triage.png)

![Incident center action queue](../assets/screenshots/workflow-incident-center-action-queue.png)

## Practical guardrails

- Keep approvals for high-impact actions.
- Use deterministic scripts and pinned software versions.
- Re-check compliance and run outcomes after each remediation cycle.
