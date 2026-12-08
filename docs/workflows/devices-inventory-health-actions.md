# Devices: Inventory, Health, and Actions

Use Devices to validate enrollment quality and execute scoped actions.

## What this workflow covers

- Inventory confidence checks.
- Device health review.
- Assignment and command actions for targeted remediation.

## Operator steps

1. Open **Devices**. Search by hostname, choose a group, or use **Needs attention** or **Offline** to narrow the current page. Group, lifecycle, search, and sort apply to the server inventory.
2. Read **Health**, **Last check-in**, and **Last run** to find devices that need inspection. Hover the check-in time for the full local timestamp. Select a device name to open its details and see any reported compliance evidence.
3. Use **Close device details** to return to the filtered list. Checked devices stay selected while you inspect a device. Use **Bulk actions** next to the selection count for commands, assignments, or group changes.
4. Recheck outcomes in **Runs & Logs**. To verify the Devices flow, open an offline device from a filtered list, close it, and confirm the filters and selection remain in place. A device without compliance evidence should show health and run status in the table without a compliance percentage.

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
