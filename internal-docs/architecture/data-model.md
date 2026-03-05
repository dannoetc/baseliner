# Data model

## Tenancy (Phase 0)

Baseliner now has a **Tenant** concept. In **Phase 0** there is exactly one tenant:

- `tenants.id = 00000000-0000-0000-0000-000000000001`
- `tenants.name = "default"`

All existing rows are backfilled to this tenant and all new rows are stamped with this `tenant_id`.

In Phase 0, the API still behaves as single-tenant; the tenant plumbing exists so we can enforce
isolation in Phase 1+ without invasive schema changes.

## Identity + access

- `users`, `oidc_identities` (OIDC-backed users)
- `tenant_memberships` (user → tenant + role)
- `admin_keys` (admin auth keys scoped to a tenant)
- `service_api_keys` (service-to-service API keys + scopes)

## Core tables

- `tenants`
- `devices`
- `device_groups`, `device_group_memberships`
- `device_auth_tokens`, `enroll_tokens`
- `device_commands`
- `policies`, `policy_assignments`
- `script_library_items`
- `software_library_items`
- `runs`, `run_items`, `log_events`
- `audit_logs`

## Tenant-scoped columns

The following tables have a required `tenant_id` foreign key to `tenants.id`:

- `devices`
- `device_groups`
- `device_group_memberships`
- `device_commands`
- `device_auth_tokens`
- `enroll_tokens`
- `admin_keys`
- `service_api_keys`
- `policies`
- `policy_assignments`
- `runs`
- `run_items`
- `log_events`
- `audit_logs`

`script_library_items` and `software_library_items` can be **tenant-scoped** or **global**
(global items use `tenant_id = NULL` with `scope = global`).
