# Devices and Enrollment

This page covers the endpoint inventory surfaces, device-specific diagnostics, grouping tools, and enrollment administration.

## Routes Covered

| Route | Purpose |
| --- | --- |
| `/devices` | Fleet inventory, bulk actions, filtering, and enrollment launch point. |
| `/devices/:deviceId` | Per-device status, history, commands, and remediation context. |
| `/ops/enrollment` | Enrollment token creation, review, and revocation. |

## Devices Inventory

Use the Devices page to answer which endpoints are online, unassigned, at risk, or ready for rollout.

### Core tasks

- Filter by search, group, lifecycle, or quick-view preset.
- Review health, compliance, and run recency at fleet scale.
- Assign policy scope and move devices between groups.
- Start controlled agent upgrade or enrollment workflows.

### Device inventory dialogs

| Dialog | Purpose |
| --- | --- |
| `Assign policy` | Binds selected devices to a policy or assignment path. |
| `Move to group` | Moves selected devices into an existing group. |
| `Add device` | Shows the device onboarding path and installer bundle guidance. |
| `Upgrade Baseliner Agent` | Queues an agent upgrade workflow for the chosen target set. |
| `Run Script` | Executes a script-library item against selected devices. |

![Devices inventory](../assets/screenshots/workflow-devices-inventory.png)

## Device Detail

Use the device detail route when you need full evidence, command progress, recent activity, or remediation history for one endpoint.

### Typical checks

- Effective policy and latest evidence state.
- Recent commands, runs, and run outcomes.
- Patch and command execution history.
- Whether a manual script or targeted action is appropriate.

### Device detail dialogs and drawers

| Dialog or drawer | Purpose |
| --- | --- |
| `Run Script` | Launches a script against the current device with typed parameters. |
| `Command Execution` | Shows command output, progress, and execution metadata. |
| `Run Detail` drawer | Opens run evidence and logs without leaving the device page. |

## Dynamic Groups

Dynamic groups are part of the device and integration workflow even though they appear through supporting components rather than a dedicated top-level route.

### What they are for

- Build repeatable rollout cohorts from endpoint facts.
- Explain why a device is or is not in a group.
- Compare Baseliner dynamic grouping with imported directory groups.

### Dynamic group dialogs

| Dialog | Purpose |
| --- | --- |
| `Create Group` / `Edit Group` | Builds or changes the group rule set. |
| `Group Members` | Lists current Baseliner-evaluated members. |
| `Membership Explanation` | Explains why a device matched or did not match. |
| `Entra Group Memberships` | Compares or inspects membership imported from a directory provider. |
| `Confirm Delete` | Removes a dynamic group. |

## Enrollment Administration

`Ops > Enrollment` is the customer-admin surface for token-based onboarding.

### Supported controls

- Single-use and bulk enrollment tokens.
- TTL control.
- Allowed hostname prefix enforcement.
- Allowed tag restriction.
- Token notes and inventory review.
- Token revocation.

### Enrollment dialogs

| Dialog | Purpose |
| --- | --- |
| `Revoke enroll token` | Permanently stops future enrollment from a token. |

## Recommended Operator Path

1. Use Devices to confirm that expected cohorts exist and are healthy.
2. Use dynamic groups before broad assignment if rollout scope should be rule-driven.
3. Use Device Detail before issuing scripts or remediation to a single endpoint.
4. Use `Ops > Enrollment` to manage join credentials instead of sharing static install secrets.
