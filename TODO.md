# TODO

Backlog for deferred engineering follow-ups.

## Security Program

- [ ] Fail closed control-plane auth/session/tenant secret configuration before launch
  - Scope:
    - Reject `CONTROL_ADMIN_KEY=change-me-control` outside explicit local/dev/test environments.
    - Require an explicit `CONTROL_SESSION_SECRET` for production-like control-plane deployments instead of deriving it from `CONTROL_ADMIN_KEY`.
    - Remove `CONTROL_TENANT_ADMIN_KEY -> CONTROL_ADMIN_KEY` fallback for tenant-admin fanout paths.
    - Add regression coverage for production startup with missing/default secrets.
  - Acceptance:
    - Production-like startup fails when launch-critical control-plane secrets are missing or defaulted.
    - Session signing and tenant-admin fanout use independent secret material.
    - Regression tests cover fail-closed behavior.

- [ ] Rotate Linode object-storage access keys before production report rollout
  - Scope:
    - Rotate `REPORT_EXPORT_S3_ACCESS_KEY_ID` / `REPORT_EXPORT_S3_SECRET_ACCESS_KEY` in control-plane secret inputs.
    - Re-sync tenant instances after rotation and verify report export/download still works.
    - Remove any temporary/dev credentials used during implementation from local/operator envs.
  - Acceptance:
    - Active keypair is rotated and documented in change record.
    - DB Check export flow succeeds post-rotation using new credentials.

- [ ] Replace hardcoded OIDC test private key fixture with ephemeral runtime key generation
  - Scope:
    - Update `server/tests/test_auth_oidc.py` to generate an in-memory RSA keypair at test runtime instead of storing PEM material in source.
    - Keep test behavior deterministic for JWT signing/verification while avoiding static private-key literals in repo.
    - Adjust security-harness secret scanning baseline so this fixture no longer appears as an S1 secret finding.
  - Acceptance:
    - OIDC auth tests still pass locally and in CI.
    - No `secret.private_key` finding is emitted for `server/tests/test_auth_oidc.py`.
    - Security run summary reflects removal of this false-positive class without suppressing real private key detection.

- [ ] Expand security harness from phase 1 to phase 2 coverage
  - Scope:
    - Add DAST API scanning and container/image vulnerability scanning modules to `tools/security-harness`.
    - Add normalized finding ingestion for those modules into `findings.json`.
    - Add CI gate mode for new high/critical DAST/image findings after baseline period.
  - Acceptance:
    - `baseliner-security run --profile soc2-phase2` produces DAST and image scan findings with stable fingerprints.
    - CI can enforce phase 2 findings via `SECURITY_ENFORCE=true`.

## Hardening

- [ ] Verify the packaged 0.19.3 Windows agent offline behavior before publishing (`BUG-20261204-001`)
  - Stop the broker while the tray is running; confirm status refreshes without repeated console windows and fallback launches stay bounded.
  - Restore the broker, disconnect the remote server, and confirm the tray remains stable and reports offline status.
  - Record the installer and payload hashes, verification evidence, and final bug status in `BUGS.md`.

- [ ] Extend tenant release/sync coverage to `agent-rollout-worker`
  - Scope:
    - Update the control-plane tenant release/sync path so `agent-rollout-worker` is updated alongside `api`, `ui`, and `integration-worker`.
    - Add rollout verification that fails when `agent-rollout-worker` remains on an older API image after a reported successful sync.
    - Document manual recovery for tenants already drifting on the rollout-worker path.
  - Acceptance:
    - A standard tenant release updates `agent-rollout-worker` without manual `kubectl set image`.
    - Release verification fails closed if the rollout-worker image does not match the requested API release.
    - `agent_update` rollout payloads use the latest server contract immediately after a successful tenant release.

- [ ] Make control-plane release/sync automation fail closed and document operator recovery
  - Scope:
    - Patch `scripts/release_instance_images.sh` to fail on non-2xx responses from control-plane rollout/sync API calls.
    - Treat `failed > 0` in `/instances/sync` responses as a release failure, not a successful rollout.
  - Add a shell-level regression or smoke harness for auth failure on the release script.
  - Document release auth recovery for `BUG-20260306-010` class failures, including how to verify the live `CONTROL_ADMIN_KEY`, `CONTROL_TENANT_ADMIN_KEY`, and `CONTROL_ACTION_MODE`.
  - Document `CONTROL_INTEGRATIONS_STUB_MODE`, `CONTROL_TENANT_ADMIN_KEY`, `CONTROL_ACTION_MODE`, and Cloudflare DNS token requirements in control-plane operator docs.
  - Decide whether tenant `POST /api/v1/admin/feed/sync-now` should downgrade missing published bundles to a clearer operator-facing error instead of a raw `500`.
  - Acceptance:
    - Release automation exits non-zero on control-plane auth failures.
    - Release automation exits non-zero when sync returns `failed > 0`.
    - Operators have a runbook for recovering scripted release/sync auth failures without falling back to guesswork.
    - Control-plane docs match supported auth, release, sync, and provisioning behavior.

- [ ] Move public agent artifact delivery onto the object-storage-backed feed origin
  - Scope:
    - Publish `/agent/releases/<version>/...` and `/agent/latest/...` into GCS alongside the existing feed bundle exports.
    - Switch `feed.baseliner.online/agent/...` away from the host bind mount and onto the same object-storage-backed public origin model as `/feed/...`.
    - Preserve versioned and latest agent URLs without changing updater expectations.
  - Acceptance:
    - Public agent artifact delivery no longer depends on `/opt/baseliner/feed-data`.
    - Versioned and latest agent URLs still return the expected payloads.
    - Publish docs match the new agent artifact flow.

- [ ] Run backup/restore drill for control-plane and one validation tenant before launch
  - Scope:
    - Define backup source, retention, and restore operator for control-plane DB and tenant DBs.
    - Execute at least one restore into a clean verification environment and record measured RTO/RPO.
    - Document rollback + restore verification steps in a durable runbook/status snapshot.
  - Acceptance:
    - Restore drill evidence is stored in repo.
    - Control-plane and tenant recovery paths are timed and repeatable.

- [ ] Complete launch performance baseline for critical control-plane and tenant routes
  - Scope:
    - Capture p50/p95/p99 and failure-rate baselines for `readyz`, control-plane instances list, tenant devices list, run/log detail, and report/export paths.
    - Run probes against production-like Postgres-backed environments, not SQLite-only local tests.
    - Record queue depth and oldest-age behavior during probe window.
  - Acceptance:
    - Baseline numbers are stored in `docs/status/` or equivalent durable record.
    - Material regressions have owners or fixes before wider rollout.

- [ ] Audit launch-critical Postgres query plans and retention jobs
  - Scope:
    - Produce `EXPLAIN` evidence for tenant devices/runs/logs/report queries and control-plane instances/job queries.
    - Add missing indexes or pruning jobs for growth-heavy tables.
    - Validate statement timeout and pool sizing against measured workloads.
  - Acceptance:
    - Launch-critical list/report queries have documented indexed plans.
    - Expired operational data has a clear retention/pruning path.

- [ ] Make tenant schema migrations privilege-safe for production databases
  - Scope:
    - Audit tenant DB ownership assumptions for startup-time Alembic migrations.
    - Ensure new tenant schema changes can run through the supported rollout path when the runtime app user is not the table owner.
    - Add a documented admin-migration fallback and rollout preflight for ownership/privilege mismatches.
  - Acceptance:
    - Server rollouts do not strand tenant `api` or `integration-worker` pods on `InsufficientPrivilege` migration failures.
    - Operators can determine before rollout whether a tenant needs an owner/admin migration path.
    - DB Check-style ownership mismatches are covered by regression or preflight verification.

- [x] Remove unbounded live compliance snapshot fallback from admin/report read paths
  - Scope:
    - Replace `build_compliance_scorecard(...)` and `build_device_posture_trend(...)` request-path fallbacks with bounded stale/pending behavior or background-only materialization.
    - Ensure missing snapshot jobs no longer trigger `compute_compliance_snapshot(... per_page=100000)` inline on API reads.
    - Document how the UI/operator experience should behave while reports are pending or stale.
  - Acceptance:
    - Compliance scorecard/trend reads stay bounded even when reporting jobs are missing.
    - Reporting freshness is explicit in API/UI responses.
    - Regression coverage prevents silent reintroduction of live full-snapshot fallback on read routes.

- [x] Remove write-on-read incident materialization from admin incident-center routes
  - Scope:
    - Stop `GET /api/v1/admin/incident-center/incidents` from synthesizing incidents, upserting `IncidentRecord`, and committing transactions on every read.
    - Move incident materialization to a worker or event-driven path and serve GETs from materialized state plus freshness metadata.
    - Add operator-visible freshness/status semantics if materialization is asynchronous.
  - Acceptance:
    - Incident-center GET routes are read-only.
    - Repeated admin refreshes do not create DB write amplification.
    - Regression coverage proves the endpoint does not perform writes during reads.

- [x] Remove inline proof-of-control materialization from proof list read endpoints
  - Scope:
    - Stop `GET /api/v1/tenants/{tenant_id}/proof-of-control/records` and `/proof-of-control/windows` from triggering `materialize_proof_of_control(...)` on normal reads.
    - Preserve explicit materialization only on bounded write/export/background paths.
    - Add freshness semantics so operators can tell whether proof data is current, building, or stale without forcing a backfill on refresh.
  - Acceptance:
    - Proof list reads stay bounded and do not scan tenant run history inline.
    - Proof export or background workflows remain able to materialize data intentionally.
    - Regression coverage prevents silent reintroduction of proof read-path materialization.

- [ ] Validate worker fairness and backlog protection under multi-tenant load
  - Scope:
    - Confirm one noisy tenant cannot starve device-command, compliance, remediation, or integration queues.
    - Verify alert rules and dashboards cover backlog age, depth, and retry exhaustion.
    - Integration sync queue now uses tenant-aware claim ordering:
      - one head-of-line claim per tenant before repeating within a worker batch
      - tenants with running sync jobs are deprioritized when other tenants are waiting
      - least-recently-served tenants are preferred across claims to reduce starvation
    - Compliance job claiming now uses tenant-head selection plus least-recently-served ordering within a batch.
    - Remediation playbook-run processing now:
      - uses an `updated_at` compare-and-swap claim before a worker advances a run
      - prioritizes tenants with no prior remediation service history first
      - rotates tenant heads by least-recently-advanced runnable work so a claimed run yields to a staler runnable sibling instead of re-winning by age alone
      - uses tenant-level service history across polling cycles so older queued siblings from the same tenant do not repeatedly outrank quieter tenants
      - de-prioritizes paused tenant heads so maintenance-window-suppressed runs do not block later runnable work for the same tenant
      - includes regression coverage for the second-pass fallback path, CAS-loss rotation, missing-timestamp progress handling, paused-head starvation, and per-tenant head rotation after claim
    - Remediation still needs live backlog validation to prove the revised claim/ordering behavior under noisy-tenant load.
    - DB Check dedicated worker topology is now fixed live, and post-rollout drain is verified:
      - compliance drained `139` jobs between `2026-03-14 05:13:11 UTC` and `2026-03-14 05:17:33 UTC`
      - remediation drained `4` queued playbook runs to `succeeded` by `2026-03-14 05:16:50 UTC`
      - active backlog is now `0` for both queues
      - limitation: DB Check has one real tenant, so tenant-skew fairness still needs a multi-tenant live window
    - Remediation maintenance-window suppression is still rechecked every worker cycle; add a lower-noise wakeup/recheck strategy before large suppressed backlogs are expected.
    - Compliance fairness still needs a lighter-weight tenant-last-served signal before large job history makes the current full-table aggregate too expensive.
  - Acceptance:
    - Fairness behavior is documented and verified under concurrent workload.
    - Operators can identify backlog starvation without raw log inspection.

- [x] Replace server policy invalidation scans and join-heavy freshness fingerprints with targeted change tracking
  - Scope:
    - Replace `_invalidate_policies_for_script_item(...)` / `_invalidate_policies_for_software_item(...)` full active-policy scans with an explicit dependency index or equivalent lookup.
    - Replace `build_policy_cache_fingerprint(...)` join-heavy freshness checks with cheaper version/timestamp invalidation signals.
    - Verify the revised invalidation model covers direct device assignment, group assignment, script refs, and software-library refs.
  - Acceptance:
    - Policy invalidation does not require scanning every active policy document.
    - Cache-hit freshness checks avoid join-heavy DB work on every device policy fetch.
    - Regression coverage protects dependency tracking and invalidation correctness.

- [ ] Implement centralized secrets manager before production go-live
  - Scope:
    - Integrate a secrets manager (for example: Vault, AWS Secrets Manager, or GCP Secret Manager) for control-plane + tenant runtime secrets.
    - Remove long-lived secret material from `.env` and static compose/k8s manifests (admin keys, OIDC secrets, registry creds, DNS tokens, DB admin creds).
    - Add secret rotation workflows (scheduled + emergency) with audit logging and rollout safety checks.
    - Update startup/deploy tooling to fetch runtime secrets via short-lived credentials/identity, not plaintext files.
  - Acceptance:
    - Production deploy path succeeds with secrets sourced from manager only.
    - Rotation can be executed without service downtime and is auditable end-to-end.
    - No production secret values are committed, logged, or stored in local env files on hosts.

- [x] Run control-plane as non-root in containers (k8s + compose)
  - Scope:
    - Add non-root user in `control-plane/Dockerfile`.
    - Set pod/container security context in `deploy/k8s/control-plane/deployment.yaml` (`runAsNonRoot`, explicit UID/GID).
    - Align compose service runtime user for `control-plane` where feasible.
  - Why:
    - Current observed process runs as UID 0 in container (`uvicorn baseliner_server.main:app` on this host).
  - Acceptance:
    - `id -u` in control-plane container is non-zero.
    - k8s manifest enforces non-root execution and deploys cleanly.

- [x] Add baseline container hardening controls for control-plane
  - Scope:
    - `allowPrivilegeEscalation: false`
    - Drop all Linux capabilities and add only required ones (prefer none).
    - `seccompProfile: RuntimeDefault`
    - `readOnlyRootFilesystem: true` with writable tmp path only where needed.
  - Acceptance:
    - k8s deployment includes these controls and app still passes health checks.

- [x] Remove production-unsafe auto-reload flags from runtime commands
  - Scope:
    - Replace `uvicorn --reload` in production compose control-plane/api commands with non-reload startup.
  - Acceptance:
    - Production compose paths start without `--reload`.

- [x] Reduce secret exposure in environment variables
  - Scope:
    - Move sensitive values (`CONTROL_ADMIN_KEY`, OIDC secrets, registry creds, DNS provider tokens) to docker/k8s secrets sources.
    - Ensure secrets are not logged or echoed by startup scripts.
  - Acceptance:
    - Runtime env dumps/logs do not expose secret values.

- [x] Minimize Kubernetes credential blast radius for control-plane
  - Scope:
    - Avoid broad host-level kubeconfig bind mounts where possible.
    - Prefer scoped service account/RBAC or minimally privileged kubeconfig for control-plane operations.
  - Acceptance:
    - Documented least-privilege RBAC and successful provisioning flows with reduced permissions.

## Partner Portal Follow-ups

- [ ] Enforce customer-owned support grants in tenant API itself (not only control-plane proxy)
  - Scope:
    - Add tenant-side enforcement hook for provider access grants with deny-by-default for production data actions.
    - Require active grant validation on sensitive tenant admin/reporting endpoints even if called outside control plane.
  - Acceptance:
    - Provider requests without active customer grant are denied at tenant API boundary in prod.
    - Regression tests cover direct tenant endpoint access attempts.

- [ ] Implement full org lifecycle APIs and UI management
  - Scope:
    - Add CRUD endpoints + UI pages for orgs (`provider`, `partner`, `customer`), memberships, and partner-customer link management.
    - Add deterministic onboarding flow for new partner/customer org creation.
  - Acceptance:
    - Operators can create/manage org hierarchy without manual DB edits.
    - Instance ownership and partner management links are visible/editable in UI.

- [ ] Add entitlement usage metering and quota alarms
  - Scope:
    - Track current usage vs entitlement limits (instances, managed customers, feature flags).
    - Emit dashboard alerts/audit events when limits are approached/exceeded.
  - Acceptance:
    - Provisioning and delegated actions are denied with explicit reasons when quotas exceeded.
    - Alerts and audit records exist for quota-related denials.

- [ ] Add customer self-service grant workflow UX
  - Scope:
    - Customer UI for support grant request approval/revocation/extension with capability templates and expiry presets.
    - Partner/provider UX for requesting access and viewing grant status.
  - Acceptance:
    - Customer can approve/revoke provider access without backend/manual intervention.
    - Provider sees explicit "grant required/expired" states with next-step guidance.

- [ ] Add break-glass workflow with dual authorization (if adopted later)
  - Scope:
    - Separate emergency access path requiring two-party approval and mandatory incident ticket.
    - Strictly isolated from normal grant flow.
  - Acceptance:
    - No silent bypass exists; break-glass events are fully audited and reportable.

## Integrations Follow-ups

- [ ] Complete phase 2 integration secret hardening after runtime key migration
  - Scope:
    - enforce `INTEGRATION_SECRET_KEY` as a startup requirement in production once all tenant runtimes have a dedicated Fernet key
    - add a bulk re-encryption/runbook flow for legacy `OIDC_SECRET_KEY`-backed integration secrets
    - emit operator-visible log/metric signal when decryption succeeds via legacy `OIDC_SECRET_KEY` fallback
    - surface secret health and key version in the integrations UI, including rotate/re-save guidance
    - stop retrying obviously invalid auth failures once provider-specific auth classification is in place
  - Acceptance:
    - production runtimes never rely on OIDC fallback for integration secret encryption
    - operators can rotate or re-save legacy secrets without DB surgery
    - connection health clearly distinguishes local secret issues from remote provider auth failures

- [ ] Retire legacy server compatibility paths that no longer earn their runtime cost
  - Scope:
    - Audit live usage of legacy device token fallback (`devices.auth_token_hash` / `revoked_auth_token_hash`) and remediation payload compatibility (`legacy_fix_params`, `merge_legacy_payload`).
    - Remove or gate compatibility code once migration evidence shows it is no longer required.
    - Document any intentionally retained compatibility surface with an explicit sunset condition.
  - Acceptance:
    - Hot auth/remediation paths no longer carry indefinite legacy branches without justification.
    - Any remaining compatibility behavior is documented, measurable, and time-bounded.

- [ ] Replace stub sync connector behavior with full provider API ingestion flows
  - Scope:
    - Implement production API clients for Microsoft Defender vulnerability ingestion and Syncro asset/ticket APIs.
    - Add resilient pagination, provider rate-limit handling, and retry/backoff semantics per provider.
  - Acceptance:
    - Sync runs in non-stub mode ingest real records from provider APIs and persist deterministic counts.
    - Failures include provider error context and remediation hints.

- [ ] Gate or hide non-GA stub/synthetic surfaces before launch
  - Scope:
    - Audit integration, provisioning, and synthetic dashboard paths that still rely on stub/demo behavior.
    - Hide, feature-flag, or relabel unsupported paths so operator UX does not imply GA support.
    - Record accepted launch scope boundaries in docs.
  - Acceptance:
    - No launch-facing route implies production support where the backend is still stubbed.
    - Remaining beta/internal-only paths are explicitly labeled and gated.

- [ ] Add scheduled integration worker orchestration and jittered polling
  - Scope:
    - Background scheduler for per-connection sync cadence (assets/vulns/tickets) with per-tenant locks.
    - Add jitter and concurrency caps to protect low-resource control-plane nodes.
  - Acceptance:
    - Scheduled sync runs execute without manual intervention and avoid overlapping runs for same connection.
    - Scheduler health and backlog are observable via API/metrics.

- [ ] Add Nodeware vulnerability connector
  - Scope:
    - New provider adapter using existing connection/sync-run contracts.
    - Map Nodeware findings into normalized external finding model.
  - Acceptance:
    - Nodeware connection, sync, and finding visibility behave the same as Defender in UI and API.

- [ ] Add second PSA connector for abstraction validation (HaloPSA or Autotask)
  - Scope:
    - Reuse ticket and asset mapping contracts; prove provider-agnostic action model.
  - Acceptance:
    - Same ticket action from compliance finding works for second PSA without UI schema changes.

- [ ] Add second RMM connector (NinjaOne or Datto RMM)
  - Scope:
    - Ingest device inventory and link to Baseliner device identities.
  - Acceptance:
    - Device linking telemetry shows parity with Syncro path and conflict handling is explicit.

## Update Management Follow-ups

- [x] Guard insight remediation against empty matched-device evidence
  - Scope:
    - prevent `POST /api/v1/admin/integrations/insights/{id}/remediate` from widening to all active tenant devices when `matched_device_ids` evidence is empty and the operator did not select explicit targets
    - add a regression proving empty-evidence insights return zero targets or a validation error instead of tenant-wide assignment
    - keep finding remediation behavior explicit: empty target selection there still means all active devices
  - Acceptance:
    - Insight remediation never broadens beyond explicit or evidence-backed device targets.
    - The UI description and backend behavior match for empty target selection.
    - Regression coverage fails if tenant-wide fallback is reintroduced for insights.

- [ ] Harden update orchestration beyond basic queueing
  - Scope:
    - add agent capability reporting/gating for update commands instead of blind queueing
    - add duplicate-job suppression so the same device cannot accumulate parallel `update_scan` / `update_install` commands
    - add explicit update execution lifecycle states (`queued`, `scan_succeeded`, `approval_blocked`, `installing`, `reboot_pending`, `verified`, `failed`)
    - add step-level agent progress reporting for long-running update operations so the UI does not wait for terminal completion to show activity
    - add a unified command progress model for `one_off` and update commands with phase checkpoints instead of duplicate transport/timeline views
    - add a condensed horizontal phase timeline UI that surfaces current phase, completed phases, and recent step evidence for active commands

## UX Notes Follow-ups

- [ ] Verify Devices evidence after the tenant UI release (`BUG-20261208-002`)
  - On dev, confirm an unevaluated device displays health and run status without a compliance score. Verify that its inspector shows either reported evidence or the no-evidence state.
  - Compare the dev inventory with the local Playwright regression covering omitted and null scores, then close the bug.

- [ ] Fix double-encoded command output parsing and rerun the tenant UI suite (`BUG-20261204-003`)
  - Decode JSON string payloads one additional level while preserving raw output for operators.
  - Recheck the full UI suite on CI's Node 22 runtime to separate product failures from local Windows timing/storage issues.

- [ ] Fix stale-apply misclassification for quick no-change heartbeats
  - Scope:
    - align the server heartbeat freshness override with the agent quick-run contract
    - treat `policy_not_modified_quick` as freshness-proof, or add a shared explicit summary marker instead of string-matching legacy reasons
    - add regression coverage on `GET /api/v1/admin/devices` for recent successful heartbeat runs after the last full `apply` ages past the stale threshold
  - Context:
    - tracked in `BUG-20260330-002`
    - live DB Check evidence on `2026-03-30` showed both tenant devices returning fresh successful `heartbeat` runs while `health.reason` still reported `stale apply`
  - Progress:
    - 2026-03-30: rebased local `main` onto `origin/main` to pick up the latest agent/UI baseline, then implemented the explicit `summary.policy_fresh` heartbeat marker plus server-side trust of that marker.
    - 2026-03-30: local regression coverage passed in `agent/tests/test_agent_fast_path.py` and `server/tests/test_admin_devices_health.py`.
    - 2026-03-30: DB Check rollout completed on `baseliner-api/ui:release-2d718e6a-20260330204435`, including the latest UI changes already rolled to the tenant.
    - Remaining step: wait for or trigger endpoint agents to emit the new `policy_fresh` marker, then re-validate live health on DB Check.
  - Acceptance:
    - recent successful no-change heartbeats keep health out of `stale apply`
    - the device list and device detail health summaries stay consistent with the latest qualifying run semantics

- [ ] Track remediation recommendation scale/telemetry follow-ups after the 2026-03-14 delta review
  - Scope:
    - move package recommendation matching off the full active-policy Python scan
    - add bounded telemetry for empty recommendation results so missing inventory mappings are visible
    - optimize incident resource inference so it does not load every run item on the detail read path
    - decide whether aggregate multi-finding insights should return merged recommendations or stay explicitly single-match
  - Acceptance:
    - recommendation and incident suggestion paths have clear scale limits or indexed query plans
    - operators can distinguish “no direct match exists” from broken/incomplete mapping data
    - product behavior for aggregate insight recommendations is documented

- [x] Implement the DeviceList / DeviceDetail slight refactor from the 2026-03-13 UI review synthesis
  - Scope:
    - make DeviceList lifecycle/run/health signals identifiable without hover by shape, not only color
    - normalize the Signals column header styling and tooltip affordance
    - reduce duplicate summary layers in DeviceDetail overview before any larger layout movement
    - rewrite the Policy results empty state so it explains missing per-policy evidence honestly
    - add optional device/source context when Command Execution opens from DeviceDetail
    - keep the current palette and avoid new decorative treatments
  - Acceptance:
    - `ops/coordination/review-results/2026-03-13-ui-device-pages-synthesis.json` is implemented without expanding into a redesign
    - `npm --prefix /opt/baseliner/ui exec playwright test e2e/devices-list.visual.spec.ts e2e/device-detail.visual.spec.ts` passes after the change
    - post-change Playwright evidence includes a `Recent activity -> Command Execution modal` capture

- [x] Finish Incident Center post-refactor hardening
  - Scope:
    - resolve the proof-record detail contract mismatch between `ui/src/pages/IncidentCenterPage.tsx` and `ui/src/pages/IncidentCenterPage.test.tsx`
    - add responsive behavior for the fixed stream/detail split and workflow action rows
    - replace click-only Incident Center row/collapse affordances with explicit interactive semantics where appropriate
    - add regression coverage for filter-collapse defaults, collapsible sections, and action-queue labeling
  - Acceptance:
    - `npm --prefix /opt/baseliner/ui test -- --run src/pages/IncidentCenterPage.test.tsx` passes
    - Incident Center remains usable on narrow/mobile widths without layout traps
    - key triage/detail interactions are keyboard-usable and regression-covered

- [x] Implement the Incident Center first-class cleanup plan from the 2026-03-27 review synthesis
  - Scope:
    - turn `Action State` into a bounded, count-first support rail instead of a full inline queue surface
    - keep only a small inline sample of queue items in triage and hand overflow into `Queue Console`
    - restore evidence-first hierarchy so the selected incident workspace dominates the first screenful
    - compress queue-card typography and metadata so one dominant line leads each card
    - repair `ui/e2e/incident-center.visual.spec.ts` for the `Queue Console` label and add a heavy-queue fixture
  - Acceptance:
    - `ops/coordination/review-results/2026-03-27-incident-center-first-class-synthesis.json` is implemented without expanding into a redesign
    - high-volume Action State scenarios stay bounded in triage
    - `cd /opt/baseliner/ui && npx playwright test e2e/incident-center.visual.spec.ts --config playwright.config.ts` passes with a heavy-queue case
    - updated visual evidence proves triage remains incident-led even when queue depth spikes

- [ ] Finish operator-notification parity on top of the shared response model
  - Scope:
    - persist server-side read/unread state for `/api/v1/admin/notifications`
    - emit webhook events for the same operator notifications the shell now shows in-app
    - extend the notification feed beyond incident/audit transitions to cover no-match insight/action-required cases explicitly
  - Acceptance:
    - notification state survives browser refreshes and device changes
    - webhook consumers can subscribe to the same operator events shown in-app
    - insight/remediation edge cases produce explicit tenant-visible notifications instead of silent absence

- [ ] Continue ingesting Melissa UX notes into `.interface-design/melissa-notes.md`
  - Scope:
    - add dated notes as they come in from Melissa
    - mirror stable system-level rules into `.interface-design/system.md`
    - review dashboard, incident, and modal surfaces against those notes during active UI work
  - Acceptance:
    - Melissa's current feedback is durable in repo context
    - future UI changes can reference one canonical preference log
    - add install-plan confirmation so operators approve a concrete package/KB set, not just a scope
    - add reboot orchestration and post-reboot verification hooks
    - classify failures by parser, transport, Windows Update, winget, policy block, and reboot-required partial success
    - reconcile detected offers against install results so cleared vs stale vs partial states are obvious
    - record richer approval/change history and add safer canary/concurrency controls
    - deepen Intune correlation for stale-vs-conflicting posture
  - Acceptance:
    - update queueing is capability-aware and idempotent for active commands
    - operator history/reporting can distinguish failure classes and reboot-pending state
    - active commands expose step-complete progress without materially increasing agent/server load
    - `one_off` and update command UX use a single phase-oriented execution model instead of separate transport and execution timelines
    - approval/install workflow is tied to a concrete install plan rather than only a broad scope

- [ ] Expand update management from quality/security patching to fuller WUfB lifecycle coverage
  - Scope:
    - Add feature update posture and approval workflows.
    - Add driver update reporting/controls where Windows/Intune surfaces are reliable.
    - Decide whether Baseliner should model Intune update rings as first-class policy objects or remain a reporting/orchestration overlay.
  - Acceptance:
    - Operators can distinguish quality/security vs feature/driver policy state and control each explicitly.

- [ ] Add safer reboot orchestration and rollback guidance for update installs
  - Scope:
    - Add reboot scheduling/notification controls beyond the current defer/allow policy.
    - Document operator recovery steps for failed patch installs and post-update instability.
    - Add execution/reporting hooks for pre-reboot and post-reboot verification.
  - Acceptance:
    - Update install workflows expose deterministic reboot handling and operator rollback guidance.

- [x] Harden the device-level update ownership and freshness UX
  - Scope:
    - replace the hard 8-row offer-table truncation with a deterministic overflow pattern (`Show more`, pagination, or equivalent)
    - keep summary counts and visible offer rows aligned so stale/managed totals are inspectable from the same surface
    - distinguish `ownership context unavailable` from true `ad hoc` when the UI cannot complete the ownership join
    - make the Device Detail patch lane explicit about when ownership/freshness is degraded because a dependency query failed
  - Progress:
    - 2026-03-27: Device Detail `Updates` now shows an explicit `Show all` overflow control and uses `Resolving context` / `Context unavailable` instead of collapsing unresolved winget offers into `Ad hoc`.
  - Acceptance:
    - operators can inspect the full cached-offer set from Device Detail
    - the page does not silently collapse unknown ownership into `ad hoc`
    - freshness/ownership cues remain trustworthy under partial-query failure

- [x] Move update ownership and freshness enrichment into the update APIs
  - Scope:
    - add API-level ownership/freshness fields to `GET /api/v1/admin/updates/offers`
    - add stale-offer and stale-scan metrics to `GET /api/v1/admin/updates/summary`
    - return owning Software Library item and policy references where they can be resolved safely
    - keep UI rendering aligned to the server contract instead of duplicating join logic in React
  - Progress:
    - 2026-03-27: implemented and verified. `GET /api/v1/admin/updates/offers` now returns `freshness_state`, `freshness_age_hours`, `ownership_state`, `ownership_library_item_id`, `ownership_library_item_name`. `GET /api/v1/admin/updates/summary` returns `stale_offer_count`, `stale_device_count`, `aging_offer_count`. Device Detail consumes server fields as primary. `BUG-20260327-005` resolved.
  - Acceptance:
    - non-UI consumers of the update APIs receive the same ownership/freshness semantics as the tenant UI
    - summary/reporting surfaces can reason about stale patch posture without re-implementing client joins
    - Device Detail can render explicit fallback states rather than inventing ownership locally

- [ ] Integrate application inventory with update ownership and explicit policy-managed state
  - Scope:
    - unify installed-software inventory, detected update offers, Software Library items, and policy assignments into an application-centric operator workflow
    - add explicit ownership treatment such as `unmanaged`, `ad hoc updates`, `library managed`, and `managed by policy`
    - link detected offers and installed applications back to the owning Software Library item and policy assignment when ownership exists
    - surface managed/unmanaged application coverage so operators can see which important applications are only raw inventory versus actively governed
    - make inventory context actionable in update flows instead of purely informational
  - Progress:
    - 2026-03-27: device detail `Updates` now shows per-offer freshness and ownership (`managed by policy`, `library managed`, `ad hoc`, `Windows Update`) for cached offers by joining effective policy, Software Library metadata, and update-scan results.
    - 2026-03-27: device detail `Inventory` now applies the same application ownership vocabulary to installed-software rows by joining preflight inventory names against Software Library entries and policy-managed `winget.package` ids.
    - 2026-03-27: device detail ownership states now drill directly into Software Library and, when safely derivable, into the owning policy resource/page.
    - 2026-03-27: device detail `Updates` now includes the first app-centric workflow, joining installed state, cached update availability, ownership, and maintenance intent in one table.
    - 2026-03-27: DB Check live validation and post-fix rollout verification passed on tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa`.
    - 2026-03-27: recent offers now render as `Fresh` with numeric age on live tenant data, and the `Applications` table is bounded by default with `Show all` / `Show fewer` controls on heavier devices.
    - 2026-03-28: admin maintenance `Updates` now includes an `Applications needing attention` table that groups loaded `winget` offers by application, ownership, freshness, and next step, and the raw offer table now surfaces ownership/freshness too.
    - 2026-03-28: route alignment review found that `/ops/operations` renders `OperationsPanel`, not `UpdatesPanel`; the same app-centric workflow now exists on `OperationsPanel` with dedicated regression coverage.
    - 2026-03-28: live DB Check validation of `/ops/operations` showed the grouped workflow reading correctly with tenant data (`8 applications`, `7 library only`, `1 ad hoc`), but still requiring too much row-by-row reading to understand coverage.
    - 2026-03-28: `OperationsPanel` now includes a fleet coverage summary alert and shorter ownership/next-step copy so operators can see the primary action path before scanning every row.
    - 2026-03-28: DB Check rollout and live verification passed on `/ops/operations`; the page now states `Loaded applications still need policy assignment` for the current tenant mix (`7 library only`, `1 ad hoc`).
    - 2026-03-30: `OperationsPanel` now surfaces onboarding suggestions for current `Ad hoc` applications, including why they should move into Software Library and a direct handoff into the library flow.
    - 2026-03-30: DB Check rollout and live verification passed on `/ops/operations`; the onboarding block is visible on tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa` with the expected `Open Software Library` handoff.
    - 2026-03-30: `OperationsPanel` now includes stronger coverage metrics ahead of the grouped table, quantifying policy-managed share, library-backed share, and ad hoc exposure with percentages plus offer/device footprint.
    - 2026-03-30: DB Check rollout and live verification passed for the coverage-metrics slice on `/ops/operations`; the current tenant read is `0% policy managed`, `100% library backed`, and `0% ad hoc exposure` across `7` grouped applications.
    - 2026-04-10: `/ops/operations` now treats grouped application triage as the primary workflow, trims the old coverage-metric card stack, and collapses raw offers behind a bounded evidence table so the page reads as live action first and raw proof second.
    - 2026-04-10: admin update offers now return `device_hostname`, and the Operations raw evidence table uses hostname-first device labels with a short device id fallback.
    - 2026-04-10: grouped applications, onboarding suggestions, and raw winget offers now share one in-place policy modal that can capture a Software Library item, create a new policy, or append the item to an existing policy.
    - Next approved execution order: improve suggestion priority rules beyond the current grouped-table heuristic.
  - Acceptance:
    - operators can tell at a glance whether an application is governed by Baseliner policy
    - update offers and installed-software records link directly to ownership context when the application is managed
    - unmanaged recurring update targets are visible as candidates for Software Library and policy onboarding

- [ ] Add update-to-policy suggestions for managed WinGet applications
  - Scope:
    - when update offers are detected for WinGet-backed software, surface insights that recommend ongoing policy management instead of repeated ad hoc installs
    - if the software already exists in the software library, offer one-click policy/task-template creation from that library item
    - if the software is not in the library, create a suggested task to add and validate the library entry first
    - make the suggestion visible in UI where operators review update offers and insights
  - Progress:
    - 2026-03-30: first onboarding suggestions are now live on the routed operations surface, but they still use the current grouped-table heuristic rather than longer-lived recurrence/priority signals.
    - 2026-03-30: stronger fleet coverage metrics are now in place on the same routed surface, so the next approved execution order is returning here for better suggestion priority rules.
    - 2026-04-10: onboarding suggestions can now complete the full policy-first ownership path from Operations, including capture-to-library for ad hoc offers and add-to-existing-policy for library-backed matches.
  - Acceptance:
    - operators can convert an update offer into a managed software policy when a matching library item exists
    - operators get an explicit add-to-library/validate suggestion when no safe library match exists

## Agent Desktop UX Follow-ups

- [x] Replace the Python tray/status UI with a native Windows tray app
  - Scope:
    - keep the existing Python service/runtime in place initially and target the user-session tray/status surface first
    - freeze and document the local UI broker contract so a native client can replace the current Python tray without changing agent runtime behavior
    - build a Windows-only native tray/status app that covers broker-backed status, logs access, support bundle actions, and startup controls
    - update installer/autostart wiring so the native tray can ship side-by-side, then replace `baseliner-tray.exe` after validation
    - reassess later whether any remaining Python service/runtime pieces still justify a deeper rewrite
  - Acceptance:
    - a native tray/status client can replace the current Python tray without changing the service-side broker contract
    - installer-managed deployments can ship the native tray as the default user-session UI
    - the service/runtime rewrite question is deferred until the tray replacement is stable and operator feedback confirms whether the remaining Python surface is still a problem

- [x] Add live execution visibility for device commands
  - Scope:
    - define a shared phase taxonomy for `one_off`, `run_library_script`, `update_scan`, and `update_install` commands such as `queued`, `lease`, `prepare`, `execute`, `collect`, `complete`
    - have the agent emit structured step-complete progress events at meaningful boundaries instead of only terminal output
    - keep progress emission lightweight by avoiding raw stdout streaming and limiting events to major milestones plus occasional long-running heartbeats
    - collapse the current command modal/device-detail duplication into one timeline-bar UI that shows current phase, finished phases, and the latest structured progress message
    - reuse existing command event storage/API rather than introducing a second live-logging transport
    - show the same execution treatment for generic `one_off` commands, not just update operations
  - Acceptance:
    - operators can tell what a command is doing while it is still running
    - active commands update in near real time from structured progress events
    - UI no longer presents transport diagnostics and execution timeline as two separate primary views for the same command
    - the added reporting overhead stays bounded to a small number of progress posts per command

## Workflow Model Follow-ups

- [ ] Add software library script parity fields (GLOBAL + tenant) for pre-install/post-install/uninstall
  - Scope:
    - Extend software library models/schemas/APIs to support script references for `pre_install`, `post_install`, and `uninstall`.
    - Support script resolution in control-plane/global feed and tenant-local overlays with deterministic precedence.
    - Ensure policy compilation and agent payload contracts include these script bindings for software resources.
    - Include execution evidence fields for each script stage in run details and remediation timelines.
  - Acceptance:
    - Operators can assign script library items to software pre/post/uninstall stages in UI/API.
    - Agent executes configured stages with bounded timeout/retry semantics and auditable evidence.
    - `ensure=absent` works with uninstall script parity for non-winget and winget-backed software entries.

- [ ] Add Policy Template Catalog APIs and materialization endpoint
  - Scope:
    - `GET /api/v1/policy-templates`
    - `POST /api/v1/policies/{id}/template-items:materialize`
    - deterministic generated resource IDs with control mapping metadata
  - Acceptance:
    - task-template authored policies can be recreated deterministically from template inputs.

- [ ] Add staged onboarding-plan execution controls (canary -> staged -> full promote)
  - Scope:
    - promotion state machine + pause window enforcement
    - rollout telemetry per cohort
  - Acceptance:
    - operators can progress and pause rollout cohorts with explicit status transitions.
