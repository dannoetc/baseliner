# TODO

Backlog for deferred engineering follow-ups.

## Security Program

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

- [ ] Restore cheap unchanged-policy agent runs with an explicit drift/full-sweep model
  - Scope:
    - Rework the agent `304 Not Modified` path so unchanged-policy runs do not fall through to a full resource sweep just because `last_applied_policy_hash` drifted.
    - Add explicit state for trusted sweep freshness and invalidation, including:
      - `last_full_sweep_at`
      - `last_full_sweep_policy_hash`
      - `last_quick_run_at`
      - `drift_suspected`
      - bounded `drift_reasons`
      - `force_full_sweep_pending`
    - Make quick runs cheap and explicit in report metadata (`validation_mode=quick`) while reserving deep resource validation for full sweeps or invalidated state.
    - Ensure mutating device commands, state-file recovery, remediation changes, and validation uncertainty mark drift so the next run performs a full sweep.
    - Preserve local diagnostics in `status`, `health.json`, support bundles, and command diagnostics so operators can see why a `304` run did or did not take the quick path.
  - Why:
    - Recent runs on unchanged policy regressed from seconds to minutes (`17+ min`, later `409s`) even when the server returned `304`, which points to the fast path no longer being trustworthy or cheap.
  - Acceptance:
    - Unchanged-policy runs with no drift complete on the quick path without invoking heavy resource handlers.
    - Drifted or overdue devices take a full sweep and then return to cheap quick runs after success.
    - Agent tests cover:
      - clean `304` quick run
      - `304` with drift forcing a full sweep
      - overdue sweep forcing a full sweep
      - mutating command / state recovery invalidation paths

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

- [ ] Replace stub sync connector behavior with full provider API ingestion flows
  - Scope:
    - Implement production API clients for Microsoft Defender vulnerability ingestion and Syncro asset/ticket APIs.
    - Add resilient pagination, provider rate-limit handling, and retry/backoff semantics per provider.
  - Acceptance:
    - Sync runs in non-stub mode ingest real records from provider APIs and persist deterministic counts.
    - Failures include provider error context and remediation hints.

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

## Workflow Model Follow-ups

- [x] Add instance UI/server support for agent drift/full-sweep controls after the agent model is stable
  - Scope:
    - Add additive policy setting support for `drift_sweep_interval_seconds` in server validation/compiler/API responses.
    - Add additive device command support for `force_full_sweep`.
    - Expose the setting and command in the instance UI only after rebasing onto the latest UI work on `main`.
    - Update run detail/list rendering for additive metadata such as `validation_mode`, `drift_suspected`, `last_full_sweep_at`, and `last_observed_state_hash`.
    - Keep this work in a separate change from the core agent runtime fix so UI/server changes can be rebased cleanly against ongoing control-plane work.
  - Acceptance:
    - Server/UI changes remain backward-compatible and additive.
    - UI changes are rebased onto current `main` before implementation resumes.
    - Device details and run views can surface the new fields when present without breaking older reports.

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
