# Software and Script Libraries

Baseliner libraries provide governed, reusable operational content.

## Software library workflow

- Use versioned software definitions as baseline install/remediation units.
- Prefer controlled publish/release flow over ad-hoc package changes.

![Library software](../assets/screenshots/workflow-library-software.png)

## Script library workflow

- Store deterministic scripts with revision history.
- Use script resources in policies and remediation playbooks.
- Keep a known-good rollback version for high-risk automations.

![Library scripts](../assets/screenshots/workflow-library-scripts.png)

## Operating guidance

- Standardize common resources centrally.
- Clone for tenant-specific variance.
- Treat version promotion as a controlled release decision.
