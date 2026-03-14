# Control Plane Reference

This page documents the MSP and platform-admin workspace in `control-ui`.

## Primary Routes

| Route | Purpose |
| --- | --- |
| `/dashboard` | Global operations overview across the control plane. |
| `/instances` | Tenant instance inventory and quick lifecycle actions. |
| `/instances/:instanceId` | Full tenant instance detail and lifecycle control. |
| `/database` | Database fleet posture and drilldown. |
| `/nodes` | Infrastructure node registration, onboarding, and provisioning job control. |
| `/reports` | Platform reporting and support-grant visibility. |
| `/integrations` | Control-plane-managed integration connection inventory by instance. |
| `/library` | Global software and script library management. |
| `/feed` | Global feed draft, release, and rollout verification. |
| `/audit` | Control-plane activity trail. |
| `/users` | Operator access and support-grant workflow. |
| `/settings` | Control-plane settings. |

## Fleet Lifecycle Surfaces

### Instances

Use Instances for quick tenant review, filtering, and top-level lifecycle actions.

#### Core actions

- Trigger sync.
- Freeze or unfreeze tenant operations.
- Deprovision an instance.
- Promote feed revisions across an environment.
- Open instance detail or attached provisioning job context.

### Instance Detail

Use instance detail when you need full operational context for one tenant.

#### Core actions

- Trigger sync with explicit reason.
- Freeze or unfreeze the tenant.
- Move the tenant to another node.
- Deprovision the tenant.
- Edit metadata such as environment and labels.
- Wire Keycloak SSO for the tenant.

### Nodes

Use Nodes for infrastructure-side capacity and provisioning orchestration.

#### Core actions

- Register a node.
- Generate a node onboarding script and token.
- Provision a new tenant instance.
- Review provisioning jobs and step status.

## Governance and Release Surfaces

### Global Library

The control-plane library manages globally shared software and script content. It includes versioning and validation-evidence review.

### Feed Publisher

Feed Publisher is the release-management surface for global content revisions.

#### Core actions

- Save a draft revision.
- Review preflight guardrails.
- Release to `stable` or `beta`.
- Force release with documented override reason when required.
- Track rollout status by environment.

### Users and Access

The Users page handles operator invitations plus support-grant request and approval flow for instance-scoped customer access.

## Control Plane Dialogs

| Route or area | Dialog | Purpose |
| --- | --- | --- |
| `/instances` | `Trigger sync` | Requests a tenant sync. |
| `/instances` | `Update environment` | Promotes or retags a target environment. |
| `/instances` | `Freeze instance` / `Unfreeze instance` | Stops or resumes tenant changes. |
| `/instances` | `Deprovision instance` | Removes a tenant instance. |
| `/instances/:instanceId` | `Move instance` | Reassigns a tenant to another node. |
| `/instances/:instanceId` | `Edit instance metadata` | Updates labels and environment metadata. |
| `/instances/:instanceId` | `Wire Keycloak SSO` | Configures tenant SSO wiring. |
| `/nodes` | `Register node` | Registers infrastructure capacity. |
| `/nodes` | `Generate node onboarding script` | Produces the bootstrap script and token. |
| `/nodes` | `Provision instance` | Starts tenant provisioning. |
| `/library` | `Create software` / `Create script` | Creates a global content item. |
| `/library` | `Create version` | Publishes a new immutable version. |
| `/library` | `Delete library item` | Removes a global item. |
| `/library` | `Validation evidence payload` | Shows validation evidence for the selected item. |
| `/feed` | `Release pipeline` | Reviews preflight and starts a release. |
| `/integrations` | `Add integration connection` | Creates a control-plane integration connection. |
| `/integrations` | `Connect integration` | Completes provider auth or credential attachment. |
| `/users` | `Invite user` | Invites an operator into the control plane. |
| `/users` | `Request support grant` | Starts instance-scoped support access workflow. |
| `/reports` | `Request support grant` | Alternate entry point for report-driven support access. |

## Recommended Control Plane Path

1. Use Dashboard and Instances for global situational awareness.
2. Use Nodes before provisioning if capacity or placement is in question.
3. Use Instance Detail for tenant-specific lifecycle actions.
4. Use Global Library and Feed Publisher together when shipping shared content.
5. Use Users, Reports, and Audit to govern customer-support access.
