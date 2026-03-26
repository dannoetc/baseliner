# agents.md

This repo contains two primary codebases:

- **server/**: Baseliner API + database migrations + admin UI backend
- **agent/**: Baseliner endpoint agent (Windows-first today)

This file is the “how we work” contract. As we discover sharp edges (CI failures, flaky tests, dev env gotchas), we **update this file** so the next person doesn’t repeat the same pain.

---

## Quick rules of thumb

- Keep changes small and reviewable.
- Prefer improving existing patterns over introducing new ones.
- If you add or change behavior that affects operators (API, policy semantics, logging, auth), update docs and/or add tests.
- If you fix a bug that could regress, add a test.
- If a bug is reported or discovered, track it in `BUGS.md` before or alongside the fix.
- Do not close bug-fix work without updating `BUGS.md` with status, root cause, resolution, and verification.
- If you hit a common dev/CI issue, add it to **Known Issues / Fixes** below.
- For software library items in production validation/publish workflows, use real customer-facing software names; reserve placeholder names for explicit local test seeds only.
- When introducing a new user flow, ship documentation in the same change set before marking work complete.
  Minimum required coverage:
  - UI path and entry point(s)
  - End-to-end workflow steps
  - Expected API/backend behavior
  - Validation/verification checklist (what to check in UI/logs/API)

## Bug Documentation Contract

- `BUGS.md` is the canonical defect ledger for this repo.
- When a bug is discovered during implementation, review, testing, or live verification, add or update the corresponding `BUGS.md` entry in the same task.
- New bugs belong in `Open Bugs` until verification is complete. Move them to `Resolved Bugs` only after verification is recorded.
- Each bug entry must capture:
  - environment and timestamp
  - symptoms
  - reproduction
  - evidence
  - impact
  - root cause
  - resolution
  - verification result
- If `BUGS.md` is not updated, bug work is incomplete.

## UI Guidance

UI work in either app must follow the shared design language in:

- `docs/ui-guidance.md`

Required for UI-affecting PRs:

- Reuse theme tokens and component defaults from `ui/src/theme.ts` and `control-ui/src/theme.ts`.
- Keep interactions consistent with existing patterns (work area on the left, details on the right where applicable, optional helper content collapsed by default).
- Capture before/after screenshots for changed states and keep them in `.artifacts/ui-audit/` during review.

## Workflow Language Contract

Use this language model consistently across UI, API docs, and operator-facing copy:

- **Policy** = desired state.
- **Task template** = guided policy composition path.
- **Onboarding plan** = staged rollout object for new endpoints/groups.
- **Assignment** = policy-to-target binding.
- **Remediation timeline** = automation attempts + outcomes.
- **Evidence** = audit-quality proof for compliance closure.

Do not introduce alternate primary rollout nouns (for example, `deployment`) in customer-facing surfaces without explicit product approval.

## Control Plane Host Operating Mode

This VM is a **control-plane host**, not a standalone tenant runtime.

- Keep local tenant services `api` and `ui` **stopped by default** on this host.
- Run only control-plane stack components needed for operations (for example `control-plane`, `control-ui`, edge proxy/cert services, and required data services).
- If image builds are needed for tenant rollout, build images locally as an artifact step, but do **not** leave local tenant `api/ui` containers running afterward.
- Prefer targeting tenant changes through control-plane workflows (provisioning/sync/release scripts) rather than running tenant app services directly on the control-plane host.

## Control Plane Release + Tenant Update Process

Use this process to release latest `api/ui` images and update a specific tenant instance (for example DB Check):

0) Commit first (required on this host):
```bash
git status --short
git add -A
git commit -m "<describe release change>"
git rev-parse --short HEAD
```

Rules:
- Do not run `scripts/release_instance_images.sh` from a dirty working tree.
- Release tags must map to a committed SHA so rollback and provenance are deterministic.

0a) If secrets are offloaded to Bitwarden, resolve runtime env first:
```bash
# Required env wiring in .env for Bitwarden-backed control-plane releases:
# CONTROL_BITWARDEN_ENABLED=true
# CONTROL_BITWARDEN_CLI_BIN=/usr/local/bin/bws   # optional; defaults to `bws`
# CONTROL_BITWARDEN_MAP_FILE=/home/dn/baseliner/scripts/secrets/bitwarden-control-plane.map
# CONTROL_BITWARDEN_ACCESS_TOKEN_FILE=/etc/baseliner/secrets/control_bitwarden_access_token

MAP_FILE="${CONTROL_BITWARDEN_MAP_FILE:-/home/dn/baseliner/scripts/secrets/bitwarden-control-plane.map}"
TOKEN_FILE="${CONTROL_BITWARDEN_ACCESS_TOKEN_FILE:-/etc/baseliner/secrets/control_bitwarden_access_token}"
BWS_BIN="${CONTROL_BITWARDEN_CLI_BIN:-bws}"
TOKEN="$(cat "$TOKEN_FILE")"

# Prefer fetching by key name to avoid stale secret IDs in older map files.
CONTROL_ADMIN_KEY_SECRET_ID="$(
  "$BWS_BIN" secret list --access-token "$TOKEN" --output json \
    | jq -r '.[] | select(.key=="CONTROL_ADMIN_KEY") | .id' \
    | head -n1
)"
CONTROL_ADMIN_KEY="$(
  "$BWS_BIN" secret get "$CONTROL_ADMIN_KEY_SECRET_ID" --access-token "$TOKEN" --output json \
    | jq -r '.value'
)"
export CONTROL_ADMIN_KEY
```

If `CONTROL_ADMIN_KEY` is empty after this step, refresh/sync the Bitwarden project mapping before running release commands.

If scripted releases return `401`, stop and verify:

- the live control-plane still accepts `CONTROL_ADMIN_KEY`
- `CONTROL_ACTION_MODE` matches the intended release/sync path
- `CONTROL_TENANT_ADMIN_KEY` is present when tenant-admin fanout is required
- `CONTROL_INTEGRATIONS_STUB_MODE` still matches the expected environment semantics
- the release script now exits non-zero on control-plane HTTP failures, so a failed run must be treated as a no-op until verified otherwise

Tenant provisioning and tenant-side feed sync also require:

- `CONTROL_K8S_FEED_PUBLIC_KEY` or `CONTROL_K8S_FEED_PUBLIC_KEY_FILE`
- `CONTROL_K8S_FEED_BASE_URL` if you are not using `https://feed.baseliner.online/feed/v1`

For the compose-based control-plane on this host, `.env` should point
`CONTROL_K8S_FEED_PUBLIC_KEY_FILE` at `/app/feed-data/keys/feed_ed25519_public.b64`.

If you use `--skip-import` for a no-op verification run, you must also pass an explicit
`--tag-suffix` that already exists in k3s. The script now refuses to mint a fresh immutable tag in
skip-import mode, because that can roll tenants into `ImagePullBackOff`.

If you rerun after a failed import with `--skip-build`, rerun from the same compose project/worktree
that produced the images. The script now refuses to fall back to global `baseliner-api:latest` /
`baseliner-ui:latest`, because that can silently retag stale local images.

1) Load control-plane env and list instances:
```bash
source .env
curl -fsS -H "X-Control-Admin-Key: ${CONTROL_ADMIN_KEY}" \
  "${VITE_CONTROL_API_BASE_URL:-https://baseliner.online/api}/instances?page=1&pageSize=200" | jq .
```

2) Run the release script targeting one instance:
```bash
./scripts/release_instance_images.sh \
  --environment prod \
  --instance-id <instance-id> \
  --reason "Release latest main and sync target instance"
```

3) Verify instance state after sync:
```bash
source .env
curl -fsS -H "X-Control-Admin-Key: ${CONTROL_ADMIN_KEY}" \
  "${VITE_CONTROL_API_BASE_URL:-https://baseliner.online/api}/instances/<instance-id>" | jq .
```

Verification criteria:
- `syncStatus` is `synced`
- `lastSyncAt` reflects the new run
- `recentEvents` includes the manual sync reason
- release output reports `failed: 0`
- tenant namespace shows `api`, `ui`, and `integration-worker` deployments available when dedicated workers are enabled

Failure handling:
- `scripts/release_instance_images.sh` must be treated as failed if:
  - control-plane rollout update returns non-2xx
  - control-plane environment sync returns non-2xx
  - control-plane sync returns `failed > 0` in the response body
- Do not treat a partially failed sync payload as a successful release.

## Agent Release Publish Process (Tenant)

Use this process when publishing a newer endpoint agent payload and registering it in a tenant (for example DB Check).

1) Publish payload + generate release JSON:
```bash
BASELINER_AGENT_FEED_BASE_URL="https://feed.baseliner.online/agent" \
  ./scripts/agent/prepare-agent-release.sh > /tmp/agent-release.json
```

Live host note:
- `feed.baseliner.online/feed/...` is now served from GCS through nginx.
- `feed.baseliner.online/agent/...` is still served from the canonical local path `/opt/baseliner/feed-data/agent`.
- On this host, publish agent artifacts with:
```bash
sudo env BASELINER_AGENT_PUBLISH_ROOT=/opt/baseliner/feed-data/agent \
  BASELINER_AGENT_FEED_BASE_URL="https://feed.baseliner.online/agent" \
  ./scripts/agent/prepare-agent-release.sh > /tmp/agent-release.json
```

Canonical path note:
- The durable host path is `/opt/baseliner/feed-data`.
- The nginx/certbot compose stack should be launched with:
```bash
export BASELINER_FEED_DATA_ROOT=/opt/baseliner/feed-data
```
- If the stack is launched from an alternate worktree without that env var, nginx can silently serve a different `./feed-data` tree.
- Control-plane feed publishing should also set:
  - `CONTROL_FEED_GCS_BUCKET`
  - `CONTROL_FEED_GCS_PROJECT`
  - `CONTROL_FEED_GCS_IMPERSONATE_SERVICE_ACCOUNT`
  - `CONTROL_FEED_PRIVATE_KEY_FILE`

Output contract:
- payload is published to both:
  - `https://feed.baseliner.online/agent/releases/<version>/...`
  - `https://feed.baseliner.online/agent/latest/...`
- generated release JSON points `artifact_storage_key` at the versioned updater script
- generated metadata includes:
  - `payload_base_url`
  - `manifest_url`
  - `hash_manifest_url`
  - latest and versioned payload/artifact URLs for rollback and audit

2) Resolve `CONTROL_ADMIN_KEY` (Bitwarden):
```bash
TOKEN="$(cat /etc/baseliner/secrets/control_bitwarden_access_token)"
KEY_ID="$(bws secret list --access-token "$TOKEN" --output json \
  | jq -r '.[] | select(.key=="CONTROL_ADMIN_KEY") | .id' | head -n1)"
CONTROL_ADMIN_KEY="$(bws secret get "$KEY_ID" --access-token "$TOKEN" --output json | jq -r '.value')"
```

3) Register release in tenant API and verify active state:
```bash
TENANT_API="https://api-<tenant-host>/api/v1"
curl -sS -X POST -H "X-Admin-Key: ${CONTROL_ADMIN_KEY}" \
  -H "Content-Type: application/json" \
  --data @/tmp/agent-release.json \
  "${TENANT_API}/admin/agent-releases"

curl -sS -H "X-Admin-Key: ${CONTROL_ADMIN_KEY}" \
  "${TENANT_API}/admin/agent-releases?limit=200&offset=0" | jq .
```

4) Ensure previous version is set inactive after cutover.
The server now deactivates any previous active release on the same channel when a newer release is created or promoted with `active: true`.

5) Accessibility check (required):
```bash
curl -sS -I https://feed.baseliner.online/agent/latest/Update-BaselinerAgent.ps1
curl -sS -I https://feed.baseliner.online/agent/latest/manifest.txt
curl -sS -r 0-1 https://feed.baseliner.online/agent/latest/baseliner-agent.exe | xxd -p -l 2
```
Expected EXE signature bytes: `4d5a`.

6) Windows lifecycle smoke (required before tenant pilot cutover):
```powershell
pwsh -File .\agent\scripts\smoke-agent-lifecycle.ps1 -ServerUrl https://api-<tenant-host> -Build
```
Pass criteria:
- installer completes and writes `%ProgramData%\Baseliner\logs\installer-<timestamp>.log`
- `BaselinerAgent` service reaches `Running`
- broker `Ping` / `GetSnapshot` / `CreateSupportBundle` succeed
- support bundle zip is created
- uninstall succeeds and removes service/binaries unless `-KeepInstalled` is used

7) Updater smoke (required before promoting a new latest pointer):
```powershell
pwsh -File .\agent\scripts\smoke-agent-update.ps1 -ServerUrl https://api-<tenant-host>
```
Pass criteria:
- `Update-BaselinerAgent.ps1` completes successfully
- `%ProgramData%\Baseliner\logs\update-<timestamp>.log` is written
- service returns to `RUNNING`
- broker `Ping` succeeds after update

Rollback guidance:
- Keep the previous feed payload published at a versioned path instead of relying only on `agent/latest`.
- To roll back a host, run `Update-BaselinerAgent.ps1` with `-PayloadBaseUrl` or `-ManifestUrl` pointed at the previous known-good versioned payload.
- After rollback, verify service state, broker `Ping`, and collect a fresh support bundle for evidence.

Reference: `internal-docs/operations/agent-release-publish.md`

## Versioning Discipline

We version `server` and `agent` independently, but for coordinated cross-component work we bump both.

Where versions live:
- Agent: `agent/pyproject.toml`, `agent/src/baseliner_agent/__init__.py`, and `agent/src/baseliner_agent/state.py` default.
- Server: `server/pyproject.toml`, `server/src/baseliner_server/__init__.py`.

Bump rules (required for every PR that changes behavior):
- Patch (`x.y.Z`): bug fixes/internal refactors with no new operator-facing capability and no contract changes.
- Minor (`x.Y.0`): new features, hardening, operational behavior changes, or backward-compatible API/contract additions.
- Major (`X.0.0`): breaking changes requiring explicit upgrade coordination.

Cross-component rule:
- If server↔agent contract changes (payload fields/enums/semantics/timing expectations), bump **both** components in the same PR.
- If change is isolated to one component, bump only that component.

Server API/version cadence (explicit):
- Any operator-facing server behavior change (API response shape, auth behavior, provisioning behavior, feed/sync semantics, audit semantics) requires at least a **minor** server version bump.
- If only internal bug fixes are merged, bump server patch at least once per batch of **5 merged fixes** (or sooner if releasing).
- Keep server version aligned in both files in the same PR:
  - `server/pyproject.toml` (`project.version`)
  - `server/src/baseliner_server/__init__.py` (`__version__`)
- Keep agent version aligned in both files when agent is bumped:
  - `agent/pyproject.toml` (`project.version`)
  - `agent/src/baseliner_agent/__init__.py` (`__version__`)

Build/release rule:
- Do not ship/publish images after behavior changes unless version files are updated per rules above and CI checks are green.
- On this control-plane host, always commit first, then release images from that commit SHA.

Release checklist item:
- Verify version constants are aligned before merge.
- Note the version bump and reason in PR/commit notes.

---

## Required local checks (matches CI)

Run these from the repo root.

### Formatting
```bash
ruff format --check .
Lint
ruff check .
Type checking
python -m mypy --config-file pyproject.toml server agent
Tests
(cd server && pytest -q)
(cd agent && pytest -q)
If you’re touching both server and agent, run all of the above.

Preferred workflow for changes
1) Identify the layer(s) you’re changing
Server-only: API routes, DB models/migrations, policy compilation, admin actions, reporting.

Agent-only: resource execution, OS-specific integrations (winget/registry/etc), logging, enrollment.

Both: changes to payload schemas, run item formats, evidence/export structures.

2) Add/adjust tests early
Server: prefer unit tests for policy/compiler logic, service functions, and API contract tests where practical.

Agent: prefer unit tests for resource execution parsing and deterministic output formatting.

3) Keep the contract stable
If you change anything that is part of the server↔agent contract:

run payloads

run item fields

status enums

evidence structures

…then update the appropriate docs (and ideally add a compatibility test).

4) Run the local CI sequence
Before pushing, run the commands in Required local checks.

Migrations
When you change DB models:

add an Alembic migration (server)

ensure the server test suite passes

confirm a fresh DB can migrate to head

If the migration requires backfill or has special order-of-operations, document it in:

the migration message/body, and

(if operationally relevant) in a doc under server/docs/ or docs/operations/

Logging & evidence expectations
When adding new run item fields or logs:

keep payload sizes bounded

prefer structured logs where possible

ensure run detail UI can handle missing/optional fields

include correlation/request IDs where available

When a feature is compliance-adjacent, ask:

“Can we prove what happened after the fact?”
If not, add evidence fields or audit hooks.

Known issues / fixes (keep updated)
Add entries here when you hit issues that are likely to recur.

Example template:

<Issue title>
Symptom:
Cause:
Fix:
Prevention (optional):

State file corruption prevents agent start
Symptom:
BaselinerAgent service starts then stops immediately; run-loop log shows "Expecting value: line 1 column 1 (char 0)".
Cause:
C:\\ProgramData\\Baseliner\\state.json became corrupted (often NUL bytes after abrupt shutdown).
Fix:
Rename the corrupt state file and restart the service:
Rename-Item "C:\\ProgramData\\Baseliner\\state.json" "state.json.bad-<date>"
Start-Service BaselinerAgent
Prevention (optional):
Agent now writes state atomically, keeps a backup, and auto-recovers from corrupt state on load (emits Event Log warning).

Postgres enum/type ordering breaks Alembic upgrades
Symptom:
`alembic upgrade head` fails with errors like `type "...supporttier" does not exist`, `invalid input value for enum ...: "local"`, or enum/text cast/type mismatch while backfilling.
Cause:
Migration steps used enum-backed columns/values before creating the enum type (or enum value), and one migration used `VARCHAR(36)` for FK columns targeting UUID PKs.
Fix:
For Postgres migrations:
- create enum types before first `add_column` use when needed
- add new enum values in an `autocommit_block()` before any UPDATE that uses the value
- drop/recreate conflicting check constraints around value rewrites
- cast enum literals explicitly in SQL backfills (`'value'::enumtype`) where needed
- use `sa.UUID().with_variant(sa.String(36), "sqlite")` for UUID FK/PK compatibility
Prevention (optional):
Always validate `alembic upgrade head` on a fresh Postgres database and on a DB at a realistic pre-migration revision (branch/merge point), not only on an already-upgraded local DB.

Host port 8000 is shadowed by a local Uvicorn process
Symptom:
Docker `api` container is healthy, but requests to `http://127.0.0.1:8000/openapi.json` return a different API (wrong title/routes), and auth checks appear to fail unexpectedly.
Cause:
Another local process is already listening on port `8000` (for example `python -m uvicorn app.main:app --port 8000`), so local requests hit that process instead of the intended Baseliner containerized API.
Fix:
Verify listeners and process command lines, then either stop the conflicting process or run Baseliner on a different host port / execute tests from inside the API container:
- `Get-NetTCPConnection -LocalPort 8000 -State Listen`
- `Get-CimInstance Win32_Process -Filter "ProcessId = <pid>" | Select-Object CommandLine`
- `docker exec baseliner-api schemathesis run http://127.0.0.1:8000/openapi.json ...`
Prevention (optional):
Before fuzzing or contract checks, confirm the live schema identity first:
- `curl http://127.0.0.1:8000/openapi.json` and validate `info.title` is `Baseliner API`.

Fast-path heartbeat posts to wrong device report endpoint
Symptom:
Agent logs show 404 or HTTP errors during policy-unchanged runs, often followed by run-loop interruption/crash behavior.
Cause:
Fast-path policy-not-modified reporting used `POST /api/v1/device/report` (singular) instead of the real endpoint `POST /api/v1/device/reports` (plural), and used a non-canonical payload shape.
Fix:
Upgrade to the fixed agent build; the fast-path now posts `SubmitReportRequest`-compatible payloads to `/api/v1/device/reports`, contains post failures, and queues fallback report payloads when needed.
Prevention (optional):
Add regression coverage for policy-not-modified fast-path reporting and run-loop exception containment so endpoint/payload regressions fail in CI.

False-positive token ACL warning in Event Log (older agent builds)
Symptom:
Event Log warns that `device_token.dpapi` ACL is broader than expected, but `icacls` output only shows SYSTEM/Administrators entries.
Cause:
ACL principal parsing in the agent could mis-handle `NT AUTHORITY\\SYSTEM` and normalize it incorrectly.
Fix:
Upgrade to the fixed agent build; ACL parsing now preserves the full principal and accepts equivalent SYSTEM aliases during validation.
Prevention (optional):
Keep ACL validation tests that include real-world `icacls` principal formats (including `NT AUTHORITY\\SYSTEM`) in CI.

Packaged agent reports stale version after update
Symptom:
`baseliner-agent.exe status` (or run diagnostics) keeps showing an older `agent_version` even after rebuilding/reinstalling.
Cause:
Frozen/PyInstaller builds may not expose `importlib.metadata` distribution metadata; older builds then fell back to the persisted `state.json` value, which can remain stale across upgrades.
Fix:
Upgrade to the fixed build; version resolution now falls back to the package `__version__` constant when metadata is unavailable.
Prevention (optional):
Keep a regression test that simulates missing metadata (`PackageNotFoundError`) so frozen builds always report the packaged version.

Installer picks stale payload from current directory
Symptom:
Running `Install-BaselinerAgent.ps1` appears to "succeed" but the service still runs an older agent build.
Cause:
If a stale `baseliner-agent.exe` exists in the current working directory, older installer logic could select it before the repo `dist` artifact.
Fix:
Use the updated installer; payload resolution now prefers script-adjacent bundle files and repo `dist` outputs before current-directory fallback, and logs the resolved `PayloadExe` path.
Prevention (optional):
Verify installer output shows the intended payload path and rebuild bundle artifacts before installing from `agent\\out`.

Pytest export/report tests fail with permission errors
Symptom:
`pytest -q` fails on compliance export/report tests with `PermissionError` writing under `/tmp/baseliner-exports`, and may also warn that `.pytest_cache` cannot be written.
Cause:
`pytest` was run as a non-root user while `/tmp/baseliner-exports` and/or `.pytest_cache` were created by root.
Fix:
Set ownership back to the active dev user:
```bash
sudo chown -R <user>:<group> /tmp/baseliner-exports /home/dn/baseliner/.pytest_cache
chmod 775 /tmp/baseliner-exports
```
Prevention (optional):
Avoid mixing root and non-root test runs in the same workspace.

Build-Agent.ps1 fails during ensurepip on this Windows host
Symptom:
`pwsh -File .\agent\packaging\Build-Agent.ps1` fails early with `ensurepip failed` or `PermissionError` under `%LOCALAPPDATA%\Temp`, and `py -3.12` may also report `No installed Python found!` even though `python` works.
Cause:
This admin session can hit temp-directory ACL issues during venv bootstrap, and the `py` launcher resolution is less reliable than the direct `python.exe` path on this host.
Fix:
Build with a repo-local temp directory and explicitly pass `-Python python`:
```powershell
$env:TEMP = "$PWD\.tmp\build-temp"
$env:TMP = $env:TEMP
pwsh -File .\agent\packaging\Build-Agent.ps1 -Python python
```
Prevention (optional):
On this host, prefer the direct `python` interpreter for agent packaging and keep build temp files under the repo when running as Administrator.

When to update this file
Update agents.md when:

a CI command changes

you discover a recurring developer setup issue

a common test failure has a known fix

you introduce a new repo-wide convention that affects how others work (naming, structure, patterns)

This is a living document.

---

## Task backlog (`TODO.md`)

Track deferred implementation work in `TODO.md` at the repo root.

Rules:
- Add operational/security follow-ups there when discovered during coding, reviews, or incident/debug work.
- Keep items actionable with a short scope, owner (if known), and acceptance criteria.
- When an item is completed, remove it from `TODO.md` in the same PR that implements it.

## Bug lifecycle (`BUGS.md`)

Track bug reports, triage, fixes, and verification in `BUGS.md` at the repo root.

Rules:
- Create/update a `BUGS.md` entry for each distinct bug using id format `BUG-YYYYMMDD-###`.
- Keep each entry current as it moves through: `reported` -> `triaged` -> `in_progress` -> `fixed_pending_verify` -> `resolved`.
- Include concrete evidence: endpoint/status, logs, timestamps, instance/tenant context, and screenshots when applicable.
- Do not mark `resolved` until verification steps and outcomes are written in the entry.
- If any bug work is intentionally deferred, add a linked item in `TODO.md`.
- For regressions, add a test where feasible and reference it in the bug entry.

## Security lifecycle (`SECURITY_BUGS.md`)

Track security findings, triage, remediation, and closure verification in `SECURITY_BUGS.md`.

Rules:
- Create/update a `SECURITY_BUGS.md` entry for each distinct security issue using id format `SEC-YYYYMMDD-###`.
- Always include severity, SOC 2 controls mapping, owner, SLA due date, and a stable finding fingerprint.
- Link run artifacts from `.artifacts/security/runs/<run_id>/` (at minimum `evidence-index.json`).
- Do not mark `resolved` until verification steps are written and closure verification is captured.
- If remediation is deferred, add a linked `TODO.md` item with explicit acceptance criteria and due date.
- Keep `.env` secret handling explicitly tracked as accepted risk until secrets manager migration is complete.
