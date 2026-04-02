## Agent Release Tenant Catalog Fix

- Date: `2026-03-31`
- Instance: `inst-783131dc`
- Tenant: `b1002faf-9dae-4f94-a233-e9d51224d0aa`

### Summary

- The DB Check Devices upgrade modal still showed `0.18.3` because the tenant-scoped agent release catalog had never been updated to `0.19.1`.
- The earlier release registration check was misleading because it was performed without the tenant header and did not reflect the actual tenant catalog the browser uses.

### Root Cause

- The Devices page calls the tenant-scoped `/api/v1/admin/agent-releases` route with `X-Tenant-ID`.
- The prior `0.19.1` registration was not applied to that tenant-scoped catalog.

### Fix

- Registered `0.19.1` directly for tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa`.
- The tenant release catalog now contains:
  - `0.19.1` -> `active=true`
  - `0.18.3` -> `active=false`
  - `0.14.0` -> `active=false`

### Verification

- Tenant-scoped API:
  - `GET https://api-dbcheck1771548489.baseliner.online/api/v1/admin/agent-releases?limit=10&offset=0`
- Browser network capture from `/devices`:
  - tenant-scoped `/agent-releases` now returns `0.19.1 active=true`

### Operator Note

- If the modal was already open in a browser tab before this fix, reload the page once so the query refetches against the corrected tenant catalog.
