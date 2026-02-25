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

### BUG-20260225-001

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-02-25 18:22 UTC`
- Last updated: `2026-02-25 18:44 UTC`
- Reported by: `operator report (local host)`
- Owner: `codex`
- Area: `agent`
- Environment: `local` (`control-plane host: C:\Users\Administrator\Documents\GitHub\baseliner`)

#### Symptoms
- Agent inventory reports Firefox as installed.
- Actual Firefox executable is not present on disk.
- Reported source appears to be Windows package metadata/Winget path.

#### Reproduction
1. Run Baseliner agent inventory/reporting on local Windows host.
2. Observe Firefox marked as installed in agent output/policy evidence.
3. Validate local filesystem and installed-app artifacts:
   - `C:\Program Files\Mozilla Firefox\firefox.exe` missing
   - `C:\Program Files(x86)\Mozilla Firefox\firefox.exe` missing
   - `C:\Users\Administrator\AppData\Local\Mozilla Firefox\firefox.exe` missing
4. Compare with Windows uninstall metadata showing `Mozilla Firefox (x64 en-US)` entry.

#### Evidence
- Host checks (2026-02-25 18:22 UTC):
  - File checks: all standard Firefox executable paths missing.
  - Registry uninstall entries: `Mozilla Firefox (x64 en-US)` present (`DisplayVersion 146.0`, `Publisher Mozilla`).
- Agent behavior: operator-observed false positive in installed software reporting for Firefox.
- Host checks (2026-02-25 18:30 UTC):
  - `winget list --id Mozilla.Firefox --exact --scope machine` reports `Mozilla Firefox (x64 en-US) Mozilla.Firefox 146.0`.
  - `C:\Program Files\Mozilla Firefox` exists but contains no top-level `*.exe` artifacts (residual files only).
  - Local probe now classifies the entry as `orphaned: true` with `no_executable_signal: true`.
- Post-deploy verification (2026-02-25 18:42-18:44 UTC):
  - Installed agent `0.4.0` via `agent/packaging/Build-Agent.ps1` + `Install-BaselinerAgent.ps1` on host.
  - `run-once` heartbeat run succeeded (`run_id=5758b8dc-44eb-427f-b0ff-70b73b9634d2`, `status=succeeded`, `agent_version=0.4.0`).
  - Forced apply run captured drift and failed as expected (`run_id=e40b71b7-1c3e-40f4-b936-e2bdbac2b94a`, Firefox item has `stale_registration_detected=true`, `local_install_footprint.orphaned=true`).

#### Impact
- Installed-software evidence can be incorrect (false positives), reducing trust in compliance and vulnerability posture data.
- Policy decisions that depend on software presence may be evaluated incorrectly.

#### Root Cause
- `winget.package` detect/validate logic trusted `winget list` output as authoritative installed state.
- On this host, stale registration metadata remained (`Mozilla.Firefox` list/registry entry) while executable footprint was missing, producing a false-positive compliance result.

#### Resolution
- Code changes:
  - `agent/src/baseliner_agent/resources/winget_package.py`: add local install-footprint probe and stale-registration classification (`local_install_footprint`, `stale_registration_detected`) in detect/validate evidence; treat orphaned registration as not installed.
  - `agent/src/baseliner_agent/winget.py`: add `parse_list_entry_output` helper to extract display name/id/version from `winget list` rows for evidence correlation.
  - `agent/tests/test_winget_package_scripts.py`: add regression test for stale registration (winget reports installed, local executable footprint missing).
  - Version bump (behavior change): `0.3.3` -> `0.4.0` in:
    - `agent/pyproject.toml`
    - `agent/src/baseliner_agent/__init__.py`
    - `agent/src/baseliner_agent/state.py`
- Ops changes: build and deploy updated agent binary, then verify run-item evidence on this host.
- References: working tree changes (commit/PR pending).

#### Verification
- Automated:
  - `pytest -q agent/tests/test_winget_package_scripts.py` -> `7 passed`
  - `pytest -q agent/tests/test_winget_resolution_wrapper.py` -> `13 passed`
  - `ruff check` on modified files -> pass
- Manual:
  - Live host probe confirms stale-registration state is detectable:
    - winget row parsed as `Mozilla Firefox (x64 en-US) / Mozilla.Firefox / 146.0`
    - footprint probe returns `orphaned: true`, `install_location_has_exe: false`, `no_executable_signal: true`
  - End-to-end validation from deployed `0.4.0` agent confirms server-side run evidence includes stale-registration fields for Firefox.
- Result: `pass`

#### Follow-ups
- Consider adding a defensive verification layer for package presence (for example, executable existence checks for selected software rules) and regression tests for stale package metadata scenarios.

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
