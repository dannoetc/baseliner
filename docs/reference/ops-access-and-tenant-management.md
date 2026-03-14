# Ops Access and Tenant Management

This page documents the tenant-admin surfaces available under `Ops`.

## Routes Covered

| Route | Purpose |
| --- | --- |
| `/ops` | Tenant-admin overview. |
| `/ops/tenants` | Tenant lifecycle entry point for superadmins. |
| `/ops/access` | Access posture, keys, membership, and tenant OIDC. |
| `/ops/enrollment` | Enrollment token administration. |
| `/ops/audit` | Cross-tenant or tenant-scoped audit search. |
| `/ops/settings` | Reserved global settings surface. |

## Access and Identity

Use `Ops > Access` to manage who can administer a tenant and how they authenticate.

### Primary controls

- Admin key issuance and revocation.
- Service key issuance and revocation.
- Tenant membership management.
- Tenant OIDC configuration and discovery testing.

### Access dialogs

| Dialog | Purpose |
| --- | --- |
| `Tenant membership and OIDC` | Opens the tenant management workspace for members, keys, stale devices, and OIDC. |
| `Remove member` | Removes a tenant member. |
| `Revoke admin key` | Revokes an admin key. |
| `Revoke service key` | Revokes a service key. |

## Tenant Management Modal

The tenant management workspace is a tabbed modal with the following areas:

| Tab | Purpose |
| --- | --- |
| `Health` | Tenant health rollup. |
| `Stale Devices` | Review stale endpoints and export or deactivate them. |
| `Members` | Add or remove tenant members. |
| `Admin keys` | Manage tenant-scoped admin keys. |
| `Service keys` | Manage service-to-service access keys. |
| `SSO (OIDC)` | Configure tenant OIDC and role mappings. |

### Tenant management dialogs and drawers

| Dialog or drawer | Purpose |
| --- | --- |
| `Deactivate stale devices` | Bulk-deactivates stale endpoints. |
| `Stale device export` drawer | Exports stale-device data for external review. |

## Enrollment

`Ops > Enrollment` is the supported path for creating and revoking endpoint join credentials. See the dedicated [Devices and Enrollment](devices-and-enrollment.md) reference for full coverage.

## Audit

Use `Ops > Audit` when tenant admins need to search administrative activity without switching into the main Runs & Logs experience.

### Audit dialog

| Dialog or drawer | Purpose |
| --- | --- |
| `Audit event detail` drawer | Shows the complete payload for a selected audit record. |

## Tenant Lifecycle

`Ops > Tenants` is available to superadmins managing the lifecycle of multiple tenants. It uses the same `Manage tenant` modal seen elsewhere in the admin workspace.

## Recommended Admin Path

1. Establish access model and break-glass keys.
2. Validate tenant membership and OIDC configuration.
3. Validate enrollment controls before onboarding endpoints.
4. Use audit search to confirm privileged actions are recorded.
