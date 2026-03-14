# Library and Content Management

This page documents the tenant content libraries used by policy, remediation, and manual operator actions.

## Routes Covered

| Route | Purpose |
| --- | --- |
| `/library?tab=software` | Software library workspace for curated and tenant-local software items. |
| `/library?tab=scripts` | Script library workspace for scripted remediation and automation content. |

## Software Library

Use the software workspace to manage installable or auditable software definitions that policies can consume.

### Common tasks

- Review shared curated items.
- Clone shared content into tenant-local ownership.
- Create and publish immutable versions.
- Inspect version history and technical definition details.

### Software dialogs

| Dialog | Purpose |
| --- | --- |
| `Create software item` / `Edit software item` | Creates or changes a software definition. |
| `Clone to Tenant` | Copies shared content into local tenant control. |
| `Software versions` | Reviews or selects immutable versions. |
| `Technical definition details` | Shows the resolved definition payload for inspection. |
| `Preview` | Shows generated or stored body content before publishing. |

![Software library](../assets/screenshots/workflow-library-software.png)

## Script Library

Use the script workspace to manage reusable scripts for investigation, remediation, and scheduled automation.

### Common tasks

- Create a new script or clone a shared template.
- Edit drafts before versioning.
- Review immutable script versions.
- Run scripts directly from device or inventory workflows.

### Script dialogs

| Dialog | Purpose |
| --- | --- |
| `New script` | Creates a new script-library item. |
| `Clone Shared Script` | Copies a shared script into the tenant workspace. |
| `Draft Editor` | Opens the draft editing surface. |
| `Script Versions` | Reviews version history. |
| Full-screen code editor | Expands editing for large script bodies or JSON content. |
| `Run Script` | Executes the selected script with operator-supplied parameters. |

![Script library](../assets/screenshots/workflow-library-scripts.png)

## How Libraries Connect to Policies

Library content is not standalone. It becomes operationally meaningful when used in:

- Policy resources.
- Remediation builder actions.
- Device- or fleet-level manual execution.
- Scheduled automation in the Ops workspace.

Use immutable versions for production rollout and customer auditability.
