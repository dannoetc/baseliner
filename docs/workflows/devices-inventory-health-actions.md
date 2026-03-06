# Devices: Inventory, Health, and Actions

Use Devices to validate enrollment quality and execute scoped actions.

## What this workflow covers

- Inventory confidence checks.
- Device health review.
- Assignment and command actions for targeted remediation.

## Operator steps

1. Filter to recent check-ins and unhealthy endpoints.
2. Verify host metadata and tenant tags are correct.
3. Execute scoped actions only after policy intent is clear.
4. Recheck outcomes in Runs.

## Installer bundle contents

Use **Devices -> Add device -> Installer bundle** for endpoint onboarding packages.

Canonical bundle artifacts:

- `agent/baseliner-agent.exe`: Windows agent executable payload.
- `agent/_internal/*`: bundled runtime dependencies required by the executable.
- `agent/Install-BaselinerAgent.ps1`: installer + enrollment orchestration script.
- `agent.toml + install-tenant.ps1`: tenant configuration and bootstrap wrapper used at install time.

## Guardrails

- Avoid broad actions without pilot filtering.
- Keep device action logs tied to incident notes.

![Devices inventory](../assets/screenshots/workflow-devices-inventory.png)
