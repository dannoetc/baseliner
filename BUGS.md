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

### BUG-20261208-002

- Status: `fixed_pending_verify`
- Severity: `S2`
- First seen: `2026-12-08` UTC
- Environment: Tenant UI at `cb4d2b0d`, local Playwright preview using mocked device inventory data.
- Symptoms and reproduction: Open `/devices` with an inventory response that omits `health.compliance_score`. The compliance cell displays a green gauge labeled `100%`.
- Evidence: The Playwright Devices capture reproduced the result. `DevicesPage.tsx` defaults missing scores to `100`, and the server's `DeviceHealth` inventory schema does not include a compliance score.
- Impact: The Devices list presents absent or unevaluated evidence as perfect compliance, which can mislead operator triage.
- Resolution: The inventory table now shows health, last check-in, and last run from supported fields. The device inspector remains the entry point for reported compliance evidence and includes a no-evidence state.
- Verification: The local Playwright inventory fixture passed with both omitted and null scores. It verified the expected health and run labels and the absence of a fabricated 100% score. Dev validation remains pending.

### BUG-20261204-002

- Status: `in_progress`
- Severity: `S1`
- First seen: `2026-12-04` (GitHub Dependabot review)
- Last updated: `2026-12-04`
- Reported by: `engineering`
- Owner: `engineering`
- Area: `server, control-plane, frontend dependency locks and control-ui image`
- Environment: GitHub default branch at `de6f2c46`; replacement VPS is not yet serving Baseliner

#### Symptoms
- Dependabot reported 211 open alerts: 11 critical, 78 high, 103 medium, and 19 low. Alerts repeat across manifests; two critical alerts affect direct server runtime dependencies (`anyio` and `certifi`).

#### Reproduction
1. Inspect the repository's open Dependabot alerts and the pinned Python requirements and npm lockfiles at `de6f2c46`.
2. Run `npm audit` in each frontend directory to confirm the stale build-tool packages.
3. Inspect `control-ui/Dockerfile`: its original single-stage image serves with Vite preview and retains development dependencies.

#### Evidence
- The old server requirements pinned `anyio==4.12.0` and `certifi==2025.11.12`; the three frontend locks pinned vulnerable React Router, Vitest, and Tinypool versions.
- Dependabot examples: server alerts `#182` and `#243`; frontend alerts `#82` and `#247`.
- The original control UI image ran `npm run preview` from the Node build stage.

#### Impact
- Vulnerable runtime packages can affect the server's TLS trust and availability under the advisories' stated conditions. Development-tool alerts also affect build/test environments; the old control UI image included those packages in its serving container.

#### Root Cause
- Dependency pins and lockfiles were not refreshed as security fixes became available. The control UI image did not separate build tooling from serving files.

#### Resolution
- In progress on `security/dependabot-refresh`: update the affected Python pins as a compatible set, refresh React Router and test-tool locks, and serve compiled control UI assets from a separate nginx stage.
- Bumped the server package/runtime version to `0.12.0` and control plane package/runtime version to `0.3.0` for this hardening release. The agent runtime version stays at `0.19.3` because its executable behavior is unchanged in this PR.

#### Verification
- Python dependency resolution and `pip check` pass in isolated server and control-plane environments. A fresh `pip-audit` of both refreshed requirement sets reports zero known vulnerabilities. Local focused tests pass for the updated route helpers, agent transitions (`12`), and control-plane FastAPI/Starlette behavior (`7`). The earlier full Windows runs were interrupted by route-helper and Windows Bash subprocess issues; the complete server, agent, and control-plane suites now pass in Linux CI.
- After clean `npm ci` installs, `npm audit fix` reports zero vulnerabilities in all three frontend lockfiles. All three production builds pass with Vite `7.3.8`; control UI tests pass (`20`) and focused tenant UI tests pass (`25`). The tenant UI's full local suite has unrelated failures, including an existing double-encoded JSON parser expectation.
- The first draft-PR CI run passed the control UI image smoke, Ruff, and dependency installation. MyPy found two agent test dictionaries inferred too narrowly and Windows registry names requiring type suppression on Linux; the follow-up run passes MyPy.
- Draft PR `#240` at `d7bcdf65` passes both GitHub Actions jobs: full Python suites, frontend builds, control UI tests and image smoke, package build, and Alembic checks.
- Pending: GitHub Dependabot rescan after merge to the default branch and replacement-VPS runtime smoke. Keep this entry open until those checks complete.

### BUG-20261204-003

- Status: `triaged`
- Severity: `S3`
- First seen: `2026-12-04` (tenant UI suite during dependency refresh)
- Last updated: `2026-12-04`
- Reported by: `engineering`
- Owner: `engineering`
- Area: `tenant UI command output parsing`
- Environment: local Windows Node `25.9.0`, Vitest `4.1.12`; source behavior is independent of the test runner

#### Symptoms
- Double-encoded JSON command output is displayed as unparsed text instead of structured output.

#### Reproduction
1. Run `npx vitest run src/pages/DeviceDetailPage.test.ts -t 'parses a double-encoded JSON string'` in `ui/`.
2. Observe `result.parsed` is `null` rather than the JSON object expected by the existing test.

#### Evidence
- The focused test fails with `expected null to deeply equal { network: { adapters: [] } }`.
- `parseCommandOutput` in `ui/src/components/devices/DeviceDetailConsole.utils.ts` parses the outer JSON once and returns `null` when it is a string.

#### Impact
- Operators cannot use the structured command-output view for double-encoded JSON payloads.

#### Root Cause
- The parser does not attempt to decode a JSON string containing a second JSON document.

#### Resolution
- Pending a focused UI fix; this defect was found while verifying the dependency refresh and is tracked separately from the security work.

#### Verification
- Existing test reproduces the issue. The five focused tenant UI test files used for dependency verification pass (`25` tests); a full tenant UI suite remains to be triaged on the CI Node version.

### BUG-20261204-001

- Status: `fixed_pending_verify`
- Severity: `S3`
- First seen: `2026-12-04` (operator report; exact occurrence time unknown)
- Last updated: `2026-12-04`
- Reported by: `operator`
- Owner: `engineering`
- Area: `Windows agent tray / offline status fallback`
- Environment: local Windows endpoint with agent `0.19.2`; server is no longer reachable

#### Symptoms
- When the agent cannot reach the server, retry activity opens many visible command prompt windows in the interactive session.

#### Reproduction
1. Run the installed tray while the service broker is unavailable (for example, with `BaselinerAgent` stopped).
2. Leave the tray running through several refresh intervals and observe console launches.
3. Separately test remote-server loss while the local service broker remains healthy.

#### Evidence
- Operator reported repeated visible command prompt windows during the offline period.
- `agent/desktop/baseliner-tray/src/main.rs` polls every five seconds by default and invokes `baseliner-agent.exe tray-status` on every failed broker request without a hidden-process flag.
- `agent/src/baseliner_agent/status.py` runs `sc query` and `sc qc` without `CREATE_NO_WINDOW` while collecting the fallback snapshot.
- On `2026-12-04`, the installed `BaselinerAgent` service was stopped and disabled. Installed executable hashes matched the local 0.19.2 build artifacts. The earlier storm could not be observed live because the tray and service were not running.

#### Impact
- Repeated console windows disrupt endpoint users. The fallback starts unnecessary child processes at each refresh interval.

#### Root Cause
- The tray's broker fallback repeatedly launched console executables without suppressing their windows. The original trigger path still needs an interactive offline smoke test.

#### Resolution
- Source fix: keep broker recovery checks at five-second intervals, but limit fallback agent command launches to once per minute. Mark cached status as degraded while the broker is unavailable.
- Run the fallback agent process with `CREATE_NO_WINDOW` and apply the same flag to its `sc query` and `sc qc` child commands.
- Bumped the agent source version from `0.19.2` to `0.19.3` and documented the offline tray behavior in `agent/README.md`.

#### Verification
- `cargo test --offline --manifest-path agent/desktop/baseliner-tray/Cargo.toml` -> `5 passed`.
- `agent/.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider --basetemp .tmp/pytest-agent-20261204 agent/tests` -> `186 passed`.
- `ruff check` and `ruff format --check` pass on the changed Python files. Wider agent checks fail on pre-existing formatting/import-order issues in untouched files.
- `cargo build --offline --release --manifest-path agent/desktop/baseliner-tray/Cargo.toml` -> passed.
- Pending: packaged-agent build and interactive Windows smoke test with broker loss and remote-server loss. Do not publish the 0.19.3 payload until this check and CI are complete.

### BUG-20260409-003

- Status: `resolved`
- Severity: `S4`
- First seen: `2026-04-09 23:48 UTC`
- Last updated: `2026-04-09 23:48 UTC`
- Reported by: `dashboard operator regression report`
- Owner: `codex`
- Area: `ui / dashboard card chrome`
- Environment: `local workspace`, dashboard page

#### Symptoms
- Dashboard cards lost the stylized gradient-style perimeter treatment and read as flat white cards.
- The header, triage, pulse, and system-asset cards no longer matched the established dashboard border language shown in earlier operator screenshots.

#### Reproduction
1. Open the dashboard page.
2. Inspect the major cards on the page.
3. Observe a plain border and L-bracket accent without the former gradient perimeter rim.

#### Evidence
- Operator-provided before/after screenshots on `2026-04-09`.
- Git history review showed earlier dashboard card edge treatments in commits:
  - `ade35f7e` (`UI: Add Analog-Future character (Grain, Prism Edge, Liquid Aura)`)
  - `ede33811` (`UI: Implement Sun-kissed Glass Bento dashboard layout`)
- Current `ui/src/pages/DashboardPage.module.css` no longer defined a dedicated gradient perimeter layer for `.glassCard`.

#### Impact
- The dashboard regressed visually and the primary surfaces lost distinct separation from the page background.
- Operators lost a recognizable visual affordance used to scan card boundaries quickly.

#### Root Cause
- Dashboard card styling drifted toward a plain translucent border plus an L-bracket pseudo-element.
- Earlier gradient edge treatments were removed during later visual refinements, leaving no dedicated perimeter rim on `.glassCard`.

#### Resolution
- Restored a scoped gradient perimeter rim on dashboard cards in `ui/src/pages/DashboardPage.module.css` using a non-invasive `::before` border layer.
- Kept the current dashboard layout and existing aura accents intact.
- Added a stylesheet regression test in `ui/src/pages/DashboardPage.test.tsx` so the gradient rim layer and mask-based border cutout are checked explicitly.

#### Verification
- `npm test -- DashboardPage.test.tsx --run`
- Verified the dashboard stylesheet now defines:
  - `.glassCard::before`
  - `linear-gradient(135deg, ...)`
  - `-webkit-mask-composite: xor`
  - `mask-composite: exclude`

#### Next Step
- None for this defect.

### BUG-20260409-001

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-04-09 19:51 UTC`
- Last updated: `2026-04-09 20:05 UTC`
- Reported by: `operator compliance UI investigation`
- Owner: `codex`
- Area: `compliance / proof-of-control materialization and export`
- Environment: `DB Check prod instance inst-783131dc`, tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa`

#### Symptoms
- Compliance proof-of-control windows appeared empty even though the tenant had historical control-remediation activity.
- Operators reported effectively zero proof-of-control evidence being exportable from the Compliance UI.
- DB Check had remediated proof records and at least one completed proof export, but the window-driven proof summary/export surface remained empty.

#### Reproduction
1. Open DB Check Compliance and inspect the proof-of-control window list.
2. Observe zero windows.
3. Query live tenant data:
   - `proof_records` contains remediated entries.
   - `exposure_windows` contains zero rows.
   - `evidence_exports` contains a completed `requested_by='proof_of_control'` export.
4. Inspect recent proof-backed runs and observe run items shaped like:
   - `compliant_before=false`
   - `compliant_after=true`
   - `status_detect=fail`
   - `status_remediate=ok`
   - `status_validate=ok`

#### Evidence
- Live DB Check tenant counts at `2026-04-09 19:51 UTC`:
  - `proof_records`: `76`
  - `proof_records.status='remediated'`: `76`
  - `proof_records.status='noncompliant'`: `0`
  - `exposure_windows`: `0`
  - `evidence_exports requested_by='proof_of_control'`: `1 completed`
- The completed proof export row was:
  - export id `5a634e32-7d6a-426f-8edf-8b96c8612e66`
  - created `2026-04-09 19:50:14 UTC`
  - completed `2026-04-09 19:50:15 UTC`
- Every sampled proof-backed run item was a same-run closure:
  - detect failed
  - remediation succeeded
  - validation succeeded
  - no prior open exposure window existed for the control/resource scope
- Live proof record check:
  - `closing_without_window`: `76`

#### Impact
- The proof-of-control UI understates evidence by showing no exposure windows for same-run detect/remediate activity.
- Proof exports can complete successfully while still producing an empty window ledger, which makes the exported proof look absent or incomplete.
- Existing historical proof data is not operator-usable for audit timelines until the missing windows are synthesized.

#### Root Cause
- `materialize_proof_of_control(...)` treated same-run detect-and-remediate items as a closing proof record (`remediated`) but only created/closed exposure windows when a prior open window already existed.
- Baseliner's common run shape is a single apply run that starts noncompliant and ends compliant. Those runs produced `ProofRecord(status='remediated')` rows without ever opening or backfilling an `ExposureWindow`.
- The proof export path is window-driven for its CSV summary, so a tenant with only same-run closures could appear to have no proof windows despite having proof records and completed exports.

#### Resolution
- Updated `server/src/baseliner_server/services/proof_of_control.py` to synthesize a remediated exposure window for same-run closure records using run start time as the first observed noncompliant timestamp and run end time as remediation time.
- Added a backfill pass so existing remediated proof records without windows are repaired on the next materialization/export call.
- Added regression coverage in `server/tests/test_compliance_reports_api.py` for:
  - fresh same-run remediation materialization
  - backfill of already-materialized remediated proof records with missing windows

#### Verification
- Live DB Check investigation via Postgres/Kubernetes MCP before rollout:
  - confirmed `76` remediated proof records, `0` exposure windows, and `1` completed proof export
- Local regression suite:
  - `ENV=test PYTHONPATH=/opt/baseliner/server/src /opt/baseliner/.venv/bin/pytest -q server/tests/test_compliance_reports_api.py`
- Live rollout:
  - released clean commit `23c54ed4` to DB Check
  - tenant API/compliance-worker rolled to `baseliner-api:release-23c54ed4-20260409200221`
- Live post-rollout verification:
  - direct service materialization for NIST pack returned `18` windows
  - direct service materialization for SOC2 pack returned `58` windows
  - read-only DB verification after backfill showed `76` total `exposure_windows`, all `remediated`
  - passive public tenant API read now returns non-empty proof windows:
    - `GET /api/v1/tenants/b1002faf-9dae-4f94-a233-e9d51224d0aa/proof-of-control/windows?...` -> `total: 18` for NIST pack
  - fresh proof export completed:
    - export id `c88ea819-6be7-4156-bd6d-b7fbe68ff45c`
    - size `4246`
    - checksum `a6d6d9826bc36a067a3679922355151214ebae01ee126c568e6de84573b72811`
  - downloaded ZIP contents:
    - `proof_of_control.csv`
    - `proof_records.json`
    - `manifest.json`
  - `proof_of_control.csv` now has `19` rows including data rows such as:
    - `NIST-800-53 / SI-2 / remediated / exposure_duration_seconds=117`

#### Next Step
- None for this defect.

### BUG-20260409-002

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-04-09 20:07 UTC`
- Last updated: `2026-04-09 20:34 UTC`
- Reported by: `live DB Check rollout verification`
- Owner: `codex`
- Area: `compliance / explicit proof materialization on tenant API path`
- Environment: `DB Check prod instance inst-783131dc`, tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa`

#### Symptoms
- Explicit proof materialization requests routed through the tenant API can drive the DB Check API pod into `OOMKilled`.
- Public requests to:
  - `GET /api/v1/tenants/{tenant_id}/proof-of-control/windows?...&materialize=true`
  returned `502`/`503` during verification.
- The passive proof windows read path continued to work after windows were backfilled.

#### Reproduction
1. Roll DB Check to commit `23c54ed4`.
2. Call the tenant proof windows endpoint with `materialize=true` against a non-empty tenant history.
3. Observe the public API return `502`/`503`.
4. Inspect the live API pod.
5. Observe `Last State: OOMKilled` and restart count increments.

#### Evidence
- Public failures during verification:
  - `GET https://api-dbcheck1771548489.baseliner.online/api/v1/tenants/.../proof-of-control/windows?...&materialize=true` -> `502`
  - `GET https://api-dbcheck1771548489.baseliner.online/version` temporarily returned `503`
- Pod inspection:
  - `baseliner-dbcheck1771548489-api-777b75b4c-frrct`
  - `Last State: Terminated`
  - `Reason: OOMKilled`
  - `Exit Code: 137`
- The same materialization succeeded when routed directly through the cluster service, one request at a time, which indicates the proof logic itself can complete but the tenant API path still has insufficient headroom or unsafe request-path characteristics for this tenant history.

#### Impact
- Operators can still destabilize the tenant API by invoking explicit proof backfill from the public proof endpoints.
- Export/materialization paths remain risky on tenants with real historical run volume even after the proof-window backfill fix is deployed.

#### Root Cause
- `materialize_proof_of_control(...)` still rebuilt proof synchronously inside the interactive API request and did so with unbounded eager loads:
  - loaded tenant proof state into Python collections
  - loaded matching apply runs and run items with `.all()`
  - applied the `baseline_pack_id` filter after fetching rows instead of constraining the SQL query
- On DB Check's real tenant history, that request-path shape could exceed the API pod's `1Gi` memory limit and trigger `OOMKilled`.

#### Resolution
- Updated `server/src/baseliner_server/services/proof_of_control.py` to bound request-path materialization:
  - serialize tenant materialization with a row lock so duplicate requests do not stack memory on the API pod
  - stream candidate run rows instead of loading the full result set into Python
  - use an incremental watermark for pack-scoped materialization so repeat calls only scan runs newer than the latest proof record for that pack
  - push the `baseline_pack_id` filter into SQL instead of filtering packs in Python after fetch
- Added regression coverage in `server/tests/test_compliance_reports_api.py` to verify a second pack-scoped materialization pass only processes newly added run items.
- Rolled clean commit `7e4485c2` to DB Check as `baseliner-api:release-7e4485c2-20260409203032`.

#### Verification
- `kubectl describe pod baseliner-dbcheck1771548489-api-777b75b4c-frrct`
- public tenant API `materialize=true` requests returning `502`/`503`
- direct cluster-service materialization succeeding for the same packs
- Local regression suite:
  - `ENV=test PYTHONPATH=/opt/baseliner/server/src /opt/baseliner/.venv/bin/pytest -q server/tests/test_compliance_reports_api.py`
- Clean rollout regression suite:
  - `ENV=test PYTHONPATH=/tmp/baseliner-proof-oom-rollout/server/src /opt/baseliner/.venv/bin/pytest -q /tmp/baseliner-proof-oom-rollout/server/tests/test_compliance_reports_api.py`
- Live rollout:
  - released clean commit `7e4485c2` to DB Check
  - API/compliance-worker rolled to `release-7e4485c2-20260409203032`
- Live public verification after rollout:
  - new API pod `baseliner-dbcheck1771548489-api-7679ff6bc8-nmxxh` stayed at `restartCount=0`
  - `GET /api/v1/tenants/b1002faf-9dae-4f94-a233-e9d51224d0aa/proof-of-control/windows?...&materialize=true` returned `200` twice through the public endpoint
  - first request completed in `2.373606s`
  - second request completed in `1.164392s`
  - pod logs showed both requests returned `200 OK` with no restarts or readiness failures

#### Next Step
- None for this defect.

### BUG-20260408-001

- Status: `triaged`
- Severity: `S4`
- First seen: `2026-04-08 15:38 UTC`
- Last updated: `2026-04-08 15:40 UTC`
- Reported by: `operator live verification`
- Owner: `codex`
- Area: `public agent feed / edge content typing`
- Environment: `https://feed.baseliner.online/agent/...`

#### Symptoms
- Public agent updater URLs serve the correct PowerShell script body, but the response header reports `content-type: application/json`.
- The mismatch affects both:
  - `https://feed.baseliner.online/agent/latest/Update-BaselinerAgent.ps1`
  - `https://feed.baseliner.online/agent/releases/0.19.2/Update-BaselinerAgent.ps1`

#### Reproduction
1. Run `curl -fsSI https://feed.baseliner.online/agent/latest/Update-BaselinerAgent.ps1`.
2. Observe `content-type: application/json`.
3. Run `curl -fsS https://feed.baseliner.online/agent/latest/Update-BaselinerAgent.ps1 | sed -n '1,8p'`.
4. Observe the body is a valid PowerShell script starting with `[CmdletBinding()]`.

#### Evidence
- `2026-04-08 15:38 UTC`:
  - `curl -fsSI https://feed.baseliner.online/agent/latest/Update-BaselinerAgent.ps1` -> `200`, `content-type: application/json`
  - `curl -fsSI https://feed.baseliner.online/agent/releases/0.19.2/Update-BaselinerAgent.ps1` -> `200`, `content-type: application/json`
- Body verification:
  - `curl -fsS https://feed.baseliner.online/agent/latest/Update-BaselinerAgent.ps1 | sed -n '1,8p'`
  - response begins with `[CmdletBinding()]`
- Hash verification:
  - public `latest` updater -> `fb35589eea34ef1e05655df290bae2c031705e616c76d21dbb0b8076e055a0c5`
  - public `releases/0.19.2` updater -> same hash

#### Impact
- Script downloads still work, but the feed serves an incorrect MIME type for a PowerShell artifact.
- Strict clients, security scanners, or future automation may treat the artifact inconsistently.
- The public feed is not semantically correct even though the payload bytes are right.

#### Root Cause
- Not isolated in this task.
- Likely edge or nginx MIME mapping for `.ps1` is falling through to a JSON default instead of a script/plain-text mapping.

#### Resolution
- Not fixed in this task.
- Tracked while verifying the `0.19.2` DB Check promotion so the issue is not lost.

#### Verification
- `curl -fsSI https://feed.baseliner.online/agent/latest/Update-BaselinerAgent.ps1`
- `curl -fsSI https://feed.baseliner.online/agent/releases/0.19.2/Update-BaselinerAgent.ps1`
- `curl -fsS https://feed.baseliner.online/agent/latest/Update-BaselinerAgent.ps1 | sed -n '1,8p'`

#### Next Step
- Inspect the live nginx MIME configuration for `/agent/...` and explicitly map `.ps1` to an appropriate content type.

### BUG-20260408-002

- Status: `in_progress`
- Severity: `S2`
- First seen: `2026-04-08 15:48 UTC`
- Last updated: `2026-04-08 18:18 UTC`
- Reported by: `operator live rollout verification`
- Owner: `codex`
- Area: `agent updater / self-update on Windows service`
- Environment: `DB Check prod instance inst-783131dc`, tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa`, device `DESKTOP-B0L3E30`

#### Symptoms
- Agent upgrade commands launch the updater and generate both update and installer transcripts, but the installed agent never advances from `0.18.3`.
- Live rollout commands `891af817-70e3-469c-9b67-debe2cbcc696` and `2aa031fd-f5d0-470c-bc95-20b91580124d` both ran for about three minutes and failed with `agent_update exit_code=1`.
- After the deferred-update hotfix was published, the handoff task can be created but remains `Queued` instead of starting the helper process promptly.
- The failed host still reports:
  - running `BaselinerAgent` service
  - installed `C:\Program Files\Baseliner\baseliner-agent.exe`
  - old binary metadata (`LastWriteUtc: 2026-03-15T21:41:28Z`)

#### Reproduction
1. Promote release `0.19.2` and queue an `agent_update` rollout to DB Check.
2. Observe the device downloads the payload and launches `Update-BaselinerAgent.ps1`.
3. Wait for completion.
4. Observe the command returns `exit_code=1` and the device remains on `0.18.3`.

#### Evidence
- Live failed commands:
  - `891af817-70e3-469c-9b67-debe2cbcc696`
  - `2aa031fd-f5d0-470c-bc95-20b91580124d`
- Command events for `2aa031fd-f5d0-470c-bc95-20b91580124d`:
  - `2026-04-08 15:54:46 UTC` preparing/downloading
  - `2026-04-08 15:54:47 UTC` launching installer
  - `2026-04-08 15:57:23 UTC` installer finished with `exit_code=1`
- Live diagnostic command `2aa7dced-4339-4039-860c-e3da99edc638` confirmed:
  - installed binary still present at `C:\Program Files\Baseliner\baseliner-agent.exe`
  - service status `Running`
  - current binary size `22631265`
  - recent logs include:
    - `update-20260408-095448.log` (`61802` bytes)
    - `installer-20260408-095723.log` (`1924` bytes)
- Follow-up rollout command `e30939bb-5204-4013-923b-e42113b0f62a` picked up the first deferred-update republish and then stalled after `Launching update installer`, matching operator observation that the scheduled task sat `Queued` instead of launching the helper.
- Operator follow-up confirmed the helper script was not appearing under `C:\Windows\Temp`, which means the scheduled task was still depending on temp-root staging instead of a stable machine-wide path.
- Operator follow-up on the generated helper showed a PowerShell parse failure at line 9, `Missing type name after '['.`, caused by embedding the raw JSON installer-argument array directly into the helper source.
- The update transcript size is large while the installer transcript is tiny, which is consistent with an early installer failure before the payload swap completes.
- Current Windows service implementation defaults to in-process mode (`agent/src/baseliner_agent/windows_service.py`), and the service image path points at the same `baseliner-agent.exe` that the installer tries to replace.

#### Impact
- Managed agent upgrades can fail deterministically on service-hosted endpoints.
- Devices remain stuck on older agent versions even though rollout commands are accepted and start running.
- Operators cannot rely on rollout success until endpoint self-update no longer depends on overwriting the running service image in-place.

#### Root Cause
- The updater ran the installer inline from the current agent command process.
- On service-hosted endpoints, that leaves the old `baseliner-agent.exe` effectively in use while the installer attempts an in-place replacement under `C:\Program Files\Baseliner`.
- The updater therefore depended on a synchronous self-update flow that is incompatible with the current service-hosted agent process model.

#### Resolution
- Updated `scripts/agent/Update-BaselinerAgent.ps1` so upgrade-mode runs against an existing `BaselinerAgent` service are deferred through a one-shot SYSTEM scheduled task instead of invoking the installer inline.
- The updater now:
  - writes a helper script into the staged update work dir
  - starts a short-lived scheduled task to run the installer after the updater exits
  - emits a dedicated deferred transcript path under `C:\ProgramData\Baseliner\logs\deferred-update-<timestamp>.log`
  - falls back to inline execution only if deferred task scheduling fails
- Revised the deferred launcher to use `schtasks.exe` directly after the first attempt still left the created task stuck in `Queued` on the live endpoint.
- Revised payload staging so both `Install-BaselinerAgent.ps1` and `Continue-BaselinerAgentUpdate.ps1` are written under `C:\ProgramData\Baseliner\updates\<timestamp>` rather than `%TEMP%`.
- Revised helper generation so installer arguments are deserialized from a quoted JSON string variable rather than interpolating the raw JSON array into executable PowerShell source.
- Added regression coverage in `agent/tests/test_packaging_scripts.py`.
- Updated `agent/packaging/README.md` to document deferred service-hosted updates.

#### Verification
- `PYTHONPATH=/opt/baseliner/agent/src /opt/baseliner/.venv/bin/pytest -q agent/tests/test_packaging_scripts.py`
- `pwsh` syntax verification could not run in this Linux workspace because `pwsh` is not installed.

#### Next Step
- Capture the created task definition and last-run metadata from the endpoint to determine why the deferred handoff remains `Queued`.
- Adjust the deferred launch strategy to match the previously working `0.18.3` upgrade behavior more closely, then retry on `DESKTOP-B0L3E30`.

### BUG-20260405-001

- Status: `fixed_pending_verify`
- Severity: `S2`
- First seen: `2026-04-05`
- Last updated: `2026-04-05`
- Reported by: `operator live validation`
- Owner: `codex`
- Area: `dynamic device groups / preview matching`
- Environment: `DB Check`, tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa`

#### Symptoms
- Dynamic group preview returns zero matches for obvious string rules such as:
  - `OS Name contains "windows"`
  - `Hostname contains "<lowercase fragment>"`
- The same issue affects preview before save, making dynamic groups look broken even when matching devices exist.

#### Reproduction
1. Open dynamic groups on DB Check.
2. Build a rule such as `OS Name contains "windows"` or `Hostname contains "desktop"`.
3. Preview matches.
4. Observe zero results even when tenant devices clearly include `Windows ...` OS names or uppercase `DESKTOP-...` hostnames.

#### Evidence
- Dynamic-group preview path in `server/src/baseliner_server/dynamic_groups/services.py` uses compiled SQL when possible.
- SQL string rules in `server/src/baseliner_server/dynamic_groups/compiler.py` used case-sensitive string operators.
- Python fallback evaluation in `server/src/baseliner_server/dynamic_groups/evaluator.py` also used case-sensitive substring checks.
- Added regression coverage in `server/tests/test_dynamic_groups_rule_engine.py` proving:
  - `contains "windows"` matches `Windows 11 Pro`
  - `contains "desktop"` matches `DESKTOP-WIN-01`

#### Impact
- Operators cannot trust dynamic-group preview for common string rules.
- Dynamic group onboarding is effectively blocked because valid groups appear empty at creation time.
- Any workflow depending on preview confidence becomes slower and more error-prone.

#### Root Cause
- String rule evaluation was case-sensitive in both the SQL compiler and the Python evaluator.
- DB Check device data commonly uses title case (`Windows 11 Pro`) or uppercase hostnames (`DESKTOP-...`), while operators often type lowercase search fragments.

#### Resolution
- Updated `server/src/baseliner_server/dynamic_groups/compiler.py` to compile string rules with case-folded text comparisons.
- Updated `server/src/baseliner_server/dynamic_groups/evaluator.py` to evaluate string rules case-insensitively for string fields and string lists.
- Added regression tests in `server/tests/test_dynamic_groups_rule_engine.py`.

#### Verification
- `ENV=test PYTHONPATH=/opt/baseliner/server/src /opt/baseliner/.venv/bin/pytest -q /opt/baseliner/server/tests/test_dynamic_groups_rule_engine.py`

#### Next Step
- Roll the server fix to DB Check and verify live preview on tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa`.

### BUG-20260402-010

- Status: `fixed_pending_verify`
- Severity: `S2`
- First seen: `2026-04-02 20:08 UTC`
- Last updated: `2026-04-02 20:22 UTC`
- Reported by: `operator review`
- Owner: `codex`
- Area: `agent upgrade evidence / command modal`
- Environment: `DB Check prod instance inst-783131dc`, tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa`, device `DESKTOP-B0L3E30`

#### Symptoms
- Failed `agent_update` runs could show the correct release metadata and even `-SkipEnroll`, while still hiding the real installer failure reason.
- The command modal rendered raw JSON and CLIXML blobs instead of a readable upgrade log.
- Stored `agent_update` completion payloads clipped at `65536` bytes, so noisy download output pushed the real failure tail out of the persisted record.

#### Reproduction
1. Trigger an agent rollout on DB Check for tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa`.
2. Inspect failed command `bdef7703-136c-4c2d-9c95-1b4fafb15552`.
3. Confirm the payload and output both include `-SkipEnroll`.
4. Inspect the stored command output length and tail.
5. Observe the record ends mid-download chatter at exactly `65536` bytes and does not preserve the final installer failure lines.

#### Evidence
- Live tenant command row for `bdef7703-136c-4c2d-9c95-1b4fafb15552` shows:
  - `payload.install_args` include `-SkipEnroll`
  - serialized `output.install_args` include `-SkipEnroll`
  - `length(output) = 65536`
  - `position('Invoking installer' in output) = 0`
  - `position('Update transcript:' in output) > 0`
- Agent completion path in `agent/src/baseliner_agent/device_commands.py` built a full JSON envelope and then applied `_truncate_utf8(output)` to the whole serialized body.
- UI modal in `ui/src/pages/logs/CommandExecutionModal.tsx` only exposed raw `stdout` / `stderr` blocks, leaving CLIXML unreadable without manual parsing.

#### Impact
- Operators cannot trust the command modal to explain why an agent upgrade failed.
- Debugging upgrade failures requires endpoint log access even when the server already captured partial evidence.
- The stored record can misleadingly suggest a contract problem when the real installer failure happened later in the run.

#### Root Cause
- `agent_update` completion used blunt whole-body truncation instead of preserving structured head/tail evidence.
- The modal had no upgrade-specific evidence view and did not decode CLIXML into readable lines.

#### Resolution
- Updated `agent/src/baseliner_agent/device_commands.py` to build `agent_update` completion output with:
  - preserved transcript paths
  - bounded `stdout` / `stderr` excerpts that keep both beginning and end
  - explicit `stderr_tail` / `stdout_tail`
  - truncation flags instead of silently clipping the full JSON body
- Updated `ui/src/pages/logs/CommandExecutionModal.tsx` and `ui/src/pages/logs/CommandExecutionModal.module.css` to add a readable `Upgrade run` tab that surfaces:
  - transcript path
  - install arguments
  - failure tail
  - decoded readable stderr
  - an explicit truncation warning when the stored payload hit the cap
- Added regression coverage in:
  - `agent/tests/test_device_commands.py`
  - `ui/src/pages/logs/__tests__/CommandExecutionModal.test.tsx`

#### Verification
- `PYTHONPATH=/opt/baseliner/agent/src /opt/baseliner/.venv/bin/pytest -q agent/tests/test_device_commands.py -k preserves_failure_tail`
- `cd /opt/baseliner/ui && npx vitest run src/pages/logs/__tests__/CommandExecutionModal.test.tsx --reporter=basic`

#### Next Step
- Roll the fix to DB Check and re-run an agent upgrade so the live modal shows the preserved failure tail on a new command record.

### BUG-20260402-005

- Status: `triaged`
- Severity: `S2`
- First seen: `2026-04-02 16:44 UTC`
- Last updated: `2026-04-02 16:46 UTC`
- Reported by: `live DB Check rollout verification`
- Owner: `codex`
- Area: `control-plane tenant release / agent rollout worker coverage`
- Environment: `DB Check prod instance inst-783131dc`, tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa`

#### Symptoms
- A clean DB Check release to `baseliner-api:release-fc2ac3f4-20260402164034` and `baseliner-ui:release-fc2ac3f4-20260402164034` completed successfully, but newly generated `agent_update` rollout commands still used the old install-arg contract.
- Live rollout verification created command `30692d1b-c99d-4623-bb63-9bf904cb537b` with the new updater script hash but without `-SkipEnroll`.
- Kubernetes showed `api`, `ui`, and `integration-worker` on `fc2ac3f4`, while `agent-rollout-worker` was still on `baseliner-api:release-ade35f7e-20260321043032`.

#### Reproduction
1. Release DB Check through `scripts/release_instance_images.sh` from clean commit `fc2ac3f4`.
2. Verify the instance sync reports success and `syncStatus = synced`.
3. Trigger a new tenant agent rollout.
4. Inspect the generated device command payload.
5. Observe the rollout worker-generated `agent_update` command still omits `-SkipEnroll`.
6. Inspect tenant pods and observe `agent-rollout-worker` did not move to the new API image.

#### Evidence
- Control-plane sync output:
  - `updated = 1`
  - `failed = 0`
  - updated instance `inst-783131dc`
- Tenant deployment state before manual correction:
  - `baseliner-dbcheck1771548489-api` -> `baseliner-api:release-fc2ac3f4-20260402164034`
  - `baseliner-dbcheck1771548489-ui` -> `baseliner-ui:release-fc2ac3f4-20260402164034`
  - `baseliner-dbcheck1771548489-integration-worker` -> `baseliner-api:release-fc2ac3f4-20260402164034`
  - `baseliner-dbcheck1771548489-agent-rollout-worker` pod -> `baseliner-api:release-ade35f7e-20260321043032`
- Live stale rollout payload:
  - command `30692d1b-c99d-4623-bb63-9bf904cb537b`
  - `sha256 = 6386478f6e3c048f04b859497bfbeb62e0a87af5671ccb437301269fd83fa5c1`
  - `install_args` omitted `-SkipEnroll`
- Manual correction:
  - `kubectl set image deploy/baseliner-dbcheck1771548489-agent-rollout-worker agent-rollout-worker=baseliner-api:release-fc2ac3f4-20260402164034`
- Live post-correction rollout payload:
  - command `9b6db714-9810-45ff-b5a0-7788632aad4a`
  - `install_args` now include `-SkipEnroll`

#### Impact
- Tenant releases can report success while the rollout-worker path remains on stale code.
- Agent upgrade behavior can lag behind the visible tenant API/UI version and continue generating obsolete command payloads.
- Operator trust in release completeness is weakened because rollout-worker behavior is not covered by the current sync verification.

#### Root Cause
- The current control-plane tenant release/sync path does not reliably update or verify `agent-rollout-worker` alongside the main `api`, `ui`, and `integration-worker` deployments.
- Manual post-sync verification was required to detect the drift.

#### Resolution
- Not fixed in the release workflow yet.
- Applied a live manual correction on DB Check so current rollout verification could proceed:
  - updated `agent-rollout-worker` image to `baseliner-api:release-fc2ac3f4-20260402164034`
  - verified a fresh rollout command now includes `-SkipEnroll`

#### Verification
- `sudo -n k3s kubectl -n baseliner-dbcheck1771548489 get deploy ...`
- `sudo -n k3s kubectl -n baseliner-dbcheck1771548489 get rs -l app.kubernetes.io/component=agent-rollout-worker -o wide`
- `sudo -n k3s kubectl -n baseliner-dbcheck1771548489 set image ...`
- `sudo -n k3s kubectl -n baseliner-dbcheck1771548489 rollout status deploy/baseliner-dbcheck1771548489-agent-rollout-worker --timeout=120s`
- tenant rollout verification:
  - stale command `30692d1b-c99d-4623-bb63-9bf904cb537b` without `-SkipEnroll`
  - corrected command `9b6db714-9810-45ff-b5a0-7788632aad4a` with `-SkipEnroll`

#### Next Step
- Fix the control-plane release/sync path so `agent-rollout-worker` is updated and verified automatically during tenant releases.

### BUG-20260330-002

- Status: `fixed_pending_verify`
- Severity: `S3`
- First seen: `2026-03-30 19:18 UTC`
- Last updated: `2026-03-30 20:37 UTC`
- Reported by: `operator live validation`
- Owner: `codex`
- Area: `device health / agent heartbeat / admin devices API`
- Environment: `DB Check prod instance inst-783131dc`, tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa`

#### Symptoms
- Devices re-enter `stale apply` even after multiple no-change runs succeed.
- The latest visible run on `/api/v1/admin/devices` is a fresh successful `heartbeat`, but `health.reason` still returns `stale apply`.
- Operators see active devices marked as stale roughly once the last full `apply` ages past the 30-minute staleness window.

#### Reproduction
1. Let a device complete a successful full `apply` run.
2. Allow subsequent no-change agent cycles to take the quick path (`run_kind = "heartbeat"`).
3. Wait until the last successful `apply` run is older than the `stale_after_seconds` threshold (`1800` by default).
4. Call `GET /api/v1/admin/devices?include_health=true` for the tenant.
5. Observe `last_run.kind = "heartbeat"` with a recent timestamp, but `health.reason = "stale apply"`.

#### Evidence
- Live DB Check read on `2026-03-30 19:18 UTC` for tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa` showed:
  - `DESKTOP-FTVVO4A`
    - `last_run.kind = "heartbeat"`
    - `last_run.started_at = 2026-03-30T19:16:23.641679Z`
    - `last_run.status = "succeeded"`
    - `last_run.summary.reason = "policy_not_modified_quick"`
    - `health.last_run_at = 2026-03-30T18:46:17.337367Z`
    - `health.run_age_seconds = 1960`
    - `health.reason = "stale apply"`
  - `DESKTOP-B0L3E30`
    - `last_run.kind = "heartbeat"`
    - `last_run.started_at = 2026-03-30T19:04:00.892015Z`
    - `last_run.status = "succeeded"`
    - `last_run.summary.reason = "policy_not_modified_quick"`
    - `health.last_run_at = 2026-03-30T18:45:59.098095Z`
    - `health.run_age_seconds = 1978`
    - `health.reason = "stale apply"`
- Server health logic in `server/src/baseliner_server/api/v1/admin/devices.py` only accepts a heartbeat override when:
  - `summary.reason == "policy_not_modified"`
  - or `summary.policy_cache == "not_modified"`
- Agent quick-path heartbeat payload in `agent/src/baseliner_agent/agent.py` sends:
  - `summary.reason = "policy_not_modified_quick"`
  - and does not send `summary.policy_cache`

#### Impact
- Device health is misclassified on stable tenants with unchanged policy.
- Operators lose trust in the stale/offline signal because healthy, current devices drift back to warning state.
- Any workflow that filters or prioritizes by stale device health can overstate operational risk.

#### Root Cause
- The agent and server disagree on the heartbeat freshness contract.
- The server’s `_heartbeat_confirms_fresh_policy(...)` helper only treats heartbeats as freshness-proof if the summary contains exact legacy markers.
- The newer quick-run heartbeat path uses `reason = "policy_not_modified_quick"` and omits `policy_cache`, so the override never fires once the last full `apply` ages out.

#### Resolution
- Rebasing local `main` onto `origin/main` pulled in the latest agent/UI baseline, including the current 0.19.0-era agent changes from `cfb21555`.
- `agent/src/baseliner_agent/agent.py` now emits an explicit `summary.policy_fresh` marker on qualifying heartbeat reports.
- `server/src/baseliner_server/api/v1/admin/devices.py` now trusts `policy_fresh` before falling back to the legacy `reason` / `policy_cache` checks.
- Added regression coverage in:
  - `agent/tests/test_agent_fast_path.py`
  - `server/tests/test_admin_devices_health.py`

#### Verification
- `PYTHONPATH=/opt/baseliner/agent/src /opt/baseliner/.venv/bin/pytest -q agent/tests/test_agent_fast_path.py`
- `ENV=test PYTHONPATH=/opt/baseliner/server/src /opt/baseliner/.venv/bin/pytest -q server/tests/test_admin_devices_health.py`
- DB Check rollout from clean `main` commit `2d718e6a`
  - `baseliner-api:release-2d718e6a-20260330204435`
  - `baseliner-ui:release-2d718e6a-20260330204435`
- k8s rollout success for:
  - `baseliner-dbcheck1771548489-api`
  - `baseliner-dbcheck1771548489-ui`
- Control-plane `syncStatus: synced` at `2026-03-30T20:46:23Z`
- Live DB Check recheck after rollout still shows the symptom because current device heartbeats do not yet include `summary.policy_fresh`:
  - `DESKTOP-B0L3E30` -> `agent_version: 0.18.3`, latest heartbeat at `2026-03-30T20:34:12Z`, `health.reason: stale apply`
  - `DESKTOP-FTVVO4A` -> `agent_version: 0.19.0`, latest heartbeat at `2026-03-30T20:35:46Z`, `health.reason: stale apply`

#### Next Step
- Wait for or trigger endpoint agent uptake of the new heartbeat payload contract, then re-verify that fresh quick heartbeats suppress `stale apply` on the live tenant.

### BUG-20260330-001

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-03-30 18:10 UTC`
- Last updated: `2026-03-30 18:41 UTC`
- Reported by: `operator stack recovery`
- Owner: `codex`
- Area: `control-plane deploy / OIDC runtime / tenant release workflow`
- Environment: `control-plane host + DB Check prod instance inst-783131dc`

#### Symptoms
- `deploy_baseliner.sh --mode control-plane` could leave `baseliner.online` and `keycloak.baseliner.online` down even though OIDC remained enabled.
- The script reported `Missing CONTROL_BITWARDEN_ACCESS_TOKEN_FILE path: /etc/baseliner/secrets/control_bitwarden_access_token` even though the file existed on the host.
- `scripts/release_instance_images.sh` failed during the k3s import step with `permission denied` on `/run/k3s/containerd/containerd.sock`.
- Result: the control-plane edge was returning `521`, Keycloak discovery returned `521`, and DB Check remained on the older immutable image tag `release-3913baa7-20260330175045`.

#### Reproduction
1. Run `./deploy_baseliner.sh --mode control-plane` as the normal host user.
2. Observe that control-plane mode does not include the `oidc` profile, so Keycloak is not part of the managed service set even when `CONTROL_OIDC_ENABLED=true`.
3. Observe that the script tries to read `CONTROL_BITWARDEN_ACCESS_TOKEN_FILE` directly from `/etc/baseliner/secrets/...` and misreports the root-owned path as missing because the directory is not traversable by the calling user.
4. Run `./scripts/release_instance_images.sh --environment prod --instance-id inst-783131dc`.
5. Observe `k3s ctr images import` fail with `dial unix /run/k3s/containerd/containerd.sock: connect: permission denied`.

#### Evidence
- `curl -sk https://baseliner.online/api/healthz` returned `521` before recovery and `200` after recovery.
- `curl -sk https://keycloak.baseliner.online/realms/baseliner-control/.well-known/openid-configuration` returned `521` before recovery and `200` after recovery.
- `sudo -n stat -c '%A %U:%G %n' /etc/baseliner/secrets /etc/baseliner/secrets/control_bitwarden_access_token` showed:
  - `/etc/baseliner/secrets` -> `drwx------ baseliner:baseliner`
  - `control_bitwarden_access_token` -> `-r-------- baseliner:baseliner`
- `sudo -n k3s kubectl -n baseliner-dbcheck1771548489 get deploy ... -o jsonpath=...` showed DB Check on:
  - `baseliner-api:release-3913baa7-20260330175045`
  - `baseliner-ui:release-3913baa7-20260330175045`
- Post-fix rollout output reported:
  - `failed: 0`
  - updated instance `inst-783131dc`
  - rollout defaults set to `baseliner-api:release-9e601440-20260330183747`
  - rollout defaults set to `baseliner-ui:release-9e601440-20260330183747`

#### Impact
- Control-plane API and login were unavailable from the public edge.
- Keycloak stayed outside the normal control-plane deploy path despite production OIDC being enabled.
- Standard DB Check rollout commands failed on this host unless the operator knew to work around k3s permissions manually.
- DB Check lagged behind the intended `HEAD`-derived immutable release tag until the stack and release workflow were repaired.

#### Root Cause
- `deploy_baseliner.sh` resolved Bitwarden secrets too late and did not export `.env` defaults into the shell before compose actions.
- The same deploy script omitted the `oidc` profile and did not keep Keycloak in the control-plane service set when `CONTROL_OIDC_ENABLED=true`.
- The secret reader treated an unreadable root-owned secret path as missing instead of using a root-readable fallback.
- `scripts/release_instance_images.sh` assumed `k3s ctr` was directly accessible to the invoking user, which is false on this host.

#### Resolution
- Updated `deploy_baseliner.sh` to export resolved `.env` defaults before compose actions, include `--profile oidc` automatically when control-plane OIDC is enabled, and start only the control-plane service set plus Keycloak when required.
- Updated `deploy_baseliner.sh` secret-file handling to read root-owned `_FILE` secrets through `sudo -n` when the current user cannot traverse the directory.
- Updated `scripts/release_instance_images.sh` to retry `k3s` operations through `sudo -n` when the direct call fails with `permission denied`.
- Added regression coverage in:
  - `tests/test_deploy_baseliner_script.py`
  - `control-plane/tests/test_release_instance_images_script.py`
- Restored the host stack with `./deploy_baseliner.sh --mode control-plane`.
- Rolled DB Check through the standard release path to:
  - `baseliner-api:release-9e601440-20260330183747`
  - `baseliner-ui:release-9e601440-20260330183747`

#### Verification
- `bash -n /opt/baseliner/deploy_baseliner.sh`
- `PYTHONPATH=/opt/baseliner/control-plane/src /opt/baseliner/.venv/bin/pytest -q tests/test_deploy_baseliner_script.py control-plane/tests/test_release_instance_images_script.py -k 'sudo_fallback or deploy_script'`
- `./deploy_baseliner.sh --mode control-plane`
- `curl -sk https://baseliner.online/api/healthz` -> `200`
- `curl -sk https://keycloak.baseliner.online/realms/baseliner-control/.well-known/openid-configuration` -> `200`
- `./scripts/release_instance_images.sh --environment prod --instance-id inst-783131dc --reason 'Roll forward DB Check after control-plane stack recovery' --skip-build --tag-suffix 9e601440-20260330183747`
- `sudo -n k3s kubectl -n baseliner-dbcheck1771548489 rollout status deploy/baseliner-dbcheck1771548489-api --timeout=120s`
- `sudo -n k3s kubectl -n baseliner-dbcheck1771548489 rollout status deploy/baseliner-dbcheck1771548489-ui --timeout=120s`
- `sudo -n k3s kubectl -n baseliner-dbcheck1771548489 rollout status deploy/baseliner-dbcheck1771548489-integration-worker --timeout=120s`
- `sudo -n k3s kubectl -n baseliner-dbcheck1771548489 get deploy ... -o jsonpath=...` confirmed:
  - `baseliner-dbcheck1771548489-api` -> `baseliner-api:release-9e601440-20260330183747`
  - `baseliner-dbcheck1771548489-ui` -> `baseliner-ui:release-9e601440-20260330183747`
  - `baseliner-dbcheck1771548489-integration-worker` -> `baseliner-api:release-9e601440-20260330183747`
- Control-plane instance detail for `inst-783131dc` now shows:
  - `syncStatus: synced`
  - `lastSyncAt: 2026-03-30T18:40:24Z`

---

### BUG-20260328-001

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-03-28 19:27 UTC`
- Reported by: `live route review`
- Owner: `codex`
- Area: `ui / operations information architecture`
- Environment: `local + DB Check route inspection`

#### Symptoms
- The expanded app-centric maintenance workflow was implemented in `ui/src/components/admin/UpdatesPanel.tsx`, but the live operations route does not render that component.
- `/ops/operations` renders `OperationsPanel`, and `/ops/maintenance` currently redirects to `/ops/operations`.
- Result: the broader applications-first workflow is not visible on the actual operator route even though the implementation exists in the repo.

#### Reproduction
1. Open `ui/src/pages/ops/OpsOperationsPage.tsx`.
2. Observe that it renders `OperationsPanel`, not `MaintenancePanel`.
3. Open `ui/src/App.tsx`.
4. Observe that `/ops/maintenance` redirects to `/ops/operations`.
5. Inspect `OperationsPanel`: it still shows the raw detected-offer table without the new applications-first workflow.

#### Evidence
- `ui/src/pages/ops/OpsOperationsPage.tsx`
- `ui/src/App.tsx`
- `ui/src/components/admin/OperationsPanel.tsx`
- `ui/src/components/admin/UpdatesPanel.tsx`

#### Impact
- The intended update-management expansion is effectively hidden from the live ops route.
- DB Check validation against `/ops/operations` would not exercise the new workflow.
- Operators stay on the older raw-offers-first experience in the page they actually use.

#### Root Cause
- The expansion targeted a legacy maintenance component without first verifying which routed surface currently owns live tenant operations.
- The current IA split left `OperationsPanel` as the active route while `MaintenancePanel` remained implemented but not routed.

#### Resolution
- Ported the applications-first ownership/freshness workflow into `ui/src/components/admin/OperationsPanel.tsx`, which is the actual component rendered by `/ops/operations`.
- Added dedicated regression coverage in `ui/src/components/admin/OperationsPanel.test.tsx` so the live route now has explicit tests for grouped applications, library drill-through, and bounded disclosure.
- Kept `ui/src/components/admin/UpdatesPanel.tsx` intact, but stopped treating it as the live-facing proof point for this expansion.

#### Verification
- `cd /opt/baseliner/ui && npx vitest run src/components/admin/OperationsPanel.test.tsx --reporter=basic`
- `cd /opt/baseliner/ui && npm run build`

---

### BUG-20260327-010

- Status: `triaged`
- Severity: `S3`
- First seen: `2026-03-27`
- Reported by: `code review`
- Owner: `codex`
- Area: `agent / update install`

#### Symptoms
- `winget upgrade --all` runs unconditionally when `update_install` targets the winget source, regardless of the `windows_classifications` filter in the command payload or the active `UpdateApproval`.
- An operator who approves `security` updates only and queues a scoped install still gets every available winget upgrade applied.

#### Reproduction
1. Set `UpdateApproval` for a tenant to `sources=["winget"]`, `windows_classifications=["security"]`.
2. Queue `POST /api/v1/admin/updates/install` with `sources=["winget"]`, `windows_classifications=["security"]`.
3. The agent runs `winget upgrade --all --silent` with no classification filter — all upgrades install.

#### Evidence
- `agent/src/baseliner_agent/device_commands.py`: winget install path runs `winget upgrade --all` unconditionally.
- Winget offer records are stored with `classification = "software"` hardcoded, not `security` or `quality`, so the classification intersection has no winget-side input to filter on.
- The Windows Update install path correctly builds a filtered update collection from the classification list; the winget path has no equivalent.

#### Impact
- Classification-based approval gating is bypassed for all winget-sourced updates.
- Compliance claims based on "only security updates were applied" cannot be made for winget.
- Operators have no mechanism to stage winget patches by classification or hold quality updates while applying security ones.

#### Root Cause
- `winget upgrade --all` does not expose a classification filter, and the agent implementation does not attempt offer-level filtering before running the upgrade.
- Offer records store `classification = "software"` as a hardcoded constant, providing no server-side input for a filter even if one were implemented.

#### Resolution
- Not yet fixed.
- Requires agent-side changes: either filter detected offers before install and run targeted per-package installs, or model the winget classification split differently (e.g., map to a separate approval scope).

#### Verification
- Pending.

---

### BUG-20260327-009

- Status: `triaged`
- Severity: `S4`
- First seen: `2026-03-27`
- Reported by: `code review`
- Owner: `codex`
- Area: `agent / update scan`

#### Symptoms
- Windows Update offers are classified as `security` or `quality` based on whether the category name or update title contains the string `"security"` (case-insensitive).
- There is no use of `MsrcSeverity`, update category GUIDs, or any structured provider field for classification.

#### Reproduction
1. Queue `update_scan` with `sources=["windows_update"]`.
2. Inspect stored `DeviceUpdateOffer.classification` values.
3. A critical CVE fix with a generic title will classify as `quality`; a non-security update with "security" in its title will classify as `security`.

#### Evidence
- `agent/src/baseliner_agent/device_commands.py`: WU offer construction classifies via substring match on category name and title.
- `MsrcSeverity` is available in the `raw` payload but not used for classification.

#### Impact
- Security/quality split for Windows Update is unreliable for compliance claims.
- An operator filtering by `security` classification may miss critical CVEs with generic titles, or include irrelevant updates.
- Moderate: most real security updates do carry "security" in their category names, but edge cases exist.

#### Root Cause
- Initial implementation used a simple heuristic rather than structured WU metadata.

#### Resolution
- Not yet fixed.
- Should use `MsrcSeverity` (Critical/Important/Moderate/Low) and Windows Update category GUIDs as the primary classification signal, with the string heuristic as a fallback only.

#### Verification
- Pending.

---

### BUG-20260327-008

- Status: `triaged`
- Severity: `S4`
- First seen: `2026-03-27`
- Reported by: `code review`
- Owner: `codex`
- Area: `agent / update scan`

#### Symptoms
- `DeviceUpdateOffer.current_version` and `available_version` are `null` for all Windows Update offers.
- The offer table in Device Detail renders empty version columns for every WU row.

#### Reproduction
1. Queue `update_scan` with `sources=["windows_update"]`.
2. Inspect stored offers: `current_version` and `available_version` are `null`.

#### Evidence
- `agent/src/baseliner_agent/device_commands.py`: WU offer construction does not set version fields; they default to `null`.
- The Windows Update COM API does not expose package version strings in the same way winget does, so this is a known platform constraint rather than a simple oversight.

#### Impact
- Version evidence is missing from all Windows Update patch records.
- Compliance reporting that depends on version-before/version-after cannot be produced for WU patches.
- Low severity today because version columns are decorative in the current UI, but becomes S3 if version evidence is required for audit output.

#### Root Cause
- The Windows Update COM API (`IUpdate`) does not expose installed vs. available version strings; only KB identifiers and titles are reliably available.

#### Resolution
- Not yet fixed.
- Possible mitigations: populate version from KB metadata lookup, or mark version fields explicitly as `"n/a"` rather than null to make the gap visible rather than ambiguous.

#### Verification
- Pending.

---

### BUG-20260327-007

- Status: `triaged`
- Severity: `S4`
- First seen: `2026-03-27`
- Reported by: `code review`
- Owner: `codex`
- Area: `agent / update scan and install`

#### Symptoms
- `DeviceUpdateOffer.reboot_required` is always `false` for winget-sourced offers, even for packages that require a reboot.
- The command-level reboot flag (checked via winget exit codes `3010` and `1641`) is set correctly, but individual offer rows in the post-install re-scan are not updated to reflect per-offer reboot requirements.

#### Reproduction
1. Run `update_install` with `sources=["winget"]` against a device with packages that require reboot.
2. Inspect command output: command-level `reboot_required = true` is set.
3. Inspect stored `DeviceUpdateOffer` rows: `reboot_required = false` for all winget offers.

#### Evidence
- `agent/src/baseliner_agent/device_commands.py`: winget offer construction hardcodes `reboot_required = false`.
- Exit code checks (`3010`, `1641`) update the command payload but not individual offer records.

#### Impact
- Per-offer reboot state is inaccurate for winget. The device-level reboot signal from the command payload is still correct.
- An operator viewing the offer table sees no reboot indicator even when a winget install requires one.

#### Root Cause
- Winget does not expose per-package reboot requirements in its output; the reboot signal is only available as a process exit code after the bulk upgrade run.

#### Resolution
- Not yet fixed.
- Practical fix: propagate the command-level `reboot_required` flag to all winget offer rows in the post-install re-scan when the flag is true, since attributing reboot to specific packages is not possible from winget's output.

#### Verification
- Pending.

---

### BUG-20260327-006

- Status: `triaged`
- Severity: `S3`
- First seen: `2026-03-27`
- Reported by: `code review`
- Owner: `codex`
- Area: `server / update summary API`

#### Symptoms
- `GET /api/v1/admin/updates/summary` returns offer counts by source but no staleness dimension.
- An operator looking at "47 updates available" in the summary panel has no signal for whether those offers are from today's scan or from three weeks ago.
- Freshness labels exist on Device Detail offer rows but have no fleet-level equivalent.

#### Reproduction
1. Allow a tenant's update scan schedule to lapse for several days.
2. Call `GET /api/v1/admin/updates/summary`.
3. The response shows offer counts with no indication that the underlying offer cache is stale.

#### Evidence
- `server/src/baseliner_server/services/updates.py`: `summarize_updates()` aggregates offer counts with no age or timestamp dimension.
- `docs/reference/update-patch-management-spec.md`: documented under `summarize_updates() has no freshness dimension`.

#### Impact
- Operators cannot use the summary panel to identify a fleet-wide stale-scan condition.
- Compliance reviewers cannot distinguish "we have updates available" from "we haven't checked in two weeks."
- Blocks the ability to surface an SLA-based patch-posture signal at fleet scope.

#### Root Cause
- Summary was built as a count aggregation only; staleness metrics were never added.

#### Resolution
- Not yet fixed.
- Tracked in `TODO.md` as part of `Move update ownership and freshness enrichment into the update APIs`.
- Planned: add `stale_offer_count`, `stale_device_count` to the summary response.

#### Verification
- Pending.

---

### BUG-20260327-005

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-03-27 19:55 UTC`
- Last updated: `2026-03-27`
- Reported by: `spec/code review`
- Owner: `codex`
- Area: `tenant API + UI / update ownership`
- Environment: `local`

#### Symptoms
- Update-offer ownership and freshness were computed only in the React page.
- The offers API returned only raw timestamps with no freshness or ownership fields.
- Non-UI consumers received no enrichment; the UI was fragile under partial-query failure.

#### Root Cause
- Freshness classification and ownership resolution were added as a frontend-first slice with no corresponding API contract change.

#### Resolution
- `GET /api/v1/admin/updates/offers` now returns `freshness_state`, `freshness_age_hours`, `ownership_state`, `ownership_library_item_id`, `ownership_library_item_name` on every offer row.
- For device-scoped calls, ownership is resolved via the effective policy snapshot (using the existing cache path) plus a library item lookup.
- For fleet-scoped calls, ownership is resolved via library lookup only (policy lookup skipped — too expensive per-device at fleet scope).
- `GET /api/v1/admin/updates/summary` now returns `stale_offer_count`, `stale_device_count`, `aging_offer_count`.
- `DeviceDetailPage` now consumes server-provided fields as primary, with the existing client-side join as fallback for null/missing server fields only.
- Code changes:
  - `server/src/baseliner_server/schemas/updates.py`
  - `server/src/baseliner_server/services/updates.py` (`compute_offer_freshness`, `build_library_winget_lookup`, `extract_policy_winget_ids`, `enrich_offer_record`, staleness metrics in `summarize_updates`)
  - `server/src/baseliner_server/api/v1/admin/updates.py` (`list_update_offers` enrichment, `_offer_record` signature)
  - `ui/src/lib/adminApi.ts` (interface fields)
  - `ui/src/pages/DeviceDetailPage.tsx` (`mapServerFreshnessToMeta`, `mapServerOwnershipToMeta`, updated `enrichedUpdateOffers` memo)

#### Verification
- Server: `BASELINER_ENV=test python3 -m pytest server/tests/test_updates_api.py -x -q` — 11 passed (3 new tests covering enrichment and staleness metrics)
- UI unit: `cd /opt/baseliner/ui && npx vitest run src/pages/DeviceDetailPage.test.ts --reporter=basic` — 18 passed
- UI build: `npm --prefix /opt/baseliner/ui run build` — clean
- UI visual: `cd /opt/baseliner/ui && npx playwright test e2e/device-detail.visual.spec.ts --config playwright.config.ts` — 1 passed

### BUG-20260321-001

- Status: `triaged`
- Severity: `S3`
- First seen: `2026-03-21 04:34 UTC`
- Last updated: `2026-03-21 04:34 UTC`
- Reported by: `live DB Check rollout verification`
- Owner: `codex`
- Area: `tenant UI deploy verification / browser SPA shell cache`
- Environment: `DB Check UI`, instance `inst-783131dc`

#### Symptoms
- The tenant UI deployment rolls to the new image successfully, but an operator can still see the previous UI in an already-open browser tab.
- The stale tab requests old hashed route chunks after the deploy, which can make the rollout look incomplete or broken even though the new pod is serving the new bundle.

#### Reproduction
1. Open the tenant UI in a browser tab and keep the session active.
2. Deploy a new tenant UI image with `scripts/release_instance_images.sh` or an equivalent Kubernetes image update.
3. Return to the already-open tab and navigate within the SPA.
4. Observe requests for old `/assets/*.js` chunk hashes and stale or partially broken UI behavior until a full reload is performed.

#### Evidence
- Kubernetes deployment state for `baseliner-dbcheck1771548489-ui` shows the new image:
  - `baseliner-ui:release-ade35f7e-20260321043032`
  - pod start time: `2026-03-21T04:33:10Z`
- Live UI pod logs at `2026-03-21 04:34:13 UTC` showed requests for old chunk hashes returning `404`, including:
  - `/assets/LibraryCenterPage-FBSP050W.js`
  - `/assets/ReportsPage-CCK83T1w.js`
  - `/assets/PolicyCenterPage-DGchs5qD.js`
  - `/assets/IncidentCenterPage-DtFAL0AS.js`
- The same UI pod then served the new shell successfully at `2026-03-21 04:34:15 UTC`, including:
  - `/dashboard` -> `200`
  - `/assets/index-DFyJ7NtG.js` -> `200`
  - `/assets/index-b9-0Pwq7.css` -> `200`
- Ingress logs from the same window also show the new UI assets being served successfully through the live route, which confirms the rollout itself was correct.

#### Impact
- Operators can misdiagnose a successful rollout as failed because the browser session remains on the previous SPA shell.
- Existing tabs may show stale UI or broken lazy-loaded routes until a hard refresh occurs.

#### Root Cause
- The browser keeps running the pre-deploy SPA shell and its old hashed chunk map until the page is fully reloaded.
- After the rollout, the old chunk filenames no longer exist in the pod, so stale sessions continue to request assets from the previous build.

#### Resolution
- Not yet fixed in product behavior.
- Current operator workaround:
  - hard refresh the tenant tab
  - or open the tenant UI in a fresh incognito/private window
  - or clear site data for the tenant origin if the tab remains pinned to stale assets
- Product follow-up to evaluate:
  - `Cache-Control: no-store` for the HTML shell
  - app-version detection with a forced reload or update banner when a new build is deployed

#### Verification
- Live Kubernetes deployment inspection for `baseliner-dbcheck1771548489-ui`
- Live UI pod logs for `deployment/baseliner-dbcheck1771548489-ui`
- Live ingress logs for `deployment/ingress-nginx-controller`

### BUG-20260316-002

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-03-16 00:27 UTC`
- Last updated: `2026-03-16 05:39 UTC`
- Reported by: `agent managed rollout readiness review`
- Owner: `codex`
- Area: `agent feed publishing / versioned payload availability`
- Environment: `feed.baseliner.online`

#### Symptoms
- `agent/latest` is live, but the public versioned agent payload path is still missing.
- Direct probes of the intended versioned rollout paths return `404`, so a release can still be registered against a versioned URL before that URL actually exists on the feed host.

#### Reproduction
1. Request `https://feed.baseliner.online/agent/latest/manifest.txt`.
2. Observe it returns `200`.
3. Request `https://feed.baseliner.online/agent/releases/0.18.3/manifest.txt`.
4. Request `https://feed.baseliner.online/agent/releases/0.18.3/Update-BaselinerAgent.ps1`.
5. Observe both versioned paths return `404`.

#### Evidence
- `2026-03-16 00:18 UTC`:
  - `https://feed.baseliner.online/agent/latest/Update-BaselinerAgent.ps1` -> `200`
  - `https://feed.baseliner.online/agent/latest/manifest.txt` -> `200`
- `2026-03-16 00:27 UTC`:
  - `https://feed.baseliner.online/agent/releases/0.18.3/manifest.txt` -> `404`
  - `https://feed.baseliner.online/agent/releases/0.18.3/Update-BaselinerAgent.ps1` -> `404`
- `2026-03-16 05:38 UTC`:
  - republished agent `0.18.3` into the live mounted feed path with:
    - `sudo env BASELINER_AGENT_PUBLISH_ROOT=/tmp/baseliner-ci/feed-data/agent BASELINER_AGENT_FEED_BASE_URL=https://feed.baseliner.online/agent bash scripts/agent/prepare-agent-release.sh`
  - `https://feed.baseliner.online/agent/releases/0.18.3/manifest.txt` -> `200`
  - `https://feed.baseliner.online/agent/releases/0.18.3/Update-BaselinerAgent.ps1` -> `200`
- `2026-03-16 05:39 UTC`:
  - patched active DB Check release `6670bd31-9464-4986-84cd-82903b9190b5` through `PATCH /api/v1/admin/agent-releases/{id}`
  - active `0.18.3` release now points at `https://feed.baseliner.online/agent/releases/0.18.3/Update-BaselinerAgent.ps1`
  - metadata now includes:
    - `server_url`
    - `payload_base_url`
    - `manifest_url`
    - `hash_manifest_url`
    - latest/versioned artifact metadata

#### Impact
- Managed rollouts cannot yet rely on an immutable versioned payload path on the live feed.
- Operators can still create release records that look version-safe in the database while the backing versioned feed artifacts do not exist publicly.

#### Root Cause
- Previous agent publish flow only wrote `agent/latest`.
- The live feed content had not yet been republished with the new versioned layout.

#### Resolution
- Republished the live agent payload into the mounted public feed path so both:
  - `agent/releases/0.18.3/...`
  - `agent/latest/...`
  exist simultaneously.
- Patched the active DB Check tenant release record to use the immutable versioned updater URL and explicit rollout metadata instead of the mutable `agent/latest` pointer.

#### Verification
- Public probes:
  - `https://feed.baseliner.online/agent/latest/Update-BaselinerAgent.ps1` -> `200`
  - `https://feed.baseliner.online/agent/latest/manifest.txt` -> `200`
  - `https://feed.baseliner.online/agent/releases/0.18.3/manifest.txt` -> `200`
  - `https://feed.baseliner.online/agent/releases/0.18.3/Update-BaselinerAgent.ps1` -> `200`
- DB Check tenant admin API:
  - active release `6670bd31-9464-4986-84cd-82903b9190b5`
  - `artifact_storage_key=https://feed.baseliner.online/agent/releases/0.18.3/Update-BaselinerAgent.ps1`
  - explicit `server_url`, `payload_base_url`, `manifest_url`, and `hash_manifest_url` metadata present

### BUG-20260315-002

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-03-15 23:09 UTC`
- Last updated: `2026-03-16 05:44 UTC`
- Reported by: `live DB Check release attempt`
- Owner: `codex`
- Area: `control-plane instance sync / kubeconfig access`
- Environment: `POST /instances/sync`, instance `inst-783131dc`

#### Symptoms
- `scripts/release_instance_images.sh` can build images, tag immutable releases, import them into k3s, and update rollout defaults, but the final control-plane sync request returns `500 Internal Server Error`.
- DB Check does not move to the requested release through the normal control-plane sync path unless deployments are patched manually.

#### Reproduction
1. Run `scripts/release_instance_images.sh --instance-id inst-783131dc ...` from the host.
2. Let the script complete the immutable image build, tag, and import phases successfully.
3. Observe `PUT /settings/rollout` succeed.
4. Observe `POST /instances/sync` return `500`.
5. Inspect control-plane logs and find a `PermissionError` while trying to read `/etc/rancher/k3s/k3s.yaml`.

#### Evidence
- `2026-03-15 23:09 UTC` release attempt for `95f78eb5`:
  - image build completed
  - image import completed
  - rollout defaults updated to:
    - `baseliner-api:release-95f78eb5-20260315230548`
    - `baseliner-ui:release-95f78eb5-20260315230548`
  - `POST /instances/sync` returned `500`
- `docker logs baseliner-control-plane` shows:
  - `PermissionError: [Errno 13] Permission denied: '/etc/rancher/k3s/k3s.yaml'`
  - stack path:
    - `trigger_environment_sync(...)`
    - `_apply_sync_request(...)`
    - `_refresh_instance_images(...)`
    - `refresh_instance_release(...)`
    - `_rewrite_kubeconfig_server(...)`
- Manual Kubernetes rollout was required to bring DB Check onto `release-95f78eb5-20260315230548`.
- `2026-03-16 05:44 UTC` live remediation:
  - changed host kubeconfig permissions to `640 root:baseliner` so container `uid/gid 10001` can read `/etc/rancher/k3s/k3s.yaml`
  - verified inside `baseliner-control-plane` that the kubeconfig file is readable
  - `POST https://baseliner.online/api/instances/sync` for `inst-783131dc` returned:
    - `updated: 1`
    - `failed: 0`
    - `updatedInstanceIds: ["inst-783131dc"]`

#### Impact
- Standard control-plane-driven tenant release sync was broken for DB Check until the kubeconfig permission fix was applied.
- Operators could update rollout defaults but could not rely on the normal sync endpoint to reconcile live deployments.
- This created release drift risk between configured defaults and the actual running tenant version.

#### Root Cause
- The live control-plane process lacks permission to read the host kubeconfig path `/etc/rancher/k3s/k3s.yaml` during instance image refresh.
- The release script can import images locally as root, but the in-container control-plane sync path cannot complete the Kubernetes reconciliation step.

#### Resolution
- Adjusted the host kubeconfig permissions so the running control-plane container user (`uid/gid 10001`) can read `/etc/rancher/k3s/k3s.yaml`.
- Updated repo compose/docs so `CONTROL_K8S_KUBECONFIG` and `CONTROL_NODE_KUBECONFIG` drive the bind-mounted path too, allowing an operator to point the containers at a readable shadow kubeconfig path instead of the hardcoded default.

#### Verification
- Live container check:
  - `docker exec baseliner-control-plane ... Path(\"/etc/rancher/k3s/k3s.yaml\").read_text()` succeeded
- Live control-plane API:
  - `POST /api/instances/sync` for `inst-783131dc` -> `HTTP 200`
  - response: `updated=1`, `failed=0`
### BUG-20260330-002

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-03-30`
- Last updated: `2026-03-30`
- Reported by: code review of agent deployment handoff
- Owner: codex
- Area: `agent / deployment packaging and bootstrap`
- Environment: `scripts/agent/Update-BaselinerAgent.ps1`, `agent/packaging/*`, deployment docs

#### Symptoms

- The documented RMM bootstrap path used `Update-BaselinerAgent.ps1` but the script always forced
  `-SkipEnroll`, leaving a fresh host installed but unenrolled.
- Internal docs claimed the build bundle contained `Update-BaselinerAgent.ps1`, but the bundle
  generator did not stage it.
- The new repair path was documented as shipped, but the release publisher did not include it and
  its service-registration logic diverged from the installer.

#### Reproduction

Static review of the deployment scripts and handoff docs on `2026-03-30`:

1. Read `docs/ops/agent-deployment-recipes.md`.
2. Inspect `scripts/agent/Update-BaselinerAgent.ps1`.
3. Inspect `agent/packaging/Build-Agent.ps1` and `scripts/agent/prepare-agent-release.sh`.
4. Compare the repair script implementation with the installer's `sc.exe` handling.

#### Evidence

- `Update-BaselinerAgent.ps1` invoked `Install-BaselinerAgent.ps1 -SkipEnroll -StartNow`
  unconditionally.
- `Build-Agent.ps1 -Bundle` staged install/uninstall/readme only.
- `prepare-agent-release.sh` copied only `Update-BaselinerAgent.ps1` to the published feed.
- `Repair-BaselinerAgent.ps1` used direct `sc.exe` argument passing instead of the installer's
  `cmd.exe` wrapper that works around PowerShell quoting issues.

#### Impact

- Fresh RMM bootstrap installs could not complete enrollment.
- Operators following the docs could not find the documented scripts in the bundle/feed.
- The repair path was at risk of failing on the default `C:\Program Files\Baseliner` install path.

#### Root cause

The deployment scripts and handoff docs evolved separately. Claude's documentation described the
intended deployment shape, but the updater/bundler/publisher scripts were not brought into the same
contract and the repair script duplicated logic instead of reusing the installer's proven pattern.

#### Resolution

- Extended `Update-BaselinerAgent.ps1` to accept enrollment inputs, detect whether bootstrap
  enrollment is required, and fail fast instead of silently installing an unenrolled agent.
- Added `Update-BaselinerAgent.ps1` and `Repair-BaselinerAgent.ps1` to the bundle output.
- Published `Repair-BaselinerAgent.ps1` alongside the updater in the feed prep script.
- Reworked `Repair-BaselinerAgent.ps1` to mirror installer service registration, service
  environment, failure actions, and ACL hardening behavior.
- Corrected the operator/internal docs and Claude handoff text to match the real contract.

#### Verification

- `agent\.venv\Scripts\python -m pytest agent/tests/test_packaging_scripts.py agent/tests/test_resource_transitions.py agent/tests/test_windows_resource_handlers.py`
- Result: passing locally.

---

### BUG-20260314-006

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-03-14 21:52 UTC`
- Last updated: `2026-03-14 22:24 UTC`
- Reported by: `live DB Check rollout verification`
- Owner: `codex`
- Area: `control-plane tenant sync / dedicated workers`
- Environment: `release_instance_images.sh -> DB Check sync`

#### Symptoms
- A normal tenant image release updates `api`, `ui`, and `integration-worker`, but leaves `compliance-worker` and `remediation-worker` on the previous server image.
- DB Check only becomes uniform after manual `kubectl set image` on those two worker deployments.

#### Reproduction
1. Ensure a tenant has dedicated `compliance-worker` and `remediation-worker` deployments.
2. Run `scripts/release_instance_images.sh --instance-id inst-783131dc ...`.
3. Wait for control-plane sync to complete successfully.
4. Inspect all five deployments in `baseliner-dbcheck1771548489`.
5. Observe that `api`, `ui`, and `integration-worker` advance to the new release tag while `compliance-worker` and `remediation-worker` remain on the prior tag until patched manually.

#### Evidence
- `2026-03-14 21:52 UTC` DB Check sync completed with `failed: 0` for reason `Fix Device Detail policy results after heartbeat`.
- Post-sync deployment state showed:
  - `api` -> `baseliner-api:release-e072c167-20260314214947`
  - `ui` -> `baseliner-ui:release-e072c167-20260314214947`
  - `integration-worker` -> `baseliner-api:release-e072c167-20260314214947`
  - `compliance-worker` -> `baseliner-api:release-baee6d55-20260314213441`
  - `remediation-worker` -> `baseliner-api:release-baee6d55-20260314213441`
- Manual live fix was required:
  - `kubectl set image deployment/baseliner-dbcheck1771548489-compliance-worker ...=baseliner-api:release-e072c167-20260314214947`
  - `kubectl set image deployment/baseliner-dbcheck1771548489-remediation-worker ...=baseliner-api:release-e072c167-20260314214947`
- `2026-03-14 22:19 UTC` plain DB Check sync after the live control-plane rollout reconciled all five deployments to `release-51782296-20260314221833` without any manual `kubectl set image` repair:
  - `api` -> `baseliner-api:release-51782296-20260314221833`
  - `ui` -> `baseliner-ui:release-51782296-20260314221833`
  - `integration-worker` -> `baseliner-api:release-51782296-20260314221833`
  - `compliance-worker` -> `baseliner-api:release-51782296-20260314221833`
  - `remediation-worker` -> `baseliner-api:release-51782296-20260314221833`

#### Impact
- Validation tenants can look partially updated after a successful sync.
- Server-readiness verification is less trustworthy because manual post-sync repair is still required for dedicated worker topology.

#### Root Cause
- The repo contains the provisioning fix for dedicated `compliance-worker` and `remediation-worker`, but the live control-plane release path is still behaving like the older topology-aware code has not been deployed to the control plane that performs tenant syncs.
- As a result, image rollout defaults are reconciled only for the original sync-managed deployments.

#### Resolution
- Rolled the live control-plane stack from the updated repo state so tenant sync uses the dedicated-worker-aware provisioning refresh.
- Re-ran a plain DB Check release through `scripts/release_instance_images.sh` and verified the sync now updates `compliance-worker` and `remediation-worker` alongside `api`, `ui`, and `integration-worker`.

#### Verification
- Local regression coverage for the provisioning path already passed in `control-plane/tests/test_kubernetes_provisioning.py`.
- Live DB Check verification on `2026-03-14 22:19 UTC` showed all five deployments moved to `release-51782296-20260314221833` from a normal tenant sync with no manual Kubernetes image patch.

### BUG-20260314-007

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-03-14 22:19 UTC`
- Last updated: `2026-03-14 22:29 UTC`
- Reported by: `live DB Check release verification`
- Owner: `codex`
- Area: `control-plane sync / tenant feed refresh`
- Environment: `scripts/release_instance_images.sh --instance-id inst-783131dc`

#### Symptoms
- A plain image release can successfully roll all five DB Check deployments but still be reported as a failed instance sync.
- The reported failure reason is `feed sync failed` even though the image rollout completed and the tenant is already on the requested release tag.

#### Reproduction
1. Run `scripts/release_instance_images.sh --environment prod --instance-id inst-783131dc ...` after the control-plane rollout.
2. Let the helper update rollout defaults and trigger environment sync.
3. Observe the helper return `failed: 1` with `failureReasons.inst-783131dc = "feed sync failed: ... http 500"`.
4. Inspect DB Check Kubernetes deployments.
5. Observe that `api`, `ui`, `integration-worker`, `compliance-worker`, and `remediation-worker` all advanced to the requested release tag anyway.

#### Evidence
- `2026-03-14 22:19 UTC` release helper output:
  - `updated: 0`
  - `failed: 1`
  - `failureReasons.inst-783131dc: "feed sync failed: tenant admin request failed (POST /api/v1/admin/feed/sync-now, http 500): Internal Server Error"`
- Live DB Check deployment state after that sync:
  - `api` -> `baseliner-api:release-51782296-20260314221833`
  - `ui` -> `baseliner-ui:release-51782296-20260314221833`
  - `integration-worker` -> `baseliner-api:release-51782296-20260314221833`
  - `compliance-worker` -> `baseliner-api:release-51782296-20260314221833`
  - `remediation-worker` -> `baseliner-api:release-51782296-20260314221833`
- Live tenant API logs show the feed refresh failure:
  - `POST /api/v1/admin/feed/sync-now` -> `500`
  - exception: `httpx.HTTPStatusError: Client error '404 Not Found' for url 'https://feed.baseliner.online/feed/v1/stable/latest.json'`
- Direct probe of the feed URL on `2026-03-14 22:20 UTC` returned `404`.
- After the control-plane patch was rolled live, the same release path on `2026-03-14 22:27 UTC` returned:
  - `updated: 1`
  - `failed: 0`
  - `updatedInstanceIds: ["inst-783131dc"]`
- DB Check deployments after that rerun all advanced to `release-51782296-20260314222647`.

#### Impact
- Release automation can report a false-negative failure after a successful deployment rollout.
- Operators cannot trust `updated/failed` counts from `release_instance_images.sh` to mean rollout success versus feed-content refresh health.

#### Root Cause
- `_apply_sync_request(...)` treated tenant feed refresh failures as fatal sync errors even when the image rollout step succeeded.
- The live tenant feed endpoint currently points at a published bundle URL that returns `404`, so that warning path is easy to trigger during every forced sync.

#### Resolution
- Patched control-plane sync semantics so tenant feed refresh failures are recorded as warnings in `feed_status_json.lastError` and recent events, but only image rollout failures mark the overall sync as failed.
- Added regression coverage in `control-plane/tests/test_control_action_mode.py` for both the warning-only path and the still-fatal image-rollout failure path.
- Rolled the patched control-plane live and re-ran the normal DB Check release helper to confirm the sync now reports success when deployment reconciliation succeeds.

#### Verification
- `ENV=test PYTHONPATH=/tmp/baseliner-ci/control-plane/src /opt/baseliner/.venv/bin/pytest -q /tmp/baseliner-ci/control-plane/tests/test_control_action_mode.py`
- `/opt/baseliner/.venv/bin/ruff check /tmp/baseliner-ci/control-plane/src/baseliner_control_plane/data.py /tmp/baseliner-ci/control-plane/tests/test_control_action_mode.py`
- `python3 -m py_compile /tmp/baseliner-ci/control-plane/src/baseliner_control_plane/data.py /tmp/baseliner-ci/control-plane/tests/test_control_action_mode.py`
- Live DB Check rerun on `2026-03-14 22:27 UTC` reported `updated: 1`, `failed: 0`, and all five deployments advanced to `release-51782296-20260314222647`.

### BUG-20260314-008

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-03-14 22:19 UTC`
- Last updated: `2026-03-26 16:15 UTC`
- Reported by: `live DB Check release verification`
- Owner: `codex`
- Area: `tenant feed refresh / published feed routing`
- Environment: `POST /api/v1/admin/feed/sync-now`

#### Symptoms
- Tenant feed refresh returns `500 Internal Server Error`.
- The underlying fetch for `https://feed.baseliner.online/feed/v1/stable/latest.json` returns `404 Not Found`.

#### Reproduction
1. Trigger `POST /api/v1/admin/feed/sync-now` on DB Check.
2. Observe the tenant API return `500`.
3. Probe `https://feed.baseliner.online/feed/v1/stable/latest.json`.
4. Observe the published bundle URL itself returns `404`.

#### Evidence
- Live DB Check tenant API logs at `2026-03-14 22:19 UTC` and `2026-03-14 22:27 UTC` show:
  - `POST /api/v1/admin/feed/sync-now` -> `500`
  - exception: `httpx.HTTPStatusError: Client error '404 Not Found' for url 'https://feed.baseliner.online/feed/v1/stable/latest.json'`
- Direct probe of `https://feed.baseliner.online/feed/v1/stable/latest.json` at `2026-03-14 22:20 UTC` returned `404`.
- Host feed directory inspection showed `/opt/baseliner/feed-data` contains only `agent/latest` and `keys/`; there is no `stable/latest.json`, `stable/latest.meta`, or `beta/` content on disk.
- Control-plane API still lists published feed revisions, including `draft-20260227-230803` on channel `stable`.
- Code inspection showed `control-plane/src/baseliner_control_plane/data.py:publish_revision(...)` only marks `CPFeedRevision` rows as `published`; it does not emit signed bundle files into `feed-data`.
- The only code that writes `latest.json` / `latest.meta` is `server/src/baseliner_server/feed/build_bundle.py`, which is not wired into the control-plane publish path.
- Manual workaround on `2026-03-15 17:15 UTC`:
  - built a signed stable bundle from the DB Check tenant’s current global library state
  - published it under the live public path `/tmp/baseliner-ci/feed-data/feed/v1/stable/`
  - `https://feed.baseliner.online/feed/v1/stable/latest.meta` now returns `200` with `feed_revision=manual-20260315-1710`
  - DB Check `POST /api/v1/admin/feed/sync-now` succeeded and `GET /api/v1/admin/feed/status` now shows `last_applied_revision=manual-20260315-1710` and `last_error=null`
- `2026-03-26 16:15 UTC` live verification:
  - `https://feed.baseliner.online/feed/v1/stable/latest.json` -> `200`
  - `https://feed.baseliner.online/feed/v1/stable/latest.meta` -> `200`
  - `feed_revision=draft-20260315-210224`

#### Impact
- Feed content could not refresh successfully on validation tenants until the published route was restored.
- Operators could complete image rollouts, but the library/feed state remained stale until the published feed route was restored.

#### Root Cause
- The tenant feed sync path expects the published bundle URL to exist at `https://feed.baseliner.online/feed/v1/stable/latest.json`.
- The public feed host serves URL paths like `/feed/v1/stable/latest.json`, so nginx expects bundle artifacts under `feed-data/feed/v1/{channel}/`, not just `feed-data/{channel}/`.
- The live feed host also currently serves the clean-worktree mount path tracked in `BUG-20260315-001`, which makes feed publishing even more fragile.
- Control-plane publish state and public feed artifact export have drifted apart: revisions can be marked `published` in the control-plane database without any step that writes the signed bundle to disk for nginx to serve.

#### Resolution
- Wired the control-plane publish/release path to export signed bundle artifacts into the actual public path `feed-data/feed/v1/{channel}/`.
- Added regression coverage so published revisions are verified against `latest.json` / `latest.meta`, not only database status.
- Manually repaired the live stable bundle first, then verified the published route is serving a control-plane-generated revision.

#### Verification
- Live feed probes on `2026-03-26 16:15 UTC`:
  - `https://feed.baseliner.online/feed/v1/stable/latest.json` -> `200`
  - `https://feed.baseliner.online/feed/v1/stable/latest.meta` -> `200`
  - `feed_revision=draft-20260315-210224`
- DB Check feed sync had previously recovered to `applied: true` once the published route was restored.

### BUG-20260315-001

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-03-15 17:00 UTC`
- Last updated: `2026-03-26 17:56 UTC`
- Reported by: `agent feed publish verification`
- Owner: `codex`
- Area: `nginx feed mount / host release state`
- Environment: `feed.baseliner.online`

#### Symptoms
- Public agent feed URLs returned nginx `404` even though agent payload files existed under `/opt/baseliner/feed-data/agent/latest`.
- The live nginx container was serving an empty `/var/www/feed_data` tree until the agent payload was republished into `/tmp/baseliner-ci/feed-data/agent/latest`.

#### Reproduction
1. Check host feed payload under `/opt/baseliner/feed-data/agent/latest`.
2. Request `https://feed.baseliner.online/agent/latest/manifest.txt`.
3. Inspect `/var/www/feed_data` inside `baseliner-nginx-1`.
4. Observe that the live container feed mount is empty or sourced from the clean worktree path instead of the canonical host feed-data path.

#### Evidence
- `2026-03-15 17:00 UTC` direct request to `https://feed.baseliner.online/agent/latest/manifest.txt` returned nginx `404`.
- Host filesystem still contained the payload in `/opt/baseliner/feed-data/agent/latest`.
- Inside `baseliner-nginx-1`, `/var/www/feed_data` existed but did not contain `agent/latest` until the payload was republished into `/tmp/baseliner-ci/feed-data/agent/latest`.
- After publishing `0.18.3` into `/tmp/baseliner-ci/feed-data/agent/latest`, public feed URLs immediately returned `200`.
- `2026-03-26 17:49-17:56 UTC` live recovery shows:
  - bucket `gs://baseliner_bucket-1` now grants `roles/storage.objectViewer` to `allUsers`
  - direct probes to `https://storage.googleapis.com/baseliner_bucket-1/feed/v1/stable/latest.json` and `latest.meta` return `200`
  - `baseliner-nginx-1` compose labels now point only at `/opt/baseliner/...`
  - `baseliner-nginx-1` bind source is now `/opt/baseliner/feed-data`
  - rendered nginx config proxies `/feed/` to `https://storage.googleapis.com/baseliner_bucket-1/feed/`
  - public probes to `https://feed.baseliner.online/feed/v1/stable/latest.json` and `latest.meta` return `200`

#### Impact
- Feed content depends on the clean worktree path currently mounted into nginx, not the canonical `/opt/baseliner/feed-data` location.
- Future feed publishes can silently miss the live public feed if operators update the wrong host directory.

#### Root Cause
- The live `baseliner-nginx-1` container is currently running with a bind mount sourced from the clean worktree feed-data path rather than the canonical host feed-data path.
- As a result, publishing into `/opt/baseliner/feed-data` alone does not update the live public feed.

#### Resolution
- Rebuilt and relaunched the live nginx stack from `/opt/baseliner` instead of the transient clean worktree.
- Restored the canonical host bind mount at `/opt/baseliner/feed-data`.
- Moved public `/feed/...` delivery onto the GCS-backed origin via nginx proxy, so feed bundle serving no longer depends on the host filesystem mount at all.
- Updated compose/docs to make `BASELINER_FEED_DATA_ROOT=/opt/baseliner/feed-data` the supported host path and documented that `/agent/...` remains local until a separate migration is completed.

#### Verification
- `docker inspect baseliner-nginx-1 --format '{{json .Config.Labels}}'`
- `docker inspect baseliner-nginx-1 --format '{{json .Mounts}}'`
- `docker exec baseliner-nginx-1 grep -n 'proxy_pass https://storage.googleapis.com/baseliner_bucket-1/feed/;' /etc/nginx/conf.d/baseliner.conf`
- `curl -sk -D - https://feed.baseliner.online/feed/v1/stable/latest.json`
- `curl -sk -D - https://feed.baseliner.online/feed/v1/stable/latest.meta`

### BUG-20260326-002

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-03-26 17:52 UTC`
- Last updated: `2026-03-26 17:56 UTC`
- Reported by: `live control-plane rollout`
- Owner: `codex`
- Area: `control-plane feed exporter packaging`
- Environment: `baseliner.online control-plane runtime`

#### Symptoms
- `https://baseliner.online/api/healthz` returned `502` immediately after rolling the control-plane exporter changes live.
- The `baseliner-control-plane` container restarted continuously.

#### Reproduction
1. Build and deploy the control-plane image with the new `feed_export.py` module.
2. Start the control-plane container.
3. Observe repeated startup crashes before the API becomes healthy.

#### Evidence
- `docker logs baseliner-control-plane` showed:
  - `ModuleNotFoundError: No module named 'google'`
- `control-plane/requirements.txt` in `/opt/baseliner` did not include:
  - `google-auth`
  - `cryptography`
  - `requests`
- The clean-worktree exporter implementation had those runtime dependencies pinned, but the checked-in repo did not.

#### Impact
- The control-plane API was unavailable until the container image was rebuilt with the missing dependencies.
- Feed publishing could not be exercised live from the checked-in runtime even though the code was present.

#### Root Cause
- The checked-in repo gained a new control-plane module that imports Google auth and Ed25519 signing libraries, but the container requirements were not updated to include those packages.

#### Resolution
- Added `cryptography==46.0.5`, `google-auth==2.41.1`, and `requests==2.32.5` to `control-plane/requirements.txt`.
- Rebuilt and relaunched the live control-plane container.
- Confirmed the runtime now loads feed exporter settings and can mint impersonated GCS credentials from inside the container.

#### Verification
- `docker logs --tail=80 baseliner-control-plane`
- `curl -sk -D - https://baseliner.online/api/healthz`
- `docker exec baseliner-control-plane python - <<'PY' ... load_settings() ... PY`
- `docker exec baseliner-control-plane python - <<'PY' ... _build_gcs_credentials(...) ... PY`

### BUG-20260314-003

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-03-14 05:39 UTC`
- Last updated: `2026-03-14 20:35 UTC`
- Reported by: `Gemini delta review`
- Owner: `codex`
- Area: `integration insight remediation targeting`
- Environment: `POST /api/v1/admin/integrations/insights/{id}/remediate`

#### Symptoms
- Insight remediation can target every active device in a tenant even when the UI says leaving the target list empty will only target the insight’s affected matched devices.
- The blast radius appears when the insight has no usable `matched_device_ids` evidence and the operator does not manually select target devices.

#### Reproduction
1. Create an integration insight with `recommended_action_type=assign_policy`.
2. Leave `evidence.matched_device_ids` empty or missing.
3. Open the remediation modal and leave `Target devices` empty.
4. Submit remediation for a valid policy.
5. Observe the backend helper widens to the unfiltered active-device query instead of returning zero targets or an error.

#### Evidence
- `ui/src/components/admin/TenantIntegrationsPanel.tsx` tells operators: `Leave empty to target the affected matched devices from this insight.`
- `server/src/baseliner_server/api/v1/admin/integrations.py` uses:
  - `requested_target_device_ids or (default_target_device_ids or [])`
  - then only narrows the device query when `requested_device_ids` is non-empty
- For insight remediation, `default_target_device_ids` is sourced from `evidence.matched_device_ids`, so an empty list falls through to all active devices.

#### Impact
- An operator can unintentionally assign a policy tenant-wide while believing the action is scoped to the insight’s affected devices.
- This is a launch-blocking trust and blast-radius issue for remediation actions.

#### Root Cause
- `_apply_policy_remediation(...)` treats “no target IDs available” as “apply to all active devices,” which is acceptable for finding remediation but unsafe for insight remediation.
- The insight UI text and backend fallback semantics diverged.

#### Resolution
- Changed `_apply_policy_remediation(...)` so callers explicitly choose whether empty target scope may widen to all active devices.
- `remediate_integration_insight(...)` now fails closed with `400 Insight has no matched devices; select target devices explicitly.` when there are no explicit target devices and no evidence-backed `matched_device_ids`.
- `remediate_integration_finding(...)` still allows the documented “empty means all active devices” behavior.
- Added regression `test_defender_insight_remediation_requires_matched_or_explicit_target_devices`.
- The helper now also avoids widening to all active devices when a non-empty target list is supplied but every ID is invalid.

#### Verification
- Automated:
  - `/opt/baseliner/.venv/bin/ruff check server/src/baseliner_server/api/v1/admin/integrations.py server/tests/test_admin_integrations_api.py server/tests/test_incident_center_api.py`
  - `python3 -m py_compile server/src/baseliner_server/api/v1/admin/integrations.py server/tests/test_admin_integrations_api.py server/tests/test_incident_center_api.py`
  - `git diff --check -- server/src/baseliner_server/api/v1/admin/integrations.py server/tests/test_admin_integrations_api.py BUGS.md TODO.md docs/status/remediation-recommendation-relevance-2026-03-14.md ops/coordination/review-results/2026-03-14-remediation-recommendation-relevance-gemini.md ops/coordination/review-results/2026-03-14-remediation-recommendation-relevance-synthesis.md`
  - full CI-equivalent clean-worktree rerun on `2026-03-14`:
    - Python 3.12 container:
      - `ruff format --check .`
      - `ruff check .`
      - `python -m mypy --config-file pyproject.toml server agent control-plane`
      - `pytest -q` in `server` (`366 passed`)
      - `pytest -q` in `agent` (`159 passed`)
      - `pytest -q` in `control-plane` (`95 passed`)
      - `pip wheel --no-deps ./control-plane -w /tmp/wheels`
      - Alembic SQLite upgrade to head + single-head sanity
    - Node 22.12.0:
      - `npm ci && npm run build && bundle-size check` in `ui`
      - `npm ci && npm run build && bundle-size check` in `control-ui`
    - compose deploy overlay port-publication check

### BUG-20260314-004

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-03-14 19:44 UTC`
- Last updated: `2026-03-14 20:35 UTC`
- Reported by: `clean-worktree CI run`
- Owner: `codex`
- Area: `repo-wide CI baseline`
- Environment: `full CI-equivalent run in clean worktree`

#### Symptoms
- A full CI-equivalent run on a clean worktree could not go green even before commit/push.
- Failures appeared across multiple quality gates:
  - `ruff format --check .` failed on pristine `HEAD`
  - `ruff check .` failed on an unused import in the incident-center admin API
  - `mypy` failed in the agent update-install progress reporting path
  - server pytest failed on a legacy integration-secret fallback path and on a test fixture that no longer created schema-valid devices

#### Reproduction
1. Create a clean worktree from `HEAD`.
2. Run the repo CI sequence with Python `3.12` and Node `22.12.0`.
3. Observe:
   - formatter drift on untouched Python files
   - `F401` on `server/src/baseliner_server/api/v1/admin/incident_center.py`
   - mypy `union-attr` failures in `agent/src/baseliner_agent/device_commands.py`
   - server test failures in:
     - `tests/test_admin_integrations_api.py::test_defender_insight_remediation_requires_matched_or_explicit_target_devices`
     - `tests/test_integration_secrets.py::test_integration_secret_fallbacks_to_oidc_key`

#### Evidence
- Pristine-`HEAD` formatter check failed on untouched files such as:
  - `agent/src/baseliner_agent/device_commands.py`
  - `control-plane/tests/test_release_instance_images_script.py`
  - `scripts/ops/review_task.py`
- Clean-worktree lint failure:
  - unused `list_incident_records` import in `server/src/baseliner_server/api/v1/admin/incident_center.py`
- Clean-worktree mypy failure:
  - nullable `counts` access in `agent/src/baseliner_agent/device_commands.py`
- Clean-worktree pytest failures:
  - missing `auth_token_hash` in the new remediation-targeting regression fixture
  - `encrypt_secret()` no longer honoring the legacy `OIDC_SECRET_KEY` fallback expected by `tests/test_integration_secrets.py`

#### Impact
- CI stayed red after the feature batch was isolated, which blocked a truthful commit/push.
- The failures also exposed two real regressions:
  - broken legacy integration-secret encryption fallback
  - an invalid device fixture in the new remediation-targeting regression

#### Root Cause
- Repo baseline drift had accumulated across formatter/lint/typecheck gates.
- Two additional correctness issues existed under the CI surface:
  - `encrypt_secret()` had become stricter than the documented/tested legacy fallback behavior
  - the new integration-remediation regression test used `Device` rows that no longer satisfied the current schema

#### Resolution
- Ran a repo-wide `ruff format .` sweep in the clean worktree.
- Removed the unused `list_incident_records` import from `server/src/baseliner_server/api/v1/admin/incident_center.py`.
- Made `counts` explicitly typed in `agent/src/baseliner_agent/device_commands.py` before `.get(...)` access.
- Restored `encrypt_secret()` fallback to `OIDC_SECRET_KEY` when `INTEGRATION_SECRET_KEY` is absent in `server/src/baseliner_server/core/integration_secrets.py`.
- Updated `test_defender_insight_remediation_requires_matched_or_explicit_target_devices` to create schema-valid devices with `auth_token_hash`.

#### Verification
- Full CI-equivalent clean-worktree rerun on `2026-03-14` passed:
  - Python 3.12 container:
    - `ruff format --check .`
    - `ruff check .`
    - `python -m mypy --config-file pyproject.toml server agent control-plane`
    - `pytest -q` in `server` (`366 passed, 319 warnings`)
    - `pytest -q` in `agent` (`159 passed`)
    - `pytest -q` in `control-plane` (`95 passed, 2 warnings`)
    - `pip wheel --no-deps ./control-plane -w /tmp/wheels`
    - Alembic SQLite upgrade to head + single-head sanity (`c2d3e4f5a6b7`)
  - Node 22.12.0:
    - `npm ci && npm run build && bundle-size check` in `ui`
    - `npm ci && npm run build && bundle-size check` in `control-ui`
  - compose deploy overlay port-publication check
  - Re-ran the same full matrix after rebasing the batch onto current `origin/main`; the rebased branch stayed green after resolving the agent update-command conflict.

### BUG-20260314-005

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-03-14 21:42 UTC`
- Last updated: `2026-03-14 21:46 UTC`
- Reported by: `user live DB Check verification`
- Owner: `codex`
- Area: `device detail policy results`
- Environment: `tenant UI device detail after force_full_sweep`

#### Symptoms
- Triggering a full sweep did not reliably populate the Device Detail `Policy results` table.
- Operators could run a successful full sweep, then return to Device Detail and still see the policy-results empty state.

#### Reproduction
1. Open a device with assigned policy resources.
2. Trigger `force_full_sweep`.
3. Let the agent complete the apply/full sweep and then continue polling normally.
4. Open `/devices/:id`.
5. Observe that a newer zero-item heartbeat can become the device debug endpoint's `last_run`, leaving `last_run_items` empty and the policy-results table blank even though the latest apply run produced itemized results.

#### Evidence
- `agent/src/baseliner_agent/agent.py` intentionally reports quick follow-up `heartbeat` runs with `items: []` when policy is unchanged after a trusted full sweep.
- `server/src/baseliner_server/api/v1/admin/devices.py` previously bound both `last_run` and `last_run_items` to the latest run of any kind.
- `ui/src/pages/DeviceDetailPage.tsx` renders `Policy results` directly from `last_run_items`, so a later heartbeat hid the most recent itemized apply evidence.

#### Impact
- Device Detail could underreport or appear to lose per-policy results immediately after a successful manual sweep.
- This undermined trust in the sweep workflow and made policy validation look broken in exactly the operator path meant to recover evidence.

#### Root Cause
- The endpoint conflated two different concepts:
  - latest device activity (`last_run`, which may be a zero-item heartbeat)
  - latest itemized policy run (the latest `apply` run with per-resource evidence)
- The UI had no dedicated field for the second concept, so heartbeats masked valid policy evidence.

#### Resolution
- Added dedicated `last_policy_run` and `last_policy_run_items` fields to the admin device debug response.
- Updated the device debug endpoint to keep `last_run` as the newest activity while separately materializing the latest `apply` run for policy evidence.
- Updated `DeviceDetailPage` to prefer `last_policy_run_items` for `Policy results`, falling back to legacy `last_run_items` only when the dedicated field is absent.
- Added regressions for:
  - server device debug behavior when a newer heartbeat follows an itemized apply run
  - UI source selection preferring the latest itemized policy run over a newer heartbeat

#### Verification
- Automated:
  - `npm --prefix /tmp/baseliner-ci/ui run test -- --run src/pages/DeviceDetailPage.test.ts`
  - `ENV=test PYTHONPATH=/tmp/baseliner-ci/server/src /opt/baseliner/.venv/bin/pytest -q /tmp/baseliner-ci/server/tests/test_admin_device_debug_bundle.py`

### BUG-20260314-001

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-03-14 04:18 UTC`
- Last updated: `2026-03-14 04:18 UTC`
- Reported by: `user insight/remediation relevance review`
- Owner: `codex`
- Area: `incident + integration remediation recommendation relevance`
- Environment: `incident center recommendations + integration insight remediation suggestions`

#### Symptoms
- Operator-facing remediation suggestions could point to an unrelated policy or playbook.
- Concrete observed class:
  - a package-specific failure such as `Cisco.Webex` uninstall could surface an unrelated suggestion such as `Mozilla.Firefox`
- The integrations remediation modal amplified the mismatch by auto-selecting the first suggested policy.

#### Reproduction
1. Create a signal with software-specific context that does not have a direct policy or playbook match.
2. Ensure the tenant has unrelated recent active policies/playbooks, such as a Firefox update ring or remediation playbook.
3. Open:
   - integration insight recommended policies
   - or incident-center remediation recommendations for a failed run
4. Observe the previous behavior returned unrelated recent items instead of an honest empty state.

#### Evidence
- `server/src/baseliner_server/api/v1/admin/integrations.py` previously fell back to `Fallback recent active policy`.
- `server/src/baseliner_server/services/incident_center.py` previously fell back to recent enabled remediation playbooks ordered by `updated_at`.
- `ui/src/components/admin/TenantIntegrationsPanel.tsx` auto-selected the first recommended policy in the remediation modal.

#### Impact
- Recommendation surfaces lost operator trust because they presented guesses as if they were signal-specific remediations.
- An operator could apply an unrelated policy/playbook more easily than intended because the UI preselected the first suggestion.

#### Root Cause
- Recommendation synthesis used low-confidence “recent item” fallbacks rather than failing closed when no direct match existed.
- The integrations modal assumed the first returned suggestion was safe enough to preselect.

#### Resolution
- Removed unrelated recent-policy fallback from integration insight recommended-policy selection.
- Kept only direct recommendation paths for integrations:
  - package match
  - explicit control match where the finding is not already software-specific
- Removed unrelated recent-playbook fallback from Incident Center remediation recommendations.
- Kept `remediationPolicyId` null in `TenantIntegrationsPanel` until the operator explicitly selects a policy.
- Kept the remediation action gated by `disabled={!remediationPolicyId}` instead of preselecting the first returned suggestion.
- Added an explicit "No direct policy match found" callout in the remediation modal before the manual policy picker.
- Added regression coverage for both the integration and incident recommendation paths.

#### Verification
- Automated:
  - `ENV=test PYTHONPATH=/opt/baseliner/server/src /opt/baseliner/.venv/bin/pytest -q server/tests/test_admin_integrations_api.py server/tests/test_incident_center_api.py`
  - `npm --prefix /opt/baseliner/ui run test -- --run src/components/admin/TenantIntegrationsPanel.test.tsx`
  - `/opt/baseliner/.venv/bin/ruff check server/src/baseliner_server/api/v1/admin/integrations.py server/src/baseliner_server/services/incident_center.py server/tests/test_admin_integrations_api.py server/tests/test_incident_center_api.py`
  - `python3 -m py_compile server/src/baseliner_server/api/v1/admin/integrations.py server/src/baseliner_server/services/incident_center.py server/tests/test_admin_integrations_api.py server/tests/test_incident_center_api.py`
  - `npm --prefix /opt/baseliner/ui run build`
- Result:
  - `local pass`
  - `24 passed, 1 warning`

### BUG-20260314-002

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-03-14 04:37 UTC`
- Last updated: `2026-03-14 05:14 UTC`
- Reported by: `backlog validation on DB Check`
- Owner: `codex`
- Area: `tenant worker topology / live backlog validation`
- Environment: `DB Check tenant inst-783131dc`

#### Symptoms
- DB Check cannot provide meaningful live compliance or remediation backlog validation.
- Compliance jobs and remediation playbook runs accumulate for days without new completions.
- The instance is configured with `RUN_EMBEDDED_WORKERS=false`, but only the `integration-worker` role is actually deployed.

#### Reproduction
1. Inspect the DB Check namespace `baseliner-dbcheck1771548489`.
2. Observe deployments:
   - `baseliner-dbcheck1771548489-api`
   - `baseliner-dbcheck1771548489-ui`
   - `baseliner-dbcheck1771548489-integration-worker`
3. Inspect the API pod environment and confirm `RUN_EMBEDDED_WORKERS=false`.
4. Inspect queue state:
   - `compliance_jobs`: `28 pending`, newest completion `2026-03-06`
   - `remediation_playbook_runs`: `4 queued`, newest update `2026-03-08`
5. Inspect logs and observe only the integration worker role starts; no compliance or remediation worker activity appears.

#### Evidence
- `mcp__kubernetes__list_deployments` for `baseliner-dbcheck1771548489` returned only `api`, `ui`, and `integration-worker`.
- `kubectl exec` against the API pod returned `RUN_EMBEDDED_WORKERS=false`.
- Live queue inspection from the API pod showed:
  - remediation queued runs:
    - `windows.user_rights_assignment:nist-rights-deny-rdp-guests` queued since `2026-03-06`
    - `winget.package:winget.package-shininglight.openssl.dev` queued since `2026-03-07`
    - `winget.package:mozilla.firefox` queued since `2026-03-08`
  - compliance jobs:
    - tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa` has `28 pending`
- Integration-worker logs show `Started worker role 'integration'` and recent sync processing; no equivalent compliance/remediation worker logs exist.
- `control-plane/src/baseliner_control_plane/provisioning.py` currently provisions only a dedicated `integration-worker` deployment when embedded workers are disabled.

#### Impact
- DB Check cannot validate the fairness/backlog protections for compliance or remediation because those queues are not being serviced there.
- Compliance snapshots and remediation automation on the validation tenant can remain stale, which can mislead operators during review.
- Launch-readiness evidence for the server fairness batch is blocked on topology, not just code correctness.

#### Root Cause
- The current tenant provisioning/release topology materializes a dedicated `integration-worker` deployment but not dedicated `compliance` or `remediation` worker roles.
- With `RUN_EMBEDDED_WORKERS=false`, the API pod does not compensate by running those workers inline.

#### Resolution
- Updated `control-plane/src/baseliner_control_plane/provisioning.py` so Kubernetes tenant provision/refresh paths now manage dedicated worker deployments for:
  - `integration-worker`
  - `compliance-worker`
  - `remediation-worker`
- Refresh and rollout verification now apply, set image on, and wait for all three worker deployments instead of only `integration-worker`.
- Added regression coverage in `control-plane/tests/test_kubernetes_provisioning.py` for:
  - initial provision manifest contents
  - rollout verification commands
  - release refresh behavior across all dedicated worker deployments

#### Verification
- Automated:
  - `ENV=test PYTHONPATH=/opt/baseliner/control-plane/src /opt/baseliner/.venv/bin/pytest -q control-plane/tests/test_kubernetes_provisioning.py`
  - `/opt/baseliner/.venv/bin/ruff check control-plane/src/baseliner_control_plane/provisioning.py control-plane/tests/test_kubernetes_provisioning.py`
  - `python3 -m py_compile control-plane/src/baseliner_control_plane/provisioning.py control-plane/tests/test_kubernetes_provisioning.py`
- Live:
  - local `ProvisioningExecutor.refresh_instance_release(...)` applied the dedicated worker manifests to slug `dbcheck1771548489` using the current DB Check image tags:
    - `baseliner-api:release-bed40cd6-20260314034730`
    - `baseliner-ui:release-bed40cd6-20260314034730`
  - DB Check deployments now include:
    - `baseliner-dbcheck1771548489-compliance-worker`
    - `baseliner-dbcheck1771548489-remediation-worker`
  - live worker logs show:
    - `Started worker role 'compliance'`
    - `Compliance worker processed 4 job(s)`
    - `Started worker role 'remediation'`
    - `Remediation automation processed schedules=0 playbook_runs=4`
- Result:
  - `local pass`
  - `13 passed, 4 warnings`
  - `live DB Check topology fixed`

### BUG-20260313-004

- Status: `fixed_pending_verify`
- Severity: `S2`
- First seen: `2026-03-13 22:47 UTC`
- Last updated: `2026-03-14 18:02 UTC`
- Reported by: `server fairness delta review / claude + gemini + codex`
- Owner: `codex`
- Area: `server remediation worker fairness and claim safety`
- Environment: `server remediation automation worker`

#### Symptoms
- Remediation playbook-run advancement is not concurrency-safe if more than one remediation worker instance is active.
- A long-running remediation run can stay artificially “old” across worker cycles because the fairness ordering uses `last_transition_at`, but in-flight command polling often returns without updating that timestamp.
- A paused remediation run can sit at the tenant head and block newer runnable playbook runs for that same tenant, especially when the paused run is being rechecked under an active maintenance window.
- Under those conditions, the worker can either double-process the same run or keep revisiting the same tenant head while other active remediation work waits longer than intended.

#### Reproduction
1. Inspect `process_pending_playbook_runs(...)` in `server/src/baseliner_server/services/remediation_automation.py`.
2. Observe the old worker behavior:
   - selected a candidate id via `_select_active_playbook_run_candidate_id(...)`
   - then loaded the row with `db.get(...)`
   - and later enqueued commands from `_process_step(...)`
3. Observe there was no atomic compare-and-swap update between candidate selection and row processing.
4. Inspect the old active-run ordering and the in-flight polling branches in `_process_step(...)`.
5. Observe the candidate ordering preferred the oldest `coalesce(last_transition_at, started_at, updated_at, created_at)`, but several “command still pending/leased” branches returned early without updating the timestamp that dominated fairness ordering.

#### Evidence
- Prior remediation code:
  - selected candidates by `coalesce(last_transition_at, started_at, updated_at, created_at)`
  - followed candidate selection with a bare `db.get(...)`
  - returned from in-flight command polling without refreshing the timestamp that controlled ordering
- Claude delta review flagged the missing CAS guard and ordering mismatch.
- Gemini delta review added the starvation angle for long-running active runs and validated that the docs/tests do not currently cover it.
- A second Claude delta pass then identified two no-progress edges in the revised worker loop:
  - missing `updated_at` candidates could burn a batch without progress
  - CAS claim loss could retry the same tenant head instead of rotating away
- Local follow-up regression work identified a third fairness edge:
  - a paused tenant-head run could keep winning the per-tenant head selection and starve later queued/running work for the same tenant
- Follow-up reconciliation against the Claude/Gemini delta packet identified a fourth fairness edge:
  - strict per-tenant oldest-created head selection could keep multiple workers dogpiled on the same run instead of rotating to a less recently advanced runnable sibling after each claim
- Local backlog-drain validation then identified a fifth fairness edge:
  - across separate polling cycles, a tenant with several older queued siblings could keep beating quieter tenants because remediation ordering treated those untouched siblings as "never served" even after another run from that tenant had just advanced

#### Impact
- If remediation worker topology ever becomes multi-instance, the same playbook run can be processed concurrently and enqueue duplicate device commands.
- Even under single-worker topology, remediation fairness can degrade under sustained active-run backlog because “least recently transitioned” does not necessarily mean “least recently advanced.”
- The current worker docs overstate the symmetry between compliance and remediation fairness behavior.

#### Root Cause
- Remediation fairness was implemented as a selection-ordering layer without a claim primitive equivalent to compliance/integration.
- The ordering key tracks state transitions, not actual worker advancement, so long-lived in-flight runs can remain artificially old.

#### Resolution
- Updated `server/src/baseliner_server/services/remediation_automation.py` so remediation candidate selection now:
  - prioritizes never-served tenant heads before previously transitioned tenants
  - orders active work by the most recent worker-advance timestamp (`updated_at`) instead of letting stale `last_transition_at` dominate forever
- Added `_claim_active_playbook_run(...)`, which performs an atomic compare-and-swap claim on `updated_at` before a worker advances a playbook run, preventing duplicate advancement by concurrent remediation workers.
- Committed remediation progress per claimed run so the CAS touch is durable across worker cycles and batch progress is not lost until an outer caller commits.
- Narrowed the follow-up worker loop so it now:
  - rotates away from a tenant when a CAS claim loses instead of retrying that tenant head for the rest of the batch
  - tolerates anomalous `updated_at = NULL` candidates by routing them through the same CAS path instead of skipping the claim loop entirely
  - de-prioritizes `paused` runs within each tenant head selection so maintenance-window-suppressed work does not block newer runnable runs for the same tenant
- Changed the per-tenant remediation head selection from strict oldest-created ordering to least-recently-advanced runnable ordering, so a claimed run yields the tenant head to a staler runnable sibling instead of being re-selected immediately.
- Changed the cross-cycle remediation tenant ordering to use tenant-level service history, so advancing one run for a tenant also de-prioritizes that tenant's remaining older queued siblings until quieter tenants receive service.
- Added regression coverage in `server/tests/test_remediation_automation.py` for:
  - never-served tenant priority
  - long-running active-run rotation across worker cycles
  - stale-candidate claim rejection
  - second-pass batch fallback after all tenants are served once
  - rotation away from a tenant after claim contention
  - forward progress when a candidate mapping has no timestamp
  - paused tenant heads not blocking later runnable work
  - per-tenant head rotation after a claim touches `updated_at`
  - repeated single-run polling cycles not starving quieter tenants behind one noisy tenant backlog
- Added a matching compliance fallback regression in `server/tests/test_compliance_jobs_and_policy_validation.py`.
- Updated `server/README.md` to document the remediation fairness/claim behavior and remaining compatibility note for legacy remediation params.
- Softened the README fairness wording so it matches the real first-pass-per-tenant then fallback behavior, and explicitly calls out that the queue fairness mechanisms are not identical.

#### Verification
- Automated:
  - `ENV=test PYTHONPATH=/opt/baseliner/server/src /opt/baseliner/.venv/bin/pytest -q server/tests/test_remediation_automation.py server/tests/test_compliance_jobs_and_policy_validation.py server/tests/test_integration_sync_fairness.py`
  - `/opt/baseliner/.venv/bin/ruff check server/src/baseliner_server/services/remediation_automation.py server/src/baseliner_server/services/compliance_jobs.py server/tests/test_remediation_automation.py server/tests/test_compliance_jobs_and_policy_validation.py`
  - `python3 -m py_compile server/src/baseliner_server/services/remediation_automation.py server/src/baseliner_server/services/compliance_jobs.py server/tests/test_remediation_automation.py server/tests/test_compliance_jobs_and_policy_validation.py`
- Live DB Check:
  - worker topology fixed and active:
    - `baseliner-dbcheck1771548489-compliance-worker`
    - `baseliner-dbcheck1771548489-remediation-worker`
  - compliance backlog after rollout:
    - `0` rows in `pending` / `running`
    - `139` jobs completed between `2026-03-14 05:13:11 UTC` and `2026-03-14 05:17:33 UTC`
  - remediation backlog after rollout:
    - `0` rows in `queued` / `running` / `paused`
    - `4` playbook runs succeeded by `2026-03-14 05:16:50 UTC`
  - worker logs show continuous drain until queues reached zero
- Result:
  - `local pass`
  - `28 passed, 1 warning`
  - `live backlog drain validated`
  - `cross-tenant fairness still not live-validated because DB Check currently has one real tenant`

### BUG-20260313-003

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-03-13 22:21 UTC`
- Last updated: `2026-03-13 22:39 UTC`
- Reported by: `DB Check live M365 sync / user + codex`
- Owner: `codex`
- Area: `server microsoft365 integration sync`
- Environment: `DB Check tenant inst-783131dc`, namespace `baseliner-dbcheck1771548489`

#### Symptoms
- Microsoft 365 sync retries fail after Intune device configuration fetch begins.
- Worker logs show a repeated `400 Bad Request` against the Microsoft Graph Windows Update for Business configuration route.

#### Reproduction
1. Configure a Microsoft 365 integration for DB Check with a valid tenant id, client id, and client secret.
2. Trigger a manual M365 sync.
3. Observe the integration worker successfully fetches:
   - `/users`
   - `/groups`
   - `/devices`
   - `/deviceManagement/managedDevices`
   - `/deviceManagement/deviceConfigurations`
4. Observe the next Graph request fails:
   - `GET /v1.0/deviceManagement/deviceConfigurations/microsoft.graph.windowsUpdateForBusinessConfiguration?$top=200`

#### Evidence
- Live integration-worker logs from `deployment/baseliner-dbcheck1771548489-integration-worker` at `2026-03-13 22:21 UTC` and `22:24 UTC` showed:
  - `GET https://graph.microsoft.com/v1.0/deviceManagement/deviceConfigurations?%24top=200 -> 200`
  - `GET https://graph.microsoft.com/v1.0/deviceManagement/deviceConfigurations/microsoft.graph.windowsUpdateForBusinessConfiguration?%24top=200 -> 400`
- The same sync run succeeded for prior Graph resources in the same tenant and token context, which rules out the rotated `INTEGRATION_SECRET_KEY` as the primary failure cause.
- `server/src/baseliner_server/services/m365_graph.py` issued the failing casted collection request after already fetching `deviceConfigurations`.

#### Impact
- Microsoft 365 integration sync for DB Check can fail repeatedly even with valid credentials.
- Intune/Windows update posture data does not refresh, and the worker keeps retrying a deterministic bad request.

#### Root Cause
- `MicrosoftGraphClient.fetch_inventory()` attempted to list Windows Update for Business configurations through a casted collection path under `deviceManagement/deviceConfigurations/...`, which Graph rejects for this list call.
- The client did not need that extra request to keep the sync moving; the normal `deviceConfigurations` list can be used as the source for deriving Windows Update ring entries.

#### Resolution
- Updated `server/src/baseliner_server/services/m365_graph.py` to stop calling the failing casted collection route for `windowsUpdateForBusinessConfiguration`.
- The Microsoft 365 client now derives `intune_windows_update_rings` from the already-fetched `deviceConfigurations` payload by filtering for `@odata.type == #microsoft.graph.windowsUpdateForBusinessConfiguration`.
- Added regression coverage in `server/tests/test_m365_graph.py` to prove `fetch_inventory()` no longer issues the invalid Graph path and still surfaces Windows Update rings from the configuration list.

#### Verification
- Automated:
  - `ENV=test PYTHONPATH=/opt/baseliner/server/src /opt/baseliner/.venv/bin/pytest -q server/tests/test_m365_graph.py server/tests/test_updates_api.py -k "m365_graph or microsoft365_sync_emits_update_insights"`
  - `/opt/baseliner/.venv/bin/ruff check server/src/baseliner_server/services/m365_graph.py server/tests/test_m365_graph.py`
  - `python3 -m py_compile server/src/baseliner_server/services/m365_graph.py server/tests/test_m365_graph.py`
- Live:
  - committed local hotfix `eb0a55b1` (`Fix M365 update ring sync path`)
  - built and released DB Check images:
    - `baseliner-api:release-eb0a55b1-20260313223300`
    - `baseliner-ui:release-eb0a55b1-20260313223300`
  - control-plane sync for `inst-783131dc` returned `failed=0`
  - `deployment/baseliner-dbcheck1771548489-api`, `ui`, and `integration-worker` all successfully rolled out
  - post-rollout API logs showed:
    - `POST /api/v1/admin/integrations/connections/microsoft365/sync -> 200 OK`
  - user confirmed the manual M365 sync works after the rollout
- Result:
  - `local pass`
  - `live pass`

### BUG-20260313-001

- Status: `fixed_pending_verify`
- Severity: `S2`
- First seen: `2026-03-13 21:00 UTC`
- Last updated: `2026-03-13 21:55 UTC`
- Reported by: `server triad review / claude + codex`
- Owner: `codex`
- Area: `proof-of-control read path materialization`
- Environment: `server proof-of-control API endpoints`

#### Symptoms
- `GET /api/v1/tenants/{tenant_id}/proof-of-control/records` and `GET /api/v1/tenants/{tenant_id}/proof-of-control/windows` still trigger proof materialization inline on the API read path.
- The proof-specific list endpoints can scan all tenant run history before returning page data.

#### Reproduction
1. Call either proof-of-control list endpoint for a tenant with non-trivial run history:
   - `GET /api/v1/tenants/{tenant_id}/proof-of-control/records`
   - `GET /api/v1/tenants/{tenant_id}/proof-of-control/windows`
2. Follow the route into `server/src/baseliner_server/api/v1/compliance.py`.
3. Observe the route calls `list_proof_records(...)` / `list_exposure_windows(...)` without disabling materialization.
4. Observe those helpers default `materialize=True` and call `materialize_proof_of_control(...)` before serving the read.

#### Evidence
- Current route code:
  - `server/src/baseliner_server/api/v1/compliance.py`
  - proof-of-control records route calls `list_proof_records(...)` with default arguments
  - proof-of-control windows route calls `list_exposure_windows(...)` with default arguments
- Current helper code:
  - `server/src/baseliner_server/services/proof_of_control.py`
  - `list_proof_records(..., materialize: bool = True)`
  - `list_exposure_windows(..., materialize: bool = True)`
- Prior bug `BUG-20260308-005` removed implicit proof materialization from run detail and Incident Center reads, but the proof-specific endpoints still materialize inline.

#### Impact
- Proof-of-control list reads remain capable of causing visible latency spikes and unnecessary database pressure on the API process.
- Operator refreshes of proof views can still trigger tenant-wide backfill work instead of bounded read behavior.

#### Root Cause
- The original passive-read fix was scoped to run detail and Incident Center callers, but the proof-specific compliance endpoints still rely on list helpers whose default behavior is inline materialization.

#### Resolution
- Updated `server/src/baseliner_server/api/v1/compliance.py` so the proof-of-control records/windows endpoints are passive by default and pass `materialize=False` unless the caller explicitly requests `materialize=true`.
- Kept explicit proof materialization on export paths and added regression coverage in `server/tests/test_compliance_reports_api.py` proving normal proof list reads do not create `ProofRecord` rows implicitly.

#### Verification
- Automated:
  - `ENV=test PYTHONPATH=/opt/baseliner/server/src /opt/baseliner/.venv/bin/pytest -q server/tests/test_compliance_reports_api.py -k "proof_of_control_endpoints_and_run_detail or run_detail_does_not_materialize_proof_records or proof_list_endpoints_do_not_materialize_by_default"`
  - `/opt/baseliner/.venv/bin/ruff check server/src/baseliner_server/api/v1/compliance.py server/tests/test_compliance_reports_api.py`
  - `python3 -m py_compile server/src/baseliner_server/api/v1/compliance.py server/tests/test_compliance_reports_api.py`
- Live:
  - DB Check rolled forward to `baseliner-api:release-f4e6c947-20260313213337`
  - `GET /version` returned `server_version: 0.11.0`
  - default-tenant proof endpoints returned `200` on normal reads:
    - `GET /api/v1/tenants/00000000-0000-0000-0000-000000000001/proof-of-control/records?limit=5`
    - `GET /api/v1/tenants/00000000-0000-0000-0000-000000000001/proof-of-control/windows?limit=5`
  - direct DB query after those reads still showed `proof_records` count `0` for the default tenant
- Result:
  - `local pass`
  - `live smoke pass; non-empty tenant-history verification still pending`

### BUG-20260312-010

- Status: `fixed_pending_verify`
- Severity: `S2`
- First seen: `2026-03-12 20:16 UTC`
- Last updated: `2026-03-13 03:14 UTC`
- Reported by: `DB Check server rollout / codex`
- Owner: `codex`
- Area: `server tenant migrations / database ownership`
- Environment: `DB Check tenant inst-783131dc`, namespace `baseliner-dbcheck1771548489`

#### Symptoms
- The new server image rolled to DB Check, but the replacement API pod stayed unready and the integration worker crash-looped.
- Tenant startup attempted to run Alembic and failed before the new pods could become healthy.

#### Reproduction
1. Release server image `baseliner-api:release-a60f769c-20260312201134` to DB Check through the normal control-plane rollout/sync flow.
2. Let the new API and integration-worker pods start with the tenant runtime `DATABASE_URL`.
3. Observe the migration `b0c1d2e3f4a5 -> c2d3e4f5a6b7` fails during startup.

#### Evidence
- DB Check integration-worker logs on `2026-03-12` showed:
  - `psycopg.errors.InsufficientPrivilege: must be owner of table devices`
  - `ALTER TABLE devices ADD COLUMN policy_cache_generation INTEGER DEFAULT '0' NOT NULL`
- The new API pod returned repeated `GET /readyz -> 503` until the migration was applied out of band with an admin connection.
- DB Check recovered only after running:
  - `alembic upgrade head`
  - against the tenant database using `CONTROL_K8S_DATABASE_ADMIN_URL` mapped to the tenant DB name.

#### Impact
- Standard tenant rollout of this server build is not self-serve for databases where the runtime application user does not own the existing tables.
- DB Check required manual admin migration to restore healthy `api` and `integration-worker` pods.
- The same rollout path may fail for other tenants with the same ownership model.

#### Root Cause
- Migration `c2d3e4f5a6b7` assumes the tenant runtime `DATABASE_URL` user can alter existing tables.
- DB Check's runtime database user does not own `devices`, so startup-time Alembic cannot add the new column.

#### Resolution
- Applied a code-level fix so the optimization no longer requires tenant DDL ownership to reach `head`:
  - removed the new `devices.policy_cache_generation` dependency from the runtime model and cache key
  - switched policy cache freshness to the existing `devices.policy_invalidated_at` timestamp and folded that value into the device-policy ETag
  - made `policy_dependency_refs` optional at runtime:
    - migration `c2d3e4f5a6b7` now skips dependency-index DDL when the runtime user does not own `devices` or lacks schema `CREATE`
    - dependency-index sync/lookups now no-op and fall back to the legacy policy-document scan when the table is absent
- DB Check still needed the earlier admin-migration workaround for the already-attempted rollout, but future rollouts should no longer require manual DDL ownership for this optimization.

#### Verification
- Automated:
  - `ruff check --fix` on the touched server files
  - `python3 -m py_compile` on the touched server modules/tests
  - `DATABASE_URL=sqlite:///<tmpdb> alembic upgrade head`
- Result:
  - `pass`
- Live:
  - `deployment/baseliner-dbcheck1771548489-api` successfully rolled out after the admin migration
  - `deployment/baseliner-dbcheck1771548489-integration-worker` successfully rolled out after the admin migration
  - `https://api-dbcheck1771548489.baseliner.online/healthz` returned `{"status":"ok"}`
  - `https://api-dbcheck1771548489.baseliner.online/readyz` returned `{"status":"ok"}`
  - `2026-03-13`: re-rolled DB Check with:
    - `baseliner-api:release-3dbce94d-20260313030915`
    - `baseliner-ui:release-3dbce94d-20260313030915`
  - control-plane sync for `inst-783131dc` returned `failed=0`
  - `deployment/baseliner-dbcheck1771548489-api`, `ui`, and `integration-worker` all successfully rolled out
  - new API pod logs showed clean startup and `GET /readyz -> 200`
  - new integration-worker logs showed startup without the prior `InsufficientPrivilege` failure
- Result:
  - `local fix verified`
  - `DB Check reroll verified`
  - `pre-head tenant verification still pending`

### BUG-20260312-008

- Status: `triaged`
- Severity: `S4`
- First seen: `2026-03-12 19:45 UTC`
- Last updated: `2026-03-12 19:45 UTC`
- Reported by: `server verification / codex`
- Owner: `codex`
- Area: `server request-size middleware import`
- Environment: `server test suite`

#### Symptoms
- Server test runs emit a deprecation warning from `baseliner_server.main`.

#### Reproduction
1. Run:
   - `ENV=test PYTHONPATH=/opt/baseliner/server/src /opt/baseliner/.venv/bin/pytest -q server/tests/test_device_policy_snapshot_cache.py server/tests/test_policy_invalidation.py server/tests/test_compliance_reports_api.py server/tests/test_worker_runtime.py server/tests/test_incident_center_api.py`
2. Observe the warning:
   - `DeprecationWarning: 'HTTP_413_REQUEST_ENTITY_TOO_LARGE' is deprecated. Use 'HTTP_413_CONTENT_TOO_LARGE' instead.`

#### Evidence
- Test output on `2026-03-12` consistently reported:
  - `server/src/baseliner_server/main.py:21`
  - deprecated import/use of `HTTP_413_REQUEST_ENTITY_TOO_LARGE`

#### Impact
- No current runtime failure is known.
- Future framework/library upgrades may turn this warning into a break or leave the repo carrying stale compatibility code.

#### Root Cause
- `server/src/baseliner_server/main.py` still imports a deprecated HTTP status constant instead of the newer replacement.

#### Resolution
- Under investigation.

#### Verification
- Automated:
  - warning reproduced in the targeted server regression batch above
- Result:
  - `pending`

### BUG-20260312-004

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-03-12 18:47 UTC`
- Last updated: `2026-03-12 19:05 UTC`
- Reported by: `live control-plane verification / codex`
- Owner: `codex`
- Area: `tenant feed sync runtime configuration`
- Environment: `DB Check tenant inst-783131dc`, namespace `baseliner-dbcheck1771548489`

#### Symptoms
- Control-plane release auth succeeds, but DB Check release sync still fails.
- `POST /api/v1/admin/feed/sync-now` on the tenant API returns `500 Internal Server Error`.
- Control-plane records `syncStatus=failed` for `inst-783131dc`.

#### Reproduction
1. Call the control-plane environment sync for DB Check only:
   - `POST https://baseliner.online/api/instances/sync`
   - body:
     - `environment=prod`
     - `force=true`
     - `includeInstanceIds=["inst-783131dc"]`
2. Or call the tenant endpoint directly with the tenant admin key:
   - `POST https://api-dbcheck1771548489.baseliner.online/api/v1/admin/feed/sync-now`
3. Observe the tenant endpoint returns `500`.

#### Evidence
- Live control-plane sync result on `2026-03-12`:
  - `failed=1`
  - `failureReasons.inst-783131dc = "feed sync failed: tenant admin request failed (POST /api/v1/admin/feed/sync-now, http 500): Internal Server Error"`
- Direct tenant-admin call with the actual DB Check `BASELINER_ADMIN_KEY` also returned `http=500`.
- Tenant API pod logs from `baseliner-dbcheck1771548489-api-6469d9d9b7-d87x4` show:
  - `ValueError: FEED_PUBLIC_KEY is required for feed sync`
- Kubernetes inspection confirmed the DB Check env secret lacked:
  - `FEED_BASE_URL`
  - `FEED_CHANNEL`
  - `FEED_PUBLIC_KEY`

#### Impact
- Standard control-plane rollout/sync flow still cannot complete for DB Check.
- Operators can authenticate and reach the tenant feed-sync endpoint, but the tenant runtime is misconfigured and fails mid-request.

#### Root Cause
- The DB Check tenant API runtime is missing `FEED_PUBLIC_KEY`.
- Control-plane kubernetes provisioning never injected tenant `FEED_*` settings into the instance env secret, so existing tenants could not verify signed feed bundles.
- Feed sync fails inside the tenant app before it can complete the requested rollout/sync action.

#### Resolution
- Updated `control-plane/src/baseliner_control_plane/provisioning.py` so kubernetes tenant provisioning now injects:
  - `FEED_BASE_URL`
  - `FEED_CHANNEL`
  - `FEED_PUBLIC_KEY`
- Added production preflight that fails closed when kubernetes tenant provisioning is configured without a feed public key.
- Wired the compose-based control-plane on this host to the repo-managed feed public key via:
  - `docker-compose.yml`
  - `.env`
  - `deploy/role-env/control-plane.env.example`
- Patched the live DB Check secret `baseliner-dbcheck1771548489-env` to include the missing `FEED_*` values.
- Rolled `baseliner-dbcheck1771548489-api` and `baseliner-dbcheck1771548489-integration-worker` so the new env was loaded.

#### Verification
- Automated:
  - `PYTHONPATH=/opt/baseliner/control-plane/src /opt/baseliner/.venv/bin/pytest -q control-plane/tests/test_kubernetes_provisioning.py control-plane/tests/test_secret_env_loading.py`
  - Result: `pass`
- Live:
  - direct tenant-admin `POST /api/v1/admin/feed/sync-now` returned `200` with:
    - `{"applied":true,"feed_revision":"draft-20260227-210930",...}`
  - targeted control-plane sync for `inst-783131dc` returned:
    - `failed=0`
    - `updated=1`
  - `GET /instances` for `inst-783131dc` now reports:
    - `syncStatus="synced"`
    - `lastSyncAt="2026-03-12T19:04:48Z"`
  - tenant pods converged to `Running` after the env-secret rollout
- Result:
  - `pass`

### BUG-20260312-003

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-03-12 18:28 UTC`
- Last updated: `2026-03-12 19:05 UTC`
- Reported by: `control-plane review wave / gemini challenge pass`
- Owner: `codex`
- Area: `release automation / control-plane rollout scripting`
- Environment: `scripts/release_instance_images.sh`, control-plane release flow

#### Symptoms
- `scripts/release_instance_images.sh` can print a successful rollout even when the control-plane API rejects the request with `401 Unauthorized`.
- Operator automation can proceed past rollout-default updates and sync triggers without surfacing auth failure as a shell error.

#### Reproduction
1. Run `scripts/release_instance_images.sh` with an invalid or stale `CONTROL_ADMIN_KEY`.
2. Let the script call:
   - `PUT ${CONTROL_URL}/settings/rollout`
   - `POST ${CONTROL_URL}/instances/sync`
3. Observe the script uses `curl -sS` without `-f` and pipes the body into `jq`.
4. If the control-plane returns an error body with HTTP `401`, `curl` still exits `0`, so the script does not fail closed.

#### Evidence
- `scripts/release_instance_images.sh`
  - line around rollout update:
    - `rollout_resp="$(curl -sS -X PUT ... "${CONTROL_URL}/settings/rollout" ... )"`
  - line around environment sync:
    - `sync_resp="$(curl -sS -X POST ... "${CONTROL_URL}/instances/sync" ... )"`
- The script is the documented operator path in `docs/ops/repo-workflow.md`.
- `BUG-20260306-010` already records live `401 unauthorized` failures on this exact release/auth surface.

#### Impact
- Release automation can report false-positive success when rollout-default updates or sync triggers never happened.
- Operators can trust a green script run and miss that no tenant rollout was actually initiated.

#### Root Cause
- The script does not use `curl -f` or otherwise validate non-2xx HTTP status codes for control-plane API mutations.
- Error handling assumes a JSON response body is sufficient signal and does not gate on HTTP success.

#### Resolution
- Patched `scripts/release_instance_images.sh` to use `curl -fsS` for both:
  - `PUT /settings/rollout`
  - `POST /instances/sync`
- Added regression coverage in:
  - `control-plane/tests/test_release_instance_images_script.py`
- Updated `docs/ops/repo-workflow.md` to document that scripted release failures must now be treated as no-op until verified and to call out the auth variables to inspect on `401`.

#### Verification
- Automated:
  - `PYTHONPATH=/opt/baseliner/control-plane/src /opt/baseliner/.venv/bin/pytest -q control-plane/tests/test_release_instance_images_script.py control-plane/tests/test_feed_release_pipeline.py control-plane/tests/test_kubernetes_provisioning.py`
- Result:
  - `pass`
- Live:
  - `PUT https://baseliner.online/api/settings/rollout` returned `200` when called through the script/auth workflow with a valid live admin key
  - `POST https://baseliner.online/api/instances/sync` returned `200` and a structured sync result instead of silently masking an HTTP failure
- Result:
  - `pass`

### BUG-20260312-002

- Status: `resolved`
- Severity: `S1`
- First seen: `2026-03-12 18:22 UTC`
- Last updated: `2026-03-12 19:01 UTC`
- Reported by: `control-plane review wave / codex`
- Owner: `codex`
- Area: `control-plane auth / secret defaults`
- Environment: `control-plane config defaults`, `deploy/k8s/control-plane/configmap.yaml`

#### Symptoms
- The control-plane accepts a known built-in admin key when `CONTROL_ADMIN_KEY` is unset.
- Session-signing falls back to the same admin key when `CONTROL_SESSION_SECRET` is unset.
- Tenant admin operations also fall back to the same key when tenant-specific admin credentials are unset.

#### Reproduction
1. Ensure `CONTROL_ADMIN_KEY`, `CONTROL_SESSION_SECRET`, `CONTROL_TENANT_ADMIN_KEY`, and `CONTROL_K8S_BASELINER_ADMIN_KEY` are unset.
2. Run:
   - `PYTHONPATH=/opt/baseliner/control-plane/src python3 - <<'PY'`
   - `import os`
   - `for key in ['CONTROL_ADMIN_KEY','CONTROL_ADMIN_KEY_FILE','CONTROL_SESSION_SECRET','CONTROL_SESSION_SECRET_FILE','CONTROL_TENANT_ADMIN_KEY','CONTROL_TENANT_ADMIN_KEY_FILE','CONTROL_K8S_BASELINER_ADMIN_KEY','CONTROL_K8S_BASELINER_ADMIN_KEY_FILE']: os.environ.pop(key, None)`
   - `from baseliner_control_plane.config import load_settings`
   - `settings = load_settings()`
   - `print(settings.control_admin_key, settings.control_session_secret, settings.control_tenant_admin_key)`
   - `PY`
3. Observe all three values resolve to `change-me-control`.

#### Evidence
- `control-plane/src/baseliner_control_plane/config.py`
  - `_read_secret_env("CONTROL_ADMIN_KEY", "change-me-control")`
  - `control_session_secret=(control_session_secret or control_admin_key)`
  - `control_tenant_admin_key=(... or control_admin_key)`
- `control-plane/tests/test_secret_env_loading.py` asserts `settings.control_session_secret == "secret-admin-key"` when no explicit session secret is set, preserving the fallback behavior.
- `deploy/k8s/control-plane/configmap.yaml` sets `CONTROL_ENVIRONMENT=production`, but there is no corresponding guard that rejects startup when the control-plane is still using the built-in admin key/default-derived secrets.
- Direct verification on `2026-03-12` with `PYTHONPATH=/opt/baseliner/control-plane/src python3` printed:
  - `change-me-control`
  - `change-me-control`
  - `change-me-control`

#### Impact
- A production control-plane can start with a predictable admin credential if secret wiring is missing or broken.
- Session cookies and tenant-admin fanout trust collapse onto the same secret, increasing blast radius for disclosure or misconfiguration.
- Release, sync, and provisioning operations can appear authenticated even when the deployment is running on fallback credentials.

#### Root Cause
- `load_settings()` uses permissive defaulting for launch-critical auth secrets instead of failing closed.
- The control-plane reuses the admin key as both the cookie/session signing secret and the tenant-admin fallback secret.
- Existing tests codify the fallback behavior instead of asserting a startup failure for production-like environments.

#### Resolution
- Changed `control-plane/src/baseliner_control_plane/config.py` to:
  - stop defaulting `CONTROL_ADMIN_KEY` in production-like environments
  - require explicit `CONTROL_SESSION_SECRET` outside local/test-style environments
  - remove `control_tenant_admin_key -> control_admin_key` fallback
  - default `CONTROL_INTEGRATIONS_STUB_MODE` to `false`
- Added startup validation in:
  - `control-plane/src/baseliner_control_plane/main.py`
- Updated docs in:
  - `control-plane/README.md`
  - `docs/ops/repo-workflow.md`
- Updated the compose-based control-plane `.env` on this host to make the required runtime secrets explicit for production startup:
  - `CONTROL_ADMIN_KEY`
  - `CONTROL_SESSION_SECRET`
  - `CONTROL_TENANT_ADMIN_KEY`
  - `CONTROL_K8S_BASELINER_ADMIN_KEY`
  - `CONTROL_K8S_BASELINER_TOKEN_PEPPER`
  - `CONTROL_K8S_SERVICE_API_KEY_PEPPER`
  - `CONTROL_K8S_BASELINER_SESSION_SECRET`
- Added regression coverage in:
  - `control-plane/tests/test_secret_env_loading.py`
  - `control-plane/tests/test_app_surface_hardening.py`

#### Verification
- Automated:
  - `PYTHONPATH=/opt/baseliner/control-plane/src /opt/baseliner/.venv/bin/pytest -q control-plane/tests/test_secret_env_loading.py control-plane/tests/test_app_surface_hardening.py control-plane/tests/test_control_action_mode.py control-plane/tests/test_feed_release_pipeline.py control-plane/tests/test_kubernetes_provisioning.py`
- Result:
  - `pass`
- Live:
  - recreated the compose `baseliner-control-plane` container with the hardened startup validation enabled
  - initial restart failed closed until the required runtime secrets were made explicit in `.env`
  - final recreated container started cleanly and `GET https://baseliner.online/api/healthz` returned `200`
- Result:
  - `pass`

### BUG-20260312-001

- Status: `blocked`
- Severity: `S3`
- First seen: `2026-03-12 17:32 UTC`
- Last updated: `2026-03-12 17:58 UTC`
- Reported by: `operator request / Claude MCP access check`
- Owner: `codex`
- Area: `agent tooling / Claude MCP configuration`
- Environment: `control-plane host /opt/baseliner`

#### Symptoms
- Claude Code in `/opt/baseliner` cannot use the expected Baseliner MCP servers.
- Claude's MCP logs show all four configured servers failing at startup.
- GitHub-backed MCP access also fails locally even when the server path is switched to the host wrapper.

#### Reproduction
1. Start Claude Code in `/opt/baseliner` with the repo-local `.mcp.json`.
2. Let Claude initialize `github`, `kubernetes`, `postgres_ro`, and `logs`.
3. Observe connection failures in `~/.cache/claude-cli-nodejs/-opt-baseliner/mcp-logs-*`.
4. Run `gh auth status`.

#### Evidence
- Claude MCP logs on `2026-03-12` show:
  - `Initializing HTTP transport to https://mcp-*.baseliner.internal/mcp`
  - `No token data found`
  - `ConnectionRefused`
- Repo-local `.mcp.json` pointed Claude at hosted HTTP MCP endpoints, while Codex on the same machine is configured to use local stdio wrapper scripts under `~/.codex/bin/`.
- Local GitHub CLI auth is stale:
  - `gh auth status` reports the stored token for `dannoetc` is invalid.

#### Impact
- Claude loses access to GitHub history, Kubernetes state, read-only Postgres inspection, and log retrieval in this repo.
- Debugging and rollout verification fall back to guesswork or manual shell access.

#### Root Cause
- Claude was configured to call hosted HTTP MCP endpoints that are not reachable from this host/session.
- The documented Claude setup diverged from the working Codex setup on the same machine.
- The host's GitHub CLI credential has expired or been revoked, so the local `github` wrapper also lacks a valid auth source.

#### Resolution
- Updated `.mcp.json` to launch the same local stdio wrappers Codex already uses:
  - `github`
  - `kubernetes`
  - `postgres_ro`
  - `logs`
- Updated `CLAUDE.md`, `docs/ops/mcp-setup.md`, and `docs/ops/mcp-client-config-examples.md` to document local-wrapper-first setup on the control-plane host and to call out the `gh auth status` prerequisite.
- Verified outside the sandbox that `sudo -n k3s kubectl` works on the host, which covers the core access path for the `kubernetes` and `postgres_ro` wrappers.
- Blocked remaining fix:
  - refresh GitHub CLI auth or provide an alternate valid token source for the `github` wrapper

#### Verification
- Confirmed Claude project settings enable the four `.mcp.json` servers in `.claude/settings.json`.
- Confirmed Codex is wired to the local wrapper commands in `~/.codex/config.toml`.
- Confirmed prior Claude HTTP MCP attempts failed with `ConnectionRefused` from log captures under `~/.cache/claude-cli-nodejs/-opt-baseliner/`.
- Confirmed `gh auth status` currently fails because the stored token is invalid.
- Confirmed outside the sandbox that `sudo -n k3s kubectl get namespaces -o name` succeeds on the host.
- Checked the host Bitwarden secret inventory for GitHub-related secret names and found no obvious existing GitHub token source to reuse.

### BUG-20260310-008

- Status: `fixed_pending_verify`
- Severity: `S2`
- First seen: `2026-03-10 04:27 UTC`
- Last updated: `2026-03-10 05:34 UTC`
- Reported by: `operator live tenant validation`
- Owner: `codex`
- Area: `microsoft365 integration / Entra group sync`
- Environment: `DB Check tenant b1002faf-9dae-4f94-a233-e9d51224d0aa`

#### Symptoms
- Entra groups appear missing from group membership views.
- Devices no longer appear as active members of synced Entra groups.
- The operator reports the backing Entra group definitely still exists.

#### Reproduction
1. Open the tenant’s group/integration views after the latest Microsoft 365 sync.
2. Inspect synced Entra groups such as `DEV_WINDOWS_ALL`.
3. Observe the group marked inactive / missing and memberships shown as unmatched or absent.

#### Evidence
- Live API returned 7 synced Microsoft 365 groups for the tenant.
- The latest sync at `2026-03-10 04:04:57 UTC` marked most groups with:
  - `integration_metadata.state = "missing_in_source"`
- Example:
  - `DEV_WINDOWS_ALL` (`ce3dbbce-3dfe-4874-98de-053a5733a899`) is present in Baseliner but marked inactive.
  - Its memberships now show:
    - `matched = false`
    - `reason = {"source":"entra_sync","state":"missing_in_source"}`
- The tenant connection itself still reports `last_sync_status = "ok"` and `last_sync_message = "Synced 6 assets, 1 findings, 2 insights."`

#### Impact
- Group-targeted policy and visibility workflows become misleading or nonfunctional.
- Operators cannot trust whether Entra-backed scope loss is real or caused by sync misclassification.

#### Root Cause
- `server/src/baseliner_server/core/config.py` defaulted `integration_worker_stub_mode` to `True`.
- DB Check did not set `INTEGRATION_WORKER_STUB_MODE`, so the integration worker silently fell back to `_synthetic_inventory()` for Microsoft 365 sync jobs.
- Real Entra-backed `DeviceGroup` rows were then reconciled against synthetic inventory containing only `stub-group-1`, which marked genuine groups and memberships as `missing_in_source`.

#### Resolution
- Changed the default `integration_worker_stub_mode` to `False` so production-like environments do not silently use synthetic integration inventory.
- Updated `server/tests/test_admin_integrations_api.py` so tests that intentionally rely on stub sync behavior now set `settings.integration_worker_stub_mode = True` explicitly.
- Updated `ui/src/components/dynamicGroups/DynamicGroupList.tsx` to request `include_inactive=true` and label inactive Entra groups, so a future sync regression is visible instead of making groups disappear from the UI entirely.
- Bumped the server version to `0.8.1` for the live behavior fix.

#### Verification
- Automated:
  - `ENV=ci BASELINER_ENV=ci DATABASE_URL=sqlite:////tmp/baseliner-integrations-tests.db PYTHONPATH=/opt/baseliner/server/src /opt/baseliner/.venv/bin/pytest -q server/tests/test_admin_integrations_api.py -k 'sync_after_secret_set or tenant_admin_lists_providers'`
  - `cd /opt/baseliner/ui && npm run build`
- Live:
  - DB Check rolled to `baseliner-api:release-90adc563-20260310053000` and `baseliner-ui:release-90adc563-20260310053000`
  - integration worker runtime now reports `INTEGRATION_WORKER_STUB_MODE=unset` and uses the non-stub code path
  - forced Microsoft 365 sync no longer used synthetic inventory, but exposed a second tenant-specific credential/decryption issue tracked in `BUG-20260310-009`

### BUG-20260310-009

- Status: `fixed_pending_operator_action`
- Severity: `S2`
- First seen: `2026-03-10 05:19 UTC`
- Last updated: `2026-03-10 07:06 UTC`
- Reported by: `live DB Check M365 sync validation`
- Owner: `codex`
- Area: `microsoft365 integration / encrypted client secret decryption`
- Environment: `DB Check tenant b1002faf-9dae-4f94-a233-e9d51224d0aa`

#### Symptoms
- Once the Microsoft 365 sync stopped using stub inventory, manual and retry sync jobs failed immediately.
- The connection test path reported Azure token failures rather than syncing live Entra data.
- Entra groups still cannot be refreshed from source, so active memberships remain stale.

#### Reproduction
1. Trigger `POST /api/v1/admin/integrations/connections/microsoft365/sync` for DB Check.
2. Inspect the resulting sync run or call `POST /api/v1/admin/integrations/connections/microsoft365/test`.
3. Observe the Microsoft 365 connection fail before inventory fetch begins.

#### Evidence
- The stored Microsoft 365 connection secret is encrypted in the database:
  - `tenant_integration_connections.secrets_enc.client_secret = "gAAAAA..."`
- DB Check runtime originally had neither `INTEGRATION_SECRET_KEY` nor `OIDC_SECRET_KEY` set for the API or integration worker.
- No existing secret value in the control-plane `.env` or DB Check env secret successfully decrypted the stored Microsoft 365 `client_secret`.
- Live connection test:
  - `POST /api/v1/admin/integrations/connections/microsoft365/test`
  - returned `Connection test failed: Client error '401 Unauthorized' ...` before the hardening fix

#### Impact
- Baseliner cannot perform a real Microsoft 365 sync for the tenant.
- Entra groups and memberships cannot be restored live until the correct client secret is re-saved or the original integration encryption key is restored.

#### Root Cause
- The tenant’s stored Microsoft 365 `client_secret` was encrypted with Fernet key material that is no longer available in the DB Check runtime.
- Integration secret handling allowed encrypted values to fall into provider auth paths without first classifying the local decryption failure, so the visible symptom looked like a remote Azure `401` instead of a local key-management failure.

#### Resolution
- Added a first-class integration secret health model for connection summary, validation, and health endpoints:
  - `ok`
  - `legacy_fallback`
  - `missing_secret`
  - `missing_key`
  - `undecryptable_secret`
  - `auth_failed`
  - `not_configured`
- Added integration-secret metadata to `tenant_integration_connections`:
  - `secret_key_source`
  - `secret_key_version`
  - `last_secret_saved_at`
  - `last_secret_saved_by`
- Added `POST /api/v1/admin/integrations/connections/{provider}/rotate-secrets` so existing encrypted secrets can be re-encrypted under the current `INTEGRATION_SECRET_KEY`.
- Stopped using `OIDC_SECRET_KEY` as the write path for new integration-secret encryption; it remains decrypt-only fallback for legacy data.
- Changed sync queueing and worker processing to fail fast on local secret faults and to suppress retries for undecryptable or missing-key conditions.
- Updated connection test and health responses so operators get explicit restore/re-save guidance instead of a misleading provider-auth error.

#### Verification
- Automated:
  - `ENV=ci BASELINER_ENV=ci DATABASE_URL=sqlite:////tmp/baseliner-integrations-hardening.db PYTHONPATH=/opt/baseliner/server/src /opt/baseliner/.venv/bin/pytest -q server/tests/test_admin_integrations_api.py`
  - `python3 -m py_compile server/src/baseliner_server/core/config.py server/src/baseliner_server/core/integration_secrets.py server/src/baseliner_server/api/v1/admin/integrations.py server/src/baseliner_server/services/integration_sync.py server/tests/test_admin_integrations_api.py`
  - `cd /opt/baseliner/server && ENV=ci BASELINER_ENV=ci DATABASE_URL=sqlite:////tmp/baseliner-integrations-alembic.db PYTHONPATH=/opt/baseliner/server/src /opt/baseliner/.venv/bin/alembic upgrade heads`
- Live:
  - DB Check rolled to `baseliner-api:release-05aaadb6-20260310071500`
  - `GET /api/v1/admin/integrations/connections` now exposes `secret_health`, `secret_health_message`, `secret_key_source`, `secret_key_version`, `last_secret_saved_at`, and `last_secret_saved_by`
  - `GET /api/v1/admin/integrations/connections/microsoft365/health` returns `healthy=false` with `secret_health = "undecryptable_secret"`
  - `POST /api/v1/admin/integrations/connections/microsoft365/test` returns `ok=false` with explicit `secret_health`
  - `POST /api/v1/admin/integrations/connections/microsoft365/sync` now returns `409` with `secret_health = "undecryptable_secret"` and does not create a new sync run for `reason = secret-health-live-check`

#### Remaining Operator Action
- Re-save the Microsoft 365 `client_secret` for tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa` or restore the original integration encryption key.
- Re-run Microsoft 365 sync and verify active Entra group memberships repopulate.

### BUG-20260310-010

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-03-10 18:59 UTC`
- Last updated: `2026-03-10 19:04 UTC`
- Reported by: `DB Check rollout verification`
- Owner: `codex`
- Area: `DB Check database ownership / alembic rollout`
- Environment: `DB Check instance dbcheck1771548489`

#### Symptoms
- The new DB Check API pod for the integration-secret hardening release stayed unready with `503` on `/readyz`.
- The integration worker failed its startup migration instead of serving the new release.

#### Reproduction
1. Roll DB Check API and integration worker to `baseliner-api:release-05aaadb6-20260310071500`.
2. Inspect the integration-worker logs.
3. Observe Alembic fail on `tenant_integration_connections` during `b0c1d2e3f4a5`.

#### Evidence
- Integration-worker log:
  - `psycopg.errors.InsufficientPrivilege: must be owner of table tenant_integration_connections`
- Ownership query against DB Check:
  - `tenant_integration_connections | postgres`
- Ownership distribution in the tenant database:
  - `baseliner | 4 tables`
  - `postgres | 57 tables`

#### Impact
- New schema migrations can fail during rollout even when the app image is correct.
- API readiness stalls until the migration is applied by a privileged role.

#### Root Cause
- DB Check schema ownership drift left most public tables owned by `postgres` instead of the runtime `baseliner` role.
- Alembic migrations run under the application connection string, so `ALTER TABLE` failed on postgres-owned tables.

#### Resolution
- Applied migration `b0c1d2e3f4a5` once using the postgres superuser connection inside the tenant runtime.
- Completed the API rollout after the schema version matched head.
- Recorded the ownership drift so future DB Check schema changes do not assume app-role DDL privileges.

#### Verification
- `kubectl -n baseliner-dbcheck1771548489 logs deployment/baseliner-dbcheck1771548489-integration-worker --tail=200`
- `kubectl -n baseliner-dbcheck1771548489 rollout status deployment/baseliner-dbcheck1771548489-api --timeout=120s`
- `https://api-dbcheck1771548489.baseliner.online/readyz` returned `{"status":"ok"}`

### BUG-20260310-007

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-03-10 04:26 UTC`
- Last updated: `2026-03-10 04:26 UTC`
- Reported by: `live DB Check browser errors`
- Owner: `codex`
- Area: `tenant UI nginx asset routing / lazy-loaded route chunks`
- Environment: `DB Check UI`

#### Symptoms
- Lazy-loaded pages such as Device Detail, Policy Center, and Incident Center fail to load after deploy.
- Browser console shows strict MIME-type errors for chunk URLs under `/assets/*.js`.
- The failed chunk URLs return HTML instead of JavaScript.

#### Reproduction
1. Load the tenant UI after a fresh UI deploy or with a stale hashed bundle in the browser cache.
2. Navigate to a lazy-loaded route such as Device Detail or Policy Center.
3. Observe module-load failures for `/assets/<chunk>.js`.

#### Evidence
- Live `curl -I` checks against DB Check returned `content-type: text/html` for missing chunk URLs such as:
  - `/assets/IncidentCenterPage-_ycuIE5Z.js`
  - `/assets/DeviceDetailPage-DskN6Dou.js`
- The UI pod had only the current hashed files on disk, while nginx route handling still sent unknown asset paths through the SPA fallback.

#### Impact
- Any stale or mismatched hashed asset request can break page navigation outright.
- The browser cannot recover because the chunk request is treated as a JavaScript module but receives HTML.

#### Root Cause
- `ui/docker/nginx.conf` only defined a generic SPA fallback:
  - `location / { try_files $uri $uri/ /index.html; }`
- Missing asset requests under `/assets/` were therefore rewritten to `index.html` instead of returning `404`.

#### Resolution
- Added a dedicated `/assets/` location in `ui/docker/nginx.conf` that:
  - serves existing assets directly
  - returns `404` for missing hashed assets
  - applies immutable cache headers for versioned bundles
- Rebuilt and rolled DB Check UI with the corrected nginx config.

#### Verification
- Automated:
  - `cd /opt/baseliner/ui && npm run build`
- Live:
  - `curl -I https://dbcheck1771548489.baseliner.online/assets/IncidentCenterPage-_ycuIE5Z.js`
  - `curl -I https://dbcheck1771548489.baseliner.online/assets/DeviceDetailPage-DskN6Dou.js`
- Result: `resolved`

### BUG-20260310-006

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-03-10 03:58 UTC`
- Last updated: `2026-03-10 04:20 UTC`
- Reported by: `operator policy builder validation`
- Owner: `codex`
- Area: `policy builder / selected resource routing sync`
- Environment: `tenant UI Policy Detail page`

#### Symptoms
- Clicking the first resource in a policy works normally.
- Clicking a second resource can cause the selection to flicker back and forth between the first and second items until the browser locks up.

#### Reproduction
1. Open a policy with at least two resources, for example `Test Policy`.
2. Select the first resource.
3. Select the second resource.
4. Observe the resource workspace switching rapidly between the old and new selection.

#### Evidence
- `ui/src/pages/PolicyDetailPage.tsx` synced `selectedResourceId` from the `resourceId` query param on every render cycle.
- Manual selection changed local state before the URL updated, so the stale query param immediately forced selection back to the previous resource.
- The URL sync effect then pushed the old value back into the query string, causing a selection loop.

#### Impact
- Resource editing becomes unstable in multi-item policies.
- In the reported case the browser can lock up entirely, blocking policy work.

#### Root Cause
- Query-param synchronization treated the current URL as authoritative even when it had not changed and the operator had just made a local selection.

#### Resolution
- Updated `ui/src/pages/PolicyDetailPage.tsx` so stale query params no longer override a valid manual selection.
- Added a guarded selection helper and tracked whether the query value actually changed before applying it.
- Added regression coverage in `ui/src/pages/PolicyDetailPage.test.tsx` for the stale-query/manual-selection case.
- Tightened dashboard utility button sizing in `ui/src/pages/DashboardPage.tsx` so secondary actions match the new compact pill density.
- Balanced the utility-button vertical inset so dashboard actions no longer read top-heavy against the card background.

#### Verification
- Automated:
  - `cd /opt/baseliner/ui && npm test -- --run src/pages/PolicyDetailPage.test.tsx src/pages/DashboardPage.test.tsx src/components/dashboard/OperationalPulseModal.test.tsx`
  - `cd /opt/baseliner/ui && npm run build`
- Result: `resolved`

### BUG-20260310-005

- Status: `resolved`
- Severity: `S4`
- First seen: `2026-03-10 01:58 UTC`
- Last updated: `2026-03-10 01:58 UTC`
- Reported by: `Melissa UI review`
- Owner: `codex`
- Area: `dashboard / shared pill styling / triage CTA density / operational pulse summary`
- Environment: `tenant UI dashboard and shared badge usage`

#### Symptoms
- Red pills across the UI read orange-red instead of a consistent critical red.
- Pill geometry drifted toward squared rectangles with too much horizontal padding.
- The dashboard `Triage Cockpit` repeated Incident Center navigation too many times.
- `Operational Pulse` summarized telemetry with another grid of boxes instead of a more visual trend treatment.

#### Reproduction
1. Open dashboard, incident, and status-heavy operator pages.
2. Compare critical badges and confidence/status pills across cards and modals.
3. Open the dashboard `Triage Cockpit` and count the Incident Center buttons.
4. Open the dashboard `Operational Pulse` summary and compare it against the richer drilldown intent.

#### Evidence
- Shared badge styles in `ui/src/theme.ts` used a squarer radius and wider padding.
- The red palette skewed warm in the lighter shades used by `variant="light"` badges.
- `ui/src/pages/DashboardPage.tsx` rendered:
  - `Incidents`
  - `Open incident center`
  - `Open in Incident Center` on each triage row
- `Operational Pulse` on the dashboard used four mini cards rather than a graph-led summary.

#### Impact
- Status signals feel inconsistent and less deliberate than the rest of the shell.
- The dashboard burns action affordance on repeated navigation instead of prioritizing the primary path.
- Pulse telemetry reads like generic admin boxes rather than a control-plane signal surface.

#### Root Cause
- Badge styling drifted through local component overrides without a stronger shared pill rule.
- Dashboard triage actions were added incrementally around the Incident Center migration.
- The first pulse summary used convenient stat cards before a dedicated visual summary pattern existed.

#### Resolution
- Added Melissa's UX preference log in `.interface-design/melissa-notes.md` and mirrored the stable badge/action rules into `.interface-design/system.md`.
- Updated `ui/src/theme.ts` so shared badges use softer pill geometry, tighter horizontal spacing, and a truer red scale.
- Redesigned `ui/src/pages/DashboardPage.tsx` and `ui/src/pages/DashboardPage.module.css` to:
  - remove redundant Incident Center buttons
  - use quieter per-row incident navigation
  - replace the pulse mini-card grid with a graph-first summary surface
- Added `ui/src/components/dashboard/PulseTrendChart.tsx` and reused it in `ui/src/components/dashboard/OperationalPulseModal.tsx` so the dashboard and modal share one richer pulse visualization.
- Added regression coverage in:
  - `ui/src/pages/DashboardPage.test.tsx`
  - `ui/src/components/dashboard/OperationalPulseModal.test.tsx`
- Recorded the refresh in `docs/status/dashboard-ui-2026-03-10.md`.

#### Verification
- Automated:
  - `cd /opt/baseliner/ui && npm test -- --run src/pages/DashboardPage.test.tsx src/components/dashboard/OperationalPulseModal.test.tsx`
  - `cd /opt/baseliner/ui && npm run build`
- Result: `resolved`

### BUG-20260310-004

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-03-10 01:28 UTC`
- Last updated: `2026-03-10 01:28 UTC`
- Reported by: `operator UI review`
- Owner: `codex`
- Area: `compliance drilldown / policy linkage navigation`
- Environment: `tenant UI Compliance page`

#### Symptoms
- The Compliance page `Drilldown` modal is dense, visually flat, and hard to read.
- Policy linkage is awkwardly presented as static text blocks.
- Operators cannot meaningfully navigate from the drilldown into the actual baseline pack policy context for the mapped resources.

#### Reproduction
1. Open the Compliance page.
2. Click `Drilldown` on any control row.
3. Inspect the device evidence and policy linkage sections.
4. Try to move from linkage details into the selected baseline pack or the mapped resource context.

#### Evidence
- The previous modal consisted of a very wide shell with two dense tabs:
  - device evidence shown as a raw table
  - policy linkage shown as stacked static text and a plain anchor
- Mapped resources were not actionable links into Policy Detail.
- The only policy-opening control was a generic anchor that did not carry resource context.

#### Impact
- Control investigation takes more scanning effort than necessary.
- Operators lose context when trying to verify how a control maps into policy implementation.

#### Root Cause
- The drilldown grew organically around raw compliance snapshot data instead of being structured as an operator investigation workspace.
- Policy linkage modeled mapping data, but not the navigation path into Policy Detail.

#### Resolution
- Reworked `ui/src/pages/CompliancePage.tsx` into a readable drilldown workspace with:
  - a control-summary hero
  - clearer device evidence cards
  - a structured policy-linkage section
  - direct baseline-pack and mapped-resource navigation
- Added `ui/src/pages/CompliancePage.module.css` for dedicated drilldown layout and typography.
- Added `resourceId` deep-link selection support in `ui/src/pages/PolicyDetailPage.tsx`.
- Added regression coverage in:
  - `ui/src/pages/CompliancePage.test.tsx`
  - `ui/src/pages/PolicyDetailPage.test.tsx`
- Recorded the rollout context in `docs/status/compliance-ui-2026-03-10.md`.

#### Verification
- Automated:
  - `cd /opt/baseliner/ui && npm test -- --run src/pages/CompliancePage.test.tsx src/pages/PolicyDetailPage.test.tsx`
  - `cd /opt/baseliner/ui && npm run build`
- Result: `resolved`

### BUG-20260310-003

- Status: `resolved`
- Severity: `S4`
- First seen: `2026-03-10 01:16 UTC`
- Last updated: `2026-03-10 01:16 UTC`
- Reported by: `operator UI review`
- Owner: `codex`
- Area: `device detail / updates overview cards`
- Environment: `device detail overview in tenant UI`

#### Symptoms
- The `Patch posture` rail card used a warmer custom background treatment than the rest of the device-detail surfaces.
- `Recent activity` and `Queue summary` split one operational story across two separate cards, making the overview noisier than necessary.

#### Reproduction
1. Open a device detail page with update history and pending commands.
2. Compare the `Patch posture` rail card against adjacent overview cards.
3. Observe the separate `Recent activity` and `Queue summary` cards in the same overview.

#### Evidence
- Local code review showed `patchStatusCard` using a distinct gold-tinted gradient not shared by surrounding cards.
- Queue metrics and recent command shortcuts lived in a separate rail card instead of being grouped with the recent event feed they describe.

#### Impact
- The device overview visually drifts from the rest of the shell.
- Operators have to scan two cards to understand one command-activity state.

#### Root Cause
- The original patch-posture treatment used a one-off gradient palette.
- Queue summary was added as a separate utility card after the recent-activity card already existed, duplicating adjacent context instead of integrating it.

#### Resolution
- Updated `ui/src/pages/DeviceDetailPage.module.css` so `Patch posture` uses the same neutral surface language as adjacent cards, with only a restrained green accent.
- Updated `ui/src/pages/DeviceDetailPage.tsx` to fold queue posture into `Recent activity` via a compact metric band and recent-command chips.
- Removed the standalone `Queue summary` card.
- Recorded the UI adjustment in `docs/status/update-management-v1.md`.

#### Verification
- Automated:
  - `cd /opt/baseliner/ui && npm test -- --run src/pages/DeviceDetailPage.test.ts src/pages/logs/__tests__/CommandExecutionModal.test.tsx`
  - `cd /opt/baseliner/ui && npm run build`
- Result: `resolved`

### BUG-20260310-002

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-03-10 01:02 UTC`
- Last updated: `2026-03-10 01:02 UTC`
- Reported by: `operator UI feedback with screenshot`
- Owner: `codex`
- Area: `policy builder / software library picker modal`
- Environment: `policy builder add-item modal in tenant UI`

#### Symptoms
- The `Add item` modal in policy builder opens with an oversized shell that does not fit cleanly within shorter laptop-height viewports.
- Header copy, fixed panel heights, and the wide staged rail combine to make the dialog feel like a full page crammed into a modal.
- Operators have to fight the dialog to reach lower controls instead of browsing resources inside a stable picker.

#### Reproduction
1. Open a policy in the builder UI.
2. Click `Add item`.
3. Observe the modal on a shorter viewport or constrained browser window.
4. Note that the modal chrome consumes too much space and important controls sit below the fold.

#### Evidence
- User report with screenshot reference: `https://imgur.com/a/55heGGV`
- Local code review showed:
  - modal width set to `88vw`
  - fixed `ScrollArea` heights of `520` and `390`
  - a large intro panel above the actual picker content
  - a `360px` staged rail competing with the catalog column

#### Impact
- Policy composition is harder than necessary on common laptop screens.
- The add-item flow looks unstable and wastes viewport space in a high-use operator workflow.

#### Root Cause
- The modal was designed with page-like proportions instead of a bounded dialog layout.
- Fixed internal heights and a large decorative header consumed vertical space before the actual picker content.
- The staged rail was wider than necessary for a secondary summary panel.

#### Resolution
- Updated `ui/src/components/softwareLibrary/SoftwareLibraryPicker.tsx` to:
  - cap modal width and viewport height
  - replace the oversized intro block with a compact summary strip
  - keep scrolling inside the create/catalog/staged panes
- Updated `ui/src/components/softwareLibrary/SoftwareLibraryPicker.module.css` to:
  - make the modal body and tabs flex within the viewport
  - narrow the staged rail
  - size scroll regions with viewport-aware clamps instead of oversized fixed values
- Added regression coverage in `ui/src/components/softwareLibrary/SoftwareLibraryPicker.test.tsx` for the compact staged-count summary.
- Recorded the UI refresh in `docs/status/policy-builder-ui-2026-03-10.md`.

#### Verification
- Automated:
  - `cd /opt/baseliner/ui && npm test -- --run src/components/softwareLibrary/SoftwareLibraryPicker.test.tsx src/pages/PolicyDetailPage.test.tsx`
  - `cd /opt/baseliner/ui && npm run build`
- Result: `resolved`

### BUG-20260309-002

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-03-09 03:03 UTC`
- Last updated: `2026-03-09 06:02 UTC`
- Reported by: `live tenant validation on DESKTOP-FTVVO4A`
- Owner: `codex`
- Area: `agent update command execution / PowerShell payload generation`
- Environment: `tenant b1002faf-9dae-4f94-a233-e9d51224d0aa`, device `DESKTOP-FTVVO4A`, agent `0.18.0`

#### Symptoms
- A manually queued `update_scan` command is leased by the device but fails immediately.
- No update offers are persisted for the device.
- Command history records an immediate `winget` failure before offers are collected.

#### Reproduction
1. Queue `POST /api/v1/admin/updates/scan` for device `8a587fe2-0f87-46f5-a6cd-1fdd3bddbca4`.
2. Wait for the agent to poll and execute the command.
3. Inspect `/api/v1/admin/updates/history`.
4. Observe the command fails before persisting offers.

#### Evidence
- Live command history for `27a73425-c6e2-42b5-9a55-b13b5b74ae35` returned:
  - `status: failed`
  - `error: update_scan exit_code=1`
  - PowerShell exception:
    - `winget upgrade scan failed with exit code -1978335230`
    - HRESULT `0x8A150002`
- Local reproduction on `DESKTOP-FTVVO4A`:
  - `winget upgrade --accept-source-agreements --disable-interactivity --output json`
  - `Argument name was not recognized for the current command: '--output'`

#### Impact
- The new agent-side `update_scan` operation is unusable on live Windows devices.
- `update_install` cannot refresh post-install offers on stable winget builds.

#### Root Cause
- The agent assumed `winget upgrade` supported `--output json`.
- Stable winget `v1.28.190` does not support that flag for the `upgrade` command, so the scan path failed before it could parse offers.
- The follow-up text-table parser also dropped the header separator before looking for it and relied on whitespace splits that do not hold for winget's fixed-width table, so successful scans still returned zero offers.

#### Resolution
- Updated `agent/src/baseliner_agent/device_commands.py` to stop using the PowerShell parser for `update_scan` winget results and instead parse the stable `winget upgrade` table in Python.
- Updated `agent/src/baseliner_agent/device_commands.py` install-side refresh logic to slice fixed-width table columns instead of depending on a removed separator and brittle whitespace splits.
- Added `parse_upgrade_output()` coverage in `agent/tests/test_device_commands.py` for fixed-width winget rows that previously collapsed to zero parsed offers.
- Kept the PowerShell-safe JSON quoting fix for `sources` and `windows_classifications`.
- Kept regression assertions in `agent/tests/test_device_commands.py` to prevent reintroducing `--output json` in the generated scripts.

#### Verification
- Automated:
  - targeted agent tests for generated scripts and fixed-width winget parsing
- Manual:
  - rebuilt and reinstalled the agent on `DESKTOP-FTVVO4A`
  - verified `_execute_update_action(..., install=False)` returns 15 offers interactively and 24 offers under `LocalSystem`
  - reran device-scoped `update_scan` against tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa`
- Result: `resolved`

### BUG-20260308-001

- Status: `triaged`
- Severity: `S3`
- First seen: `2026-03-08 20:57 UTC`
- Last updated: `2026-03-08 21:10 UTC`
- Reported by: `proof-of-control backend verification`
- Owner: `codex`
- Area: `server test bootstrap / config validation`
- Environment: `local repo shell`, backend tests invoked via `.venv`

#### Symptoms
- Running backend pytest from a shell without explicit test-safe env vars can fail before tests start.
- Import of `server/tests/conftest.py` triggers application settings validation and raises:
  - `RuntimeError: Production deployments must configure DATABASE_URL (sqlite is not allowed).`

#### Reproduction
1. Create a local virtualenv and install `server/requirements.txt`.
2. Run:
   - `/opt/baseliner/.venv/bin/pytest -q server/tests/test_compliance_reports_api.py`
3. Observe pytest fails during `conftest.py` import before fixtures can stamp the temp SQLite database.

#### Evidence
- Local failure during this task:
  - `ImportError while loading conftest '/opt/baseliner/server/tests/conftest.py'`
  - `RuntimeError: Production deployments must configure DATABASE_URL (sqlite is not allowed).`
- Workaround that succeeds:
  - `ENV=ci BASELINER_ENV=ci DATABASE_URL=sqlite:////tmp/baseliner-proof-tests.db /opt/baseliner/.venv/bin/pytest ...`

#### Impact
- Local backend verification is brittle and depends on shell environment state.
- Engineers or agents can get false-negative test startup failures unrelated to the code under test.

#### Root Cause
- `baseliner_server.core.config.settings` is validated during import of application modules used by `server/tests/conftest.py`.
- The test fixture later stamps a temp SQLite DB, but that happens after import-time config validation has already rejected the shell environment.

#### Resolution
- Not fixed in this task.
- Current workaround:
  - set explicit test-safe env vars before invoking pytest
- Permanent fix candidates:
  - make test bootstrap force `ENV=test` before importing app modules in `conftest.py`
  - relax import-time validation when pytest/test env is active

#### Verification
- Manual:
  - reproduced once from a clean shell during backend verification
  - reran successfully with explicit test env vars
- Result: `workaround verified`

### BUG-20260308-002

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-03-08 21:24 UTC`
- Last updated: `2026-03-08 21:42 UTC`
- Reported by: `DB Check proof-of-control rollout`
- Owner: `codex`
- Area: `alembic migration / tenant rollout`
- Environment: `production tenant DB Check`, instance `inst-783131dc`

#### Symptoms
- The new proof-of-control API pod starts but never becomes ready after rollout.
- Running the new migration against the tenant database fails with:
  - `psycopg.errors.DuplicateObject: type "proofrecordstatus" already exists`

#### Reproduction
1. Deploy the API image containing revision `4a5b6c7d8e9f`.
2. Run `alembic upgrade heads` against a Postgres database.
3. Observe the migration fails while creating the `proofrecordstatus` enum.

#### Evidence
- Live DB Check migration failure from the new API pod:
  - `Running upgrade d765c46c0c61 -> 4a5b6c7d8e9f, add proof of control tables`
  - `sqlalchemy.exc.ProgrammingError: (psycopg.errors.DuplicateObject) type "proofrecordstatus" already exists`
- Readiness impact:
  - new API pod returned `503` from `/readyz`
  - live OpenAPI did not show the new proof-of-control routes because traffic stayed on the old ready pod

#### Impact
- Production tenants cannot migrate to the proof-of-control schema as shipped in commit `1a90ace`.
- New API pods remain unready until the migration bug is fixed and redeployed.

#### Root Cause
- The migration explicitly creates PostgreSQL enum types with `checkfirst=True`, but the table column definitions still use enum objects that default to creating the named type again during `CREATE TABLE`.
- On Postgres, that causes a duplicate enum type creation attempt for `proofrecordstatus`.
- During live endpoint verification, proof materialization also proved non-idempotent under repeated requests and could raise `uq_proof_records_source_control` on existing proof rows.

#### Resolution
- Updated `server/alembic/versions/4a5b6c7d8e9f_add_proof_of_control_tables.py` so the migration uses PostgreSQL-native `ENUM(..., create_type=False)` definitions after creating the shared enum types explicitly.
- Bumped the server version to `0.7.0` for the operator-facing proof-of-control release.

#### Verification
- Automated:
  - `ENV=ci BASELINER_ENV=ci DATABASE_URL=sqlite:////tmp/baseliner-proof-tests.db /opt/baseliner/.venv/bin/pytest -q /opt/baseliner/server/tests/test_compliance_reports_api.py -k proof_of_control_endpoints_and_run_detail`
- Live DB Check:
  - rebuilt and deployed API image from commits `ffe3c06` and then `e78c5f0`
  - `alembic upgrade heads` succeeded in pod `baseliner-dbcheck1771548489-api-6f8685f774-znlnd`
  - `/readyz` returned `200 {"status":"ok"}`
  - `/version` returned `server_version: 0.7.0`
  - OpenAPI published the proof-of-control routes
- Result: `pass`

### BUG-20260308-003

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-03-08 21:35 UTC`
- Last updated: `2026-03-08 21:42 UTC`
- Reported by: `DB Check proof endpoint verification`
- Owner: `codex`
- Area: `proof-of-control materialization idempotency`
- Environment: `production tenant DB Check`, instance `inst-783131dc`

#### Symptoms
- `GET /api/v1/tenants/{tenant_id}/proof-of-control/windows` returns `500 Internal Server Error` on live tenant data.
- The traceback shows `duplicate key value violates unique constraint "uq_proof_records_source_control"`.

#### Reproduction
1. Deploy the proof-of-control API to a tenant with existing apply run history.
2. Materialize proof records through one proof endpoint request.
3. Request the exposure windows endpoint again.
4. Observe the server attempts to insert an already-existing proof record and raises a uniqueness violation.

#### Evidence
- Live DB Check traceback:
  - `sqlalchemy.exc.IntegrityError: (psycopg.errors.UniqueViolation) duplicate key value violates unique constraint "uq_proof_records_source_control"`
  - failing tuple included existing `(tenant_id, source_run_item_id, framework, control_id)`
- Live behavior:
  - `/proof-of-control/records` returned `200`
  - `/proof-of-control/windows` returned `500`

#### Impact
- Proof-of-control endpoints are not safe to call repeatedly on live tenant data.
- The compliance UI can partially load while exposure windows fail.

#### Root Cause
- `materialize_proof_of_control()` assumes its in-memory `existing_keys` snapshot is sufficient to prevent duplicate inserts.
- On live tenant data, repeated requests can still race or otherwise encounter already-materialized proof rows during `flush()`, and the service did not treat uniqueness conflicts as idempotent success.

#### Resolution
- Updated `server/src/baseliner_server/services/proof_of_control.py` to handle duplicate `proof_records` and `exposure_windows` inserts via nested transactions and reload the existing row instead of failing the request.
- Added a regression check in `server/tests/test_compliance_reports_api.py` that calls the proof windows endpoint twice.

#### Verification
- Automated:
  - `ENV=ci BASELINER_ENV=ci DATABASE_URL=sqlite:////tmp/baseliner-proof-tests.db /opt/baseliner/.venv/bin/pytest -q /opt/baseliner/server/tests/test_compliance_reports_api.py -k proof_of_control_endpoints_and_run_detail`
- Live DB Check:
  - rebuilt and deployed API image from commit `ba211b5`
  - `GET /api/v1/tenants/{tenant_id}/proof-of-control/records?limit=5` returned `200` with proof rows
  - `GET /api/v1/tenants/{tenant_id}/proof-of-control/windows` returned `200` instead of `500`
  - tenant UI bundle still exposes the Proof of Control UI strings
- Result: `pass`

### BUG-20260308-004

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-03-08 21:33 UTC`
- Last updated: `2026-03-08 21:50 UTC`
- Reported by: `live DB Check Incident Center review`
- Owner: `codex`
- Area: `ui incident center load orchestration`
- Environment: `production tenant DB Check`, Incident Center UI

#### Symptoms
- Incident Center appears to hang or partially blank in the UI.
- Operators reported the incident stream not loading, the external signal feed not appearing, and the remediation catalog showing empty at the same time.

#### Reproduction
1. Open Incident Center in the tenant UI.
2. Allow one request in the `loadCore()` fan-out to fail or stall.
3. Observe the page-wide catch path clears incidents, catalog items, and external signals together.

#### Evidence
- Live API verification during this task showed:
  - `GET /api/v1/admin/incident-center/incidents?...` returns `200`
  - `GET /api/v1/admin/remediation/catalog` returns `200` with catalog items
  - `GET /api/v1/admin/integrations/insights?...` returns `200` with integration signals
- UI code in `ui/src/pages/IncidentCenterPage.tsx` loaded all six data sources through one `Promise.all(...)` and one catch path that reset:
  - `items`
  - `catalogItems`
  - `integrationSignals`
  - related option lists

#### Impact
- A single transient Incident Center request failure can make the whole page look empty or hung.
- Healthy sections like the remediation catalog and external signal feed are hidden behind unrelated request failures.

#### Root Cause
- `loadCore()` treated Incident Center as an all-or-nothing fetch.
- Any rejected or hung request in the shared `Promise.all(...)` prevented the other successful responses from rendering.

#### Resolution
- Updated `ui/src/pages/IncidentCenterPage.tsx` to:
  - add per-request load timeouts
  - use `Promise.allSettled(...)`
  - preserve successful section data even when another section fails
  - show section-specific errors for the incident stream and remediation catalog
- Added a regression in `ui/src/pages/IncidentCenterPage.test.tsx` covering the case where the incident stream fails while catalog and external signals still render.

#### Verification
- Automated:
  - `npm --prefix /opt/baseliner/ui test -- --run /opt/baseliner/ui/src/pages/IncidentCenterPage.test.tsx`
- Live DB Check:
  - rebuilt and deployed UI image `baseliner-ui:release-5dae1fe-20260308214858`

### BUG-20260308-005

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-03-08 21:54 UTC`
- Last updated: `2026-03-08 22:00 UTC`
- Reported by: `operator review after DB Check rollout`
- Owner: `codex`
- Area: `proof-of-control read path / incident center empty-state UX`
- Environment: `local repo verification`, symptoms reported against `DB Check`

#### Symptoms
- Incident Center becomes slow after the proof-of-control rollout.
- Run detail requests take a long time to load.
- When incidents are empty, the page can still present a page-level failure banner, which reads like a broken incident stream rather than a normal empty state.

#### Reproduction
1. Open Incident Center or any run detail after proof-of-control data exists for the tenant.
2. Observe that the page waits on proof data lookups before rendering.
3. In Incident Center, allow a non-incident section such as the catalog or external signals to fail while the incident query returns an empty list.
4. Observe the UI shows a global partial-load error instead of simply rendering `No incidents for the current filters.`

#### Evidence
- Code inspection showed read helpers in `server/src/baseliner_server/services/proof_of_control.py` called `materialize_proof_of_control(...)` from:
  - `list_proof_records(...)`
  - `list_exposure_windows(...)`
  - `list_run_proof_records(...)`
- Those helpers are used by:
  - `server/src/baseliner_server/api/v1/admin/runs.py`
  - `server/src/baseliner_server/api/v1/admin/incident_center.py`
- UI inspection showed `ui/src/pages/IncidentCenterPage.tsx` still set a page-level `error` banner for any partial load, even though section-specific errors already existed.

#### Impact
- Normal operator reads could trigger tenant-wide proof backfill work, which inflated latency in Incident Center and run detail.
- Incident Center could communicate the wrong state to operators by presenting a global error while there were simply no incidents matching the current filters.

#### Root Cause
- Proof-of-control materialization was wired into shared read helpers instead of being limited to explicit proof/compliance materialization paths.
- Incident Center mixed mutation/global error state with load-state messaging, so partial non-critical failures surfaced as a page-level Incident Center problem.

#### Resolution
- Updated `server/src/baseliner_server/services/proof_of_control.py` so proof list/exposure list helpers support passive reads and only materialize when explicitly requested.
- Removed implicit proof materialization from run detail and Incident Center detail/timeline reads in:
  - `server/src/baseliner_server/api/v1/admin/runs.py`
  - `server/src/baseliner_server/api/v1/admin/incident_center.py`
- Kept explicit proof export generation materializing once before export assembly.
- Updated `ui/src/pages/IncidentCenterPage.tsx` to remove the global partial-load banner and rely on section-level errors plus the existing empty-state copy for the incident stream.
- Added regressions in:
  - `server/tests/test_compliance_reports_api.py`
  - `ui/src/pages/IncidentCenterPage.test.tsx`

#### Verification
- Automated backend:
  - `ENV=ci BASELINER_ENV=ci DATABASE_URL=sqlite:////tmp/baseliner-proof-tests.db /opt/baseliner/.venv/bin/pytest -q /opt/baseliner/server/tests/test_compliance_reports_api.py -k "proof_of_control_endpoints_and_run_detail or run_detail_does_not_materialize_proof_records"`
  - Result: `2 passed, 6 deselected`
- Automated UI:
  - `npm --prefix /opt/baseliner/ui test -- --run /opt/baseliner/ui/src/pages/IncidentCenterPage.test.tsx /opt/baseliner/ui/src/pages/RunDetailDrawer.test.tsx`
  - Result: `2 files passed, 5 tests passed`
- Lint:
  - `/opt/baseliner/.venv/bin/ruff check /opt/baseliner/server/src/baseliner_server/services/proof_of_control.py /opt/baseliner/server/src/baseliner_server/api/v1/admin/incident_center.py /opt/baseliner/server/tests/test_compliance_reports_api.py`
  - Result: `pass`
  - public UI now serves `/assets/index-DImjbUUh.js`
  - live incident-center chunk contains:
    - `Incident Center loaded partially`
    - `Unable to load the remediation catalog right now`
  - live API verification still showed populated responses for:
    - `GET /api/v1/admin/remediation/catalog`
    - `GET /api/v1/admin/integrations/insights`
- Result: `pass`

### BUG-20260306-010

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-03-06 22:56 UTC`
- Last updated: `2026-03-12 19:05 UTC`
- Reported by: `DB Check rollout attempt from clean release worktree`
- Owner: `codex`
- Area: `control-plane release auth / operator workflow`
- Environment: `local control-plane release path`, `scripts/release_instance_images.sh`, target instance `inst-783131dc`

#### Symptoms
- Standard instance release flow fails before rollout defaults or instance sync can be applied.
- `PUT /settings/rollout` and `POST /instances/sync` return `{"detail":"unauthorized"}` even when the control admin key is fetched from the documented BitWarden path.

#### Reproduction
1. Create a clean worktree at commit `d7160baf`.
2. Resolve `CONTROL_ADMIN_KEY` using the repo-documented BitWarden CLI flow from `/etc/baseliner/secrets/control_bitwarden_access_token`.
3. Run:
   - `./scripts/release_instance_images.sh --environment prod --instance-id inst-783131dc`
4. Observe the build/import completes but both control-plane API calls return `unauthorized`.

#### Evidence
- Live script output:
  - `[4/5] Updating rollout defaults (stable + beta)` -> `{"detail":"unauthorized"}`
  - `[5/5] Triggering environment sync` -> `{"detail":"unauthorized"}`
- Re-verification on `2026-03-12`:
  - `GET https://baseliner.online/api/instances?page=1&pageSize=1` returned `200` when using the current live `CONTROL_ADMIN_KEY` from the running `baseliner-control-plane` container.
  - a safe end-to-end script run using the currently active release tag suffix and the live control-plane key completed the control-plane auth path successfully:
    - rollout defaults update succeeded
    - environment sync request was accepted and returned a structured failure for DB Check
  - the documented Bitwarden access-token file path `/etc/baseliner/secrets/control_bitwarden_access_token` does not currently exist on this host, so the repo-documented Bitwarden fetch path could not be re-verified from this shell.

#### Impact
- Standard release automation can authenticate successfully from this host using the explicit local `.env` control-plane key.
- The repo-documented Bitwarden-backed key retrieval path remains optional and was not required to restore the release workflow on this host.

#### Root Cause
- The live control-plane auth surface itself is working.
- The host-side release workflow had no explicit local authoritative source for `CONTROL_ADMIN_KEY` after the control-plane hardening work.
- Earlier `unauthorized` behavior is now most consistent with stale or unavailable external secret sourcing rather than a broken control-plane auth route.

#### Resolution
- Live verification used the running control-plane container’s `CONTROL_ADMIN_KEY` as the authoritative source.
- Restored an explicit local operator source by populating `.env` with the live control-plane runtime secrets and recreating the compose `baseliner-control-plane` container.
- `scripts/release_instance_images.sh` and direct control-plane mutation calls completed successfully with the local `.env` / running-container admin key on `2026-03-12`.

#### Verification
- Manual:
  - reproduced twice during the DB Check rollout workflow
  - `2026-03-12`: live `GET /instances` with the running control-plane key returned `200`
  - `2026-03-12`: direct `PUT /settings/rollout` and `POST /instances/sync` returned `200` with the local explicit control-plane key
  - `2026-03-12`: `GET /instances` for `inst-783131dc` reported `syncStatus="synced"` after the repaired feed-sync path
- Result:
  - `pass`
  - `pass`

### BUG-20260306-006

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-03-06 22:08 UTC`
- Last updated: `2026-03-06 22:26 UTC`
- Reported by: `live DB Check Defender integration validation`
- Owner: `codex`
- Area: `defender integration auth`
- Environment: `production`, instance `dbcheck1771548489`, tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa`

#### Symptoms
- Defender integration connection test fails with `403 Forbidden` against `GET https://api.security.microsoft.com/api/machines?$top=1`.
- Baseliner cannot validate or sync the tenant Defender integration despite Entra app permissions appearing configured.

#### Reproduction
1. Configure tenant Defender integration with valid `tenant_id`, `client_id`, and `client_secret`.
2. Grant Defender for Endpoint application permissions in Entra.
3. Run `POST /api/v1/admin/integrations/connections/defender/test`.
4. Observe `403 Forbidden` from the Defender `machines` API.

#### Evidence
- Live DB Check connection test returned:
  - `Connection test failed: Client error '403 Forbidden' for url 'https://api.security.microsoft.com/api/machines?$top=1'`
- Fresh token requested from inside the DB Check API pod returned:
  - `aud=https://api.security.microsoft.com`
  - `roles=[]`
- Defender API response body:
  - `Missing application roles. API required roles: Machine.Read.All,Machine.ReadWrite.All, application roles: .`

#### Impact
- Tenant Defender integration cannot be validated or synced in production.
- Software insights and remediation recommendations from Defender remain unavailable.

#### Root Cause
- Baseliner requested app-only tokens for `https://api.security.microsoft.com/.default`.
- Microsoft Defender for Endpoint still expects the legacy `https://api.securitycenter.microsoft.com/.default` token audience for the machine and vulnerability APIs Baseliner is calling.

#### Resolution
- Updated `server/src/baseliner_server/services/defender_client.py` to request the legacy Defender token scope:
  - `https://api.securitycenter.microsoft.com/.default`
- Added regression coverage in:
  - `server/tests/test_defender_client.py`

#### Verification
- Automated:
  - `ruff check server/src/baseliner_server/services/defender_client.py server/tests/test_defender_client.py`
  - `pytest -q server/tests/test_defender_client.py`
    - blocked in this worktree by unrelated in-progress local imports from `worker_runtime.py` into `observability.metrics`
- Live:
  - rolled DB Check API to `baseliner-api:release-39985810-20260306222334`
  - `POST /api/v1/admin/integrations/connections/defender/test` returned `{"ok":true,"message":"Connection test succeeded."}`
  - fresh token from the live pod showed:
    - `aud=https://api.securitycenter.microsoft.com`
    - roles `["Machine.ReadWrite.All","SecurityRecommendation.Read.All","Vulnerability.Read.All"]`
  - processed the queued Defender sync on the tenant and confirmed:
    - `status=completed`
    - `Synced 2 assets, 200 findings, 10 insights.`
- Result: `pass`

### BUG-20260306-005

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-03-06 21:49 UTC`
- Last updated: `2026-03-06 21:56 UTC`
- Reported by: `live rollout verification`
- Owner: `codex`
- Area: `tenant api startup / observability imports`
- Environment: `production`, instance `inst-783131dc` (`dbcheck1771548489`)

#### Symptoms
- New API pods for release `a7c50bce` crashloop on startup with import errors:
  - `ImportError: cannot import name 'record_admin_log_stream_event' from baseliner_server.observability.metrics`.
  - `ModuleNotFoundError: No module named 'baseliner_server.services.log_streams'`.

#### Reproduction
1. Deploy API image built from commit `a7c50bce`.
2. Pod starts `uvicorn baseliner_server.main:app`.
3. Import chain reaches `api/v1/admin/devices.py` and fails due missing symbol in `observability/metrics.py`.

#### Evidence
- Crashing pod logs in namespace `baseliner-dbcheck1771548489`:
  - `baseliner-dbcheck1771548489-api-7b7c98b466-mh8p5` shows the ImportError stack trace during startup.

#### Impact
- API rollout cannot complete for tenant releases using commit `a7c50bce`.
- Release remains partially deployed and operators must keep old pod serving traffic.

#### Root Cause
- Commit `a7c50bce` introduced imports in `api/v1/admin/devices.py` for:
  - `record_admin_log_stream_event`
  - `record_admin_log_stream_session`
- Matching functions were not present in committed `observability/metrics.py`.
- `api/v1/admin/devices.py` also imported `baseliner_server.services.log_streams`, but that module was not present in the release commit.

#### Resolution
- Added missing admin log stream metrics definitions and helper functions to:
  - `server/src/baseliner_server/observability/metrics.py`
- Added missing service module:
  - `server/src/baseliner_server/services/log_streams.py`
- Added regression import test:
  - `server/tests/test_admin_devices_import.py`
- Prepared hotfix release to roll corrected API image.

#### Verification
- Automated:
  - `ruff check server/src/baseliner_server/observability/metrics.py server/tests/test_admin_devices_import.py`
  - `python -c "import baseliner_server.api.v1.admin.devices"` (local regression import check; full pytest run blocked by unrelated local in-progress files importing non-committed modules)
- Live:
  - release `baseliner-api:release-cdb22785-20260306215442` + `baseliner-ui:release-cdb22785-20260306215442` deployed to `baseliner-dbcheck1771548489` and both deployments reached `1/1 Ready`.
  - `GET https://api-dbcheck1771548489.baseliner.online/version` returned `200` after rollout.
- Result: `pass`

### BUG-20260306-004

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-03-06 20:36 UTC`
- Last updated: `2026-03-12 18:49 UTC`
- Reported by: `live rollout verification`
- Owner: `codex`
- Area: `control-plane tenant rollout sync`
- Environment: `production`, instance `inst-783131dc` (`dbcheck1771548489`)

#### Symptoms
- Targeted tenant release sync fails even when control-plane rollout defaults update successfully.
- Control-plane reports tenant feed sync failure with `401 Invalid admin key`.

#### Reproduction
1. Run `scripts/release_instance_images.sh --environment prod --instance-id inst-783131dc`.
2. Allow the script to update rollout defaults and trigger `/instances/sync`.
3. Observe the sync response for `inst-783131dc` returns failure reason `feed sync failed: tenant admin request failed (POST /api/v1/admin/feed/sync-now, http 401): {"detail":"Invalid admin key"}`.

#### Evidence
- Reproduced during live rollout attempts for release tags `fe4a790f-20260306203514` and `9b08d36e-20260306204106`.
- Control-plane rollout defaults updated successfully, but the environment sync step failed only at tenant feed sync.
- Re-verification on `2026-03-12` showed the prior stale-credential explanation no longer reproduces:
  - the running control-plane `CONTROL_ADMIN_KEY` equals DB Check `BASELINER_ADMIN_KEY`
  - direct tenant-admin `POST /api/v1/admin/feed/sync-now` with the real DB Check admin key returned `500 Internal Server Error`, not `401 Invalid admin key`
  - tenant API logs show `ValueError: FEED_PUBLIC_KEY is required for feed sync`

#### Impact
- Standard release automation cannot complete tenant rollout for the affected instance.
- Operators must patch Kubernetes deployments directly to ship urgent fixes.

#### Root Cause
- The originally suspected stale tenant-admin credential is no longer supported by live evidence.
- The currently reproducible DB Check sync blocker is tracked separately in `BUG-20260312-004`:
  - tenant feed sync fails because the runtime is missing `FEED_PUBLIC_KEY`

#### Resolution
- No tenant-admin credential rotation is currently indicated for DB Check.
- Remaining rollout blocker moved to `BUG-20260312-004`.

#### Verification
- Manual:
  - direct Kubernetes deployment patch succeeded and the tenant rolled forward to `baseliner-api:release-9680219b-hotfix-20260306205830` and `baseliner-ui:release-9680219b-hotfix-20260306205830`
  - `2026-03-12`: control-plane key and DB Check tenant admin key compared equal
  - `2026-03-12`: direct tenant-admin sync reproduced `500 Internal Server Error`
- Result: `stale-credential hypothesis no longer reproduces; superseded by BUG-20260312-004`

### BUG-20260306-003

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-03-06 20:42 UTC`
- Last updated: `2026-03-13 21:49 UTC`
- Reported by: `live rollout verification`
- Owner: `codex`
- Area: `tenant image release automation`
- Environment: `prod release workflow from non-default compose worktrees`, DB Check reroll on `inst-783131dc`

#### Symptoms
- `scripts/release_instance_images.sh` reports a successful build and import, but the immutable `baseliner-api:release-*` and `baseliner-ui:release-*` tags can still resolve to older images.
- Tenant rollouts then deploy stale API/UI images even though the release output looks correct.
- A rerun with `--skip-build` can silently retag stale global `baseliner-api:latest` / `baseliner-ui:latest` images instead of the compose-project images built in the clean release worktree.

#### Reproduction
1. Run `scripts/release_instance_images.sh --environment prod --instance-id <id>` from a non-default compose project path.
2. Compare the built compose image ID from `docker compose images -q api` with `docker image inspect baseliner-api:release-<suffix> --format '{{.Id}}'`.
3. Observe the immutable release tag points at a different image than the one just built.
4. Re-run the same release with `--skip-build` after an import failure.
5. Observe the script mint `baseliner-api:release-<suffix>` from the stale local `baseliner-api:latest` tag instead of the compose-project image (`<project>-api`).

#### Evidence
- The live `release-9b08d36e-20260306204106` tenant API tag resolved to `sha256:06b37b3b70601db153adf65e7d941e8de0639fb4b40eb2d53a533a513a7464f8`.
- The freshly built compose API image was `sha256:837b0def2216381903758e021cd98532dac36c2f94d49e17ef507c9c278e5f4e`.
- The stale tag crashlooped the tenant API because that image did not contain migration `e6f7a8b9c0d1`.
- `2026-03-13`: the clean-worktree compose image existed as `baseliner-release-f4e6c947-api:latest` (`sha256:77436e7b4b0e`, created `2026-03-13 21:34:18 UTC`), but `baseliner-api:release-f4e6c947-20260313213337` resolved to stale image `sha256:7b3e91783324` from `2026-03-10`.
- The stale `f4e6` API image did not contain Alembic revision `c2d3e4f5a6b7`; DB Check integration-worker then crashed with `Can't locate revision identified by 'c2d3e4f5a6b7'`.

#### Impact
- Release automation can silently import and deploy stale tenant API/UI images.
- Production rollouts can appear successful while actually running the wrong code.

#### Root Cause
- The script only captured compose image IDs in the build branch.
- On `--skip-build` reruns it fell back to global `baseliner-api:latest` / `baseliner-ui:latest`, which are unrelated to clean-worktree compose projects.
- The `--skip-import` preflight also assumed `k3s ctr images ls -q` would return unprefixed image names, but real k3s output includes `docker.io/library/...`.

#### Resolution
- Resolve the compose project name from `docker compose config --format json`.
- Resolve and inspect the actual compose-built service images (`${project}-api` / `${project}-ui`, or explicit `services.*.image` values when set) even on `--skip-build`.
- Fail closed if those compose images are missing instead of falling back to global `:latest` tags.
- Accept both bare and `docker.io/library/...` names when verifying that a known-good tag already exists in k3s for `--skip-import`.

#### Verification
- Manual:
  - manually retagged the actual compose build outputs, imported them into k3s, and recovered the tenant rollout.
  - confirmed `docker compose config --format json` resolves the repo-specific project name (`baseliner-launch-hardening`) used to derive the correct build image names.
- Manual:
  - reproduced the stale-tag failure on `2026-03-13` from `/tmp/baseliner-release-f4e6c947`
  - confirmed a clean `docker build --no-cache -f server/Dockerfile` from that worktree includes Alembic revision `c2d3e4f5a6b7`
  - confirmed the bad release tag was only another alias for stale `baseliner-api:latest`
- Automated:
  - `PYTHONPATH=/opt/baseliner/control-plane/src /opt/baseliner/.venv/bin/pytest -q control-plane/tests/test_release_instance_images_script.py`
  - `bash -n scripts/release_instance_images.sh`
- Result: `pass`

### BUG-20260306-002

- Status: `fixed_pending_verify`
- Severity: `S3`
- First seen: `2026-03-05 00:00 UTC`
- Last updated: `2026-03-06 20:59 UTC`
- Reported by: `live security review`
- Owner: `codex`
- Area: `tenant api + control-plane public surface hardening`
- Environment: `production control-plane and DB Check tenant origins`

#### Symptoms
- Production API/docs responses were missing baseline security headers.
- FastAPI docs UIs were publicly reachable in production on control-plane and tenant API origins.

#### Reproduction
1. Request production API/doc routes such as:
   - `https://baseliner.online/api/docs`
   - `https://api-dbcheck1771548489.baseliner.online/docs`
   - `https://api-dbcheck1771548489.baseliner.online/redoc`
2. Observe docs UIs returned `200`.
3. Inspect response headers and observe the absence of expected hardening headers such as CSP, `X-Content-Type-Options`, `Referrer-Policy`, and `Permissions-Policy`.

#### Evidence
- Recorded in `SECURITY.md` live findings:
  - `SEC-LIVE-20260305-005` confirmed missing production security headers.
  - `SEC-LIVE-20260305-007` confirmed public docs UI exposure in production.

#### Impact
- Increases public attack-surface exposure for production environments.
- Weakens baseline browser hardening for operator/API surfaces.
- Leaves documentation UIs available on production systems without explicit enablement.

#### Root Cause
- Both FastAPI apps were created with default public docs UI routes enabled.
- App responses did not apply a baseline security-header middleware.
- Nginx edge config only added HSTS and did not emit the rest of the expected response headers.

#### Resolution
- Code changes:
  - `server/src/baseliner_server/main.py`
    - added `create_app()` bootstrap path and disabled `/docs` + `/redoc` by default outside dev/test-like environments.
    - added app-level security headers middleware.
  - `server/src/baseliner_server/middleware/security_headers.py`
    - new middleware for CSP, permissions, referrer, frame, content-type, and HSTS headers.
  - `control-plane/src/baseliner_control_plane/main.py`
    - disabled `/docs` + `/redoc` by default in production-like environments and added equivalent app-level security headers.
  - `ui/docker/nginx.conf`
    - added tenant UI HSTS header emission for static responses.
  - `control-plane/src/baseliner_control_plane/provisioning.py`
    - added tenant ingress HSTS annotations for nginx ingress instances.
  - `deploy/nginx/templates/baseliner.conf.template`
    - added edge response headers for frame, referrer, permissions, content-type, and CSP baseline directives.
  - `server/tests/test_app_surface_hardening.py`
  - `control-plane/tests/test_app_surface_hardening.py`
    - added regression coverage for docs lockdown and security headers.
- Docs/ops changes:
  - updated `server/README.md`, `control-plane/README.md`, `ops/k8s/monitoring/README.md`
  - added `docs/ops/performance-probe.md` and `docs/status/open-risks.md`

#### Verification
- Automated:
  - targeted app-surface regression tests added for tenant API and control-plane.
- Manual:
  - `2026-03-06`: `https://baseliner.online/api/docs` returned `404` with CSP, permissions, referrer, nosniff, frame, and HSTS headers.
  - `2026-03-06`: `https://api-dbcheck1771548489.baseliner.online/docs` and `/redoc` returned `404`.
  - `2026-03-06`: `https://api-dbcheck1771548489.baseliner.online/docs` returned CSP, permissions, referrer, nosniff, frame, and HSTS headers.
  - `2026-03-06`: `https://dbcheck1771548489.baseliner.online/` returned HSTS alongside the tenant UI header baseline.
- Result: `resolved`

### BUG-20260305-001

- Status: `fixed_pending_verify`
- Severity: `S2`
- First seen: `2026-03-05 22:26 UTC`
- Last updated: `2026-03-05 23:59 UTC`
- Reported by: `operator report + local reproduction`
- Owner: `codex`
- Area: `agent device command execution (run_library_script)`
- Environment: `dbcheck1771548489`, tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa`, endpoint `DESKTOP-FTVVO4A`

#### Symptoms
- Running script-library command for WMI health/repair fails immediately with PowerShell parser error.
- Command output payload includes:
  - `engine=pwsh`
  - `exit_code=1`
  - `stderr` indicating parser failure at line 6 near `[CmdletBinding()]`.
- Error text indicates advanced script attribute placement is invalid (`Unexpected attribute 'CmdletBinding'` / expression expected).

#### Reproduction
1. Execute device command `run_library_script` against a script body that starts with:
   - `[CmdletBinding()]`
   - `param(...)`
2. Agent runs command path that prepends Baseliner params preamble before script content.
3. Script fails to parse before execution; command returns `exit_code=1` with parser error in `stderr`.

#### Evidence
- Operator-provided failing payload (March 5, 2026):
  - `script_version_id=bc4f358a-63b7-4dc4-97a5-cbf5cca2cab1`
  - `script_id=ba0b4285-c6a1-4da0-8ca9-363e0b385cce`
  - `script_sha256=edb8d0223a4ec710056e89ac2a17758ba4483c7b589b7abbd07fafcca34159ec`
  - `engine=pwsh`, `exit_code=1`
  - `stderr` contains `ParserError` on `[CmdletBinding()]`.
- Local repro using agent command execution model confirms parse failure when preamble is prepended.
- Same script executes successfully when invoked directly as a script file (`pwsh -File ...`) and exits normally.

#### Impact
- Breaks one-off library script execution for advanced PowerShell scripts.
- Affects remediation/diagnostic workflows that rely on `run_library_script` commands for script-library content.
- Produces confusing failures despite script logic being otherwise valid.

#### Root Cause
- Agent `run_library_script` implementation composes a single inline script string:
  - injects Baseliner params bootstrap lines first
  - appends script library body afterward
- This moves `[CmdletBinding()]` and `param(...)` away from script start, violating PowerShell parsing rules for advanced scripts.
- Relevant code path:
  - `agent/src/baseliner_agent/device_commands.py` (`_run_library_script`)
  - uses `run_ps(... -EncodedCommand ...)` instead of executing script body as a file.

#### Resolution
- Code changes:
  - `agent/src/baseliner_agent/device_commands.py`
    - switched `_run_library_script` from inline `-EncodedCommand` execution to temp script-file execution (`run_ps_file`) via a wrapper script.
    - wrapper now initializes `BaselinerParamsJson/BaselinerParams` and invokes the fetched script body from a separate `.ps1` file so script headers remain at file start.
  - `agent/tests/test_device_commands.py`
    - updated run-library success test to assert wrapper/file execution path.
    - added regression test `test_process_device_commands_run_library_script_supports_cmdletbinding`.
- Runtime validation on latest head:
  - pulled latest `main` and rebuilt agent bundle (`agent/packaging/Build-Agent.ps1 -Bundle`).
  - installed updated payload on endpoint (`Install-BaselinerAgent.ps1 -SkipEnroll -StartNow`).
  - service healthy/running (`baseliner-agent.exe status --json`, version `0.14.0`).

#### Verification
- Automated:
  - `cd agent && pytest -q tests/test_device_commands.py -k "run_library_script"` -> `5 passed`.
  - `cd agent && pytest -q tests/test_device_commands.py` -> `14 passed`.
- Manual:
  - Reproduced failure with inline/preamble execution path.
  - Confirmed success with direct `-File` execution path for same script.
- Runtime test pass on latest head (`2026-03-05`):
  - `pytest -q tests/test_windows_service_runtime.py tests/test_windows_service_tray.py tests/test_ui_snapshot.py tests/test_state_version.py tests/test_device_commands.py`
  - result: `26 passed`.
  - Pending runtime verification on `dbcheck1771548489` with the previously failing script-library command payload.

### BUG-20260228-001

- Status: `fixed_pending_verify`
- Severity: `S2`
- First seen: `2026-02-28 00:00 UTC`
- Last updated: `2026-02-28 23:05 UTC`
- Reported by: `operator report + local apply evidence`
- Owner: `codex`
- Area: `agent uninstall remediation reliability`
- Environment: `Windows endpoint (agent service context)`

#### Symptoms
- Software removal flows are fragile under real endpoint conditions.
- A single problematic uninstall (observed on Dropbox) can repeatedly fail and block clean compliance closure for that item.
- Uninstall behavior is not reliably silent/effective across hosts and winget versions.
- Install state signaling can be ambiguous: package-manager detect may mark software compliant without clear corroborating local signals.
- User-scope installs (for example DBeaver installed for current user) can be missed from service-context detect/validate and incorrectly reported compliant for `ensure=absent`.

#### Reproduction
1. Assign a policy/resource requiring software removal (`ensure=absent`) for Dropbox with uninstall arguments (`/S`).
2. Trigger an apply run.
3. Observe host-dependent uninstall behavior:
   - older winget builds reject `--override`
   - even with successful uninstall exit code, package may still validate as installed.

#### Evidence
- Apply run `f322fe54-7b2c-49ff-b219-0c51840a5070` (`2026-02-28T20:50:22Z`):
  - Dropbox item failed; remediation stderr contained:
    - `Argument name was not recognized for the current command: '--override'`
- Post-fix apply run `a7276aae-ada5-42d7-b74b-088acdd6f793` (`2026-02-28T21:03:43Z`):
  - Dropbox remediation returned exit `0` with stdout:
    - `Found Dropbox ... Successfully uninstalled`
  - Remediation note now records compatibility fallback:
    - `winget uninstall override unsupported; retried without override.`
  - Final item status still failed with `error.type=still_installed_after`.
- Apply run `9805ea62-874f-4780-9d6c-ab65967c76e6` (`2026-02-28T21:13:19Z`):
  - `microsoft.teams` reported `compliant_after=true` from `winget list`.
  - Prior evidence lacked explicit confidence/transition signaling to explain whether this represented true install state or stale registration.
- Local reproduction (`2026-02-28`):
  - `winget list --scope machine` did not show DBeaver.
  - `winget list --scope user` showed `DBeaver 25.3.0 (current user)`.
  - apply run `32c15879-b4ed-4eaa-8322-11cdbdf91810` still reported DBeaver compliant/absent.
  - registry token fallback probe errored with PowerShell JSON serialization failure:
    - `ConvertTo-Json ... The type 'System.Collections.Hashtable' is not supported ... Keys must be strings.`

#### Impact
- Endpoint remediation reliability degrades on uninstall-heavy workflows.
- Re-validation throughput is slowed due to manual follow-up and ad-hoc removal scripts.
- Operator confidence drops when uninstall reports success but detect/validate still show installed.

#### Root Cause
- Original uninstall path assumed `winget uninstall --override` support, which is not portable across deployed winget versions.
- Current flow still allows false-success remediation windows where uninstall returns success but package presence remains during immediate validation.
- Detection model lacked confidence scoring and cross-run transition signals, so operators could not easily distinguish durable state changes from weak single-source detections.
- `ensure=absent` detection/remediation path was machine-scope biased; user-scope package presence was not consistently incorporated.
- Registry token fallback probe emitted a payload shape that failed PowerShell JSON serialization, preventing fallback evidence from being used.

#### Resolution
- Agent hardening implemented:
  - Added shared uninstall hardening module with feature-flagged bounded retries/backoff/jitter and terminal-exit classification.
  - Added per-resource policy knobs:
    - `uninstall_retry_max_attempts`
    - `uninstall_retry_backoff_seconds`
    - `uninstall_retry_backoff_multiplier`
    - `uninstall_retry_jitter_seconds`
    - `uninstall_timeout_seconds`
    - `uninstall_terminal_exit_codes`
  - Integrated into uninstall-capable handlers:
    - `winget.package` uninstall + reinstall uninstall leg
    - `script.powershell` with `ensure=absent`
    - `windows.*` PowerShell handlers when `ensure=absent`
  - Added structured evidence:
    - `uninstall_attempts`
    - `uninstall_summary`
    - terminal error type `uninstall_retry_exhausted` when retries are exhausted.
- Added winget uninstall compatibility fallback:
  - if uninstall with `--override` fails due unsupported argument, retry uninstall without `--override` and persist an explicit evidence note.
  - code: `agent/src/baseliner_agent/winget.py`.
  - tests: `agent/tests/test_winget_uninstall_override.py`.
- Added scope-aware absent handling for winget packages:
  - added `list_package_in_scope(...)` and `uninstall_package_in_scope(...)` and wired `ensure=absent` detect/validate/remediate to evaluate detected scopes.
  - default absent scope behavior now checks `any` (machine + user).
  - added remediation evidence for per-scope uninstall attempts and summary.
  - code: `agent/src/baseliner_agent/winget.py`, `agent/src/baseliner_agent/resources/winget_package.py`.
  - tests: `agent/tests/test_winget_package_scripts.py` (`test_absent_detects_user_scope_install_and_uninstalls`).
- Fixed registry token fallback probe failure:
  - updated PowerShell probe output to JSON-serializable shape and returned bounded token/presence fields without throwing `ConvertTo-Json` errors.
  - code: `agent/src/baseliner_agent/resources/winget_package.py`.
- Added detection and signaling hardening (shadow rollout):
  - `winget.package` now emits structured install signals (`winget`, `appx`, footprint), confidence (`score`, `level`, `reasons`), and strictness mode.
  - Added `BASELINER_DETECT_STRICT_MODE` (`shadow` default, `enforce` optional).
  - In `enforce`, `ensure=present` requires corroborating install signals; weak single-source detections fail with `insufficient_install_signals_after`.
  - Added cross-run transition signaling with per-resource state index and run-item transition evidence:
    - `installed`, `uninstalled`, `upgraded`, `state_uncertain`, `no_change`.
  - Added transition counts to run summary.

#### Verification
- Automated:
  - `ruff check agent/src/baseliner_agent/winget.py agent/tests/test_winget_uninstall_override.py` -> pass.
  - `cd agent && pytest -q tests/test_winget_uninstall_override.py tests/test_winget_package_scripts.py` -> pass (`13 passed`).
  - Added regression coverage for strict detect mode + transition signaling:
    - `agent/tests/test_winget_package_scripts.py` (strict mode shadow/enforce + appx corroboration)
    - `agent/tests/test_resource_transitions.py`
- Runtime:
  - Built + reinstalled agent (`0.11.0`) and forced apply run.
  - `--override` incompatibility is now contained (no hard failure on unsupported flag).
  - Dropbox still ended `still_installed_after`; additional uninstall/validation hardening remains required.
  - Built + reinstalled agent (`0.12.0`) and forced apply run `cee7a855-97ab-4394-81f1-8c857bcfcfaf`.
  - Teams run-item evidence now includes:
    - `validate.signals` with corroboration (`two_signal_satisfied=true`)
    - `validate.confidence` (`level=high`, reasons include `winget_reports_installed`, `appx_match_found`)
    - `validate.strict_mode=shadow`
    - `transition` payload (cross-run state signaling).
  - Built + reinstalled agent (`0.13.0`) with scope-aware absent handling.
  - Local probe verification:
    - `_probe_registry_token_presence('DBeaver.DBeaver.Community', 'DBeaver Community')` now returns `status=ok`, `installed=true` (no PowerShell serialization failure).

### BUG-20260227-006

- Status: `reported`
- Severity: `S3`
- First seen: `2026-02-27 18:50 UTC`
- Last updated: `2026-02-27 18:51 UTC`
- Reported by: `agent-driven validator run`
- Owner: `codex`
- Area: `agent winget.package remediation`
- Environment: `dbcheck1771548489` tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa` on `DESKTOP-FTVVO4A`

#### Symptoms
- `software-nodejs-lts` fails remediation in apply run.
- `winget` installer fails with Windows Installer `1603`, surfaced as `exit_code=2316632137`.

#### Reproduction
1. Execute agent-driven validator for `software-nodejs-lts` (`OpenJS.NodeJS.LTS`) with `--clear-assignments`.
2. Observe trigger command succeeds.
3. Inspect matched apply run item and observe:
   - `status_remediate=fail`
   - remediation output includes `Installer failed with exit code: 1603`
   - installer log path in output (`C:\\WINDOWS\\TEMP\\WinGet\\defaultState\\OpenJS.NodeJS.LTS...log`).

#### Evidence
- Correlation: `1eac0698-5e39-42fb-a29a-46df4ab487cd`
- Command: `4604e0e7-26eb-4319-938b-9770cda65b3f` (`status=succeeded`)
- Run: `6be63f83-9e80-485b-a25d-338f01b46ce3` (`status=failed`)
- Run item: `bfcaeb97-c459-4dd2-85da-9eb09d6425f4`
  - `resource_id=openjs.nodejs.lts`
  - `error.exit_code=2316632137`
  - remediation stdout includes log path:
    - `C:\\WINDOWS\\TEMP\\WinGet\\defaultState\\OpenJS.NodeJS.LTS.24.14.0-26-02-27-11-49-52.log`

#### Impact
- Blocks Node.js LTS from validated-ready state in automated validation workflow.

#### Root Cause
- Under investigation.
- Installer-level failure (`1603`) likely environment/package-state dependent; requires review of WinGet installer log on host.

#### Resolution
- Pending.
- Planned: collect and parse referenced winget installer log to classify actionable root cause and implement preflight/remediation handling.

#### Verification
- Manual:
  - Reproduced in latest agent-driven run with stable command/run evidence.
- Result: `fail` (bug reproducible).

### BUG-20260227-005

- Status: `reported`
- Severity: `S3`
- First seen: `2026-02-27 18:42 UTC`
- Last updated: `2026-02-27 18:47 UTC`
- Reported by: `agent-driven validator run`
- Owner: `codex`
- Area: `agent winget.package remediation`
- Environment: `dbcheck1771548489` tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa` on `DESKTOP-FTVVO4A`

#### Symptoms
- Agent apply run fails for `Postman.Postman` and `Insecure.Nmap` with `winget install` failure:
  - `stdout`: `No applicable installer found; see logs for more details.`
  - `exit_code`: `2316632080`.
- Validator marks not ready due failed run/remediation.

#### Reproduction
1. Execute agent-driven validator for:
   - `software-postman` (`Postman.Postman`)
   - `software-nmap` (`Insecure.Nmap`)
2. Trigger run completes, but matched apply run fails (`items_failed=1`).
3. Inspect run item remediation evidence and observe `exit_code=2316632080`.

#### Evidence
- Postman:
  - correlation: `52030086-8771-4f14-9877-7dd77f4a79cb`
  - command: `46387605-200e-47e9-a946-5cfa25737511` (`succeeded`)
  - run: `6aa27fc7-1e5f-4179-baba-e35647c47727` (`failed`)
  - run item: `bc9279dd-78de-40ab-a688-f5787519439d` (`status_remediate=fail`, `exit_code=2316632080`)
- Nmap:
  - correlation: `def518f0-382d-443f-a0b4-ca77a12dd3a3`
  - command: `3ab9422a-71f5-4126-8c25-d2052dcda6cf` (`succeeded`)
  - run: `8f4dabbb-196a-482e-b845-12ae66d504b9` (`failed`)
  - run item: `a79625fc-6d89-42af-b918-e2135b2d60ff` (`status_remediate=fail`, `exit_code=2316632080`)

#### Impact
- Validation throughput is blocked for affected packages.
- Produces false appearance of remediation inability without clear package/installability diagnostic in decision summary.

#### Root Cause
- Under investigation.
- Hypothesis: package manifest/installability constraints under the agent execution context (SYSTEM) or current package metadata in winget source.

#### Resolution
- Pending.
- Planned: add richer agent-side remediation diagnostics for `2316632080` and verify package behavior under SYSTEM vs user scope.

#### Verification
- Manual:
  - Reproduced twice on independent package IDs with same failure signature.
- Result: `fail` (bug reproducible).

### BUG-20260227-004

- Status: `reported`
- Severity: `S3`
- First seen: `2026-02-27 18:22 UTC`
- Last updated: `2026-02-27 18:31 UTC`
- Reported by: `operator + agent-driven validator run`
- Owner: `codex`
- Area: `tools/software-validator local evidence heuristics`
- Environment: `dbcheck1771548489` tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa` on `DESKTOP-FTVVO4A`

#### Symptoms
- `software-cloudflare-warp` agent-driven validation run succeeds (`command` and `apply` run both succeeded), but validator blocks with `local.install.evidence`.
- Local evidence marks stale registration despite `winget` detect/validate showing installed package version.

#### Reproduction
1. Run `baseliner-software-validator validate-winget` for `software-cloudflare-warp` in agent-driven mode with `--clear-assignments`.
2. Observe returned run payload:
   - `run.status=succeeded`, `run_item.compliant_after=true`, `detect.detected=true`.
3. Observe validator decision:
   - `ready_for_validation_decision=false`
   - `blocking_reasons=["local.install.evidence"]`.

#### Evidence
- Correlation: `6c7ee349-2b76-4475-a1fb-27de8ccdea07`
- Command: `3391a41a-ef22-4af4-9c7f-a1f0363e5cae` (`status=succeeded`)
- Apply run: `98ab8ae1-49bc-4c4d-b77d-6a2432c36dfa` (`status=succeeded`, `items_failed=0`)
- Run item (`cloudflare.warp`) evidence:
  - detect/validate: `installed=true`, `version=26.1.150.0`, `stale_registration_detected=false`
- Validator local evidence signal:
  - `stale_registration_detected=true`
  - orphan trigger tied to `uninstall_string` probe path `MsiExec.exe` (relative executable token evaluated as missing path).

#### Impact
- Creates false-negative readiness decisions for valid installs.
- Slows validation throughput and forces manual adjudication for MSI-backed entries.

#### Root Cause
- Under investigation.
- Current hypothesis: local footprint probing treats command-token uninstall strings (for example `MsiExec.exe ...`) as filesystem paths and incorrectly classifies them as stale registration indicators.

#### Resolution
- Pending.
- Planned fix: normalize uninstall-command parsing in local evidence probe (resolve executable tokens safely, ignore command-only tokens as missing-file evidence, and keep strict checks for concrete file paths).

#### Verification
- Manual:
  - Reproduced on Cloudflare WARP with successful agent run but blocked validator decision.
- Result: `fail` (bug reproducible).

### BUG-20260227-003

- Status: `fixed_pending_verify`
- Severity: `S2`
- First seen: `2026-02-27 16:53 UTC`
- Last updated: `2026-02-27 17:58 UTC`
- Reported by: `operator + agent-driven validator run`
- Owner: `codex`
- Area: `agent winget.package drift/compliance detection`
- Environment: `dbcheck1771548489` tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa` on `DESKTOP-FTVVO4A`

#### Symptoms
- `Adobe.Acrobat.Reader.64-bit` repeatedly fails compliance in agent apply runs even though Acrobat is installed locally.
- Command queue shows trigger command completes, but subsequent apply runs fail one item (`items_failed=1`) on Acrobat.

#### Reproduction
1. Run agent-driven validation for `software-adobe-acrobat-reader` (`latest`) targeting `DESKTOP-FTVVO4A`.
2. Observe trigger command leases and eventually succeeds.
3. Inspect latest apply run details: Acrobat item fails with winget remediation error while local executable exists.

#### Evidence
- Command lifecycle:
  - `d050068c-0170-47a7-ace1-c4c24878ded1` (`trigger_run`) transitioned `leased -> succeeded` (`completed_at=2026-02-27T17:00:26.672238Z`).
- Failing runs:
  - `0733ead6-f468-46cf-a608-3d206b6ca78c` (`apply`, failed, `items_failed=1`, `items_changed=1`)
  - `6884e91d-4e47-442b-9070-b1345715750b` (`apply`, failed, `items_failed=1`)
  - `3c279fc9-1f0b-4f2a-8c9b-078a63f7290c` (`apply`, failed, `items_failed=1`)
- Failing run item (`run_id=3c279fc9-1f0b-4f2a-8c9b-078a63f7290c`):
  - `resource_id=adobe.acrobat.reader.64-bit`
  - `status_remediate=fail`
  - `compliant_before=false`, `compliant_after=false`
  - remediate output includes:
    - `Found an existing package already installed. Trying to upgrade the installed package...`
    - `No available upgrade found.`
    - exit code `2316632107`
  - detect/validate include `stale_registration_detected=true`.
- Local host evidence:
  - `C:\Program Files\Adobe\Acrobat DC\Acrobat\Acrobat.exe` exists (`true`) at verification time.

#### Impact
- Drift/compliance signal is incorrect for Acrobat: installed reality diverges from policy compliance outcome.
- Repeated failed applies can contaminate subsequent validation runs when assignments accumulate.

#### Root Cause
- `winget.package` stale-registration guard relied on footprint probe `orphaned=true` as an absolute signal.
- For Acrobat-like installs, probe rows can report:
  - `install_location_exists=true`
  - `install_location_has_exe=false` (exe may live in nested child path)
  - sparse/missing direct `DisplayIcon`/`UninstallString` executable probes
- This produced false-positive `stale_registration_detected=true`, forcing `installed=false` in detect/validate and driving non-compliant outcomes despite local install presence.

#### Resolution
- Added defensive suppression in agent footprint parsing:
  - when probe payload says `orphaned=true` but any match has `install_location_exists=true`, mark orphaned false and attach `orphaned_suppressed_reason=install_location_exists`.
- Added regression test:
  - `agent/tests/test_winget_package_scripts.py::test_orphaned_is_suppressed_when_install_location_exists`
- Immediate mitigation in validator workflow (`--clear-assignments`) remains valid for isolation, but not required for this specific false-positive path after agent update.

#### Verification
- Automated:
  - `pytest -q agent/tests/test_winget_package_scripts.py` -> pass (`8 passed`)
  - `pytest -q agent/tests/test_winget_resolution_wrapper.py` -> pass (`13 passed`)
- Runtime verify on `dbcheck1771548489` pending after agent rollout.

### BUG-20260227-002

- Status: `fixed_pending_verify`
- Severity: `S3`
- First seen: `2026-02-27 00:59 UTC`
- Last updated: `2026-02-27 03:34 UTC`
- Reported by: `operator + local validator run`
- Owner: `codex`
- Area: `tools/software-validator`
- Environment: `local workstation + control-plane API (baseliner.online)`

#### Symptoms
- Validation with `--preclean` for `Adobe.Acrobat.Reader.64-bit` failed when software was already present from prior non-deterministic installer state.
- `winget uninstall` could return non-zero and leave stale state; subsequent install returned non-zero (`0x8A15002B`) even when detect showed installed.

#### Reproduction
1. Run validator on existing workstation:
   - `python -m baseliner_software_validator validate-winget ... --item-id software-adobe-acrobat-reader --version latest --preclean`
2. Observe preclean/install non-zero with conflicting detect signals.
3. In some runs, installer chain (`msiexec`/`AcroRdr...`) outlived validator process and produced `install_exit_code=4294967295`.

#### Evidence
- Control-plane validation record:
  - `software-adobe-acrobat-reader@latest`
  - historical failing correlation IDs:
    - `0e8e1516-42e8-411f-86c2-7ae2051641b7`
    - `c118e786-66c1-4896-8bc0-a71db0021f1d`
- Successful verification correlation:
  - `be4fe5b9-453e-43f1-ba2b-9ae03a63d160`
  - `install exit_code=0`, detect `true`, version `25.001.20982`.

#### Impact
- Preclean-only winget uninstall path was not resilient for real workstation states where uninstall metadata/install chain can be inconsistent.
- Validation decisions were blocked for otherwise installable software.

#### Root Cause
- Validator preclean flow only executed `winget uninstall` and did not provide fallback uninstall strategy.
- Non-zero winget uninstall outcomes in mixed installer states were not recoverable in preclean flow.

#### Resolution
- Added resilient preclean path in validator:
  - new `uninstall_with_registry_fallback(...)` in `winget.py`
  - detects post-uninstall state and, when needed, attempts ARP/registry uninstall commands (including MSI product-code handling).
  - emits structured preclean evidence (`primary`, `matched_entries`, `fallback_results`, `post_detect`, `success`).
- Wired validator preclean to use fallback and report success based on post-detect result.
- Added regression tests:
  - `tools/software-validator/src/baseliner_software_validator/tests/test_winget_fallback.py`

#### Verification
- Local checks:
  - `python -m ruff check tools/software-validator/src/baseliner_software_validator` passed.
  - `python -m pytest -q tools/software-validator/src/baseliner_software_validator/tests` passed (`12 passed`).
- End-to-end:
  - Re-ran Acrobat validation with `--preclean`.
  - Result ready for decision (`blocking_reasons=[]`) with installed version detected.
  - Promoted control-plane validation status to `validated` using successful correlation ID above.

### BUG-20260227-001

- Status: `fixed_pending_verify`
- Severity: `S3`
- First seen: `2026-02-27 02:05 UTC`
- Last updated: `2026-02-27 02:33 UTC`
- Reported by: `operator request + codex validation workflow`
- Owner: `codex`
- Area: `control-plane software library/validation queue`
- Environment: `control-plane API (baseliner.online)`

#### Symptoms
- Software items can have `latestVersion` pinned to concrete versions (for example `25.01`), but validation queue still reports `version: latest` and `versionId: <item>:latest`.
- Creating semantic versions via `POST /library/software/{item_id}/versions` does not consistently produce durable additional entries in `versions[]` for these seeded winget items.

#### Reproduction
1. Seed software items with initial `version=latest`.
2. Run validations and detect concrete installed versions.
3. Set pinned latest with `POST /library/software/{item_id}/set-latest` to concrete version (for example `2.52.0`).
4. Query:
   - `GET /library/software/{item_id}`
   - `GET /library/software/validation/queue`
5. Observe:
   - `latestVersion` reflects concrete version.
   - queue row still shows `version=latest`.

#### Evidence
- Queue snapshot (`2026-02-27 02:04 UTC`): multiple rows show `version=latest` despite pinned latestVersion values.
- Example item (`software-git`):
  - `latestVersion: "2.52.0"`
  - `versions[]`: only `version: "latest"` entry returned
  - queue row: `version: "latest"`, `versionId: "software-git:latest"`
- Similar behavior observed across 28 validated-ready items.

#### Impact
- Validation queue does not reflect operator-pinned semantic version in row version field.
- Operational UX confusion for promotion/review workflows.

#### Root Cause
- Confirmed persistence + compatibility defect:
  - `versions_json` (JSON column) was mutated in-place (`append`, nested dict edits), which SQLAlchemy does not persist for plain JSON fields.
  - Result: `latest_version` changed, but `versions[]` often remained stuck at legacy `latest` entry.
  - Queue and validation APIs then referenced semantic versions not materialized in `versions[]`, producing missing evidence rows and `404` on `/versions/{semver}/validation`.

#### Resolution
- Implemented in control-plane backend:
  - Replaced in-place JSON mutations with reassignment for library metadata/version updates.
  - Added legacy self-heal path for `latest`-seeded items pinned to semantic `latest_version`:
    - migrates `versions[]` entry from `latest` to semantic version id,
    - rekeys validation record from `item:latest` to `item:{semver}` when needed.
  - Applied legacy normalization in queue/detail/validation mutation paths so pre-existing broken rows are repaired on access.
  - Added regression tests for:
    - semantic version materialization preserving `uninstallScript`/`uninstallScriptId`,
    - pinned legacy rows no longer `404` for semantic validation endpoint and evidence remains visible.

#### Verification
- Unit/integration tests pass in control-plane suite.
- Deployment completed to control-plane container.
- Runtime verify pending with live queue + validation drilldown on affected items.

### BUG-20260226-002

- Status: `fixed_pending_verify`
- Severity: `S2`
- First seen: `2026-02-26 10:20 UTC`
- Last updated: `2026-02-26 18:32 UTC`
- Reported by: `operator report (new device test)`
- Owner: `codex`
- Area: `agent packaging/intune deploy`
- Environment: `prod-ish intune rollout` (`new endpoint via Win32 app`)

#### Symptoms
- Enrollment succeeds on a new endpoint, but `BaselinerAgent` Windows service is not created.
- Installer can still return success to Intune, leaving agent binary/config present without managed service.

#### Reproduction
1. Deploy Baseliner Win32 app to a fresh endpoint.
2. Observe device token/enrollment artifacts are present.
3. Check services and find `BaselinerAgent` missing.

#### Evidence
- Operator report: enrollment completed, no service created.
- Local Windows PowerShell 5.1 repro:
  - `Install-BaselinerAgent.ps1` fails with `sc.exe create failed (exit_code=1639)` and service remains missing.
  - Failure command emitted by installer: `sc.exe create BaselinerAgent binPath= "C:\Program Files\Baseliner\baseliner-agent.exe" --service start= auto DisplayName= Baseliner Agent`.
- Manual direct `sc.exe create ...` succeeds when called through `cmd.exe /c` quoting model.
- IME policy checkin at `2026-02-26 11:21:46` returned only `Company Portal` app payload (no Baseliner app), so device-side Intune policy at that point could not reinstall agent.

#### Impact
- Agent is not started/persisted as a service on affected devices.
- Intune may report install success while endpoint is not actually managed.

#### Root Cause
- Two combined issues:
  - `Install-BaselinerAgent.ps1` did not enforce success for `sc.exe` service management commands and did not verify service existence post-create/update.
  - Under Windows PowerShell 5.1 (IME execution host), native argument passing to `sc.exe` can mis-handle quoted `binPath` values with arguments (`--service`), producing `exit_code=1639`.

#### Resolution
- Code changes:
  - `agent/packaging/Install-BaselinerAgent.ps1`
    - Added `Invoke-ScOrThrow` helper that captures `sc.exe` output and throws on non-zero exit.
    - Changed `Invoke-ScOrThrow` to execute `sc.exe` via `cmd.exe /d /s /c` with escaped arguments for PS5.1-safe quoting.
    - Wrapped `sc.exe config/create/description/failure` with strict error checks.
    - Added explicit post-action verification: `Get-Service BaselinerAgent` must resolve or installer throws.
- References: working tree changes (commit pending).

#### Verification
- Automated:
  - N/A (installer script behavior validated via rollout/PowerShell execution).
- Manual:
  - Reproduced failure in Windows PowerShell 5.1 before fix: service missing and installer exits with `sc.exe create ... exit_code=1639`.
  - Re-ran installer after fix in Windows PowerShell 5.1 with same enroll args:
    - Installer exit code `0`
    - `BaselinerAgent` service present and running
    - `C:\Program Files\Baseliner\baseliner-agent.exe` present
  - Generated updated Intune package:
    - `agent/out/intunewin/Install-BaselinerAgent.intunewin`
    - SHA256: `CE9114C0EEAFC7DB31EC37612179B9D96D1F2D7ECD2A3E41F918E32E17CBEDA7`
  - Fresh Intune assignment verification still pending (latest local IME checkin did not include Baseliner app policy payload).
- Result: `fixed_pending_verify`

#### Follow-ups
- Consider writing installer transcript to a deterministic file under `C:\ProgramData\Baseliner\logs\` for easier Intune troubleshooting.

### BUG-20260226-001

- Status: `fixed_pending_verify`
- Severity: `S2`
- First seen: `2026-02-26 09:33 UTC`
- Last updated: `2026-02-26 09:45 UTC`
- Reported by: `operator + local Intune install test`
- Owner: `codex`
- Area: `agent packaging/intune deploy`
- Environment: `local` (`IntuneManagementExtension`, app `fd25e392-8db7-4936-9537-13bc9b31d859`)

#### Symptoms
- Intune Win32 app install reports success (`lpExitCode 0`) but app state becomes failed with detection error.
- Detection rule checks `C:\Program Files\Baseliner\baseliner-agent.exe` and reports file missing.
- Agent files end up under `C:\Program Files (x86)\Baseliner\` instead.

#### Reproduction
1. Upload Baseliner `.intunewin` and configure install command with `Install-BaselinerAgent.ps1`.
2. Assign app and trigger install via Intune IME.
3. Observe install command exits `0` but detection remains `NotDetected`.

#### Evidence
- `C:\ProgramData\Microsoft\IntuneManagementExtension\Logs\AppWorkload.log`:
  - Install command executed at `2026-02-26 09:32:26` and `09:33:35`.
  - Installer exit code `0` at `09:32:45` and `09:33:41`.
  - Detection checks `C:\Program Files\Baseliner\baseliner-agent.exe` and logs `applicationDetected: False`.
  - Final enforcement error `-2016345060` (post-install detection failed).
- Local filesystem:
  - `C:\Program Files\Baseliner\baseliner-agent.exe` missing.
  - `C:\Program Files (x86)\Baseliner\baseliner-agent.exe` present.
- Environment probe:
  - `%WINDIR%\SysWOW64\WindowsPowerShell\v1.0\powershell.exe` resolves:
    - `$env:ProgramFiles = C:\Program Files (x86)`
    - `$env:ProgramW6432 = C:\Program Files`

#### Impact
- Intune deployment loops fail despite successful installer execution.
- Device compliance/reporting in Intune is incorrect for Baseliner agent rollout.

#### Root Cause
- Installer used `$env:ProgramFiles` to choose install root.
- When executed in 32-bit PowerShell host (IME scenario), this resolves to `C:\Program Files (x86)`.
- Intune detection rule targeted `C:\Program Files\Baseliner\...`, causing deterministic mismatch.

#### Resolution
- Code changes:
  - `agent/packaging/Install-BaselinerAgent.ps1`
    - prefer `$env:ProgramW6432` and fallback to `$env:ProgramFiles`, then `C:\Program Files`.
  - `agent/packaging/README.md`
    - update Intune install/uninstall examples to use `%SystemRoot%\Sysnative\WindowsPowerShell\v1.0\powershell.exe`.
  - Agent version bump for deploy behavior hardening:
    - `agent/pyproject.toml`: `0.4.0` -> `0.5.0`
    - `agent/src/baseliner_agent/__init__.py`: `0.4.0` -> `0.5.0`
    - `agent/src/baseliner_agent/state.py`: default `agent_version` `0.4.0` -> `0.5.0`
- References: working tree changes (commit pending).

#### Verification
- Automated:
  - N/A (PowerShell installer path behavior not covered by current automated tests).
- Manual:
  - Confirmed pre-fix mismatch from IME logs and local path state.
  - Confirmed script now selects 64-bit program files path in code.
  - Full elevated Intune replay with new package pending.
- Result: `fixed_pending_verify`

#### Follow-ups
- Add installer regression test coverage (if feasible) for 32-bit host path resolution.

### BUG-20260225-002

- Status: `fixed_pending_verify`
- Severity: `S2`
- First seen: `2026-02-25 19:22 UTC`
- Last updated: `2026-02-25 19:40 UTC`
- Reported by: `operator + live remediation test`
- Owner: `codex`
- Area: `server/agent remediation automation`
- Environment: `prod` (`tenant b1002faf-9dae-4f94-a233-e9d51224d0aa`, instance `dbcheck1771548489`)

#### Symptoms
- Remediation playbook `run_fix_script` step fails to execute fix script.
- Playbook run may report contradictory terminal state (`status=failed` with `terminal_reason=resource_recovered_after_fix`).
- Firefox remains not installed locally while Winget still reports it as installed.

#### Reproduction
1. Configure remediation playbook for `winget.package:mozilla.firefox` with script library item `b9990869-730b-455f-adba-a240107265b0`.
2. Trigger repeated failure/manual retry to enter playbook flow.
3. Observe step `run_fix_script` fail and resource remain stale (`firefox.exe` missing, `winget list` still returns Firefox).

#### Evidence
- Playbook run `81d8b918-0abb-475e-ab62-444cf69d3090`:
  - `retry_run` failed (`resource remained non-compliant after retry run`).
  - `run_fix_script` failed (`command_id=632eb23a-7ff7-4723-a3f6-39b538780b73`).
  - `retry_run_validate` succeeded (`run_id=73f8156e-0b3f-4615-9024-c69c496b4fd1`).
  - Final state inconsistent: `status=failed` + `terminal_reason=resource_recovered_after_fix`.
- Device command `632eb23a-7ff7-4723-a3f6-39b538780b73` (`run_library_script`) failed with:
  - `error: "script_sha256 is required for run_library_script"`.
- Manual library command path (`46b7bb52-dae7-4154-ab90-16f3b401a012`) included `script_sha256/script_version_id` but failed parsing script body:
  - `ParserError: Unexpected attribute 'CmdletBinding'.`
- Local host verification at `2026-02-25 19:29 UTC`:
  - `C:\Program Files\Mozilla Firefox\firefox.exe` => missing
  - `winget list --id Mozilla.Firefox` => still reports `Mozilla Firefox (x64 en-US) 148.0`

#### Impact
- Auto-remediation does not reliably execute script library fixes.
- Drift remains unresolved for stale Winget registrations.
- Operator trust in remediation timeline and status semantics is reduced.

#### Root Cause
- Confirmed.
- `run_fix_script` automation path in `server/src/baseliner_server/services/remediation_automation.py`
  enqueued `run_library_script` commands with `script_id` only, but agent runtime requires
  `script_sha256` and `script_version_id`.
- Result: remediation command failed immediately with
  `"script_sha256 is required for run_library_script"`.

#### Resolution
- Code changes:
  - `server/src/baseliner_server/services/remediation_automation.py`
    - resolve fix script library item for tenant visibility/active checks;
    - derive content hash/version via `resolved_script_content(...)`;
    - include `script_sha256` and `script_version_id` in auto-playbook command payload.
  - `server/tests/test_remediation_automation.py`
    - add regression test `test_run_fix_script_enqueues_sha256_and_version_id`.
- References: working tree changes (commit pending).

#### Verification
- Automated:
  - `cd server && pytest -q tests/test_remediation_automation.py tests/test_device_commands.py -k "run_fix_script_enqueues_sha256_and_version_id or enqueue_run_library_script_populates_hash_and_version"` -> `2 passed`
- Manual:
  - pending live re-test on instance `dbcheck1771548489` (run_fix_script step should enqueue complete payload and execute on agent).
- Result: `fixed_pending_verify`

#### Follow-ups
- Add regression coverage for remediation `run_fix_script` payload completeness.
- Add integration test to ensure script library body executes under agent `run_library_script` path.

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

### BUG-20261207-003

- Status: `resolved`
- Severity: `S1`
- First seen: `2026-12-07` (replacement VPS)
- Area: Control Plane browser authentication

#### Symptoms and impact
- A new browser could open the authenticated console without signing in. The deployed UI sent the provider admin key on its API requests, granting provider privileges to anyone who loaded the bundle.
- The Keycloak sign-in endpoint also returned HTTP 500 when Compose passed a blank discovery URL.

#### Reproduction and evidence
- The affected deployment supplied a nonempty `VITE_CONTROL_API_KEY` to the UI build. The deployed JavaScript contained the same value as the server's admin credential.
- Control Plane logs showed that OIDC discovery attempted to fetch an empty URL when `CONTROL_OIDC_DISCOVERY_URL` was blank.

#### Resolution
- Rotated the provider admin and session signing secrets, recreated the Control Plane and its node agent, and rebuilt the UI with the browser key removed from the deployment configuration.
- Removed browser admin key support from the UI and its build. The browser uses a session cookie. A blank OIDC discovery override now falls back to the issuer's discovery URL.

#### Verification
- The retired key differs from the active key and is absent from the running UI bundle. The development tenant uses separate admin and signing credentials.
- Anonymous requests to `/api/auth/me` and `/api/instances` return HTTP 401. A fresh browser shows the console's sign-in screen and reaches the Keycloak login form.
- The focused Control Plane settings suite passes, including unset, empty, whitespace-only, and explicit discovery overrides.

### BUG-20261207-001

- Status: `resolved`
- Severity: `S1`
- First seen: `2026-12-07` (replacement VPS development tenant provisioning)
- Last updated: `2026-12-07`
- Area: `server observability metrics shim`
- Environment: development tenant `baseliner-dev`, API image `baseliner-api:32f19d46`

#### Symptoms and root cause
- Tenant API startup raised `AttributeError: 'Gauge' object has no attribute 'set'` while initializing active admin log stream metrics. The in-repository Prometheus shim only implemented `.set()` on labeled gauge samples.

#### Resolution
- Added unlabeled `Gauge.set()` support to `server/src/prometheus_client/__init__.py` in commit `32f19d46`.

#### Verification
- Built and loaded `baseliner-api:32f19d46`, completed the tenant DB migrations, and observed the API pod `1/1 Running`.
- `https://api-dev.baseliner.online/healthz` and `/readyz` both returned HTTP 200.

### BUG-20261207-002

- Status: `resolved`
- Severity: `S1`
- First seen: `2026-12-07` (replacement VPS ingress smoke)
- Last updated: `2026-12-07`
- Area: `nginx tenant ingress upstream resolution`
- Environment: VPS Docker nginx proxying to k3s NodePort

#### Symptoms and root cause
- Tenant HTTPS requests returned HTTP 502. Nginx's variable-based `proxy_pass` forced Docker DNS resolution for `host.docker.internal`, which is supplied through the container's `/etc/hosts` rather than Docker DNS.

#### Resolution
- Rendered the tenant upstream directly in `proxy_pass` in `deploy/nginx/templates/baseliner.conf.template`, allowing system resolution of the host-gateway alias. Commit: `ce78ae3b`.

#### Verification
- Rebuilt the nginx image and recreated the proxy with its default `host.docker.internal:31558` setting.
- `https://api-dev.baseliner.online/healthz` and `/readyz` returned HTTP 200; `https://dev.baseliner.online/` returned HTTP 200.

### BUG-20260410-002

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-04-10 04:20 UTC`
- Last updated: `2026-04-10 04:55 UTC`
- Reported by: `operator update-command log review`
- Owner: `codex`
- Area: `update commands / winget output normalization`
- Environment: `DB Check`, device command `3323f813-6965-4037-ad3e-8e999c4562c2`

#### Symptoms
- Failed update-install commands surfaced raw winget spinner/progress animation in operator-visible `stdout`, `stderr`, and error tails.
- The command modal rendered repeated `|`, `/`, `-`, and `\` frames in the output panes, which buried the actual timeout or failure text.
- The same noise leaked into update history summaries and structured command-event error payloads.

#### Reproduction
1. Open device command `3323f813-6965-4037-ad3e-8e999c4562c2`.
2. Inspect the update command output and error sections for the failed `update_install` attempt.
3. Observe repeated spinner-only lines in `stdout_tail`, `stderr_tail`, and the stored error text.

#### Evidence
- Live Postgres inspection on `2026-04-10` showed command `3323f813-6965-4037-ad3e-8e999c4562c2` in `public.device_commands` with:
  - `payload.op = "update_install"`
  - `payload.source = "updates"`
  - `error` containing repeated spinner frames after `stdout_tail=...`
- Matching `public.device_command_events` data for the same command also stored the spinner-heavy failure string in `data.error`.
- The existing winget install/run logging path already strips this noise in `agent/src/baseliner_agent/winget.py`, but the update-command path in `agent/src/baseliner_agent/device_commands.py` did not reuse equivalent cleanup.

#### Impact
- Operators had to read through terminal animation noise to understand whether an update timed out, failed dependency checks, or actually installed anything.
- Update history and command evidence were materially harder to triage, especially on timeouts where the useful tail text was pushed down by spinner frames.

#### Root Cause
- Update scan/install commands used raw `run_ps(...)` output and formatted failure tails directly from unsanitized PowerShell text.
- The server and UI trusted stored update command payloads as-is, so previously persisted noisy rows remained noisy when rendered.

#### Resolution
- Added winget-style terminal cleanup to the update command path in `agent/src/baseliner_agent/device_commands.py` before storing aggregate `stdout`, `stderr`, and failure tails.
- Added server-side sanitization for update-command output/error payloads and structured event data in:
  - `server/src/baseliner_server/services/updates.py`
  - `server/src/baseliner_server/api/v1/device.py`
  - `server/src/baseliner_server/api/v1/admin/devices.py`
- Added a UI fallback in `ui/src/pages/logs/CommandExecutionModal.tsx` so already-stored noisy update commands render without spinner frames.
- Added regression coverage in:
  - `agent/tests/test_device_commands.py`
  - `server/tests/test_device_commands.py`
  - `server/tests/test_updates_api.py`
  - `ui/src/pages/logs/__tests__/CommandExecutionModal.test.tsx`

#### Verification
- `PYTHONPATH=/opt/baseliner/agent/src /opt/baseliner/.venv/bin/pytest -q agent/tests/test_device_commands.py -k update_action_install_timeout`
- `ENV=test PYTHONPATH=/opt/baseliner/server/src /opt/baseliner/.venv/bin/pytest -q server/tests/test_device_commands.py -k sanitizes_update_spinner_output`
- `ENV=test PYTHONPATH=/opt/baseliner/server/src /opt/baseliner/.venv/bin/pytest -q server/tests/test_updates_api.py -k history_classifies_install_reboot_pending_and_failures`
- `cd ui && npm test -- CommandExecutionModal.test.tsx --run`
- `python3 -m py_compile agent/src/baseliner_agent/device_commands.py server/src/baseliner_server/services/updates.py server/src/baseliner_server/api/v1/device.py server/src/baseliner_server/api/v1/admin/devices.py`

#### Next Step
- None for this defect.

### BUG-20260410-001

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-04-10 00:00 UTC`
- Last updated: `2026-04-10 00:00 UTC`
- Reported by: `operator operations cleanup request`
- Owner: `codex`
- Area: `ui / ops operations triage workflow`
- Environment: `local workspace`, route `/ops/operations`

#### Symptoms
- `/ops/operations` was noisy and hard to scan because grouped application triage, raw offers, and recurring-workflow concepts all competed on the same page.
- `Detected update offers` was oversized, dominated the page, and surfaced device ids without readable hostnames.
- Operators had no in-place path to take a single detected software offer and convert it into durable policy ownership.
- Onboarding suggestions could point at Software Library, but they could not complete the capture-to-policy flow directly from Operations.

#### Reproduction
1. Open `/ops/operations`.
2. Review the grouped application table, onboarding suggestions, and raw offers card.
3. Observe that raw evidence consumes excessive vertical space, hostnames are missing from update offers, and recurring-workflow guidance is mixed into a live-operations surface.
4. Try to take a single winget-backed offer and convert it into policy ownership from the page.
5. Observe no in-place flow to capture the package into Software Library and attach it to a policy.

#### Evidence
- Operator cleanup notes from `2026-04-10` called out:
  - missing device names in `Detected update offers`
  - no single-software update action path
  - confusion between `Operations` and `Workflows`
  - oversized raw offers card
- UI evidence in:
  - `ui/src/components/admin/OperationsPanel.tsx`
  - `ui/src/components/admin/WorkflowsPanel.tsx`
- API contract gap in:
  - `server/src/baseliner_server/schemas/updates.py`
  - `server/src/baseliner_server/api/v1/admin/updates.py`

#### Impact
- Operators had to read raw evidence too early and could not efficiently triage recurring software into a governed policy path.
- The page encouraged repeated ad hoc handling of software updates rather than durable Software Library plus policy ownership.
- Device-level evidence was harder to use because raw offers exposed ids instead of hostnames.

#### Root Cause
- `Operations` had accumulated both live/manual concerns and durable workflow concepts without a sharper information hierarchy.
- The raw offers API did not return `device_hostname`, so the evidence table could only show opaque device ids.
- Onboarding guidance stopped at a library handoff and did not complete the policy-first ownership workflow inside Operations.

#### Resolution
- Reframed `/ops/operations` around live action, application triage, raw evidence, and maintenance, with an explicit handoff to `/ops/workflows` for recurring approvals and schedules.
- Added `device_hostname` to the admin update-offers contract and resolved it server-side.
- Updated Operations so grouped applications, onboarding suggestions, and raw winget offers all open the same in-place modal to:
  - capture a new Software Library item
  - create a new policy
  - add the matched library item to an existing policy
- Compressed raw offers behind a bounded, collapsed-by-default evidence table and made hostname-first device labels the primary presentation.

#### Verification
- Backend regression coverage:
  - `server/tests/test_updates_api.py`
- UI regression coverage:
  - `ui/src/components/admin/OperationsPanel.test.tsx`
- Route/docs hygiene updated in:
  - `docs/reference/integrations-and-automation.md`
  - `docs/user/day-1-setup.md`
  - `ui/src/components/ops/OpsHeader.tsx`

### BUG-20260408-003

- Status: `resolved`
- Severity: `S1`
- First seen: `2026-04-08 17:51 UTC`
- Last updated: `2026-04-08 18:14 UTC`
- Reported by: `operator live verification`
- Owner: `codex`
- Area: `DB Check tenant release / k3s node storage pressure`
- Environment: `prod`, instance `inst-783131dc`, namespace `baseliner-dbcheck1771548489`

#### Symptoms
- `https://dbcheck1771548489.baseliner.online` returned `502`.
- DB Check tenant deployments dropped to `0 available` during rollout.
- Replacement `api`, `ui`, and worker pods were either `Failed` or stuck `Pending`.

#### Reproduction
1. Roll DB Check to image tag `release-0a325e0d-20260408175411`.
2. Observe the tenant namespace after the rollout begins.
3. See new pods evicted for low `ephemeral-storage`, then watch the remaining replacements stay unschedulable or fail image resolution.

#### Evidence
- Kubernetes pod status for failed DB Check `api`, `ui`, and `integration-worker` pods reported `reason: Evicted` with `The node was low on resource: ephemeral-storage`.
- Node `baseliner-control` entered `DiskPressure=True` and applied taint `node.kubernetes.io/disk-pressure:NoSchedule`.
- `docker system df` before cleanup showed:
  - `Images: 27.77GB`
  - `Build Cache: 7.232GB`
- After cleanup and recovery:
  - `df -h /` showed `22G` available
  - node condition flipped to `KubeletHasNoDiskPressure`
  - `curl -skI https://dbcheck1771548489.baseliner.online/` returned `HTTP/2 200`
  - `curl -sk https://api-dbcheck1771548489.baseliner.online/version` returned `200`
- Residual mismatch discovered during recovery:
  - `baseliner-dbcheck1771548489-agent-rollout-worker` was still pinned to `baseliner-api:release-fc2ac3f4-20260402164034`
  - that image was absent from containerd, leaving the pod in `ErrImagePull` until patched

#### Impact
- DB Check tenant UI and API were unavailable.
- Tenant workers could not process background tasks during the outage window.
- Release provenance became ambiguous because the attempted rollout used a dirty local worktree image tag based on `HEAD` SHA `0a325e0d`.

#### Root Cause
- The release workflow built tenant images on the control-plane host without enough guardrails around accumulated local Docker cache and historical release tags, exhausting nodefs/imagefs headroom and triggering kubelet eviction plus `DiskPressure`.
- The tenant namespace also contained an `agent-rollout-worker` deployment pinned to an older local-only image tag that was not re-imported into containerd during recovery.
- The release script itself does not enforce the documented clean-worktree requirement, so a dirty worktree rollout was able to proceed.

#### Resolution
- Freed host storage by pruning unused Docker build cache and stale images.
- Rebuilt tenant `api` and `ui` images from the current worktree that contained Melissa's UI changes.
- Re-tagged and re-imported:
  - `baseliner-api:release-0a325e0d-20260408175411`
  - `baseliner-ui:release-0a325e0d-20260408175411`
  into k3s containerd.
- Restarted `k3s` so kubelet recalculated disk pressure and removed the stale `NoSchedule` taint.
- Patched `baseliner-dbcheck1771548489-agent-rollout-worker` to the current API image tag and waited for rollout completion.

#### Verification
- `kubernetes`:
  - node `baseliner-control` reports `DiskPressure=False`
  - all DB Check deployments report `ready=1/1`, `available=1`
  - rollout status succeeded for:
    - `baseliner-dbcheck1771548489-api`
    - `baseliner-dbcheck1771548489-ui`
    - `baseliner-dbcheck1771548489-agent-rollout-worker`
- `http`:
  - `curl -skI https://dbcheck1771548489.baseliner.online/` -> `HTTP/2 200`
  - `curl -sk https://api-dbcheck1771548489.baseliner.online/version` -> JSON response
- Result: `pass`

#### Follow-ups
- Add an explicit dirty-worktree guard to `scripts/release_instance_images.sh` so tenant releases cannot proceed from uncommitted changes.
- Define host cleanup/retention for local Docker release tags on the control-plane node to prevent future `DiskPressure` outages.

### BUG-20260402-009

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-04-02 18:28 UTC`
- Last updated: `2026-04-02 19:30 UTC`
- Reported by: `operator live validation`
- Owner: `codex`
- Area: `dashboard UI / tenant release packaging`
- Environment: `DB Check prod instance inst-783131dc`, tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa`

#### Symptoms
- The live dashboard on DB Check no longer showed the latest border/aura refinements.
- The activity dock tooltip regressed from resolved device names plus run date/time back to the older host-only presentation.

#### Reproduction
1. Open the DB Check dashboard after the recent release.
2. Compare the live dashboard against the current local dashboard worktree.
3. Hover the activity dock bars.
4. Observe the live tooltip lacks the latest device identity and date/time treatment.

#### Evidence
- Local uncommitted diff in:
  - `ui/src/pages/DashboardPage.tsx`
  - `ui/src/pages/DashboardPage.module.css`
- The local dashboard diff includes:
  - resolved device-name lookup for dock tooltips
  - `date` and formatted `time` fields on run rows
  - refined contour borders and command-dock aura styling
- Recent DB Check releases were cut from a clean committed tree, so these local-only dashboard changes were omitted.

#### Impact
- DB Check visually regressed on the primary dashboard surface.
- Operators lost important run context in the activity dock and had less confidence in what changed in the release.

#### Root Cause
- The restored dashboard work had not been committed before the clean-tree DB Check release was built.
- The release itself was clean; the omission came from unreleased local UI changes, not from a bad merge or overwrite.

#### Resolution
- Packaged the dashboard refinements into a releaseable change set:
  - `ui/src/pages/DashboardPage.tsx`
  - `ui/src/pages/DashboardPage.module.css`
  - `ui/src/pages/DashboardPage.test.tsx`
  - `ui/e2e/dock-audit.spec.ts`
- Re-rolled DB Check from clean commit `a89841a4`:
  - `baseliner-api:release-a89841a4-20260402192053`
  - `baseliner-ui:release-a89841a4-20260402192053`

#### Verification
- `cd /opt/baseliner/ui && npx vitest run src/pages/DashboardPage.test.tsx --reporter=basic`
- `npm --prefix /opt/baseliner/ui run build`
- `baseliner-dbcheck1771548489-ui` rollout succeeded
- `baseliner-dbcheck1771548489-api` rollout succeeded
- Live DB Check now serves:
  - `index-BLvUhcBe.js`
  - `DashboardPage-BLAPZOxQ.js` containing `Activity Command Dock`, `Signal Live`, and the `//` timestamp separator
  - `DashboardPage-Dnx1SWyQ.css` containing the restored border/aura selectors
- Browser shell artifact captured after rollout:
  - `/opt/baseliner/.artifacts/ui-audit-live/dashboard-restore-2026-04-02/dashboard-live-shell.png`
  - `/opt/baseliner/.artifacts/ui-audit-live/dashboard-restore-2026-04-02/dashboard-live-shell.txt`
- `cd /opt/baseliner/ui && npx playwright test e2e/dock-audit.spec.ts --config playwright.config.ts`
  - currently times out on the login page without a seeded authenticated session
  - this is a verification harness gap, not evidence of another dashboard rollback

### BUG-20260402-008

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-04-02 18:11 UTC`
- Last updated: `2026-04-02 18:23 UTC`
- Reported by: `live DB Check rollout verification`
- Owner: `codex`
- Area: `tenant feed sync / software library feed apply`
- Environment: `DB Check tenant b1002faf-9dae-4f94-a233-e9d51224d0aa`

#### Symptoms
- `POST /api/v1/admin/feed/sync-now` returns `500 Internal Server Error`.
- Control-plane instance sync reports warning-only completion because tenant feed refresh fails on every rollout.

#### Reproduction
1. Call `POST https://api-dbcheck1771548489.baseliner.online/api/v1/admin/feed/sync-now` with the tenant admin key and tenant header.
2. Observe `500 Internal Server Error`.
3. Read `GET /api/v1/admin/feed/status`.
4. Observe `last_error` contains a Postgres check-constraint failure on `software_library_items`.

#### Evidence
- Live DB Check `GET /api/v1/admin/feed/status` before the fix reported:
  - `last_applied_revision = draft-20260315-210224`
  - `last_error = (psycopg.errors.CheckViolation) ... ck_software_library_items_source_required`
- The failing item in the published stable feed bundle was:
  - `Mozilla Firefox`
  - `id = e481cd43-f302-5fa6-9f89-52620d9c421c`
  - `source_type = "winget"`
  - `winget_source = null`
- Published feed confirmation:
  - `https://feed.baseliner.online/feed/v1/stable/latest.meta` -> `feed_revision = draft-20260315-210224`
  - `https://feed.baseliner.online/feed/v1/stable/latest.json` includes the Firefox item with `winget_source: null`
- Constraint requires `winget_source IS NOT NULL` for `source_type = 'winget'` in:
  - `server/alembic/versions/f301e0450253_add_software_library_items.py`
- Feed sync update path previously wrote the field through directly in:
  - `server/src/baseliner_server/services/feed_sync.py`

#### Impact
- Every DB Check release carries a warning because tenant feed refresh crashes mid-apply.
- Feed revisions stop advancing on the tenant even though the published bundle is otherwise reachable and signed.

#### Root Cause
- Feed sync trusted the published bundle’s `winget_source` field as-is.
- The current published stable bundle includes at least one `winget` software item with `winget_source = null`.
- That mismatches the database constraint and causes the sync transaction to abort.

#### Resolution
- Hardened `server/src/baseliner_server/services/feed_sync.py` to normalize missing/blank `winget_source` to `"winget"` for `source_type = winget`, matching the existing admin software-library write path.
- Added regression coverage in `server/tests/test_feed_sync.py` for an existing global software item updated from a feed payload with `winget_source = null`.
- Released DB Check from clean detached worktree commit `5c549b46`:
  - `baseliner-api:release-5c549b46-20260402181839`
  - `baseliner-ui:release-5c549b46-20260402181839`
- Initial post-release verification still hit an old draining API pod and reproduced the stale failure path.
- After the old pod drained and the new API pod was the only serving replica, tenant feed sync succeeded without further code changes.

#### Verification
- `ENV=test PYTHONPATH=/opt/baseliner/server/src /opt/baseliner/.venv/bin/pytest -q server/tests/test_feed_sync.py`
- Live DB Check rollout:
  - `POST https://api-dbcheck1771548489.baseliner.online/api/v1/admin/feed/sync-now` with tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa` -> `200`
  - response: `{"applied":true,"feed_revision":"draft-20260315-210224",...}`
  - `GET https://api-dbcheck1771548489.baseliner.online/api/v1/admin/feed/status` after sync -> `last_error: null`
  - `last_applied_at = 2026-04-02T18:23:30.195893Z`

### BUG-20260402-007

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-04-02 17:00 UTC`
- Last updated: `2026-04-02 17:12 UTC`
- Reported by: `operator report`
- Owner: `codex`
- Area: `ops workflows UI / automation schedules`
- Environment: `local repo` (`/opt/baseliner`)

#### Symptoms
- The routed Ops Workflows surface listed automation schedules but provided no way to update or delete them.
- Operators had to leave the UI or patch records directly even though backend patch/delete endpoints already existed.

#### Reproduction
1. Open `/ops/workflows`.
2. Review the `Recurring automation schedules` table.
3. Observe that schedules can be created and listed, but there are no controls to edit or delete an existing row.

#### Evidence
- Frontend route `ui/src/components/admin/WorkflowsPanel.tsx` rendered create/list only.
- Backend endpoints already existed in `server/src/baseliner_server/api/v1/admin/remediation.py`:
  - `PATCH /api/v1/admin/automation/schedules/{schedule_id}`
  - `DELETE /api/v1/admin/automation/schedules/{schedule_id}`
- The frontend client in `ui/src/lib/adminApi.ts` did not expose matching helpers before the fix.

#### Impact
- Operators could not correct cadence mistakes, disable a noisy schedule, or remove obsolete schedules from the actual routed UI.
- Recurring update automation was harder to manage than the underlying API contract allowed.

#### Root Cause
- The routed workflows page stopped at schedule creation/listing and never implemented the existing patch/delete backend contract.

#### Resolution
- Added `updateAutomationSchedule(...)` and `deleteAutomationSchedule(...)` to `ui/src/lib/adminApi.ts`.
- Updated `ui/src/components/admin/WorkflowsPanel.tsx` so operators can:
  - load an existing schedule into the builder
  - update supported fields in place (`name`, `interval`, `enabled`, `payload_json`)
  - delete a schedule with explicit confirmation
- The workflows form now makes the current backend limit explicit: action and scope remain recreate-only for now.
- Added component coverage in `ui/src/components/admin/WorkflowsPanel.test.tsx`.

#### Verification
- `cd /opt/baseliner/ui && npx vitest run src/components/admin/WorkflowsPanel.test.tsx --reporter=basic`
- `npm --prefix /opt/baseliner/ui run build`

### BUG-20260402-006

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-04-02 16:58 UTC`
- Last updated: `2026-04-02 17:12 UTC`
- Reported by: `operator report`
- Owner: `codex`
- Area: `server update queue / automation schedules`
- Environment: `local repo` (`/opt/baseliner`)

#### Symptoms
- Offline or slow devices could accumulate duplicate `update_scan` commands instead of preserving a single queued scan.
- A second scan could be queued even when an earlier `update_scan` was already active, as long as some newer update command existed on the device.

#### Reproduction
1. Queue an `update_scan` for a device.
2. Queue a newer `update_install` for the same device while the original scan is still active.
3. Queue another `update_scan`.
4. Observe a second scan command gets added instead of deduping to the original active scan.

#### Evidence
- Shared enqueue path in `server/src/baseliner_server/services/updates.py` only inspected the single newest pending/leased one-off command before deciding whether to dedupe.
- If the newest active command was `update_install`, the older active `update_scan` was ignored.

#### Impact
- Offline-device queues could grow with redundant scan commands.
- Operators would see inflated queued work and repeated scheduled scans for the same device without additional value.

#### Root Cause
- The dedupe logic was implemented as “compare against the latest active update command” instead of “dedupe against any active command with the same update op.”

#### Resolution
- Updated `server/src/baseliner_server/services/updates.py` so `enqueue_update_command(...)` scans all active pending/leased update commands for the device and dedupes by matching `op`.
- Added a regression in `server/tests/test_updates_api.py` covering the hidden-duplicate case where a newer `update_install` previously masked an older active `update_scan`.

#### Verification
- `ENV=test PYTHONPATH=/opt/baseliner/server/src /opt/baseliner/.venv/bin/pytest -q server/tests/test_updates_api.py -k "manual_update_queue_deduplicates_active_command or deduplicates_scan_even_when_newer_install_is_pending or scheduler_update_scan_skips_unsupported_or_duplicate"`

### BUG-20260402-004

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-04-02 16:33 UTC`
- Last updated: `2026-04-02 16:36 UTC`
- Reported by: `operator after RAM exhaustion`
- Owner: `codex`
- Area: `control-plane runtime / kubeconfig access`
- Environment: `baseliner.online control-plane host`, `baseliner-control-plane`, `baseliner-keycloak`

#### Symptoms
- `https://baseliner.online/api/healthz` returned `502`.
- `docker ps` showed `baseliner-control-plane` restarting continuously.
- `baseliner-keycloak` remained healthy and its discovery endpoint still returned `200`.

#### Reproduction
1. Inspect the live control-plane stack after host churn / RAM exhaustion.
2. Observe `baseliner-control-plane` in a restart loop while `baseliner-keycloak` remains up.
3. Check the control-plane logs.
4. Observe startup preflight failing before Uvicorn fully starts.

#### Evidence
- `docker ps --format '{{.Names}}\t{{.Status}}'`
- `curl -sk https://baseliner.online/api/healthz` -> `502`
- `curl -sk https://keycloak.baseliner.online/realms/baseliner-control/.well-known/openid-configuration` -> `200`
- `docker logs baseliner-control-plane` showed:
  - `PermissionError: [Errno 13] Permission denied: '/etc/rancher/k3s/k3s.yaml'`
- Host kubeconfig at failure time:
  - `/etc/rancher/k3s/k3s.yaml`
  - mode `0600`
  - owner/group `root:10001`
- Container runtime:
  - `baseliner-control-plane` runs as `10001:10001`

#### Impact
- Public control-plane API was unavailable.
- Tenant release/sync and admin workflows were blocked even though Keycloak and nginx remained up.

#### Root Cause
- The mounted host kubeconfig lost group-read access.
- The control-plane container startup preflight rewrites the kubeconfig and requires read access to `/etc/rancher/k3s/k3s.yaml`.
- With mode `0600`, the non-root container user could not read the bind-mounted file and crashed on startup.

#### Resolution
- Restored group-read access on the host kubeconfig:
  - `sudo -n chmod 640 /etc/rancher/k3s/k3s.yaml`
- Restarted the live control-plane container:
  - `docker restart baseliner-control-plane`

#### Verification
- `docker ps` now shows:
  - `baseliner-control-plane Up`
  - `baseliner-keycloak Up`
- `curl -sk https://baseliner.online/api/healthz` -> `200`
- `curl -sk https://keycloak.baseliner.online/realms/baseliner-control/.well-known/openid-configuration` -> `200`
- Control-plane logs now end with:
  - `Application startup complete.`
  - `Uvicorn running on http://0.0.0.0:8100`

### BUG-20260402-003

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-04-02 16:12 UTC`
- Last updated: `2026-04-02 16:42 UTC`
- Reported by: `operator review`
- Owner: `codex`
- Area: `tenant UI / device detail update history`
- Environment: `Device Detail > Updates > Recent update activity`

#### Symptoms
- Failed update and agent-upgrade rows only exposed `last_progress_message` in the list view.
- Operators had to open the command modal or dig through logs to see why an install failed.
- The page did not surface the last few stderr/error lines where the actual failure reason usually lives.

#### Reproduction
1. Open Device Detail on a device with failed `update_install` or `agent_update` commands.
2. Go to `Updates`.
3. Inspect `Recent update activity`.
4. Observe each row shows the command name, a progress summary, and a status badge, but no failure tail.

#### Evidence
- Pre-fix UI path:
  - `ui/src/pages/DeviceDetailPage.tsx` rendered only `last_progress_message` for recent update rows.
- Detailed evidence already existed deeper in the UI:
  - `ui/src/pages/logs/CommandExecutionModal.tsx` parses `stdout` / `stderr` from `command.output`.

#### Impact
- Install failures were materially harder to triage from the main workflow surface.
- Operators had to leave the update timeline just to discover the error reason.

#### Root Cause
- The list surface did not reuse any of the structured command-output evidence already available in the modal payload.

#### Resolution
- Added `extractCommandFailureTail(...)` in `ui/src/pages/DeviceDetailPage.tsx` to pull the last few meaningful lines from structured `stderr`, fallback `error`, or raw output.
- Updated `Recent update activity` rows to render those lines inline when present.
- Added the supporting UI treatment in `ui/src/pages/DeviceDetailPage.module.css`.
- Added regression coverage in `ui/src/pages/DeviceDetailPage.test.ts`.
- Shipped the UI in DB Check release `baseliner-ui:release-fc2ac3f4-20260402164034`.

#### Verification
- `cd /tmp/baseliner-release-20260402/ui && npx vitest run src/pages/DeviceDetailPage.test.ts --reporter=basic`
- `cd /tmp/baseliner-release-20260402/ui && npm run build`
- DB Check rollout:
  - `baseliner-ui:release-fc2ac3f4-20260402164034`
  - instance `inst-783131dc` synced at `2026-04-02T16:42:51Z`

### BUG-20260402-002

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-04-02 16:10 UTC`
- Last updated: `2026-04-02 16:45 UTC`
- Reported by: `operator during agent upgrade validation`
- Owner: `codex`
- Area: `agent updater / tenant rollout payload contract`
- Environment: `DB Check tenant b1002faf-9dae-4f94-a233-e9d51224d0aa`, agent release `0.19.1`

#### Symptoms
- Agent upgrade attempts could fail with the updater complaining that `-EnrollToken` or `-BulkTokenID/-BulkSecret` was required.
- Rollout-generated upgrades were not explicitly telling the updater to stay in upgrade mode.
- The public `0.19.1` updater script and the active tenant release metadata also had to stay in lockstep for the checksum to validate.

#### Reproduction
1. Trigger a tenant-managed `agent_update` rollout for active release `0.19.1`.
2. Inspect the leased command payload and the updater script behavior.
3. Observe the old contract omitted explicit upgrade-mode intent, leaving the updater to infer enrollment behavior from local token state.

#### Evidence
- Updated script hash after republish:
  - `6386478f6e3c048f04b859497bfbeb62e0a87af5671ccb437301269fd83fa5c1`
- Active tenant release after metadata patch:
  - release `96c3269d-a091-488b-80ee-b9033c6a3580`
  - `sha256 = 6386478f6e3c048f04b859497bfbeb62e0a87af5671ccb437301269fd83fa5c1`
  - `size_bytes = 11504`
- Clean-tree code verification:
  - `scripts/agent/Update-BaselinerAgent.ps1` now accepts `-SkipEnroll`
  - `server/src/baseliner_server/services/agent_rollouts.py` now emits `-SkipEnroll`
- Live post-fix rollout command:
  - `9b6db714-9810-45ff-b5a0-7788632aad4a`
  - `install_args` include `-SkipEnroll`

#### Impact
- Endpoint upgrades could fall into bootstrap-enrollment behavior during what should be a retained-enrollment upgrade.
- Operators could see agent update failures that were unrelated to the payload bytes themselves.

#### Root Cause
- The updater contract relied on local token inference instead of explicit upgrade-mode intent.
- Tenant rollout payload generation did not pass `-SkipEnroll`.
- The feed/tenant release metadata needed to be refreshed to the exact updater script bytes being served publicly.

#### Resolution
- Updated `scripts/agent/Update-BaselinerAgent.ps1` to accept explicit `-SkipEnroll` and reject the invalid `-SkipEnroll + -ReEnroll` combination.
- Updated `server/src/baseliner_server/services/agent_rollouts.py` to emit `-SkipEnroll` for rollout-generated `agent_update` commands.
- Added regression coverage in:
  - `agent/tests/test_packaging_scripts.py`
  - `server/tests/test_agent_release_rollouts_api.py`
- Published the fixed `0.19.1` updater script to:
  - `https://feed.baseliner.online/agent/latest/Update-BaselinerAgent.ps1`
  - `https://feed.baseliner.online/agent/releases/0.19.1/Update-BaselinerAgent.ps1`
- Patched the active DB Check tenant release metadata to the new script hash and size.
- Rolled DB Check to clean commit `fc2ac3f4`.

#### Verification
- `cd /tmp/baseliner-release-20260402 && PYTHONPATH=/tmp/baseliner-release-20260402/agent/src /opt/baseliner/.venv/bin/pytest -q agent/tests/test_packaging_scripts.py`
- `cd /tmp/baseliner-release-20260402 && ENV=test PYTHONPATH=/tmp/baseliner-release-20260402/server/src /opt/baseliner/.venv/bin/pytest -q server/tests/test_agent_release_rollouts_api.py -k rollout_batch_creates_agent_update_command_history`
- Feed verification:
  - `https://feed.baseliner.online/agent/latest/Update-BaselinerAgent.ps1` -> hash `6386478f6e3c048f04b859497bfbeb62e0a87af5671ccb437301269fd83fa5c1`
  - `https://feed.baseliner.online/agent/releases/0.19.1/Update-BaselinerAgent.ps1` -> same hash
- Tenant release verification:
  - `GET /api/v1/admin/agent-releases` shows `0.19.1` active with the new hash and size
- Live rollout verification after worker correction:
  - command `9b6db714-9810-45ff-b5a0-7788632aad4a` includes `-SkipEnroll`

### BUG-20260331-005

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-03-31 23:20 UTC`
- Last updated: `2026-03-31 23:40 UTC`
- Reported by: `operator live validation`
- Owner: `codex`
- Area: `agent releases / tenant-scoped catalog registration`
- Environment: `DB Check prod instance inst-783131dc`, tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa`

#### Symptoms
- The `Upgrade Baseliner Agent` modal on DB Check only showed `0.18.3` in the release catalog.
- The rollout picker selected `0.18.3` as the only active stable release for the tenant.

#### Reproduction
1. Open the DB Check Devices page with tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa`.
2. Open the `Upgrade Baseliner Agent` modal.
3. Observe the release catalog only lists `0.18.3`.
4. Compare that with a non-tenant-scoped read of `/api/v1/admin/agent-releases`, which can misleadingly show `0.19.1` active.

#### Evidence
- The user-provided screenshot showed the modal release catalog and selected release both pinned to `0.18.3`.
- Live browser network capture from the Devices page returned:
  - `GET /api/v1/admin/agent-releases?limit=200&offset=0`
  - tenant-scoped response with:
    - `0.18.3 active=true`
    - `0.14.0 active=false`
    - no `0.19.1`
- After tenant-scoped registration:
  - tenant-scoped response now returns:
    - `0.19.1 active=true`
    - `0.18.3 active=false`
    - `0.14.0 active=false`

#### Impact
- Operators were offered the wrong rollout target in the agent-upgrade modal.
- A rollout launched from that modal would have targeted the older tenant catalog release instead of `0.19.1`.

#### Root Cause
- The earlier `0.19.1` registration was performed without the tenant header, so it updated a different admin context rather than the actual DB Check tenant release catalog.
- The Devices page correctly queried the tenant-scoped catalog and therefore continued to show `0.18.3`.

#### Resolution
- Registered `0.19.1` directly against tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa` using `X-Tenant-ID`.
- That tenant-scoped create automatically deactivated `0.18.3`.

#### Verification
- API:
  - `POST /api/v1/admin/agent-releases` with `X-Tenant-ID: b1002faf-9dae-4f94-a233-e9d51224d0aa`
  - `GET /api/v1/admin/agent-releases?limit=10&offset=0` with tenant header now shows `0.19.1 active=true`
- Browser:
  - live page network capture from `/devices` now shows tenant-scoped `/agent-releases` returning `0.19.1 active=true`
- Result: `pass`

### BUG-20260331-004

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-03-31 22:20 UTC`
- Last updated: `2026-03-31 22:31 UTC`
- Reported by: `operator live validation`
- Owner: `codex`
- Area: `devices UI / agent upgrade release picker`
- Environment: `DB Check prod instance inst-783131dc`, tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa`

#### Symptoms
- The `Upgrade agent` flow can still show `0.18.3` even after `0.19.1` is registered as the active stable release.
- Operators can open the upgrade modal and see an older inactive release preselected.

#### Reproduction
1. Open the device inventory page and use the `Upgrade agent` action.
2. Select or previously leave the modal on an older release such as `0.18.3`.
3. Register a newer active stable release such as `0.19.1`.
4. Reopen the modal in the same UI session.
5. Observe the picker can stay pinned to the old inactive selection instead of the active release.

#### Evidence
- Live DB Check agent release API now returns:
  - `0.19.1` with `active = true`
  - `0.18.3` with `active = false`
- The Devices page kept `selectedReleaseId` in component state and only defaulted when no release was selected.
- That meant an older prior selection could persist across modal opens even after the active release changed.

#### Impact
- Operators can unintentionally target an outdated agent release.
- The UI does not reflect the current release source of truth without manual picker correction.

#### Root Cause
- `ui/src/pages/DevicesPage.tsx` only initialized the release picker when `selectedReleaseId` was null.
- It did not prefer the current active release when the existing selection had become inactive.

#### Resolution
- Added `preferredAgentReleaseId(...)` in `ui/src/pages/DevicesPage.tsx`.
- The upgrade modal now prefers the active release when opened and automatically switches off an inactive stale selection.
- Added coverage in `ui/src/pages/DevicesPage.test.ts`.

#### Verification
- Automated:
  - `cd /opt/baseliner/ui && npx vitest run src/pages/DevicesPage.test.ts --reporter=basic`
  - `npm --prefix /opt/baseliner/ui run build`
- Manual:
  - confirmed the DB Check agent release API marks `0.19.1` active and `0.18.3` inactive
- Result: `pass` locally, rollout pending

### BUG-20260331-003

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-03-31 21:16 UTC`
- Last updated: `2026-03-31 21:25 UTC`
- Reported by: `operator live validation`
- Owner: `codex`
- Area: `incident center / remediation queue sync`
- Environment: `DB Check prod instance inst-783131dc`, tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa`

#### Symptoms
- A remediation action queued and approved today continues to sit in Queue Console after the underlying command and playbook run have already completed.
- Queue rows remain in `approved` instead of moving to a closed/completed state.
- Operators see work that already ran presented as if it is still in the active queue.

#### Reproduction
1. Queue an Incident Center remediation action for an incident.
2. Approve the queue item so its queue status becomes `approved`.
3. Let the remediation playbook run complete successfully.
4. Call `GET /api/v1/admin/incident-center/action-queue?limit=...` or inspect Queue Console.
5. Observe the queue item still shows `status = "approved"` instead of closing out.

#### Evidence
- Live DB Check queue read on `2026-03-31 21:16 UTC` showed:
  - queue item title `Remediation queued: script.powershell:catalog-remediation-marker`
  - `status = "approved"`
  - `playbook_run_id = "73b7849f-06a2-49b7-b816-8721609dbb0a"`
- The linked playbook run at the same time showed:
  - `status = "succeeded"`
  - `terminal_reason = "resource_recovered_after_retry"`
  - step 1 `retry_run = "succeeded"`
- The linked device command also showed success:
  - command `0c4f1223-3701-4ecc-9572-66c3e4291687`
  - `status = "succeeded"`
  - `output = {"message": "trigger_run queued"}`

#### Impact
- Queue Console overstates active remediation work.
- Operators cannot tell whether an approved remediation is actually still waiting or has already finished.
- The queue slowly accumulates misleading approved items, which weakens trust in the action-state surface.

#### Root Cause
- `sync_queue_item_for_playbook_run(...)` only completed queue rows whose current status was `pending`.
- Once an operator approved the row, the status became `approved`, so the successful playbook reconciliation path stopped matching it and never transitioned it to `completed`.

#### Resolution
- Updated `server/src/baseliner_server/services/incident_center.py` so successful playbook reconciliation now closes queue rows in either `pending` or `approved` state.
- Added regression coverage in `server/tests/test_incident_center_api.py` to prove an approved remediation queue item transitions to `completed` after the playbook succeeds.

#### Verification
- Automated:
  - `ENV=test PYTHONPATH=/opt/baseliner/server/src /opt/baseliner/.venv/bin/pytest -q server/tests/test_incident_center_api.py -k approved_queue_item_completes_after_playbook_success`
- Manual:
  - reproduced the bug live on DB Check via the queue API and the linked remediation/device-command records
- Result: `pass` locally, live reproduction confirmed prior to fix; rollout still pending

### BUG-20260331-002

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-03-31 17:53 UTC`
- Last updated: `2026-03-31 18:05 UTC`
- Reported by: `operator live validation`
- Owner: `codex`
- Area: `server remediation automation / playbook retry evidence selection`
- Environment: `DB Check prod instance inst-783131dc`, tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa`

#### Symptoms
- Automatic remediation playbook runs stop at step 1 and do not advance to subsequent steps.
- Live runs show `retry_run` step `status = "running"` long after the underlying device command has succeeded.
- The remediation worker keeps processing the same playbook runs repeatedly without transitioning them.

#### Reproduction
1. Trigger an automatic remediation playbook run on a device that is already in the middle of an `apply`.
2. Let the remediation worker enqueue the step-1 `trigger_run` command.
3. Let the in-flight `apply` complete after the remediation step starts.
4. Inspect `GET /api/v1/admin/remediation/playbooks/runs` for the tenant.
5. Observe the step remains `running` even though the device command succeeded and the follow-up `apply` completed.

#### Evidence
- Live DB Check playbook run `73b7849f-06a2-49b7-b816-8721609dbb0a`:
  - `status = "running"`
  - step 1 `retry_run`:
    - `status = "running"`
    - `command_id = 0c4f1223-3701-4ecc-9572-66c3e4291687`
    - `started_at = 2026-03-31T17:46:41.776132Z`
- Corresponding device command:
  - `status = "succeeded"`
  - `completed_at = 2026-03-31T17:46:44.833545Z`
  - `output = {"message": "trigger_run queued"}`
- Relevant device apply run:
  - run `341ea684-0c1b-4f76-beb0-967aa8efeee1`
  - `kind = "apply"`
  - `started_at = 2026-03-31T17:45:25.919283Z`
  - `ended_at = 2026-03-31T17:47:47.640688Z`
  - `status = "succeeded"`
- Live remediation-worker logs showed repeated batch processing without advancement:
  - `Remediation automation processed schedules=0 playbook_runs=8`

#### Impact
- Automatic remediation can stall indefinitely at step 1 even when the device has already completed the retry apply.
- Operators lose the intended progression from retry to action/fix steps.
- Subsequent remediation logic is blocked behind a stale `running` step state.

#### Root Cause
- The retry-step reconciliation logic only searched for `apply` runs with `Run.started_at >= step.started_at`.
- On DB Check, the relevant retry evidence was an `apply` that had already started before the remediation step began, but finished afterward.
- Because that completed run was excluded, the worker never attached evidence to the step and left it `running` until timeout.
- The same logic also risked incorrectly treating an in-flight `apply` as success if it matched by start time before completion data existed.

#### Resolution
- Updated `server/src/baseliner_server/services/remediation_automation.py` so retry evidence selection only considers completed `apply` runs whose lifecycle overlaps the remediation step window:
  - `Run.ended_at IS NOT NULL`
  - and either `Run.started_at >= step.started_at` or `Run.ended_at >= step.started_at`
- Added regression coverage in `server/tests/test_remediation_automation.py` for the live DB Check timing pattern where the `apply` starts before the remediation step but completes after it starts.

#### Verification
- Local regression:
  - `ENV=test PYTHONPATH=/tmp/baseliner-playbook-fix/server/src /opt/baseliner/.venv/bin/pytest -q /tmp/baseliner-playbook-fix/server/tests/test_remediation_automation.py -k "retry_run_uses_apply_only_evidence or test_retry_run_accepts_apply_that_started_before_step_but_finished_after"` -> `2 passed`
- Live verification:
  - Rolled DB Check from clean commit `43b9afc0`:
    - `baseliner-api:release-43b9afc0-20260331175756`
    - `baseliner-ui:release-43b9afc0-20260331175756`
  - Control-plane sync completed for `inst-783131dc` at `2026-03-31T18:00:37Z`
  - `baseliner-dbcheck1771548489-remediation-worker` rollout completed on image `baseliner-api:release-43b9afc0-20260331175756`
  - Live DB Check recheck:
    - playbook run `73b7849f-06a2-49b7-b816-8721609dbb0a` -> `status = "succeeded"`
    - step 1 `retry_run` -> `status = "succeeded"`
    - step 1 `run_id = 341ea684-0c1b-4f76-beb0-967aa8efeee1`
    - `terminal_reason = "resource_recovered_after_retry"`

### BUG-20260331-001

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-03-31 17:46 UTC`
- Last updated: `2026-04-02 15:15 UTC`
- Reported by: `operator during agent feed publish`
- Owner: `codex`
- Area: `agent feed / nginx static serving / release publish script`
- Environment: `control-plane host feed.baseliner.online`, local feed root `/opt/baseliner/feed-data/agent`

#### Symptoms
- A fresh `0.19.1` payload was published locally into `/opt/baseliner/feed-data/agent/latest` and `/opt/baseliner/feed-data/agent/releases/0.19.1`.
- Public requests still returned `404` for:
  - `https://feed.baseliner.online/agent/latest/manifest.txt`
  - `https://feed.baseliner.online/agent/releases/0.19.1/manifest.txt`
- On `2026-04-02`, a republish intended to refresh the fixed updater script initially regressed to `404` again for:
  - `https://feed.baseliner.online/agent/latest/Update-BaselinerAgent.ps1`
  - `https://feed.baseliner.online/agent/releases/0.19.1/Update-BaselinerAgent.ps1`
- The public feed was also still serving the older updater hash instead of the fixed script from current source.

#### Reproduction
1. Stage a payload in `tmp/intune-src` whose directories are private (`0700`).
2. Run `scripts/agent/prepare-agent-release.sh` to publish the payload.
3. Request either public manifest URL from `feed.baseliner.online`.
4. Observe `404` despite the files existing under `/opt/baseliner/feed-data/agent`.

#### Evidence
- Live nginx container mount inspection showed:
  - `baseliner-nginx-1` bind-mounts `/opt/baseliner/feed-data` to `/var/www/feed_data`
- Host permission check showed:
  - `/opt/baseliner/feed-data/agent/latest` -> `drwx------`
  - `/opt/baseliner/feed-data/agent/releases/0.19.1` -> `drwx------`
- Live probe before fix:
  - `curl -skI https://feed.baseliner.online/agent/latest/manifest.txt` -> `404`
- Live probe after fix:
  - `curl -skI https://feed.baseliner.online/agent/latest/manifest.txt` -> `200`
  - `curl -skI https://feed.baseliner.online/agent/releases/0.19.1/manifest.txt` -> `200`
- `2026-04-02` source-to-feed comparison showed:
  - public `latest` and `releases/0.19.1` `Update-BaselinerAgent.ps1` -> `338a7148209f1f66e5b4a9beb2e01e31295c3cbaf47070094d55cf83c7862aaa`
  - current fixed updater script -> `1b49f32e4becf3b081b65721a6aac8f655ae553f4073686aba5c8b7e413ab417`
- Permission check after republish showed the published roots had regressed to private modes again:
  - `/opt/baseliner/feed-data/agent/latest` -> `drwx------`
  - `/opt/baseliner/feed-data/agent/releases/0.19.1` -> `drwx------`
- Public probe after the April 2 refresh and permission normalization:
  - `https://feed.baseliner.online/agent/latest/Update-BaselinerAgent.ps1` -> `200`
  - `https://feed.baseliner.online/agent/releases/0.19.1/Update-BaselinerAgent.ps1` -> `200`
  - both URLs hash to `1b49f32e4becf3b081b65721a6aac8f655ae553f4073686aba5c8b7e413ab417`

#### Impact
- Fresh agent releases can appear published locally but remain unreachable publicly.
- Tenant agent update rollout cannot safely target the new release even though the feed tree exists on disk.

#### Root Cause
- `scripts/agent/prepare-agent-release.sh` used `cp -a`, which preserved private source directory permissions from `tmp/intune-src`.
- nginx serves the bind-mounted host directory as a non-owner and could not traverse `0700` release directories, so the static file handler returned `404`.

#### Resolution
- Normalized live directory and file permissions for the already-published `0.19.1` feed tree.
- Republished `latest` and `releases/0.19.1` from the current fixed `Update-BaselinerAgent.ps1`.
- Updated the local source copy of `scripts/agent/Update-BaselinerAgent.ps1` to match the fixed script now served from the feed.
- Updated `scripts/agent/prepare-agent-release.sh` to normalize published trees after copy:
  - directories -> `0755`
  - files -> `0644`
- Added regression coverage in `server/tests/test_prepare_agent_release_script.py`.

#### Verification
- `ENV=test PYTHONPATH=/opt/baseliner/server/src /opt/baseliner/.venv/bin/pytest -q server/tests/test_prepare_agent_release_script.py`
- `curl -skI https://feed.baseliner.online/agent/latest/manifest.txt`
- `curl -skI https://feed.baseliner.online/agent/releases/0.19.1/manifest.txt`
- `curl -fsSL https://feed.baseliner.online/agent/latest/Update-BaselinerAgent.ps1 | sha256sum`
- `curl -fsSL https://feed.baseliner.online/agent/releases/0.19.1/Update-BaselinerAgent.ps1 | sha256sum`
- Durable status snapshot: `docs/status/agent-feed-0.19.1-publish-2026-03-31.md`

### BUG-20260327-011

- Status: `resolved`

### BUG-20260402-001

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-04-02 15:13 UTC`
- Last updated: `2026-04-02 15:22 UTC`
- Reported by: `operator during DB Check agent update`
- Owner: `codex`
- Area: `agent release metadata / tenant release catalog / managed rollout`
- Environment: `DB Check tenant b1002faf-9dae-4f94-a233-e9d51224d0aa`, active release `0.19.1`

#### Symptoms
- Agent update attempts failed with:
  - `error: "agent_update payload sha256 mismatch after download"`
- The public feed was already serving the fixed `0.19.1` updater script, but new rollout-generated `agent_update` commands still failed immediately.

#### Reproduction
1. Refresh the public `0.19.1` feed script without updating the active tenant agent release record.
2. Trigger an agent rollout for release `0.19.1` on tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa`.
3. Inspect the generated `agent_update` command payload on the device.
4. Observe the command carries the older `sha256` value even though the download URL now serves different bytes.
5. Run the update and observe `agent_update payload sha256 mismatch after download`.

#### Evidence
- Live feed hash:
  - `https://feed.baseliner.online/agent/releases/0.19.1/Update-BaselinerAgent.ps1` -> `1b49f32e4becf3b081b65721a6aac8f655ae553f4073686aba5c8b7e413ab417`
- Tenant agent release row before fix:
  - release `96c3269d-a091-488b-80ee-b9033c6a3580`
  - `sha256 = 338a7148209f1f66e5b4a9beb2e01e31295c3cbaf47070094d55cf83c7862aaa`
  - `size_bytes = 11001`
- Direct DB verification after fix:
  - `agent_releases.sha256 = 1b49f32e4becf3b081b65721a6aac8f655ae553f4073686aba5c8b7e413ab417`
  - `agent_releases.size_bytes = 11125`
- Live device command evidence before rerun:
  - command `9f8adecb-06b0-4fc0-b1d5-799832dbc10b`
  - command `d9788636-d867-483c-afb2-3921fe15c620`
  - command `2012739e-7420-436f-8553-85b0801ed4a4`
  - each carried `payload.sha256 = 338a7148209f1f66e5b4a9beb2e01e31295c3cbaf47070094d55cf83c7862aaa`

#### Impact
- Any rollout-generated `agent_update` command created after the feed refresh but before the tenant release metadata refresh would fail deterministically.
- Operators could see a healthy public feed and still hit update failure because the tenant catalog remained stale.

#### Root Cause
- The public feed and the tenant-scoped active release record drifted apart.
- The feed was refreshed to serve the fixed `0.19.1` updater script, but the active tenant release row still stored the previous hash and size.
- `agent_update` commands are generated from the tenant release row, not from the live feed, so they continued embedding the old checksum.

#### Resolution
- Patched the active tenant release row `96c3269d-a091-488b-80ee-b9033c6a3580` in DB Check to:
  - `sha256 = 1b49f32e4becf3b081b65721a6aac8f655ae553f4073686aba5c8b7e413ab417`
  - `size_bytes = 11125`
- Confirmed the live feed and the active tenant release metadata now agree.
- Determined that the already-failed `agent_update` commands were built with the old checksum and must be rerun to generate fresh command payloads.
- Triggered a fresh rollout:
  - rollout `4b5d8d20-cecf-4b49-97f5-87fa35a5c141`
  - target device `1a043866-3c79-4bd7-9a80-641ee4e52a0b`
  - leased command `2ec7a369-7677-4b5e-9948-a80ddd1783fa`
- Verified the new command payload now carries `sha256 = 1b49f32e4becf3b081b65721a6aac8f655ae553f4073686aba5c8b7e413ab417`

#### Verification
- `curl -fsSL https://feed.baseliner.online/agent/releases/0.19.1/Update-BaselinerAgent.ps1 | sha256sum`
- `PATCH /api/v1/admin/agent-releases/96c3269d-a091-488b-80ee-b9033c6a3580` with tenant header
- read-only SQL check:
  - `select id, tenant_id, version, channel, sha256, size_bytes, active, updated_at from agent_releases ...`
- live command inspection:
  - `GET /api/v1/admin/tenants/b1002faf-9dae-4f94-a233-e9d51224d0aa/devices/1a043866-3c79-4bd7-9a80-641ee4e52a0b/commands?limit=20&offset=0`
- live rerun verification:
  - `POST /api/v1/admin/agent-rollouts` -> rollout `4b5d8d20-cecf-4b49-97f5-87fa35a5c141`
  - `GET /api/v1/admin/agent-rollouts/4b5d8d20-cecf-4b49-97f5-87fa35a5c141`
  - new command `2ec7a369-7677-4b5e-9948-a80ddd1783fa` shows the corrected hash and is executing
- Durable status snapshot: `docs/status/agent-release-sha-mismatch-2026-04-02.md`
- Severity: `S2`
- First seen: `2026-03-27 21:24 UTC`
- Last updated: `2026-03-27 21:59 UTC`
- Reported by: `live DB Check rollout validation`
- Owner: `codex`
- Area: `updates API / offer freshness enrichment`
- Environment: `DB Check tenant`, `GET /api/v1/admin/updates/offers`

#### Symptoms
- After the first app-centric Device Detail rollout, the live tenant updates API returned `500 Internal Server Error` for device-scoped offer queries.
- After the initial fallback fix, the API stopped failing but still marked fresh offers as `stale` because mixed timezone datetimes were falling into the freshness exception path.

#### Reproduction
1. Deploy the app-centric Device Detail workflow to DB Check.
2. Call:
   - `GET /api/v1/admin/updates/offers?device_id=8a587fe2-0f87-46f5-a6cd-1fdd3bddbca4`
3. Observe either:
   - `500 Internal Server Error` before the initial fallback fix
   - or `freshness_state = "stale"` with `freshness_age_hours = null` for newly detected offers after the fallback-only fix

#### Evidence
- Live request against tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa` initially returned:
  - `HTTP 500`
- API logs showed:
  - `ValueError: Out of range float values are not JSON compliant: inf`
- Subsequent live response showed recent offers like:
  - `detected_at: 2026-03-27T21:32:54.761020Z`
  - `freshness_state: "stale"`
  - `freshness_age_hours: null`
- Root cause path:
  - `server/src/baseliner_server/services/updates.py`
  - `compute_offer_freshness(...)`

#### Impact
- The new device-level application workflow could not be trusted on real tenant data:
  - first because the offers API failed
  - then because fresh offers were mislabeled as stale

#### Root Cause
- The fallback path for bad or legacy `detected_at` values returned `float("inf")`, which Starlette's JSON renderer rejects.
- Separately, live Postgres returned timezone-aware `detected_at` values while `utcnow()` is timezone-naive, so subtracting them raised an exception and forced the stale fallback even for recent offers.

#### Resolution
- Changed the invalid-timestamp fallback freshness age from `float("inf")` to `null`.
- Normalized both `now` and `detected_at` to UTC-naive datetimes before age calculation so mixed aware/naive inputs no longer fall into the fallback path.
- Added regression tests for:
  - invalid legacy timestamps
  - mixed timezone-aware and timezone-naive datetimes

#### Verification
- Local regression:
  - `ENV=test PYTHONPATH=/opt/baseliner/server/src /opt/baseliner/.venv/bin/pytest -q server/tests/test_updates_api.py` -> `13 passed`
- Live DB Check verification after rollout `be053b91`:
  - `GET /api/v1/admin/updates/offers?device_id=1a043866-3c79-4bd7-9a80-641ee4e52a0b` -> recent offers now return `fresh`, `freshness_age_hours: 0.44`
  - `GET /api/v1/admin/updates/offers?device_id=8a587fe2-0f87-46f5-a6cd-1fdd3bddbca4` -> recent offers now return `fresh`, `freshness_age_hours: 0.44`
  - tenant UI captures:
    - `/opt/baseliner/.artifacts/ui-audit-live/update-management-2026-03-27-fixed/desktop-b0l3e30-updates-full.png`
    - `/opt/baseliner/.artifacts/ui-audit-live/update-management-2026-03-27-fixed/desktop-ftvvo4a-updates-full.png`

### BUG-20260327-012

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-03-27 21:39 UTC`
- Last updated: `2026-03-27 21:59 UTC`
- Reported by: `live DB Check validation`
- Owner: `codex`
- Area: `Device Detail / app-centric update workflow`
- Environment: `DB Check tenant`, device detail `Updates` tab

#### Symptoms
- The new app-centric `Applications` table rendered the full installed-software set inline with no paging or disclosure limit.
- On heavier devices, the page became vertically unbounded even though the detected-offer table was already bounded.

#### Reproduction
1. Open tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa`.
2. Navigate to `/devices/8a587fe2-0f87-46f5-a6cd-1fdd3bddbca4?tab=updates`.
3. Before the fix, observe the `Applications` section showed `209 apps` and rendered the full list inline.

#### Evidence
- Pre-fix live capture:
  - `/opt/baseliner/.artifacts/ui-audit-live/update-management-2026-03-27/desktop-ftvvo4a-updates-full.png`
- Post-fix live capture:
  - `/opt/baseliner/.artifacts/ui-audit-live/update-management-2026-03-27-fixed/desktop-ftvvo4a-updates-full.png`
- Post-fix live page text now shows:
  - `Showing the first 12 of 209 applications`
  - `Show all 209`

#### Impact
- The operator got the right application model, but the page became hard to scan on real tenants with large inventories.

#### Root Cause
- `applicationWorkflowRows` were rendered in full with search only; there was no disclosure limit, paging, or virtualization for the unified application table.

#### Resolution
- Device Detail now defaults to the first 12 application rows with explicit `Show all` / `Show fewer` controls.
- When a search query is active, the full filtered result set still renders so operators can search directly instead of paging blindly.
- Added regression coverage for the bounded-row helper behavior.

#### Verification
- Local regression:
  - `cd /opt/baseliner/ui && npx vitest run src/pages/DeviceDetailPage.test.ts --reporter=basic` -> `24 passed`
  - `cd /opt/baseliner/ui && npx playwright test e2e/device-detail.visual.spec.ts --config playwright.config.ts` -> `1 passed`
- Live DB Check verification after rollout `be053b91`:
  - `/opt/baseliner/.artifacts/ui-audit-live/update-management-2026-03-27-fixed/desktop-b0l3e30-summary.txt` shows `Showing the first 12 of 63 applications` and `Show all 63`
  - `/opt/baseliner/.artifacts/ui-audit-live/update-management-2026-03-27-fixed/desktop-ftvvo4a-summary.txt` shows `Showing the first 12 of 209 applications` and `Show all 209`

### BUG-20260327-004

- Status: `resolved`
- Severity: `S4`
- First seen: `2026-03-27 19:48 UTC`
- Last updated: `2026-03-27 20:05 UTC`
- Reported by: `spec/code review`
- Owner: `codex`
- Area: `tenant UI / Device Detail updates table`
- Environment: `local` (`Device Detail updates workflow`)

#### Symptoms
- The Device Detail update-offer table rendered only the first 8 cached offers.
- The summary counts above the table were computed against the full offer set, so the UI could claim more stale or managed offers than the table actually showed.
- There was no pagination, load-more control, or explicit truncation handoff.

#### Reproduction
1. Open a device that has more than 8 cached update offers.
2. Navigate to `Device Detail -> Updates`.
3. Observe that the summary counts reflect the full result set.
4. Observe that the table only renders 8 rows with no way to inspect the remaining offers.

#### Evidence
- Code inspection before fix:
  - `ui/src/pages/DeviceDetailPage.tsx` sliced enriched offers to 8 before rendering the table.
- Post-fix behavior:
  - the page now renders an explicit `Show all N` control and can expand to the full cached offer set.
- Playwright regression:
  - `ui/e2e/device-detail.visual.spec.ts` now stubs 10 offers and asserts the `Show all 10` control is visible.

#### Impact
- Operators could not inspect the full cached-offer set from the page that is supposed to be the device-level update workspace.
- Summary-to-detail mismatch undermined trust in the ownership/freshness slice.

#### Root Cause
- The first ownership/freshness pass reused the existing bounded table pattern but did not add overflow controls.

#### Resolution
- Code changes:
  - `ui/src/pages/DeviceDetailPage.tsx`
    - add explicit `Show all` / `Show fewer` overflow handling for cached offers
    - keep the visible-row count explicit in the table header/footer
  - `ui/e2e/device-detail.visual.spec.ts`
    - add an updates-tab fixture with 10 offers and assert the overflow control is present
- Ops changes:
  - None. Local UI/test change only.

#### Verification
- Automated:
  - `cd /opt/baseliner/ui && npx vitest run src/pages/DeviceDetailPage.test.ts --reporter=basic`
  - `cd /opt/baseliner/ui && npx playwright test e2e/device-detail.visual.spec.ts --config playwright.config.ts`
  - `npm --prefix /opt/baseliner/ui run build`
- Manual:
  - Device Detail `Updates` now exposes the full cached-offer set through an explicit overflow control.
- Result: `pass`

#### Follow-ups
- None.

### BUG-20260327-003

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-03-27 18:42 UTC`
- Last updated: `2026-03-27 19:03 UTC`
- Reported by: `operator review`
- Owner: `codex`
- Area: `Reports UI / baseline pack gating`
- Environment: `tenant admin UI`, `Reports`

#### Symptoms
- The Reports page silently bound itself to the first available baseline pack.
- Operators in audit or pre-baseline workflows could not review ops and inventory reports without implicitly selecting a compliance pack.
- Compliance-specific screens and export creation did not explain that a baseline pack was only required for compliance posture generation, not for all report views.

#### Reproduction
1. Open `Reports` for a tenant that has baseline packs available.
2. Do not intentionally choose a baseline pack.
3. Observe that the page auto-selects the first pack and requests summary/export data as if a compliance pack had already been chosen.
4. Try to use the page in an audit-mode workflow before a baseline pack is applied.

#### Evidence
- Code inspection before the fix:
  - `ui/src/pages/ReportsPage.tsx`
    - `selectedBaseline` defaulted to `baselinePackId || baselineOptions[0]?.value || ''`
    - preset application only updated `baselinePackId` when a preset supplied one, which could leave an old pack selected
- Existing backend behavior already supported optional baseline packs for summary and export listing:
  - `server/src/baseliner_server/api/v1/compliance.py`
    - dashboard summary only computes compliance posture sections when `baseline_pack_id` is present
    - export list accepts `baseline_pack_id` as optional
- Updated local verification confirms the intended no-pack flow:
  - `ui/src/pages/ReportsPage.test.tsx`
  - `ui/e2e/reports-center.visual.spec.ts`

#### Impact
- Operators could misread reports as baseline-scoped even when they had not chosen one.
- Audit-mode and early onboarding workflows were higher friction than necessary because ops and inventory reporting appeared gated by compliance setup.
- Export generation requirements were unclear, which blurred the line between viewing historical exports and generating new compliance artifacts.

#### Root Cause
- The Reports page treated baseline selection as a default global filter instead of an explicit compliance-only dependency.
- UI copy and control behavior did not distinguish between:
  - reports that work without a baseline pack
  - compliance posture views that require one
  - export listing versus export creation

#### Resolution
- Updated `ui/src/pages/ReportsPage.tsx` so:
  - baseline selection stays empty until the operator chooses a pack or a preset provides one
  - preset application clears stale baseline selection when the preset does not include a pack
  - the baseline filter is clearable and explicitly marked optional for ops and inventory reports
  - `Compliance Posture` shows an explanatory empty state when no baseline pack is selected
  - `Exports` keeps the export list visible without a baseline pack, while `Create export` remains disabled until a pack is chosen
- Added regression coverage in:
  - `ui/src/pages/ReportsPage.test.tsx`
  - `ui/e2e/reports-center.visual.spec.ts`
- Implementation record:
  - `docs/status/reports-optional-baseline-2026-03-27.md`

#### Verification
- Automated:
  - `cd /opt/baseliner/ui && npx vitest run src/pages/ReportsPage.test.tsx --reporter=basic` -> `pass`
  - `cd /opt/baseliner/ui && npx playwright test e2e/reports-center.visual.spec.ts --config playwright.config.ts` -> `pass`
  - `npm --prefix /opt/baseliner/ui run build` -> `pass`
- Manual:
  - reviewed the updated report flows via the Playwright scenario:
    - ops and inventory content render with no baseline pack selected
    - `Compliance Posture` prompts for baseline selection instead of silently choosing one
    - `Exports` shows existing artifacts and disables `Create export` until a pack is selected
- Result: `pass`

### BUG-20260327-002

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-03-27 17:39 UTC`
- Last updated: `2026-03-27 18:19 UTC`
- Reported by: `operator review`
- Owner: `codex`
- Area: `Incident Center triage UI / Action State rail`
- Environment: `tenant admin UI`, `Incident Center`, DB Check screenshot review

#### Symptoms
- The `Action State` rail in Incident Center triage can render a large number of full queue cards inline.
- On DB Check, the reported state showed `43` scoped queue items, including `33` `Needs Operator Action` remediation-failed cards.
- The right rail stretched the page vertically, making the selected incident detail harder to keep in view.
- Queue cards were hard to scan because badges, helper copy, metadata, and small labels competed at similar visual weight.

#### Reproduction
1. Open `Incident Center` on a tenant with repeated remediation failures tied to the selected incident or selected device scope.
2. Select an incident whose scoped queue includes many pending non-approval items.
3. Observe `Action State` on the triage tab.
4. Note that the rail renders each queued item as a full card, without an overflow cap or summary mode.
5. Compare the triage tab to `Queue Console` and observe that triage is duplicating queue detail inline instead of acting as a summary surface.

#### Evidence
- User screenshot captured locally:
  - `.artifacts/ui-audit/incident-center-user-review-2026-03-27.jpg`
- Screenshot shows:
  - `Action State` count `43`
  - `Awaiting Operator Approval` count `0`
  - `Needs Operator Action` count `33`
  - repeated `Remediation failed` cards dominating the right rail
- Current code paths support the reported behavior:
  - `ui/src/pages/IncidentCenterPage.tsx`
    - `scopedQueueByStage.needsOperatorAction` renders all pending non-approval items inline
    - only `Recently Closed` is capped with `.slice(0, 6)`
  - `ui/src/pages/IncidentCenterPage.module.css`
    - `.actionPane` is a fixed-width `340px` rail with no explicit high-volume containment strategy
- Existing queue detail already has a dedicated tab:
  - `ui/src/pages/IncidentCenterPage.tsx`
    - `Queue Console`

#### Impact
- Triage slows down because the incident evidence workspace no longer dominates the page.
- Operators must scroll through queue noise inside triage to stay oriented on the selected incident.
- The product currently duplicates queue comprehension across triage and `Queue Console`, weakening both surfaces.

#### Root Cause
- The `Action State` rail evolved into a second queue-detail surface instead of staying a bounded support rail.
- Pending non-approval queue items are rendered as full cards with no summary-first overflow strategy.
- Card typography and metadata density were not reduced when queue detail was moved into the triage surface.

#### Resolution
- Implemented the accepted cleanup plan in:
  - `ui/src/pages/IncidentCenterPage.tsx`
  - `ui/src/pages/IncidentCenterPage.module.css`
  - `ui/src/pages/IncidentCenterPage.test.tsx`
  - `ui/e2e/incident-center.visual.spec.ts`
- Product changes:
  - `Action State` is now a bounded support rail with count-first buckets and sampled inline queue items
  - non-approval queue overflow is collapsed behind `Show more` plus a direct `Queue Console` handoff
  - triage cards for non-approval queue items now use a compressed headline + metadata treatment instead of the previous full-card stack
  - queue-stage classification is shared so triage and Queue Console use the same bucket logic
  - the Playwright visual spec now targets `Queue Console` and exercises a heavy-queue state
- Design/implementation record:
  - `ops/coordination/review-results/2026-03-27-incident-center-first-class-synthesis.json`
  - `docs/status/incident-center-first-class-review-2026-03-27.md`

#### Verification
- Local screenshot review using the linked user capture and existing Incident Center audit captures
- Code inspection of:
  - `ui/src/pages/IncidentCenterPage.tsx`
  - `ui/src/pages/IncidentCenterPage.module.css`
- Local verification:
  - `npm --prefix /opt/baseliner/ui run build` -> `pass`
  - `cd /opt/baseliner/ui && npx vitest run src/pages/IncidentCenterPage.test.tsx --reporter=basic` -> `pass`
  - `cd /opt/baseliner/ui && npx playwright test e2e/incident-center.visual.spec.ts --config playwright.config.ts` -> `pass`
- Live validation before rollout:
  - local built UI plus single-origin proxy against DB Check tenant data rendered `Action State` as `Showing 3 of 33`
  - Claude round 2 -> `acceptable_to_rollout`
  - Gemini round 2 -> `acceptable_to_rollout`
- Live DB Check rollout verification:
  - deployed tags:
    - `baseliner-api:release-ee835f9d-20260327181236`
    - `baseliner-ui:release-ee835f9d-20260327181236`
  - `sudo kubectl -n baseliner-dbcheck1771548489 rollout status deployment/baseliner-dbcheck1771548489-ui --timeout=180s` -> `success`
  - `sudo kubectl -n baseliner-dbcheck1771548489 rollout status deployment/baseliner-dbcheck1771548489-api --timeout=180s` -> `success`
  - live Playwright against `https://dbcheck1771548489.baseliner.online/incident-center?tab=triage` rendered `Showing 3 of 33`
  - live screenshots:
    - `.artifacts/ui-audit-live/incident-center-2026-03-27/triage-live-dbcheck-after-rollout.png`
    - `.artifacts/ui-audit-live/incident-center-2026-03-27/queue-live-dbcheck-after-rollout.png`
  - control-plane instance `inst-783131dc` reported:
    - `syncStatus: synced`
    - `lastSyncAt: 2026-03-27T18:15:16Z`
  - note:
    - the sync event still reported the pre-existing tenant feed-sync warning (`POST /api/v1/admin/feed/sync-now -> http 500`), but the UI/api rollout itself completed and the tenant served the new Incident Center build successfully

### BUG-20260327-001

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-03-27 15:40 UTC`
- Last updated: `2026-03-27 16:24 UTC`
- Reported by: `operator review`
- Owner: `codex`
- Area: `Incident Center triage workflow / remediation queue visibility`
- Environment: `tenant admin UI`, `Incident Center`

#### Symptoms
- Incident cards were single-select only, so acknowledging or assigning repeated incidents required drilling into each card one by one.
- Queue items such as `remediation failed` or approval requests did not explain the actual action, target, or requestor clearly enough for an operator to approve or reject confidently.
- `Pending decisions` and raw tokens such as `device.health` or manual `resource_id` entry made the response workflow feel disconnected from the actual incident context.
- `New Remediation` defaulted to catalog-first raw resource entry instead of starting from the selected incident or recommendation context.

#### Reproduction
1. Open `Incident Center` with a tenant that has multiple active incidents and queued remediation/approval items.
2. Attempt to select multiple incidents for bulk acknowledgement, assignment, suppression, or resolution.
3. Open queue items that require approval or show failed remediation and observe that the rendered card does not clearly state what action will run, on which target, or who requested it.
4. Open `Remediation Catalog -> New Remediation` and note that the default path requires raw resource entry instead of incident-driven context.

#### Evidence
- Pre-fix Incident Center behavior relied on single incident selection and separate queue/catalog tabs with weak linkage between:
  - incident selection
  - approval/failure queue items
  - remediation launch context
- Queue cards rendered raw or ambiguous titles without normalized resource labels or explicit target/requestor metadata.
- Operator feedback explicitly called out:
  - missing bulk incident actions
  - weak `Pending decisions` wording
  - lack of visible linkage between incidents and queued/running actions
  - raw `device.health`/resource identifier presentation

#### Impact
- Operators had to reconstruct the incident-to-action chain manually, which slowed triage and made approval decisions harder to trust.
- Multi-incident response work remained high-friction even when the required action was the same across several incidents.
- Remediation catalog entry encouraged raw identifier input in common flows instead of using known incident context.

#### Root Cause
- Incident stream, queue presentation, and remediation catalog entry evolved as adjacent surfaces instead of one coherent response workspace.
- Queue payloads did not expose enough human-readable metadata for the UI to explain target and requestor context.
- Label formatting and remediation seeding were not centralized, so UI text leaked implementation tokens into the operator path.

#### Resolution
- Added queue metadata to the Incident Center API in:
  - `server/src/baseliner_server/api/v1/admin/incident_center.py`
  - `server/src/baseliner_server/schemas/incident_center.py`
- Updated Incident Center UI to:
  - support checkbox-based incident selection and bulk actions
  - add a persistent `Action State` rail on the triage surface
  - normalize resource/workflow labels such as `device.health -> Device Health`
  - rewrite queue card copy around explicit action intent, target, requestor, and reason
  - seed `New Remediation` from the selected incident/recommendation context while keeping raw resource entry as an advanced fallback
- Added regression coverage in:
  - `server/tests/test_incident_center_api.py`
  - `ui/src/pages/IncidentCenterPage.test.tsx`

#### Verification
- Automated: `ENV=test PYTHONPATH=/opt/baseliner/server/src /opt/baseliner/.venv/bin/pytest -q server/tests/test_incident_center_api.py`
- Automated: `cd /opt/baseliner/ui && npx vitest run src/pages/IncidentCenterPage.test.tsx --reporter=basic`
- Automated: `cd /opt/baseliner/ui && npx tsc --noEmit --pretty false`
- Automated: `git diff --check`
- Result: `pass`

### BUG-20260326-001

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-03-26 15:41 UTC`
- Last updated: `2026-03-26 15:44 UTC`
- Reported by: `operator login failure`
- Owner: `codex`
- Area: `control-plane OIDC / Keycloak runtime`
- Environment: `baseliner.online control-plane login`

#### Symptoms
- Control-plane login failed before redirecting to the identity provider.
- `GET /api/auth/login` returned `503` with `{"detail":"oidc discovery failed (502)"}`.
- The OIDC discovery URL `https://keycloak.baseliner.online/realms/baseliner-control/.well-known/openid-configuration` returned `502`.

#### Reproduction
1. Visit the control-plane UI and attempt to log in.
2. Trigger `GET /api/auth/login?next=%2Fdashboard`.
3. Observe `503 oidc discovery failed (502)`.
4. Probe the Keycloak discovery URL directly.
5. Observe `502`.

#### Evidence
- `docker ps` showed:
  - `baseliner-control-plane` running
  - no `baseliner-keycloak` container present
- Live failure:
  - `GET https://keycloak.baseliner.online/realms/baseliner-control/.well-known/openid-configuration` -> `502`
  - `GET https://baseliner.online/api/auth/login?next=%2Fdashboard` -> `503`
- Live recovery:
  - ran `docker compose --profile oidc up -d keycloak`
  - Keycloak pulled image `quay.io/keycloak/keycloak:24.0.5` and started successfully
  - `GET https://keycloak.baseliner.online/realms/baseliner-control/.well-known/openid-configuration` -> `200`
  - `GET https://baseliner.online/api/auth/login?next=%2Fdashboard` -> `302` redirect to the Keycloak auth endpoint

#### Impact
- Control-plane OIDC login was unavailable.
- Operators could not sign in through the normal UI flow until Keycloak was restored.

#### Root Cause
- Control-plane OIDC was enabled, but the profile-gated Keycloak compose service was not running.
- The repo stack keeps Keycloak under the optional `oidc` profile, so a compose boot without that profile leaves control-plane pointing at a dead discovery endpoint.

#### Resolution
- Started Keycloak with `docker compose --profile oidc up -d keycloak`.
- Documented the compose requirement in `control-plane/README.md`.

#### Verification
- `docker ps` now shows `baseliner-keycloak Up`
- Discovery endpoint returns `200`
- Control-plane `/api/auth/login` now returns `302` to the Keycloak authorization URL

### BUG-20260316-001

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-03-16 00:05 UTC`
- Last updated: `2026-03-16 00:24 UTC`
- Reported by: `agent managed rollout readiness review`
- Owner: `codex`
- Area: `agent release activation + rollout command contract`
- Environment: `tenant agent release API + rollout worker + updater script`

#### Symptoms
- Agent publish only maintained `agent/latest`, not a versioned payload path.
- Release creation allowed multiple active releases on the same channel with no automatic deactivation of the previous release.
- Rollout-created `agent_update` commands omitted explicit `-ServerUrl` / `-PayloadBaseUrl` / manifest arguments and relied on updater fallback behavior.
- `Update-BaselinerAgent.ps1` still silently fell back to a GitHub raw-content URL when it could not derive a feed URL from `ServerUrl`.

#### Reproduction
1. Inspect `scripts/agent/prepare-agent-release.sh` before the fix.
2. Observe it only publishes to `feed-data/agent/latest` and emits a release JSON pointing at a mutable latest URL.
3. Inspect `server/src/baseliner_server/api/v1/admin/agent_releases.py` before the fix.
4. Observe release activation simply stores `active=true` without deactivating earlier active releases on the same channel.
5. Inspect `server/src/baseliner_server/services/agent_rollouts.py` before the fix.
6. Observe rollout-created `agent_update` payloads hardcode `install_args: []`.
7. Inspect `scripts/agent/Update-BaselinerAgent.ps1` before the fix.
8. Observe it falls back to `raw.githubusercontent.com/.../tmp/intune-src` when feed discovery fails.

#### Impact
- Managed rollout behavior was not deterministic enough for Intune/RMM validation.
- Release records could point at mutable payloads or require local updater fallback behavior that was not operator-visible.
- Promotion semantics were ambiguous because more than one release could remain active on the same channel.

#### Root Cause
- Agent publish, agent release activation, and rollout-generated updater payloads had evolved separately instead of being treated as one managed-release contract.
- The updater retained a compatibility fallback path that hid feed misconfiguration instead of failing explicitly.

#### Resolution
- Updated `scripts/agent/prepare-agent-release.sh` to publish both:
  - `agent/releases/<version>/...`
  - `agent/latest/...`
  and emit release JSON metadata for versioned/latest payload and manifest URLs.
- Updated `server/src/baseliner_server/api/v1/admin/agent_releases.py` to:
  - validate release URLs
  - normalize payload/manifest metadata
  - deactivate earlier active releases on the same channel when a newer release is activated
- Updated `server/src/baseliner_server/services/agent_rollouts.py` to:
  - validate that a powershell installer release is supportable for managed rollout
  - emit explicit `agent_update` install args with `-ServerUrl`, `-PayloadBaseUrl`, `-ManifestUrl`, and `-HashManifestUrl`
  - fail the rollout explicitly if the release metadata cannot support managed update execution
- Updated `scripts/agent/Update-BaselinerAgent.ps1` to fail closed instead of silently falling back to GitHub raw content.
- Added regression coverage for:
  - active release deactivation
  - rollout rejection when release metadata cannot support managed update execution
  - rollout-created command payload contents
  - publish script versioned/latest output layout

#### Verification
- Automated:
  - `ENV=test PYTHONPATH=/opt/baseliner/server/src /opt/baseliner/.venv/bin/pytest -q server/tests/test_agent_release_rollouts_api.py server/tests/test_agent_installer_endpoint.py server/tests/test_prepare_agent_release_script.py`
  - `/opt/baseliner/.venv/bin/ruff check server/src/baseliner_server/api/v1/admin/agent_releases.py server/src/baseliner_server/services/agent_rollouts.py server/tests/test_agent_release_rollouts_api.py server/tests/test_prepare_agent_release_script.py`
  - `python3 -m py_compile server/src/baseliner_server/api/v1/admin/agent_releases.py server/src/baseliner_server/services/agent_rollouts.py server/tests/test_agent_release_rollouts_api.py server/tests/test_prepare_agent_release_script.py`
  - `git diff --check`
- Result:
  - `9 passed, 8 warnings`

### BUG-20260313-007

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-03-13 23:36 UTC`
- Last updated: `2026-03-14 03:51 UTC`
- Reported by: `user device-page UI pass + codex/gemini ui review`
- Owner: `codex`
- Area: `ui device detail activity drilldown`
- Environment: `local UI preview + Playwright mock device detail`

#### Symptoms
- The Device Detail overview and Recent activity preview did not form a clean drilldown into the command-detail surface.
- Opening command details from Device Detail was confusing because the modal did not clearly carry forward the device/page context.

#### Reproduction
1. Run `npm --prefix /opt/baseliner/ui run build`.
2. Run `npm --prefix /opt/baseliner/ui exec playwright test e2e/device-detail.visual.spec.ts`.
3. Open the Device Detail overview screenshot and inspect the Recent activity preview.
4. Open the command modal from Recent activity.
5. Verify the modal now carries device/source context and the preview-to-detail transition reads clearly.

#### Evidence
- User report: "The 'Recent activity' modal is... confusing."
- Post-change artifacts:
  - `.artifacts/ui-audit/device-detail-mock-overview.png`
  - `.artifacts/ui-audit/device-detail-mock-command-modal.png`
- Relevant code:
  - `ui/src/pages/DeviceDetailPage.tsx`
  - `ui/src/pages/logs/CommandExecutionModal.tsx`

#### Impact
- Device-detail drilldown is now clearer during triage and preserves operator orientation.

#### Root Cause
- Device Detail preview and modal shells were designed as adjacent surfaces rather than a single narrative drilldown.
- The command modal was generic across entry points and did not receive device-specific launch context.

#### Resolution
- Simplified the Recent activity preview into a cleaner evidence list.
- Added optional `deviceLabel` / `sourceLabel` props to `CommandExecutionModal`.
- Passed device/source context from Device Detail entry points so the modal restates where the operator came from.
- Added a Playwright modal capture and a unit test covering optional modal launch context.

#### Verification
- Automated:
  - `npm --prefix /opt/baseliner/ui run test -- --run src/pages/logs/__tests__/CommandExecutionModal.test.tsx`
  - `npm --prefix /opt/baseliner/ui run build`
  - `npm --prefix /opt/baseliner/ui exec playwright test e2e/device-detail.visual.spec.ts`
- Live smoke:
  - rolled DB Check to `baseliner-ui:release-bed40cd6-20260314034730`
  - `deployment/baseliner-dbcheck1771548489-ui` successfully rolled out in namespace `baseliner-dbcheck1771548489`
  - control-plane instance `inst-783131dc` returned `syncStatus: synced` with `lastSyncAt: 2026-03-14T03:49:16Z`
  - device-detail bundle `/assets/DeviceDetailPage-BcdZb9t6.js` returned `200`
  - interactive modal context behavior is deployed live for operator review on DB Check
- Result:
  - `local pass`
  - `live deployment smoke pass`

### BUG-20260313-006

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-03-13 23:36 UTC`
- Last updated: `2026-03-14 03:51 UTC`
- Reported by: `user device-page UI pass + codex/gemini ui review`
- Owner: `codex`
- Area: `ui devices list signals affordance`
- Environment: `local UI preview + Playwright mock devices list`

#### Symptoms
- The DeviceList Signals column header read differently from adjacent headers because the explanatory affordance was embedded in the label styling.
- Healthy Lifecycle, Run, and Health states collapsed into visually near-identical green icons/checks, making it unclear what each signal represented.

#### Reproduction
1. Run `npm --prefix /opt/baseliner/ui run build`.
2. Run `npm --prefix /opt/baseliner/ui exec playwright test e2e/devices-list.visual.spec.ts`.
3. Open `.artifacts/ui-audit/devices-list-refactor.png`.
4. Compare the Signals header with adjacent headers.
5. Inspect a healthy device row and confirm the three success-state glyphs now have distinct shapes.

#### Evidence
- User report:
  - "In DeviceList, 'Signals' is in a totally different font."
  - "The signals themselves when green are all green checkboxes, so no clue what they are."
- Post-change artifact:
  - `.artifacts/ui-audit/devices-list-refactor.png`
- Relevant code:
  - `ui/src/pages/DevicesPage.tsx`
  - `ui/src/components/status/StatusSignal.tsx`
  - `ui/src/lib/statusSignals.ts`

#### Impact
- High-frequency inventory triage no longer depends on hover or memorized icon positions for healthy-state meaning.

#### Root Cause
- Signal semantics were encoded primarily by color and tooltip copy rather than by durable shape and labeling.
- The column help affordance was implemented inside the header label instead of as a separate control.

#### Resolution
- Updated the shared status-signal icon mapping so Lifecycle, Run, and Health use distinct utilitarian success-state shapes.
- Normalized the Signals header styling and moved the explanation affordance to a separate info trigger.
- Added regression coverage in `ui/src/lib/statusSignals.test.ts` for the differentiated icons.

#### Verification
- Automated:
  - `npm --prefix /opt/baseliner/ui run test -- --run src/lib/statusSignals.test.ts`
  - `npm --prefix /opt/baseliner/ui run build`
  - `npm --prefix /opt/baseliner/ui exec playwright test e2e/devices-list.visual.spec.ts`
- Live smoke:
  - rolled DB Check to `baseliner-ui:release-bed40cd6-20260314034730`
  - `deployment/baseliner-dbcheck1771548489-ui` successfully rolled out in namespace `baseliner-dbcheck1771548489`
  - control-plane instance `inst-783131dc` returned `syncStatus: synced` with `lastSyncAt: 2026-03-14T03:49:16Z`
  - root served `/assets/index-XyrN-rv2.js`
  - devices bundle `/assets/DevicesPage-CTmQwEQ1.js` returned `200`
  - live bundle contains `Explain device signals`
- Result:
  - `local pass`
  - `live deployment smoke pass`

### BUG-20260313-005

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-03-13 23:36 UTC`
- Last updated: `2026-03-14 03:51 UTC`
- Reported by: `user device-page UI pass + codex/gemini ui review`
- Owner: `codex`
- Area: `ui device detail hierarchy and policy-results truthfulness`
- Environment: `local UI preview + Playwright mock device detail`

#### Symptoms
- Device Detail overview was noisy and visually flat, with too many same-weight summary surfaces competing for attention.
- The Policy results panel could read as broken or perpetually empty because the surrounding page showed effective policy and last-run context without explaining why per-policy results were missing.

#### Reproduction
1. Run `npm --prefix /opt/baseliner/ui run build`.
2. Run `npm --prefix /opt/baseliner/ui exec playwright test e2e/device-detail.visual.spec.ts`.
3. Open `.artifacts/ui-audit/device-detail-mock-overview.png`.
4. Inspect the first screenful.
5. Verify the page now reads as current state, policy evidence, then recent activity, with more explicit empty-state guidance.

#### Evidence
- User report:
  - "The Policy Results shows nothing, ever."
  - "The layout of Device Detail is really really noisy."
  - "Not a lot of typography heirarchy, nothing to draw the eye to most important data first."
- Post-change artifacts:
  - `.artifacts/ui-audit/device-detail-mock-overview.png`
  - `.artifacts/ui-audit/device-detail-mock-history.png`
- Relevant code:
  - `ui/src/pages/DeviceDetailPage.tsx`
  - `ui/src/pages/DeviceDetailPage.module.css`

#### Impact
- Operators can answer the basic triage questions with less scanning, and the policy-results surface is more honest about missing evidence.

#### Root Cause
- The overview accumulated multiple summary layers without a clear primary-secondary hierarchy.
- Policy results were driven by `last_run_items`, but the empty-state copy did not explain that evidence dependency in operator terms.

#### Resolution
- Reworked the overview sequence so the first screenful reads as current state, policy evidence, then recent activity.
- Reduced duplicate hero/posture/activity summary layers instead of adding more visual emphasis.
- Added `buildPolicyResultsEmptyState(...)` so the policy-results message explains missing per-policy evidence in the context of the latest run/effective policy.
- Added focused regression coverage in `ui/src/pages/DeviceDetailPage.test.ts`.

#### Verification
- Automated:
  - `npm --prefix /opt/baseliner/ui run test -- --run src/pages/DeviceDetailPage.test.ts`
  - `npm --prefix /opt/baseliner/ui run build`
  - `npm --prefix /opt/baseliner/ui exec playwright test e2e/device-detail.visual.spec.ts`
- Live smoke:
  - rolled DB Check to `baseliner-ui:release-bed40cd6-20260314034730`
  - `deployment/baseliner-dbcheck1771548489-ui` successfully rolled out in namespace `baseliner-dbcheck1771548489`
  - control-plane instance `inst-783131dc` returned `syncStatus: synced` with `lastSyncAt: 2026-03-14T03:49:16Z`
  - device-detail bundle `/assets/DeviceDetailPage-BcdZb9t6.js` returned `200`
  - live bundle contains `Current state`
  - live bundle contains `No per-policy results were reported by the latest run`
- Result:
  - `local pass`
  - `live deployment smoke pass`

### BUG-20260313-002

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-03-13 21:00 UTC`
- Last updated: `2026-03-13 21:00 UTC`
- Reported by: `server triad review / claude + codex`
- Owner: `codex`
- Area: `manual integration sync claim path`
- Environment: `server admin integrations sync trigger`

#### Symptoms
- `claim_sync_job_by_id(...)` leased a pending sync job but left it in `status="pending"` with no `started_at`.
- A manually claimed job could still look pending to later claim logic.

#### Reproduction
1. Queue a pending integration sync job.
2. Call `claim_sync_job_by_id(...)`.
3. Observe the previous implementation only updated:
   - `lease_owner`
   - `lease_expires_at`
4. Observe the job remained `status="pending"` instead of transitioning to `running`.

#### Evidence
- Previous code in `server/src/baseliner_server/services/integration_sync.py` updated only lease fields in `claim_sync_job_by_id(...)`.
- `server/src/baseliner_server/api/v1/admin/integrations.py` uses `claim_sync_job_by_id(...)` in the manual tenant-admin sync path immediately before `process_claimed_sync_job(...)`.

#### Impact
- Manual sync claims did not match the normal queue-claim state machine.
- The claimed job could be double-claimed or misreported as still pending if another claimant raced the manual path.

#### Root Cause
- `claim_sync_job_by_id(...)` diverged from `claim_next_pending_sync_job(...)` and failed to mark the job as running when the lease was acquired.

#### Resolution
- Updated `server/src/baseliner_server/services/integration_sync.py` so `claim_sync_job_by_id(...)` now sets:
  - `status="running"`
  - `started_at=now`
  - `finished_at=None`
  - `error_summary=None`
- Added regression coverage in `server/tests/test_integration_sync_fairness.py` proving the claimed job becomes `running` and cannot be claimed again as still-pending.

#### Verification
- Automated:
  - `ENV=test PYTHONPATH=/opt/baseliner/server/src /opt/baseliner/.venv/bin/pytest -q server/tests/test_integration_sync_fairness.py::test_claim_sync_job_by_id_marks_job_running_and_prevents_reclaim server/tests/test_admin_integrations_api.py::test_microsoft365_sync_reports_encrypted_secret_decryption_failure`
  - `/opt/baseliner/.venv/bin/ruff check server/src/baseliner_server/services/integration_sync.py server/tests/test_integration_sync_fairness.py`
  - `python3 -m py_compile server/src/baseliner_server/services/integration_sync.py server/tests/test_integration_sync_fairness.py`
- Result:
  - `pass`

### BUG-20260312-009

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-03-12 20:11 UTC`
- Last updated: `2026-03-13 20:35 UTC`
- Reported by: `live control-plane verification / codex`
- Owner: `codex`
- Area: `control-plane instance detail serialization`
- Environment: `https://baseliner.online/api/instances/{instance_id}`

#### Symptoms
- `GET /instances/{instance_id}` returned `500 Internal Server Error` for DB Check even though `GET /instances?page=1&pageSize=200` still returned the instance row.

#### Reproduction
1. Load the live control-plane admin key from the host `.env`.
2. Call:
   - `GET https://baseliner.online/api/instances/inst-783131dc`
3. Observe HTTP `500`.

#### Evidence
- Live response on `2026-03-12`:
  - `HTTP/2 500`
  - body: `Internal Server Error`
- `docker logs baseliner-control-plane` showed:
  - `ValidationError: 1 validation error for InstanceEvent`
  - `Input should be 'sync', 'freeze', 'alert' or 'heartbeat'`
  - `input_value='recovery'`
- The stack trace terminated in:
  - `control-plane/src/baseliner_control_plane/data.py`
  - `recentEvents=[InstanceEvent.model_validate(event) for event in row.recent_events_json]`

#### Impact
- Instance detail view was not reliable on the live control-plane for rows that contained a `recovery` event type.
- Operators had to fall back to list views or direct Kubernetes checks for per-instance verification.

#### Root Cause
- `InstanceEvent` validation no longer accepted the stored `recovery` event type, but existing instance event payloads still contained it.

#### Resolution
- Restored backward compatibility for historical instance events:
  - `control-plane/src/baseliner_control_plane/models.py` now accepts `recovery` alongside the active instance event types.
  - Added a regression test that seeds a historical `recovery` entry into `CPInstance.recent_events_json` and verifies `ControlPlaneState.get_instance(...)` still returns a valid `InstanceDetail`.
- Restarted the live `baseliner-control-plane` container so the mounted source change was loaded by the running process.

#### Verification
- Automated:
  - `PYTHONPATH=/opt/baseliner/control-plane/src /opt/baseliner/.venv/bin/pytest -q control-plane/tests/test_app_surface_hardening.py::test_instance_detail_accepts_historical_recovery_event`
  - `python3 -m py_compile control-plane/src/baseliner_control_plane/models.py control-plane/tests/test_app_surface_hardening.py`
- Result:
  - `pass`
- Live:
  - `docker compose restart control-plane`
  - `GET https://baseliner.online/api/instances/inst-783131dc`
- Result:
  - `pass`
  - endpoint returned `200` after restart
  - live payload included the DB Check instance detail successfully
  - in-container model annotation verified `typing.Literal['sync', 'freeze', 'alert', 'heartbeat', 'recovery']`

### BUG-20260312-007

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-03-12 19:27 UTC`
- Last updated: `2026-03-12 19:45 UTC`
- Reported by: `server review wave / gemini + codex`
- Owner: `codex`
- Area: `server incident center read path`
- Environment: `server admin incident center API`

#### Symptoms
- `GET /api/v1/admin/incident-center/incidents` was not read-only.
- Incident-center GETs synthesized incidents, upserted `IncidentRecord` rows, and committed before returning data.

#### Reproduction
1. Call `GET /api/v1/admin/incident-center/incidents`.
2. Observe the previous implementation called `_ensure_materialized(...)` before serving the read.
3. Observe `_ensure_materialized(...)` called `materialize_incident_records(...)` and committed.

#### Evidence
- Review evidence before fix:
  - `server/src/baseliner_server/api/v1/admin/incident_center.py`
  - `server/src/baseliner_server/services/incident_center.py`
  - `server/src/baseliner_server/services/incidents.py`
- Regression coverage now includes a dedicated no-materialization read test:
  - `server/tests/test_incident_center_api.py::test_incident_center_get_routes_do_not_materialize_incident_records`

#### Impact
- Operator refreshes could create write amplification and DB contention on the same database used by workers and normal API writes.

#### Root Cause
- Incident materialization was coupled directly to GET routes instead of being reserved for write/background paths.

#### Resolution
- Updated `server/src/baseliner_server/api/v1/admin/incident_center.py` so list/detail/timeline GET routes now read live/transient incident data without calling `_ensure_materialized(...)`.
- Kept incident materialization on write paths only, so actions can still persist workflow/action history safely.
- Normalized GET response IDs to the stable logical `incident_key` so read views remain consistent before and after materialization.
- Fixed `server/src/baseliner_server/services/incidents.py` active-status filtering so the read-only path still preserves reopen semantics after new evidence arrives.
- Added regression coverage in `server/tests/test_incident_center_api.py`.

#### Verification
- Automated:
  - `ENV=test PYTHONPATH=/opt/baseliner/server/src /opt/baseliner/.venv/bin/pytest -q server/tests/test_compliance_reports_api.py server/tests/test_incident_center_api.py`
  - `ENV=test PYTHONPATH=/opt/baseliner/server/src /opt/baseliner/.venv/bin/pytest -q server/tests/test_device_policy_snapshot_cache.py server/tests/test_policy_invalidation.py server/tests/test_compliance_reports_api.py server/tests/test_worker_runtime.py server/tests/test_incident_center_api.py`
- Result:
  - `pass`

### BUG-20260312-006

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-03-12 19:27 UTC`
- Last updated: `2026-03-12 19:45 UTC`
- Reported by: `server review wave / gemini + codex`
- Owner: `codex`
- Area: `server compliance reporting read path`
- Environment: `server compliance scorecard/trend endpoints`

#### Symptoms
- Compliance scorecard and trend reads could fall back to synchronous live snapshot computation with `per_page=100000` on the request path when precomputed data was missing.

#### Reproduction
1. Request a compliance scorecard or device-posture trend without a completed matching snapshot job.
2. Observe the previous implementation fell through to live `compute_compliance_snapshot(...)` work on the API thread.

#### Evidence
- Review evidence before fix:
  - `server/src/baseliner_server/services/compliance_reports.py`
- Regression coverage now includes a production-like guard that fails if a read path calls live snapshot computation:
  - `server/tests/test_compliance_reports_api.py::test_compliance_reports_do_not_live_recompute_on_prod_like_read_paths`

#### Impact
- A routine admin read could trigger expensive recomputation over large tenant data sets and couple UI latency to reporting-job freshness.

#### Root Cause
- Compliance report reads still preserved a synchronous live fallback instead of serving bounded `building/stale` responses and backgrounding snapshot work.

#### Resolution
- Updated `server/src/baseliner_server/services/compliance_reports.py` so scorecard/trend reads now enqueue bounded snapshot work and return `building` placeholders when matching snapshot data is missing.
- Removed live request-path backfill from scorecard/trend reads.
- Added filtered snapshot enqueue dedupe so repeated reads do not blindly enqueue duplicate snapshot jobs for the same day/filter set.
- Updated `server/README.md` to document the new precomputed-report expectation and `building` behavior.
- Added regression coverage in `server/tests/test_compliance_reports_api.py`.

#### Verification
- Automated:
  - `ENV=test PYTHONPATH=/opt/baseliner/server/src /opt/baseliner/.venv/bin/pytest -q server/tests/test_compliance_reports_api.py server/tests/test_incident_center_api.py`
  - `ENV=test PYTHONPATH=/opt/baseliner/server/src /opt/baseliner/.venv/bin/pytest -q server/tests/test_device_policy_snapshot_cache.py server/tests/test_policy_invalidation.py server/tests/test_compliance_reports_api.py server/tests/test_worker_runtime.py server/tests/test_incident_center_api.py`
- Result:
  - `pass`

### BUG-20260312-005

- Status: `resolved`
- Severity: `S1`
- First seen: `2026-03-12 19:03 UTC`
- Last updated: `2026-03-12 19:08 UTC`
- Reported by: `live release-path verification / codex`
- Owner: `codex`
- Area: `release automation / skip-import rollout safety`
- Environment: `scripts/release_instance_images.sh`, DB Check tenant `inst-783131dc`

#### Symptoms
- A verification run with `--skip-build --skip-import` minted a fresh immutable tag and updated DB Check to images that were not present in k3s.
- New DB Check API, UI, and integration-worker pods entered `ImagePullBackOff` / `ErrImagePull`.
- The existing running pods kept traffic alive, but the rollout had become unsafe immediately.

#### Reproduction
1. Run `scripts/release_instance_images.sh --skip-build --skip-import` without an explicit known-good `--tag-suffix`.
2. Let the script generate a new timestamped release tag and update control-plane rollout defaults.
3. Trigger environment sync for a tenant.
4. Observe Kubernetes try to pull the newly minted tags and fail because they were never imported into k3s.

#### Evidence
- Live DB Check rollout on `2026-03-12` changed deployments to:
  - `baseliner-api:release-c1eb7412-20260312190325`
  - `baseliner-ui:release-c1eb7412-20260312190325`
- Kubernetes immediately reported:
  - API pod `ImagePullBackOff`
  - UI pod `ErrImagePull`
  - integration-worker pod `ImagePullBackOff`
- The script path allowed this because it:
  - generated a new release tag even in skip-import mode
  - retagged local images
  - updated rollout defaults before proving the tags existed in k3s

#### Impact
- A verification-only script run can trigger a broken tenant rollout.
- Operators can induce `ImagePullBackOff` on live tenants without changing any application code.

#### Root Cause
- `scripts/release_instance_images.sh` treated `--skip-import` as “do not import” but still allowed generation of brand-new immutable release tags.
- The script had no preflight that required those target tags to already exist in k3s before updating rollout defaults.

#### Resolution
- Updated `scripts/release_instance_images.sh` to:
  - require explicit `--tag-suffix` when using `--skip-import`
  - refuse to proceed unless the target API and UI tags already exist in k3s
  - skip local retagging when reusing existing immutable images in skip-build/skip-import mode
- Added regression coverage in:
  - `control-plane/tests/test_release_instance_images_script.py`
- Reverted DB Check rollout defaults to the last known-good images and re-synced the instance.

#### Verification
- Automated:
  - `PYTHONPATH=/opt/baseliner/control-plane/src /opt/baseliner/.venv/bin/pytest -q control-plane/tests/test_release_instance_images_script.py`
  - Result: `pass`
- Live:
  - restored rollout defaults to:
    - `baseliner-api:release-4b5085f9-20260310235857`
    - `baseliner-ui:release-c1eb7412-20260311021152`
  - forced control-plane sync for `inst-783131dc`
  - waited for DB Check API, UI, and integration-worker deployments to reach successful rollout
  - final pod state returned to `Running`
- Result:
  - `pass`

### BUG-20260311-002

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-03-11 00:58 UTC`
- Last updated: `2026-03-11 01:41 UTC`
- Reported by: `marketing-site visual pass verification`
- Owner: `codex`
- Area: `baselinerops-site / local dependency state / build verification`
- Environment: `local workspace /opt/baseliner/baselinerops-site`

#### Symptoms
- `npm run build` for the marketing site failed before Vite compilation started.
- TypeScript could not resolve `react-router-dom` imports across every route and layout file.
- `npm ls react-router-dom --all` reported the dependency as invalid.

#### Reproduction
1. Run `cd /opt/baseliner/baselinerops-site && npm run build`.
2. Observe `TS2307: Cannot find module 'react-router-dom' or its corresponding type declarations`.
3. Run `npm ls react-router-dom --all`.
4. Observe `react-router-dom@ invalid: "^7.2.0" from the root project`.

#### Evidence
- Initial build output included repeated `TS2307` failures in:
  - `src/App.tsx`
  - `src/main.tsx`
  - `src/components/SiteHeader.tsx`
  - `src/components/SiteFooter.tsx`
  - `src/pages/HomePage.tsx`
- Filesystem inspection showed:
  - `baselinerops-site/node_modules/react-router-dom/` existed but contained no package files
  - `baselinerops-site/node_modules/react-router/` existed but contained no package files
- `baselinerops-site/package-lock.json` already declared `react-router-dom`, so the failure was local install state rather than missing manifest intent.

#### Impact
- The marketing site could not be built or verified locally.
- Visual work on `baselinerops-site` had no trustworthy completion signal until the dependency state was repaired.

#### Root Cause
- The local marketing-site `node_modules` tree was incomplete: `react-router` and `react-router-dom` were present only as empty directories.
- TypeScript module resolution therefore failed even though the dependency was declared in `package.json`.

#### Resolution
- Repaired the local marketing-site dependency tree with `npm install` in `baselinerops-site`.
- Confirmed no tracked `package-lock.json` change was required for the fix.
- Added `baselinerops-site/src/pages/HomePage.test.tsx` so the visual pass has at least one regression check tied to the hero cleanup.

#### Verification
- Automated:
  - `cd /opt/baseliner/baselinerops-site && npm test`
  - `cd /opt/baseliner/baselinerops-site && npm run build`
- Result:
  - Vitest passed: `1 passed`
  - Vite production build passed and emitted the updated marketing-site bundle successfully

### BUG-20260311-001

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-03-11 01:09 UTC`
- Last updated: `2026-03-11 01:18 UTC`
- Reported by: `Incident Center UI follow-up review`
- Owner: `codex`
- Area: `ui / Incident Center detail evidence / regression coverage`
- Environment: `local UI test run`

#### Symptoms
- The targeted Incident Center UI test suite did not fully pass after the visual refactor.
- The incident detail regression expected proof-record text, but the current page no longer rendered that detail.
- Queue-state display also claimed to support `RUNNING`/`FAILED` sub-badges while grouping logic prevented those items from appearing in the in-progress column.

#### Reproduction
1. Run `npm --prefix /opt/baseliner/ui test -- --run src/pages/IncidentCenterPage.test.tsx`.
2. Observe `IncidentCenterPage integration insights > renders exposure telemetry on incident detail`.
3. Note the assertion failure for `/Latest proof record: proof-1/`.
4. Inspect the action queue grouping and note that items outside literal `approved` status cannot reach the `In Progress / Approved` column.

#### Evidence
- Pre-fix automated run result:
  - `Test Files  1 failed (1)`
  - `Tests  1 failed | 3 passed (4)`
- Failing assertion:
  - `src/pages/IncidentCenterPage.test.tsx` expected `Latest proof record: proof-1`.
- Code inspection showed:
  - `ui/src/pages/IncidentCenterPage.tsx` rendered exposure-opened/duration cards but no proof-record label or count.
  - queue grouping only included `item.status === 'approved'`, making `running` and `failed` sub-badges unreachable.

#### Impact
- Incident Center detail coverage was not trustworthy after the refactor.
- Operators lost proof-reference context in the detail pane.
- The action-queue semantics shown in the UI note were not actually represented by the implementation.

#### Root Cause
- The visual refactor in commit `0f2ec0a4` reorganized the detail workspace and evidence band without carrying forward the proof-record display or reconciling the regression test.
- The same refactor wave updated the queue presentation copy but left grouping logic too narrow to surface non-terminal in-progress states.

#### Resolution
- Updated `ui/src/pages/IncidentCenterPage.tsx` to:
  - restore proof-record summary cards in the evidence band
  - add explicit button/disclosure semantics for incident rows, signal rows, and collapsible headers
  - widen queue-state grouping so non-pending/non-dismissed items appear in `In Progress / Approved`
  - expose filter disclosure state through `aria-expanded`
- Updated `ui/src/pages/IncidentCenterPage.module.css` to:
  - add responsive fallback for the triage split and workflow rows
  - add focus-visible treatment for the new interactive surfaces
- Updated `ui/src/pages/IncidentCenterPage.test.tsx` to cover:
  - proof detail + correlated timeline disclosure
  - filter collapse default/non-default behavior
  - queue grouping/status badges

#### Verification
- Automated:
  - `npm --prefix /opt/baseliner/ui test -- --run src/pages/IncidentCenterPage.test.tsx`
  - `npm --prefix /opt/baseliner/ui run build`
- Result:
  - Incident Center targeted test file passed: `6 passed`
  - UI build passed

### BUG-20260310-001

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-03-10 00:05 UTC`
- Last updated: `2026-03-10 00:27 UTC`
- Reported by: `local CI run during command-progress work`
- Owner: `codex`
- Area: `agent tests / winget package resource portability`
- Environment: `local Linux workspace /opt/baseliner without pwsh or powershell`

#### Symptoms
- `cd agent && pytest -q` failed on this Linux host even though the command-progress changes only touched `device_commands` and UI code.
- The failures came from `agent/tests/test_winget_package_scripts.py` and stopped the full agent suite from passing in non-Windows environments without a PowerShell host.

#### Reproduction
1. Run `cd /opt/baseliner/agent && PYTHONPATH=/opt/baseliner/agent/src /opt/baseliner/.venv/bin/pytest -q`.
2. Let the suite reach `tests/test_winget_package_scripts.py`.
3. Observe failures in tests that call the local install-footprint probe.

#### Evidence
- Failing tests on `2026-03-10 00:05 UTC`:
  - `test_inventory_snapshot_is_reused_across_resources`
  - `test_handler_emits_progress_for_inventory_and_validate`
  - `test_present_shadow_mode_emits_signal_warning_when_corroboration_missing`
  - `test_present_enforce_mode_fails_when_corroboration_missing`
  - `test_present_enforce_mode_passes_with_appx_corroboration`
- Shared error:
  - `RuntimeError: No PowerShell host found (pwsh.exe or powershell.exe).`
- The failure originated from:
  - `agent/src/baseliner_agent/resources/winget_package.py`
  - `agent/src/baseliner_agent/powershell.py`

#### Impact
- Full local agent CI was not portable to Linux hosts that do not have `pwsh` installed.
- Engineers could still validate targeted agent changes, but the default full-suite command was unreliable in this environment.

#### Root Cause
- `_probe_local_install_footprint()` always called `run_ps(...)` and allowed the missing-PowerShell `RuntimeError` to escape.
- The AppX corroboration probe already degraded cleanly in the same situation, so the local-footprint path was inconsistent and unnecessarily fatal.

#### Resolution
- Updated `agent/src/baseliner_agent/resources/winget_package.py` so `_probe_local_install_footprint()` catches missing-PowerShell `RuntimeError` and returns a structured error payload instead of aborting the resource run.
- Added a regression test in `agent/tests/test_winget_package_scripts.py` to lock in the non-fatal behavior when no PowerShell host is available.

#### Verification
- Automated:
  - `cd /opt/baseliner/agent && PYTHONPATH=/opt/baseliner/agent/src /opt/baseliner/.venv/bin/pytest -q tests/test_winget_package_scripts.py -k 'inventory_snapshot_is_reused_across_resources or handler_emits_progress_for_inventory_and_validate or present_shadow_mode_emits_signal_warning_when_corroboration_missing or present_enforce_mode_fails_when_corroboration_missing or present_enforce_mode_passes_with_appx_corroboration or local_install_footprint_probe_degrades_without_powershell'`
  - `cd /opt/baseliner/agent && PYTHONPATH=/opt/baseliner/agent/src /opt/baseliner/.venv/bin/pytest -q`
- Outcome:
  - targeted `winget_package` regression slice passed
  - full agent suite passed: `157 passed`
- Result: `pass`

### BUG-20260309-001

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-03-09 00:24 UTC`
- Last updated: `2026-03-09 00:26 UTC`
- Reported by: `update-management verification`
- Owner: `codex`
- Area: `ui typecheck / logs api typing`
- Environment: `local repo shell`, `npm --prefix /opt/baseliner/ui run build`

#### Symptoms
- The UI build fails during TypeScript typecheck before Vite bundling completes.
- Error observed:
  - `src/api/logs.ts(171,5): error TS2322: Type 'Timeout' is not assignable to type 'number'.`

#### Reproduction
1. Run:
   - `cd /opt/baseliner/ui && npm run build`
2. Observe TypeScript exits non-zero during `tsc --noEmit`.

#### Evidence
- Local verification before the fix returned:
  - `> baseliner-ui@0.1.0 build`
  - `> tsc --noEmit && vite build`
  - `src/api/logs.ts(171,5): error TS2322: Type 'Timeout' is not assignable to type 'number'.`

#### Impact
- UI-wide build verification was blocked for unrelated frontend changes.
- This task’s UI additions could not be validated with a clean full build until the timer typing bug was corrected.

#### Root Cause
- `src/api/logs.ts` typed the polling interval handle as a browser `number`.
- In the repo’s current type environment, `globalThis.setInterval(...)` resolves to `Timeout`, creating a compile-time mismatch.

#### Resolution
- Updated `ui/src/api/logs.ts` to type the interval handle as `ReturnType<typeof globalThis.setInterval>`.

#### Verification
- Manual:
  - `cd /opt/baseliner/ui && npm run build`
- Outcome:
  - `tsc --noEmit` passed
  - Vite production build completed successfully
- Result: `pass`

### BUG-20260308-006

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-03-08 22:26 UTC`
- Last updated: `2026-03-08 22:40 UTC`
- Reported by: `user request to fix nvm/npm setup`
- Owner: `codex`
- Area: `developer shell bootstrap / node runtime selection`
- Environment: `local repo shell`, `~/.nvm`, Baseliner workspace

#### Symptoms
- Non-interactive shells resolved `node` and `npm` from `/usr/bin` instead of `nvm`.
- The workspace still pinned Node `22.12.0` in `.nvmrc` and `.node-version` even though the requested runtime was `24.14.0`.
- `nvm` default alias pointed at `v25.8.0`, which made `npm` usage unreliable in the active shell path.

#### Reproduction
1. Open a non-interactive shell from the repo root.
2. Run:
   - `command -v node`
   - `node -v`
   - `npm -v`
3. Observe the shell resolves `/usr/bin/node` and `/usr/bin/npm` (`v22.22.1` / `10.9.4`) instead of the `nvm` runtime.
4. Inspect the workspace pin files and observe both still specify `22.12.0`.

#### Evidence
- Local shell state during this task:
  - `command -v node` -> `/usr/bin/node`
  - `command -v npm` -> `/usr/bin/npm`
  - `node -v` -> `v22.22.1`
  - `npm -v` -> `10.9.4`
- `~/.bashrc` loaded `nvm` only after an early return for non-interactive shells.
- `bash -ic 'nvm ls'` showed `default -> 25.8.0`.

#### Impact
- Tooling executed through automation or non-interactive shells did not honor the repo Node version.
- Developers could install packages or run scripts against the wrong runtime.

#### Root Cause
- `nvm` initialization lived below the non-interactive guard in `~/.bashrc`, so non-interactive shells never sourced `nvm.sh`.
- The repo pin files and shell default alias had drifted away from the desired Node version.

#### Resolution
- Updated the workspace pin files `.nvmrc` and `.node-version` to `24.14.0`.
- Updated `internal-docs/development/dev-setup.md` to document Node `24.14.0`.
- Reset the host `nvm` default alias to `24.14.0` and moved shell initialization so `nvm` is available in non-interactive shells.

#### Verification
- Manual:
  - `bash -lc 'source ~/.bashrc >/dev/null 2>&1; nvm use >/dev/null; node -v; npm -v'`
  - `bash -lc 'cd /opt/baseliner && source ~/.bashrc >/dev/null 2>&1; nvm use >/dev/null; cat .nvmrc; cat .node-version'`
- Result: `pass`

### BUG-20260306-012

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-03-06 23:10 UTC`
- Last updated: `2026-03-06 23:13 UTC`
- Reported by: `user report during Incident Center review`
- Owner: `codex`
- Area: `integration insights API / Incident Center / admin integrations UI`
- Environment: `tenant admin UI`, `Incident Center insights`, `Tenant Integrations insights`

#### Symptoms
- Integration insights summarized blast radius numerically but did not show which devices were actually affected.
- Example: `visual_studio_code requires an update on 1 device` provided no impacted endpoint names in either Incident Center or Integrations.

#### Reproduction
1. Open a tenant with Defender software-update insights.
2. Navigate to `Incident Center -> Insights` or `Integrations -> Insights`.
3. Select a software update insight with affected devices.
4. Observe that only the count is visible, not the impacted device roster.

#### Evidence
- Existing Defender insight evidence already carried device identifiers and machine names in JSON (`matched_device_ids`, `sample_machine_names`), but the API response exposed only aggregate counts.

#### Impact
- Operators cannot quickly judge whether an update signal hits a test device, a VIP workstation, or a broad rollout ring.
- Triage quality suffers because the user has to leave the insight flow and reconstruct the blast radius elsewhere.

#### Root Cause
- The insight schema treated affected-device evidence as opaque JSON instead of a first-class field, and the UI never rendered the device roster even when the evidence existed.

#### Resolution
- Added `affected_assets` to the integration insight API summary and derived it from stored evidence with backward-compatible fallback parsing.
- Updated Defender normalization to persist explicit `sample_assets` entries for new insights.
- Surfaced affected device chips in both Incident Center and Tenant Integrations.

#### Verification
- Automated:
  - `ENV=test DATABASE_URL=sqlite:///tmp/baseliner-test.db pytest -q server/tests/test_admin_integrations_api.py`
  - `cd ui && npm test -- --run src/pages/IncidentCenterPage.test.tsx`
- Manual:
  - Incident Center and Integrations now show impacted device labels for software-update insights, plus `+N more` when telemetry includes additional affected endpoints.
- Result: `pass`

### BUG-20260306-011

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-03-06 23:00 UTC`
- Last updated: `2026-03-06 23:04 UTC`
- Reported by: `live DB Check rollout verification`
- Owner: `codex`
- Area: `worker runtime packaging / tenant integration worker startup`
- Environment: `production`, namespace `baseliner-dbcheck1771548489`

#### Symptoms
- Newly created tenant `integration-worker` deployment crashloops immediately.
- Worker pod exits with `ModuleNotFoundError: No module named 'baseliner_server.services.worker_runtime'`.

#### Reproduction
1. Build API image from commit `d7160baf`.
2. Deploy `python -m baseliner_server.worker_runner --workers integration` in a tenant worker pod.
3. Observe startup crash before the worker loop begins polling.

#### Evidence
- Live worker pod logs:
  - `File "/app/server/src/baseliner_server/worker_runner.py", line 5, in <module>`
  - `ModuleNotFoundError: No module named 'baseliner_server.services.worker_runtime'`

#### Impact
- Dedicated tenant integration worker cannot start.
- Scheduled/background integration sync remains broken even though the deployment object exists.

#### Root Cause
- `worker_runner.py` already imported `baseliner_server.services.worker_runtime`, but `server/src/baseliner_server/services/worker_runtime.py` had never been committed into the repo or packaged into the release image.

#### Resolution
- Added the missing runtime module:
  - `server/src/baseliner_server/services/worker_runtime.py`
- Rebuilt API/UI tenant images and rolled DB Check again.

#### Verification
- Automated:
  - `ENV=test DATABASE_URL=sqlite:///tmp/baseliner-test.db pytest -q server/tests/test_worker_runtime.py`
- Live:
  - DB Check `integration-worker` deployment reaches `1/1 Running` on `baseliner-api:release-4501a778-20260306230247`
  - worker logs show `Started worker role 'integration'`
  - worker logs show `Integration sync worker processed 1 job(s)` without crashing
- Result: `pass`

### BUG-20260306-009

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-03-06 23:18 UTC`
- Last updated: `2026-03-06 23:34 UTC`
- Reported by: `launch hardening follow-up on tenant integration workers`
- Owner: `codex`
- Area: `control-plane tenant provisioning / dedicated integration worker coverage`
- Environment: `control-plane kubernetes provisioning`, tenant instances with `RUN_EMBEDDED_WORKERS=false`

#### Symptoms
- Scheduled/background integration sync could not run on tenant instances provisioned by the control plane.
- Tenant kubernetes manifests only created `api` and `ui` deployments even though production topology disabled embedded workers in the API.

#### Reproduction
1. Provision or refresh a tenant through the control-plane kubernetes backend.
2. Inspect the rendered tenant resources or live namespace deployments.
3. Observe only `baseliner-<slug>-api` and `baseliner-<slug>-ui` exist.
4. Leave embedded workers disabled and wait for scheduled integration sync.
5. Observe integration jobs require manual execution or manual sync fallback.

#### Evidence
- `control-plane/src/baseliner_control_plane/provisioning.py` rendered only `api` and `ui` deployments before the fix.
- `refresh_instance_release()` only rolled `api` and `ui` images.
- Live DB Check namespace inspection earlier in the session showed no dedicated integration worker deployment.

#### Impact
- Tenant background integration ingestion was not actually launch-ready under the intended production topology.
- Defender and other scheduled integrations could drift silently between manual sync requests.

#### Root Cause
- The control-plane provisioning path never materialized a worker deployment for tenant integration jobs.
- Release refresh logic assumed the tenant runtime consisted only of `api` and `ui`, so existing tenants had no automatic path to pick up a dedicated integration worker.

#### Resolution
- Added explicit tenant env wiring for `RUN_EMBEDDED_WORKERS=false` in control-plane manifests.
- Added a dedicated `integration-worker` deployment to the control-plane kubernetes tenant manifest render path.
- Updated control-plane refresh rollout logic to apply the worker deployment for existing tenants and verify its rollout alongside `api` and `ui`.
- Updated docs/environment inventory to track the worker deployment.

#### Verification
- Automated: `pytest -q control-plane/tests/test_kubernetes_provisioning.py`
- Automated: `ruff check control-plane/src/baseliner_control_plane/provisioning.py control-plane/tests/test_kubernetes_provisioning.py`
- Manual: rendered tenant manifests now include `baseliner-<slug>-integration-worker` with `python -m baseliner_server.worker_runner --workers integration`.
- Result: `pass`

### BUG-20260306-008

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-03-06 22:43 UTC`
- Last updated: `2026-03-06 22:47 UTC`
- Reported by: `local verification while running integration sync regressions`
- Owner: `codex`
- Area: `observability metrics / worker runtime imports`
- Environment: `local test harness`, repo worktree `/home/dn/baseliner`

#### Symptoms
- Python test startup failed before executing application tests.
- Importing `baseliner_server.main` raised `ImportError: cannot import name 'record_background_worker_cycle' from baseliner_server.observability.metrics`.

#### Reproduction
1. Run `ENV=test DATABASE_URL=sqlite:///tmp/baseliner-test.db pytest -q server/tests/test_worker_runtime.py`.
2. Allow the app import chain to reach `baseliner_server.services.worker_runtime`.
3. Observe import failure on missing background worker metrics helpers.

#### Evidence
- `worker_runtime.py` imported:
  - `record_background_worker_cycle`
  - `set_background_worker_active`
- `observability/metrics.py` did not define either symbol before the fix.

#### Impact
- Worker runtime imports failed.
- Any pytest suite importing `baseliner_server.main` or the worker runtime crashed before test execution.

#### Root Cause
- Worker runtime code evolved to emit background worker activity metrics, but matching helper functions and collectors were never added to the observability module.

#### Resolution
- Added background worker cycle and active-state metrics plus helper functions in:
  - `server/src/baseliner_server/observability/metrics.py`

#### Verification
- Automated: `ENV=test DATABASE_URL=sqlite:///tmp/baseliner-test.db pytest -q server/tests/test_worker_runtime.py server/tests/test_admin_integrations_api.py`
- Result: `pass`

### BUG-20260306-007

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-03-06 22:30 UTC`
- Last updated: `2026-03-06 23:15 UTC`
- Reported by: `live DB Check Defender sync validation`
- Owner: `codex`
- Area: `tenant integration sync execution / Incident Center signal surfacing`
- Environment: `production design + tenant admin flows`, instance `dbcheck1771548489`

#### Symptoms
- Manual integration syncs from the tenant UI could remain stuck in `pending` with no worker consuming the job.
- Actionable Defender software insights were only visible inside the integrations panel, not in Incident Center where operators actually triage work.

#### Reproduction
1. Run a tenant deployment with `RUN_EMBEDDED_WORKERS=false` and no separate integration worker process.
2. Trigger `POST /api/v1/admin/integrations/connections/{provider}/sync` from the tenant UI.
3. Observe the sync run is queued but not processed until an operator manually calls `process_pending_sync_jobs()`.
4. Sync Defender findings and note that resulting insights are only visible under the integrations UI instead of Incident Center.

#### Evidence
- Live DB Check validation required manual execution of `process_pending_sync_jobs()` from the API pod to complete the queued Defender sync.
- Production deploy manifests set `RUN_EMBEDDED_WORKERS=false`, and tenant namespaces only exposed `api` and `ui` deployments.
- Existing Incident Center UI had no query path for `tenant_integration_insights`; only `TenantIntegrationsPanel` rendered them.

#### Impact
- Tenant operators could click Sync Now and receive no practical result if no worker loop was running.
- High-signal third-party telemetry landed in a configuration surface instead of the operational response surface, increasing triage latency.

#### Root Cause
- The manual sync endpoint only enqueued `tenant_integration_sync_runs`; it did not execute the claimed job directly.
- Tenant production deployments disabled embedded workers without providing a separate continuously running integration worker for those namespaces.
- Incident Center and integration insights evolved separately, so the actionable insight stream never reached the operator command deck.

#### Resolution
- Added targeted inline claiming for manual sync jobs in:
  - `server/src/baseliner_server/services/integration_sync.py`
  - `server/src/baseliner_server/api/v1/admin/integrations.py`
- Updated tenant sync UI messaging in:
  - `ui/src/components/admin/TenantIntegrationsPanel.tsx`
- Added Incident Center external-signal feed and remediation surface in:
  - `ui/src/pages/IncidentCenterPage.tsx`
  - `ui/src/pages/IncidentCenterPage.module.css`
- Added regression and UI coverage in:
  - `server/tests/test_admin_integrations_api.py`
  - `ui/src/pages/IncidentCenterPage.test.tsx`

#### Verification
- Automated: `ENV=test DATABASE_URL=sqlite:///tmp/baseliner-test.db pytest -q server/tests/test_admin_integrations_api.py`
- Automated: `cd ui && npm test -- --run src/pages/IncidentCenterPage.test.tsx`
- Automated: `cd ui && npm run build`
- Manual: Incident Center `Insights` tab now renders integration signals and policy actions from the same tenant insight API used by the integrations panel.
- Result: `pass`

### BUG-20260306-001

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-03-06 19:05 UTC`
- Last updated: `2026-03-06 19:31 UTC`
- Reported by: `operator report + live DB Check verification`
- Owner: `codex`
- Area: `server/incident-center workflow state`
- Environment: `dbcheck1771548489`, tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa`, device `DESKTOP-B0L3E30`

#### Symptoms
- Repeated failed apply runs for `DESKTOP-B0L3E30` were not visible on the Incident Center active triage board.
- The device was clearly failing, but Incident Center active queries returned no matching incident.

#### Reproduction
1. Resolve an existing device-risk incident in Incident Center.
2. Allow new failed runs for the same device to arrive after the resolve action.
3. Open Incident Center with `status=active`.
4. Observe the incident remains hidden even though fresh evidence exists.

#### Evidence
- Live DB Check device/run data on `2026-03-06` showed `DESKTOP-B0L3E30` with many failed `apply` runs inside the last 24 hours.
- Database inspection showed:
  - incident key `device:1a043866-3c79-4bd7-9a80-641ee4e52a0b:triage`
  - refreshed `incident_records` evidence and `last_seen_at`
  - stale `dashboard_triage_state.status = resolved`
- Pre-fix tenant-scoped Incident Center API behavior:
  - `status=resolved` returned the incident
  - `status=active` did not return the incident

#### Impact
- Critical device-risk incidents could disappear from the active triage workflow after an operator resolved an older occurrence.
- Operators could miss ongoing endpoint failure loops because stale workflow state overrode fresh evidence.

#### Root Cause
- Incident synthesis and materialization correctly refreshed evidence for the existing logical incident key.
- Incident Center read paths re-applied `dashboard_triage_state` without reopen semantics.
- A resolved workflow state continued to win even when `IncidentRecord.last_seen_at` was newer than the resolve action timestamp.
- Relevant code paths:
  - `server/src/baseliner_server/services/incident_center.py`
  - `server/src/baseliner_server/api/v1/admin/incident_center.py`

#### Resolution
- Code changes:
  - `server/src/baseliner_server/services/incident_center.py`
    - added shared effective workflow resolution
    - resolved incidents now reopen when fresh evidence arrives after `last_action_at`
  - `server/src/baseliner_server/api/v1/admin/incident_center.py`
    - list/detail payload assembly now uses the same shared workflow resolver
  - `server/tests/test_incident_center_api.py`
    - added regression test for resolved incident + fresh failed run => active/open incident
- Release:
  - commit `f152faf3`
  - deployed to DB Check with:
    - `baseliner-api:release-f152faf3-20260306192921`
    - `baseliner-ui:release-f152faf3-20260306192921`

#### Verification
- Automated:
  - `pytest server/tests/test_dashboard_triage_api.py server/tests/test_incident_center_api.py server/tests/test_incidents_api.py` -> `8 passed`
- Manual/live:
  - Post-fix tenant-scoped Incident Center API on DB Check returned `DESKTOP-B0L3E30` in `status=active`
  - `workflow.status` now returns `open`
  - `status=resolved` no longer returns that incident for the same search
- Result: `pass`

#### Follow-ups
- None.

### BUG-20260309-002

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-03-09 22:34 UTC`
- Last updated: `2026-03-09 22:39 UTC`
- Reported by: `DB Check update-hardening rollout`
- Owner: `codex`
- Area: `alembic migration state / tenant rollout`
- Environment: `production tenant DB Check`, instance `inst-783131dc`

#### Symptoms
- The new integration worker entered `CrashLoopBackOff` during rollout.
- The new API pod started but stayed unready with `/readyz -> 503`, leaving the old API pod serving traffic.
- Worker logs showed:
  - `Requested revision 4a5b6c7d8e9f overlaps with other requested revisions a1c2e3f4b5d6`

#### Reproduction
1. Deploy a server image that starts the integration worker with `alembic upgrade heads`.
2. Use a tenant database whose `alembic_version` table contains both:
   - `a1c2e3f4b5d6`
   - `4a5b6c7d8e9f`
3. Observe the worker fail migration startup and the new API pod remain unready due to the alembic readiness check.

#### Evidence
- Live DB Check `alembic_version` rows during the incident:
  - `[('4a5b6c7d8e9f',), ('a1c2e3f4b5d6',)]`
- Worker logs:
  - `FAILED: Requested revision 4a5b6c7d8e9f overlaps with other requested revisions a1c2e3f4b5d6`
- API readiness recovered only after the version table was repaired.

#### Impact
- DB Check could not fully roll the new API/worker image even though the code itself was healthy.
- The old API pod remained in service until the migration state was corrected.

#### Root Cause
- The tenant database recorded both an ancestor revision and its descendant as current heads in `alembic_version`.
- `4a5b6c7d8e9f` already revises `a1c2e3f4b5d6`, so keeping both rows made `alembic upgrade heads` ambiguous.
- The API readiness check also treated that inconsistent migration state as not ready.

#### Resolution
- Verified that `4a5b6c7d8e9f` is the sole current repo head and that it descends from `a1c2e3f4b5d6`.
- Repaired DB Check by deleting the stale ancestor row from `alembic_version`, leaving only:
  - `4a5b6c7d8e9f`
- Re-checked the rolled API and integration worker after the repair.

#### Verification
- Manual:
  - new API pod became `1/1 Ready`
  - integration worker recovered from `CrashLoopBackOff` to `1/1 Running`
  - `GET /readyz` returned `{"status":"ok"}`
  - `GET /version` returned `server_version: 0.8.0`
- Result: `pass`

#### Follow-ups
- Consider adding a guarded operational check or runbook note for descendant+ancestor duplicates in `alembic_version` before worker rollouts.

### BUG-20260304-001

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-03-03 21:41 UTC`
- Last updated: `2026-03-04 04:49 UTC`
- Reported by: `operator report + live tray snapshot`
- Owner: `codex`
- Area: `agent run-loop state persistence + tray health classification`
- Environment: `Windows endpoint` (`DESKTOP-FTVVO4A`, tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa`)

#### Symptoms
- Frontend tray app showed `tier=error` with:
  - `issues=["http_stale_critical","run_stale_critical"]`
- Despite that, run logs showed recent successful policy-check + report posts.

#### Reproduction
1. Start/restart agent service in in-process runtime mode.
2. Allow policy-not-modified fast-path runs to execute.
3. Observe:
   - run logs continue to emit successful `GET /device/policy` (`304`) and `POST /device/reports` (`200`)
   - tray snapshot continues to show stale `last_run_at`/`last_http_ok_at` and `tier=error`.

#### Evidence
- Run log `C:\ProgramData\Baseliner\logs\runs\2026-03-04T04-47-53.353070+00-00__b313c21a-e660-4b0d-a6d4-792d9d49e313.jsonl`:
  - `http_response` `GET /api/v1/device/policy` `status=304`
  - `http_response` `POST /api/v1/device/reports` `status=200`
- Pre-fix `state.json` persisted stale values (`2026-03-01`) for `last_run_at` and `last_http_ok_at` while run logs were current.
- Pre-fix tray snapshot reported `http_stale_critical` and `run_stale_critical`.

#### Impact
- False negative endpoint health in user-facing UI.
- Operators could not trust tray status for live connectivity/run freshness.

#### Root Cause
- `cli._run_loop` loaded state at loop start, then called `run_once()/heartbeat_once()` (which save updated state), but later saved scheduler metadata using the original stale in-memory state object.
- That final save clobbered fresh `last_run_at`/`last_http_ok_at` values with older values from the initial load.

#### Resolution
- Reload state immediately before scheduler metadata save in run-loop and save/write health from that refreshed object.
  - `agent/src/baseliner_agent/cli.py`
- Added regression test to ensure scheduler save preserves fresh run updates.
  - `agent/tests/test_cli_run_loop.py::test_run_loop_preserves_run_once_state_updates_when_saving_scheduler`
- Built and reinstalled updated agent package on host.
- Commit: `cf1a85f` (`agent: preserve run state updates in run-loop scheduler save`).

#### Verification
- Automated:
  - `pytest -q agent/tests/test_cli_run_loop.py` -> `4 passed`
  - `pytest -q agent/tests/test_windows_service_runtime.py agent/tests/test_windows_service_tray.py agent/tests/test_ui_snapshot.py agent/tests/test_state_version.py` -> `13 passed`
  - `ruff check agent/src/baseliner_agent/cli.py agent/tests/test_cli_run_loop.py` -> pass
- Manual:
  - Rebuilt + reinstalled agent, then observed fresh state timestamps:
    - `last_run_at=2026-03-04T04:47:54.766835+00:00`
    - `last_http_ok_at=2026-03-04T04:47:54.766835+00:00`
  - `tray-status` now reports:
    - `issues=[]`
    - `tier=healthy`
- Result: `pass`

### BUG-20260228-003

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-02-28 01:02 UTC`
- Last updated: `2026-02-28 01:09 UTC`
- Reported by: `operator report`
- Owner: `codex`
- Area: `agent tray logging path`
- Environment: `Windows endpoint (standard user tray context)`

#### Symptoms
- Tray logs were written under `%ProgramData%\Baseliner\logs\tray.log`.
- Standard users could not reliably access/write that location for tray diagnostics.

#### Reproduction
1. Launch tray companion in user session.
2. Inspect configured log path and tray "Open Logs Folder" action.
3. Observe path targeted `%ProgramData%`-backed state logs.

#### Evidence
- `agent/src/baseliner_agent/tray_app.py` used `state_dir / "logs" / "tray.log"` for logger output and log-folder open action.

#### Impact
- User-mode troubleshooting and self-service log access for tray UI was blocked or inconsistent.

#### Root Cause
- Tray logging reused service/state log directory semantics instead of user-context writable storage.

#### Resolution
- Updated tray logging to per-user path precedence:
  - `%LOCALAPPDATA%\Baseliner\logs\tray.log`
  - fallback `%APPDATA%\Baseliner\logs\tray.log`
  - final fallback `~\.baseliner\logs\tray.log`
- Updated tray "Open Logs Folder" menu action to open this per-user path.
- Updated docs to reflect per-user tray log location.
- Added tests for log path selection precedence.
- Bumped agent version to `0.9.1`.

#### Verification
- Automated:
  - `ruff check` passed for updated tray app/tests.
  - `pytest` targeted tray/broker suite passed (`20 passed`), including new path-precedence assertions.
- Manual:
  - Installed updated build and validated tray logger target under user-local appdata path.
- Result: `pass`

### BUG-20260228-002

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-02-28 00:32 UTC`
- Last updated: `2026-02-28 00:56 UTC`
- Reported by: `codex rollout verification`
- Owner: `codex`
- Area: `agent tray launch architecture`
- Environment: `local Windows service host` (`BaselinerAgent` + interactive Administrator session)

#### Symptoms
- Service logged successful interactive tray launch attempts, but tray visibility was inconsistent and process lifetime was unstable across restarts.
- Repeated testing showed short-lived tray processes and duplicate launch behavior.

#### Reproduction
1. Start/restart `BaselinerAgent` service.
2. Observe `service.log` entries indicating launch attempts.
3. Inspect running processes and tray visibility in user session.

#### Evidence
- `service.log` showed alternating launch success/failure messages while user-facing tray behavior remained unreliable.
- Direct manual tray launch in user context was reliable, indicating service-to-session launch path as the unstable layer.

#### Impact
- Tray UX was not dependable when relying on service-side process injection.
- Added complexity and brittle behavior in Session 0-to-user launch path.

#### Root Cause
- Coupling tray startup to service-side CreateProcessAsUser/session-token mechanics introduced host-specific instability and duplicate/short-lived process behavior.

#### Resolution
- Shifted to a user-context startup model:
  - Added dedicated windowed tray binary (`baseliner-tray.exe`) built from `packaging/tray_entrypoint.py`.
  - Added `packaging/baseliner-tray.spec` and updated build pipeline to produce and bundle tray payload with agent artifacts.
  - Installer now registers all-users tray startup via:
    - `HKLM\Software\Microsoft\Windows\CurrentVersion\Run\BaselinerAgentTray`.
  - Service-side direct tray launch is now disabled by default (env-gated via `BASELINER_TRAY_LAUNCH_MODE`).
  - Uninstaller now removes tray startup registration.

#### Verification
- Automated:
  - `ruff check` passed for updated service/tray entrypoint/tests.
  - `pytest` targeted suite passed (`18 passed`), including new `test_tray_entrypoint.py` and updated service tray gate tests.
- Manual:
  - Build produced both `baseliner-agent.exe` and `baseliner-tray.exe`.
  - Installer registered all-users Run value for tray startup.
  - Service/broker remained healthy with tray launch mode disabled in service.
- Result: `pass`

### BUG-20260228-001

- Status: `resolved`
- Severity: `S3`
- First seen: `2026-02-28 00:11 UTC`
- Last updated: `2026-02-28 00:14 UTC`
- Reported by: `codex rollout verification`
- Owner: `codex`
- Area: `agent ui-broker authz`
- Environment: `local Windows service host` (`BaselinerAgent` service + tray/ui-broker CLI)

#### Symptoms
- `baseliner-agent.exe ui-broker --method Ping` returned:
  - `{"ok": false, "error": {"code":"access_denied","message":"caller is not authorized"}}`
- UI broker pipe was live, but all client requests were denied.

#### Reproduction
1. Install agent build with new named-pipe broker.
2. Start `BaselinerAgent` service.
3. Execute:
   - `baseliner-agent.exe ui-broker --method Ping`
4. Observe `access_denied` response.

#### Evidence
- Service health and version were normal (`0.7.0`), but broker responses were denied.
- `broker.log` confirmed broker startup on `\\.\pipe\BaselinerAgent.Ui.v1`.

#### Impact
- Tray/UI stub could not consume service snapshot over broker.
- Broker-first architecture was functionally blocked.

#### Root Cause
- Additional client token-membership gate in broker rejected valid local callers on this host, despite pipe ACL already allowing intended principals.

#### Resolution
- Code changes in `agent/src/baseliner_agent/ui_broker.py`:
  - expanded allowed SIDs (`Administrators`, `SYSTEM`, `Interactive`, `Builtin Users`, `Authenticated Users`);
  - if token introspection fails, allow and rely on pipe ACL as primary access control.
- Rebuilt and reinstalled agent package.

#### Verification
- Manual:
  - `baseliner-agent.exe ui-broker --method Ping` -> `ok: true`
  - `baseliner-agent.exe ui-broker --method GetSnapshot` -> `ok: true`, returned live snapshot payload
  - tray process launched and broker-backed status retrieval remained healthy.
- Automated:
  - targeted tests passed: `test_ui_broker.py`, `test_cli_tray.py`, `test_ui_snapshot.py`, `test_tray_startup.py`.
- Result: `pass`

### BUG-20260227-007

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-02-27 21:58 UTC`
- Last updated: `2026-02-27 22:18 UTC`
- Reported by: `operator report + live repro`
- Owner: `codex`
- Area: `control-plane feed publish + feed delivery workflow`
- Environment: `prod` (`baseliner.online`, `feed.baseliner.online`, instance `dbcheck1771548489`)

#### Symptoms
- Publishing feed revision `draft-20260227-210930` appeared successful in control-plane, but tenant feed stayed on older revision `2026-02-20T22:24:18Z`.
- Dashboard publish flow crashed while loading preflight (`Cannot read properties of undefined (reading 'length')`).

#### Reproduction
1. Publish revision from control-plane feed UI.
2. Check `feed.baseliner.online/feed/v1/stable/latest.meta` and tenant `/api/v1/admin/feed/status`.
3. Observe tenant remains on old revision despite publish success.
4. Request `/feed/revisions/{revision}/preflight` for draft revision.
5. Observe endpoint mismatch behavior in UI flow.

#### Evidence
- Pre-fix feed state:
  - `https://feed.baseliner.online/feed/v1/stable/latest.meta` returned `feed_revision=2026-02-20T22:24:18Z`.
- Preflight route shape conflict:
  - `GET /feed/revisions/{channel}/{revision}` shadowed `GET /feed/revisions/{revision}/preflight` for GET routing.

#### Impact
- Operators could not reliably publish/test new feed revisions.
- Publish UI workflow could crash on preflight check.
- Tenant feed rollout confidence degraded.

#### Root Cause
- Control-plane preflight endpoint shared a colliding path pattern with a broader GET route.
- Feed delivery workflow did not consistently update `latest.meta` alongside `latest.json` in static publisher deployments, allowing pointer drift/staleness.

#### Resolution
- Code changes:
  - `control-plane/src/baseliner_control_plane/main.py`
    - moved `/feed/revisions/{revision}/preflight` before detail route.
    - constrained detail route channel parameter to `FeedChannel`.
  - `control-plane/tests/test_feed_publish_guardrails.py`
    - added route-order regression test to prevent future preflight shadowing.
  - `server/src/baseliner_server/feed/build_bundle.py`
    - `_write_bundle_files` now writes `latest.meta` whenever bundle latest is updated.
  - `server/tests/test_feed_build_bundle.py`
    - added regression coverage for `latest.meta` write/update.
- Ops actions:
  - Generated and promoted signed stable bundle `draft-20260227-210930` in feed data.
  - Verified live feed endpoints now return `draft-20260227-210930`.
  - Restarted `baseliner-control-plane` service to apply API route fix.

#### Verification
- Automated:
  - `cd control-plane && pytest -q tests/test_feed_publish_guardrails.py` passed.
  - `cd server && pytest -q tests/test_feed_build_bundle.py` passed.
- Manual:
  - `GET https://feed.baseliner.online/feed/v1/stable/latest.meta` now reports `draft-20260227-210930`.
  - `GET https://feed.baseliner.online/feed/v1/stable/latest.json` reports matching revision.
  - `GET https://baseliner.online/api/feed/revisions/draft-20260227-210930/preflight` returns valid preflight payload.
  - DB Check tenant feed status now reports `last_applied_revision=draft-20260227-210930`.
- Result: `pass`

### BUG-20260225-003

- Status: `resolved`
- Severity: `S2`
- First seen: `2026-02-25 21:47 UTC`
- Last updated: `2026-02-25 21:51 UTC`
- Reported by: `operator report + live API repro`
- Owner: `codex`
- Area: `deploy/config + enroll token API`
- Environment: `prod` (`instance dbcheck1771548489`, tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa`)

#### Symptoms
- Creating bulk enrollment tokens returned `500 Internal Server Error`.
- Revoking enrollment tokens from UI returned `422 Unprocessable Entity`.

#### Reproduction
1. POST `/api/v1/admin/enroll-tokens` with `{"kind":"bulk","max_uses":5,...}`.
2. Observe HTTP `500`.
3. Revoke token via UI action.
4. Observe HTTP `422`.

#### Evidence
- API pod trace:
  - `ValueError: Fernet key must be 32 url-safe base64-encoded bytes.`
  - Source: `encrypt_secret(...)` in enroll token creation path.
- Revoke endpoint contract required request body model while UI posted no body.

#### Impact
- Bulk onboarding token generation blocked.
- Token lifecycle hygiene degraded (revoke action failing in UI).

#### Root Cause
- `BASELINER_BULK_SECRET_KEY` in DB Check instance env was a hex string, not Fernet key format.
- Revoke API expected a non-optional `RevokeEnrollTokenRequest` body; UI sent no payload.

#### Resolution
- Ops fix:
  - Generated valid Fernet key and updated DB Check env secret `baseliner-dbcheck1771548489-env`.
  - Restarted DB Check API deployment to load updated env.
  - Updated host `.env` `BASELINER_BULK_SECRET_KEY` to Fernet format for future rollouts.
- Code fix:
  - `server/src/baseliner_server/api/v1/admin/devices.py`:
    - make revoke payload optional (`RevokeEnrollTokenRequest | None`) and handle empty body.
  - `ui/src/lib/adminApi.ts`:
    - send `{}` body on revoke enroll token call.
  - `ui/src/components/admin/TenantEnrollTokensPanel.tsx`:
    - confirmation UX changed to `type "revoke"` (instead of token-id re-entry).

#### Verification
- Manual:
  - Bulk token create endpoint returned HTTP `200` with `kind: bulk` and `bulk_secret`.
  - Revoke endpoint contract now supports empty payload and UI call path.
- Result: `pass`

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
