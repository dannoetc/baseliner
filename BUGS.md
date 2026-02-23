# BUGS

Tracked bug lifecycle for Baseliner engineering work.

Purpose:
- Keep a single running record of observed bugs and their resolution state.
- Preserve debugging context (symptoms, reproduction, root cause, fix, verification).
- Prevent repeat regressions by requiring tests and explicit verification notes.

## Workflow

1. Report
- Add a new entry in `Open Bugs` as soon as a bug is reproducible or has credible evidence.
- Assign a bug id using `BUG-YYYYMMDD-###` (increment `###` for that day).
- Capture exact environment, timestamps, and raw error evidence.

2. Triage
- Set severity and impact.
- Add current hypothesis and suspected scope (UI/API/agent/control-plane/deploy).
- Link relevant logs, screenshots, and requests.

3. Fix
- Record code changes and commit/PR references.
- Note any migrations, rollout steps, or operational actions required.

4. Verify
- Record verification steps and outcomes in the same bug entry.
- Include where verification ran (local, CI, staging, prod instance).
- Add regression tests when feasible (or explain why not).

5. Close
- Move the entry from `Open Bugs` to `Resolved Bugs`.
- Keep unresolved follow-up work in `TODO.md` and cross-link it.

## Severity Guide

- `S1`: critical outage/data risk/security impact.
- `S2`: major feature broken/no acceptable workaround.
- `S3`: moderate defect with workaround.
- `S4`: minor defect/cosmetic/low-risk.

## Status Values

- `reported`
- `triaged`
- `in_progress`
- `blocked`
- `fixed_pending_verify`
- `resolved`
- `wont_fix`

## Open Bugs

Use this template for each new bug:

```md
### BUG-YYYYMMDD-###

- Status: `reported`
- Severity: `S3`
- First seen: `YYYY-MM-DD HH:MM UTC`
- Last updated: `YYYY-MM-DD HH:MM UTC`
- Reported by: `<name|source>`
- Owner: `<name|unassigned>`
- Area: `<ui|server|agent|control-plane|deploy>`
- Environment: `<local|ci|staging|prod>` (`<instance/tenant/host>`)

#### Symptoms
- `<what failed, exact message or behavior>`

#### Reproduction
1. `<step>`
2. `<step>`
3. `<step>`

#### Evidence
- Request/response: `<endpoint + status + key payload>`
- Logs: `<path, container, or excerpt>`
- Screenshot/video: `<path>`

#### Impact
- `<who/what is affected>`
- `<scope and frequency>`

#### Root Cause
- `<known cause or "under investigation">`

#### Resolution
- Code changes: `<files>`
- Ops changes: `<rollout/restart/config>`
- References: `<commit/PR>`

#### Verification
- Automated: `<tests/checks>`
- Manual: `<steps + result>`
- Result: `<pass/fail/pending>`

#### Follow-ups
- `<TODO.md item id/link if deferred>`
```

## Resolved Bugs

Move completed entries here without deleting context.

### BUG-20260222-003

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-02-22 22:00 UTC`
- Last updated: `2026-02-22 22:31 UTC`
- Reported by: `operator report + API behavior review`
- Owner: `codex`
- Area: `server/auth`
- Environment: `prod` (`api-dbcheck1771548489.baseliner.online`)

#### Symptoms
- Requests without explicit credentials could resolve as admin context in some paths.

#### Reproduction
1. Send unauthenticated request to protected endpoints.
2. Observe admin-context behavior rather than strict `401` in fallback path.

#### Evidence
- Request/response: `/api/v1/admin/whoami` and `/api/v1/auth/*` behavior review during incident debugging.
- Logs: `server/src/baseliner_server/api/deps.py` fallback resolution in `get_principal`.

#### Impact
- Ambiguous auth behavior and higher risk of accidental privilege fallback.

#### Root Cause
- `get_principal` contained a bootstrap/fallback admin resolution path when explicit auth was absent.

#### Resolution
- Code changes:
  - `server/src/baseliner_server/api/deps.py` removed implicit admin fallback path and now returns `401 Authentication required` for missing credentials.
  - `server/tests/test_auth_required.py` added regression coverage for protected endpoint auth requirements.
- Ops changes:
  - None required; behavior is server runtime code-path only.

#### Verification
- Automated:
  - `cd server && pytest -q tests/test_auth_required.py` (and related auth/admin suites) pass.
- Manual:
  - Unauthenticated calls to `/api/v1/admin/*` and `/api/v1/auth/*` now return `401`.
- Result: `pass`

#### Follow-ups
- None.

### BUG-20260222-001

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-02-22 22:00 UTC`
- Last updated: `2026-02-22 22:31 UTC`
- Reported by: `operator report`
- Owner: `codex`
- Area: `server/auth`
- Environment: `prod` (`dbcheck1771548489`, tenant UI/Compliance)

#### Symptoms
- Compliance page failed because `/api/v1/auth/tenants` returned `403`.

#### Reproduction
1. Open tenant UI on `dbcheck1771548489`.
2. Load Compliance page.
3. Observe `GET /api/v1/auth/tenants -> 403`.

#### Evidence
- Request/response: `GET https://api-dbcheck1771548489.baseliner.online/api/v1/auth/tenants` returned `403` pre-fix.
- Logs: API logs showed `OPTIONS ... 200`, `GET ... 403`.

#### Impact
- Tenant auth bootstrap failed for some sessions; Compliance page did not load correctly.

#### Root Cause
- `/api/v1/auth/tenants` only accepted `UserPrincipal`; admin/service-key principals were rejected.

#### Resolution
- Code changes:
  - `server/src/baseliner_server/api/v1/auth.py` (`list_tenants` now supports `AdminPrincipal` and `ServiceKeyPrincipal`).
  - `server/tests/test_auth_tenants_admin.py` (new regression coverage).
- Ops changes:
  - Rolled new API image to instance `inst-783131dc`.

#### Verification
- Automated:
  - `cd server && pytest -q tests/test_auth_tenants_admin.py tests/test_auth_oidc.py::test_auth_tenants_lists_memberships` passed.
- Manual:
  - `GET /api/v1/auth/tenants` now returns `200` on prod instance.
- Result: `pass`

#### Follow-ups
- None.

### BUG-20260222-002

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-02-22 22:08 UTC`
- Last updated: `2026-02-22 22:31 UTC`
- Reported by: `operator report`
- Owner: `codex`
- Area: `server/compliance`
- Environment: `prod` (`dbcheck1771548489`, tenant `Test Tenant`)

#### Symptoms
- Compliance baseline packs were missing from `/compliance`.

#### Reproduction
1. Open Compliance page.
2. Baseline pack selector/query returns empty set.
3. Compare with existing policies and observe baseline pack policies present but not detected.

#### Evidence
- Request/response:
  - Pre-fix: `/api/v1/admin/policies?baseline_pack_only=true` returned `total: 0`.
  - Policies existed and had resource-level `controls`.
- Inspection:
  - Baseline pack policies lacked top-level `document.baseline_pack` metadata.

#### Impact
- Compliance workflows could not select baseline packs despite packs existing in tenant policies.

#### Root Cause
- `_baseline_pack_metadata` only recognized top-level `baseline_pack` metadata and did not infer packs from resource control mappings.

#### Resolution
- Code changes:
  - `server/src/baseliner_server/api/v1/admin/policies.py`:
    - baseline detection now infers pack/frameworks from resource `controls` when metadata is missing.
  - `server/tests/test_admin_policies_list_show.py`:
    - added regression test for legacy/resource-controls-only baseline packs.
  - `server/src/baseliner_server/api/v1/auth.py`:
    - superadmin tenant list normalization fix for enum scope handling.
- Ops changes:
  - Rolled API image to instance `inst-783131dc`.

#### Verification
- Automated:
  - `cd server && pytest -q tests/test_admin_policies_list_show.py tests/test_auth_tenants_admin.py` passed.
- Manual:
  - `GET /api/v1/admin/policies?baseline_pack_only=true` now returns 5 baseline packs for tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa`.
  - `GET /api/v1/auth/tenants` returns both `default` and `Test Tenant` in current prod response.
- Result: `pass`

#### Follow-ups
- None.
