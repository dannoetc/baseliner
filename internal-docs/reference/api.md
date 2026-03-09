# API reference

Baseliner exposes operational endpoints at the root and product APIs under `/api/v1`.

## Authentication

### Admin auth

Supported admin auth methods:

- `X-Admin-Key: <ADMIN_KEY>` (admin keys)
- `Authorization: Bearer <SERVICE_KEY>` or `X-Api-Key: <SERVICE_KEY>` (service API keys)
- `Authorization: Bearer <OIDC_TOKEN>` (OIDC, when enabled)

Tenant selection:

- Superadmin keys can scope requests with `X-Tenant-ID: <tenant_id>`.
- OIDC sessions can select tenants with `X-Baseliner-Tenant` (or `OIDC_TENANT_HEADER`) or
  `?select_tenant=<tenant_id>`.

### Device auth

- `Authorization: Bearer <DEVICE_TOKEN>`

## Ops endpoints

- `GET /health` — lightweight liveness
- `GET /healthz` — lightweight liveness
- `GET /livez` — liveness
- `GET /readyz` — readiness (DB + Alembic checks)
- `GET /version` — build metadata
- `GET /metrics` — Prometheus metrics (only when `METRICS_ENABLED=true`)

## Enrollment (device bootstrap)

- `POST /api/v1/enroll` — exchange enroll token + device metadata for a device token

## Device endpoints

- `GET /api/v1/device/policy` — fetch compiled effective policy + hash
- `POST /api/v1/device/reports` — submit a run report (items + logs)
- `GET /api/v1/device/commands/next` — fetch next queued device command
- `POST /api/v1/device/commands/{command_id}/lease` — lease a command
- `POST /api/v1/device/commands/{command_id}/complete` — complete a command
- `GET /api/v1/device/script-library/{item_id}/body` — fetch script library body
- `GET /api/v1/device/software-library/items/{item_id}/script?kind=<kind>` — fetch software library script

## Admin endpoints (high-level)

### Devices

- `GET /api/v1/admin/devices`
- `GET /api/v1/admin/devices/{device_id}`
- `DELETE /api/v1/admin/devices/{device_id}` (soft delete)
- `POST /api/v1/admin/devices/{device_id}/restore`
- `POST /api/v1/admin/devices/{device_id}/revoke-token`
- `GET /api/v1/admin/devices/{device_id}/tokens`

Tenant-scoped group management lives under `/api/v1/admin/tenants/{tenant_id}`:

- `GET /api/v1/admin/tenants/{tenant_id}/device-groups`
- `POST /api/v1/admin/tenants/{tenant_id}/device-groups`
- `POST /api/v1/admin/tenants/{tenant_id}/device-groups/{group_id}/memberships`

### Dynamic device groups

Dynamic device groups build on the device group model by setting `membership_mode="dynamic"` and
providing a rule expression AST. Membership rows are preserved and the `matched` flag indicates
current membership; the list endpoint returns only matched members by default. Set
`include_unmatched=true` to include non-matching rows.

Endpoints:

- `POST /api/v1/admin/tenants/{tenant_id}/device-groups` — create a dynamic group
  (`membership_mode="dynamic"`, `expression_ast=<rule>`).
- `GET /api/v1/admin/tenants/{tenant_id}/device-groups/{group_id}`
- `PATCH /api/v1/admin/tenants/{tenant_id}/device-groups/{group_id}` — update metadata or rule.
- `POST /api/v1/admin/tenants/{tenant_id}/device-groups/preview` — preview count + sample devices.
- `POST /api/v1/admin/tenants/{tenant_id}/device-groups/{group_id}/recompute` — batch recompute.
- `GET /api/v1/admin/tenants/{tenant_id}/device-groups/{group_id}/memberships`
  (`include_unmatched=true` to include unmatched rows).
- `GET /api/v1/admin/tenants/{tenant_id}/device-groups/{group_id}/memberships/{device_id}/why` —
  compute an on-demand explainability trace for a device.
- `POST /api/v1/admin/tenants/{tenant_id}/device-groups/devices/{device_id}/events` — evaluate
  dynamic group rules for a device event.

Rule AST overview:

- Boolean composition: `{ "op": "and" | "or", "clauses": [<rule>, ...] }` and
  `{ "op": "not", "clause": <rule> }`
- Comparisons: `{ "op": "=", "!=", "<", "<=", ">", ">=", "field": "<path>", "value": <scalar> }`
- String ops: `{ "op": "contains" | "starts_with" | "ends_with", "field": "<path>", "value": "<str>" }`
- Sets: `{ "op": "in" | "not_in", "field": "<path>", "value": [<scalar>, ...] }`
- Exists: `{ "op": "exists" | "not_exists", "field": "<path>" }`
- Regex: `{ "op": "regex", "field": "<path>", "value": "<pattern>" }`
- Temporal: `{ "op": "within_last" | "older_than", "field": "<path>", "value": "<duration>" }`
- Semver: `{ "op": "semver_lt" | "semver_lte" | "semver_gt" | "semver_gte", "field": "<path>", "value": "<version>" }`

Explainability strategy:

- Batch recompute stores `matched` / `matched_at` but does **not** store full `reason` trees by
  default for performance.
- The `why` endpoint computes explainability on demand and persists the latest `reason`.

Device command queueing:

- `POST /api/v1/admin/tenants/{tenant_id}/devices/{device_id}/commands`
- `GET /api/v1/admin/tenants/{tenant_id}/devices/{device_id}/commands` — list commands (optional `status`, `limit`, `offset`; newest first)
- `GET /api/v1/admin/tenants/{tenant_id}/device-commands/{command_id}` — get command detail (includes output/error, truncated safely)
- `POST /api/v1/admin/tenants/{tenant_id}/device-commands/{command_id}/cancel` — idempotent cancel (pending/leased → canceled)
- `POST /api/v1/admin/tenants/{tenant_id}/device-commands/{command_id}/retry` — retry failed/expired/canceled by enqueueing a new pending command

Supported command types:

- `trigger_run` — triggers an immediate agent run (policy evaluation)
- `one_off` — one-off operations:
  - `{ "op": "collect_diagnostics" }` — collect agent state snapshot
  - `{ "op": "preflight_summary" }` — comprehensive MSP onboarding snapshot (includes diagnostics, winget status, Windows Update status, installed software inventory, network info)
  - `{ "op": "update_scan", "source": "updates", "sources": ["winget", "windows_update"], "windows_classifications": ["security", "quality"] }` — collect available local software/OS update offers
  - `{ "op": "update_install", "source": "updates", "sources": ["winget", "windows_update"], "windows_classifications": ["security", "quality"], "reboot_policy": "defer" | "allow" }` — install local approved/manual updates
- `run_library_script` — payload shape `{ "script_id": "<string>", "params": { ...optional... } }`

### Policies + assignments

- `GET /api/v1/admin/policies`
- `POST /api/v1/admin/policies`
- `PUT /api/v1/admin/policies/{policy_id}`
- `GET /api/v1/admin/policies/{policy_id}/operations`
- `PUT /api/v1/admin/policies/{policy_id}/operations/resources/{resource_key}/rule`
- `POST /api/v1/admin/assign-policy`
- `GET /api/v1/admin/devices/{device_id}/assignments`
- `GET /api/v1/admin/tenants/{tenant_id}/device-groups/{group_id}/assignments`
- `DELETE /api/v1/admin/devices/{device_id}/assignments/{policy_id}`

### Runs + logs

- `GET /api/v1/admin/runs`
- `GET /api/v1/admin/runs/{run_id}`
- `GET /api/v1/admin/runs/{run_id}/logs`
- `GET /api/v1/admin/devices/{device_id}/runs`

### Compliance

- `GET /api/v1/tenants/{tenant_id}/baseline-packs/{baseline_pack_id}/compliance-snapshot`
- `GET /api/v1/tenants/{tenant_id}/baseline-packs/{baseline_pack_id}/exceptions`
- `POST /api/v1/tenants/{tenant_id}/baseline-packs/{baseline_pack_id}/exceptions`
- `POST /api/v1/tenants/{tenant_id}/baseline-packs/{baseline_pack_id}/exceptions/{exception_id}/approve`
- `POST /api/v1/tenants/{tenant_id}/baseline-packs/{baseline_pack_id}/exceptions/{exception_id}/revoke`
- `POST /api/v1/tenants/{tenant_id}/baseline-packs/{baseline_pack_id}/exports`
- `GET /api/v1/exports/{export_id}`
- `GET /api/v1/exports/{export_id}/download`

### Enroll tokens

- `POST /api/v1/admin/enroll-tokens`
- `GET /api/v1/admin/enroll-tokens`
- `POST /api/v1/admin/enroll-tokens/{token_id}/revoke`
- `POST /api/v1/admin/enroll-tokens/{token_id}/rotate-secret`

### Script + software libraries

- `GET /api/v1/admin/script-library`
- `POST /api/v1/admin/script-library`
- `GET /api/v1/admin/software-library/items`
- `POST /api/v1/admin/software-library/items`
- `POST /api/v1/admin/software-library/items/{item_id}/validate`

Tenant-scoped software library endpoints:

- `GET /api/v1/admin/tenants/{tenant_id}/software-library/items`
- `POST /api/v1/admin/tenants/{tenant_id}/software-library/items`

### Admin keys + service keys + tenants

- `GET /api/v1/admin/tenants`
- `POST /api/v1/admin/tenants`
- `GET /api/v1/admin/admin-keys`
- `POST /api/v1/admin/admin-keys`

Tenant-scoped keys:

- `GET /api/v1/admin/tenants/{tenant_id}/admin-keys`
- `POST /api/v1/admin/tenants/{tenant_id}/admin-keys`
- `GET /api/v1/admin/tenants/{tenant_id}/service-keys`
- `POST /api/v1/admin/tenants/{tenant_id}/service-keys`

### Audit + maintenance

- `GET /api/v1/admin/audit`
- `POST /api/v1/admin/maintenance/prune`
- `GET /api/v1/admin/automation/windows`
- `POST /api/v1/admin/automation/windows`
- `PATCH /api/v1/admin/automation/windows/{window_id}`
- `DELETE /api/v1/admin/automation/windows/{window_id}`
- `GET /api/v1/admin/automation/schedules`
- `POST /api/v1/admin/automation/schedules`
- `PATCH /api/v1/admin/automation/schedules/{schedule_id}`
- `DELETE /api/v1/admin/automation/schedules/{schedule_id}`
- `GET /api/v1/admin/updates/summary`
- `GET /api/v1/admin/updates/approvals`
- `PUT /api/v1/admin/updates/approvals`
- `GET /api/v1/admin/updates/offers`
- `POST /api/v1/admin/updates/scan`
- `POST /api/v1/admin/updates/install`
- `GET /api/v1/admin/updates/history`
- `GET /api/v1/admin/remediation/playbooks`
- `POST /api/v1/admin/remediation/playbooks`
- `PATCH /api/v1/admin/remediation/playbooks/{playbook_id}`
- `DELETE /api/v1/admin/remediation/playbooks/{playbook_id}`
- `GET /api/v1/admin/remediation/playbooks/runs`
- `GET /api/v1/admin/remediation/playbooks/runs/{playbook_run_id}`
- `POST /api/v1/admin/remediation/playbooks/runs/{playbook_run_id}/resume`
- `POST /api/v1/admin/remediation/playbooks/runs/{playbook_run_id}/cancel`
- `POST /api/v1/admin/remediation/playbooks/runs/{playbook_run_id}/retry`

See `docs/operations/remediation-automation.md` for end-to-end workflow automation behavior,
heuristic triggering, suppression windows, and playbook execution semantics.

## Auth helper endpoints

- `GET /api/v1/auth/whoami`
- `GET /api/v1/auth/tenants`
- `GET /api/v1/auth/tenant`

## Enroll tokens (admin)

Enroll tokens are **single-use** by default (`kind="single"`). Bulk tokens (`kind="bulk"`) must set
`max_uses >= 1`, increment `uses_count` on each successful enrollment, and are considered **used**
once `used_at` is set or (for bulk) when `uses_count >= max_uses`. Tokens may also constrain
enrollment via `allowed_prefix`, `allowed_tags`, or `device_group_id`.

Bulk tokens return a `bulk_secret` **only at creation/rotation**. Operators must store it securely
and derive per-device enroll tokens using:

```
<token_id>.<HMAC_SHA256(bulk_secret, device_key)>
```

Server-side encryption at rest requires `BASELINER_BULK_SECRET_KEY` (a Fernet key).

Minimal bulk token request:

```json
{
  "kind": "bulk",
  "max_uses": 3
}
```

## Device auth tokens (admin)

Baseliner stores **device auth token history** (hashes only) so operators can audit token rotation events
and see when a token was last used.

- `GET /api/v1/admin/devices/{device_id}/tokens`
  - Returns token history **without** exposing raw tokens (only a short hash prefix + timestamps).
  - `last_used_at` updates on successful `POST /api/v1/device/reports` requests.
