# Control Plane Activation Task Plan (v0.1)

Source of truth: `docs/architecture/control-plane-spec.md`.

## Current status (February 17, 2026)

- [x] `control-plane/` app scaffold and route surface exist.
- [x] `docker-compose.yml` includes `control-plane` service.
- [x] Control API key auth is enforced on non-health endpoints.
- [x] DB-backed persistence baseline implemented (SQLAlchemy tables + startup seeding).
- [x] `/readyz` now verifies DB connectivity before returning ready.
- [ ] `control-ui` full browser-flow validation against live API is still pending.
- [x] DB migrations workflow (Alembic) added for `control-plane`.
- [ ] Node inventory/lifecycle APIs are not implemented yet.
- [ ] Instance provisioning workflow is not implemented yet.
- [x] Node inventory/lifecycle API baseline implemented (`/nodes`, register, drain/activate/decommission).
- [x] Instance provisioning job baseline implemented (`POST /instances/provision`, `/provisioning/jobs`).

## Activation backlog (execution order)

1. Contract parity and UI validation
- [ ] Run `control-ui` in live API mode (`VITE_CONTROL_API_ENABLED=true`) and walk all pages:
- [ ] Dashboard, Instances, Instance detail, Library + detail pages.
- [ ] Feed publisher + feed revision details.
- [ ] Audit, Users, Settings (+ API tokens flag path).
- [ ] Capture and fix any response-shape mismatch discovered in browser behavior.

2. Persistence hardening
- [x] Introduce Alembic for `control-plane` schema migrations.
- [x] Replace `Base.metadata.create_all` bootstrap with migration-driven startup in compose startup command.
- [x] Add seed CLI (`python -m baseliner_control_plane.seed`) for deterministic local/dev data.
- [x] Add DB indexes for common filters (`instance_id`, `timestamp`, `channel`, `sync_status`).

3. Control actions integration
- [ ] Add adapter client(s) from control-plane to Baseliner server/admin APIs.
- [x] Implement real `sync`/`freeze` orchestration mode per instance (`CONTROL_ACTION_MODE=tenant_api`) with tenant API execution and failure reporting.
- [ ] Add idempotency key handling for publish/sync/freeze mutations.
- [ ] Persist control-action job state (`pending`, `running`, `failed`, `succeeded`).

4. Security and identity
- [ ] Keep `X-Control-Admin-Key` for bootstrap but add optional OIDC auth mode.
- [ ] Add operator roles and per-action authorization checks.
- [ ] Add API token issue/revoke endpoints if `CONTROL_API_TOKENS=true`.

5. Operations and reliability
- [x] Add control-plane tests (API contract + persistence behaviors).
- [x] Add `/metrics` and baseline Prometheus counters.
- [x] Update deploy docs for backup/restore of control-plane tables.
- [x] Add CI target to run control-plane lint/tests/build in PRs.

6. Node management (single-node bootstrap to multi-node growth)
- [x] Add tables/models for `cp_nodes`, `cp_node_events`, `cp_instance_placements`.
- [x] Implement node API set: list, detail, register, drain, activate, decommission.
- [x] Add placement policy (start with simple binpack/spread and reserve headroom).
- [x] Track per-node capacity snapshots (CPU, memory, disk allocatable).
- [x] Define node health checks and stale heartbeat thresholds.

7. Instance provisioning orchestration (primary product outcome)
- [x] Add `POST /instances/provision` contract with request validation:
- [x] `slug`, `environment`, `region`, plan, optional preferred node.
- [x] Enforce slug and URL uniqueness (`<slug>.baseliner.online` baseline).
- [x] Add `cp_provisioning_jobs` with step-level logs and status transitions.
- [x] Add `cp_provisioning_job_steps` and live polling endpoint (`GET /provisioning/jobs/{job_id}/steps`).
- [x] Build script-backed executor adapter to `tools/instance-ops/provision.sh`.
- [x] Persist job output, audit actions, and instance placement after completion.
- [x] Add retry endpoint baseline for failed provisioning jobs (`POST /provisioning/jobs/{job_id}/retry`).
- [x] Add rollback hook baseline for failed real provisioning runs (`CONTROL_PROVISION_ROLLBACK_HOOK`).

8. DNS and ingress integration
- [ ] Add DNS provider abstraction (manual mode first, automated provider next).
- [ ] Persist requested hostname and DNS sync status.
- [ ] Verify ingress/path mapping for:
- [ ] `https://<slug>.baseliner.online` and `https://<slug>.baseliner.online/api`.
- [ ] Add readiness gate that provisioning does not finish until DNS/health checks pass.

## Immediate implementation target

Milestone: from control-plane API, create a new Baseliner customer instance and return:

- instance ID + slug
- assigned node
- canonical URL (`https://<slug>.baseliner.online`)
- provisioning job status and trace
