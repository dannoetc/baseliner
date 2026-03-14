# Modal Catalog

This catalog lists the primary dialogs and drawers exposed in the current tenant UI and control plane. Use it when you need to document a specific action path or answer "where does this happen?" quickly.

## Tenant Operator Workspace

| Area | Route or component | Dialog or drawer | Purpose |
| --- | --- | --- | --- |
| Dashboard | `/dashboard` | `Operational Pulse` | Focused triage-pressure view. |
| Dashboard | `/dashboard` | `Run Detail` | Inline run inspection. |
| Devices | `/devices` | `Assign policy` | Applies policy scope to selected devices. |
| Devices | `/devices` | `Move to group` | Reassigns devices to a group. |
| Devices | `/devices` | `Add device` | Opens onboarding guidance. |
| Devices | `/devices` | `Upgrade Baseliner Agent` | Queues agent upgrade workflow. |
| Devices | `/devices` | `Run Script` | Runs a script against selected devices. |
| Device detail | `/devices/:deviceId` | `Run Script` | Runs a script against the current device. |
| Device detail | `/devices/:deviceId` | `Command Execution` | Shows command output and status. |
| Device detail | `/devices/:deviceId` | `Run Detail` drawer | Shows run evidence without leaving the page. |
| Policy list | `/policies` | `Create policy` | Creates a new policy. |
| Policy list | `/policies` | `Delete selected policies` | Removes selected policies. |
| Policy detail | `/policies/:policyId` | `Bulk add targets` | Adds targets in bulk. |
| Policy detail | `/policies/:policyId` | `Remediation Builder` | Builds remediation sequence for a resource. |
| Policy detail | `/policies/:policyId` | `Add item to policy` | Selects a software-library item for policy use. |
| Incident Center | `/incident-center` | `Remediation Builder` | Builds action plan from incident context. |
| Logs | `/logs` | `Run Detail` | Full run inspection. |
| Logs | `/logs` | `Command Execution` | Detailed command inspection. |
| Logs | `/logs` | `Log Detail` / `Log Event` | Log-event inspection. |
| Logs | `/logs` | `Audit Event` | Audit-entry inspection. |
| Compliance | `/compliance` | Control drilldown | Shows control-level evidence and posture. |
| Compliance | `/compliance` | `Request exception` | Starts exception workflow. |
| Software Library | `/library?tab=software` | `Create software item` / `Edit software item` | Creates or edits software content. |
| Software Library | `/library?tab=software` | `Clone to Tenant` | Copies shared item to local ownership. |
| Software Library | `/library?tab=software` | `Software versions` | Reviews immutable versions. |
| Software Library | `/library?tab=software` | `Technical definition details` | Shows full technical definition. |
| Software Library | `/library?tab=software` | `Preview` | Shows stored content before save or publish. |
| Script Library | `/library?tab=scripts` | `New script` | Creates a script item. |
| Script Library | `/library?tab=scripts` | `Clone Shared Script` | Copies shared script into tenant scope. |
| Script Library | `/library?tab=scripts` | `Draft Editor` | Opens draft editing. |
| Script Library | `/library?tab=scripts` | `Script Versions` | Reviews script versions. |
| Code editor | Shared component | Full-screen editor | Expands script or JSON editing. |

## Tenant Admin Workspace

| Area | Route or component | Dialog or drawer | Purpose |
| --- | --- | --- | --- |
| Access | `/ops/access` | `Tenant membership and OIDC` | Opens tenant management workspace. |
| Tenant management | Shared modal | `Remove member` | Removes a tenant member. |
| Tenant management | Shared modal | `Revoke admin key` | Revokes admin credentials. |
| Tenant management | Shared modal | `Revoke service key` | Revokes service credentials. |
| Tenant management | Shared modal | `Deactivate stale devices` | Bulk-deactivates stale endpoints. |
| Tenant management | Shared modal | `Stale device export` drawer | Exports stale-device inventory. |
| Enrollment | `/ops/enrollment` | `Revoke enroll token` | Revokes an onboarding token. |
| Audit | `/ops/audit` | `Audit event detail` drawer | Shows full audit payload. |
| Integrations | `/ops/integrations` | `Asset details` | Displays synced asset context. |
| Integrations | `/ops/integrations` | `Remediate finding` / `Remediate insight` | Queues remediation from external findings. |
| Integrations | `/ops/integrations` | `Create ticket from finding` | Sends a finding into a ticketing workflow. |
| Dynamic groups | Shared components | `Create Group` / `Edit Group` | Builds dynamic-group rules. |
| Dynamic groups | Shared components | `Group Members` | Shows evaluated members. |
| Dynamic groups | Shared components | `Entra Group Memberships` | Shows imported directory memberships. |
| Dynamic groups | Shared components | `Membership Explanation` | Explains membership result for a device. |
| Dynamic groups | Shared components | `Confirm Delete` | Deletes a dynamic group. |
| Operations | `/ops/operations` | `Run prune now?` | Confirms destructive prune. |

## Control Plane

| Area | Route | Dialog or drawer | Purpose |
| --- | --- | --- | --- |
| Instances | `/instances` | `Trigger sync` | Requests tenant sync. |
| Instances | `/instances` | `Update environment` | Promotes or retags an environment. |
| Instances | `/instances` | `Freeze instance` / `Unfreeze instance` | Stops or resumes tenant changes. |
| Instances | `/instances` | `Deprovision instance` | Removes tenant instance. |
| Instance detail | `/instances/:instanceId` | `Trigger sync` | Requests sync with explicit reason. |
| Instance detail | `/instances/:instanceId` | `Freeze instance` / `Unfreeze instance` | Toggles tenant freeze state. |
| Instance detail | `/instances/:instanceId` | `Move instance` | Moves tenant to another node. |
| Instance detail | `/instances/:instanceId` | `Deprovision instance` | Removes the tenant. |
| Instance detail | `/instances/:instanceId` | `Edit instance metadata` | Updates environment or labels. |
| Instance detail | `/instances/:instanceId` | `Wire Keycloak SSO` | Configures tenant SSO wiring. |
| Nodes | `/nodes` | `Register node` | Adds infrastructure node. |
| Nodes | `/nodes` | `Generate node onboarding script` | Produces bootstrap script and token. |
| Nodes | `/nodes` | `Provision instance` | Starts tenant provisioning. |
| Global library | `/library` | `Create software` / `Create script` | Creates global content item. |
| Global library | `/library` | `Create version` | Publishes immutable version. |
| Global library | `/library` | `Delete library item` | Removes global content item. |
| Global library | `/library` | `Validation evidence payload` | Shows validation evidence. |
| Feed Publisher | `/feed` | `Release pipeline` | Reviews preflight and starts release. |
| Integrations | `/integrations` | `Add integration connection` | Creates connection record. |
| Integrations | `/integrations` | `Connect integration` | Completes auth or credential attach. |
| Users | `/users` | `Invite user` | Sends operator invitation. |
| Users | `/users` | `Request support grant` | Requests support access for an instance. |
| Reports | `/reports` | `Request support grant` | Alternate support-grant entry point. |
