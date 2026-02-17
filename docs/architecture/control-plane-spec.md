# Control Plane App Spec (v0.1)

## Purpose

Create a dedicated **control-plane application** (separate from the existing Baseliner tenant API) that:

1. Serves the `control-ui` data contract.
2. Manages fleet-level Baseliner instances.
3. Coordinates feed revisions and publish workflow.
4. Manages cluster node capacity and placement for instance growth.

The control plane is an operator-facing app for multi-instance operations. It does not replace tenant-scoped Baseliner APIs.

## Current State (as of February 17, 2026)

- `control-ui/` exists and runs with mock data by default.
- `control-ui` can switch to real API mode via:
  - `VITE_CONTROL_API_ENABLED=true`
  - `VITE_CONTROL_API_BASE_URL=<url>`
- `control-plane/` backend exists with v0 endpoints and DB-backed seed persistence.
- Main `docker-compose.yml` includes `control-plane`.
- Instance lifecycle automation exists primarily through scripts in `tools/instance-ops/`.
- Initial operating model is **single host** running Docker/Kubernetes workloads.

## Product Scope

### In scope (v0.1)

- New standalone backend service: `control-plane/`.
- REST endpoints required by `control-ui/src/control/lib/api.ts`.
- Persistent store for control-plane entities (instances, feed revisions, audit events, operators).
- Docker runtime and compose integration for local/server execution.
- Kubernetes-ready manifest baseline (deployment + service + config + secret refs).
- Basic auth gate for operator API (shared key for v0).
- Cluster model for:
  - host/node inventory,
  - host onboarding/decommission,
  - assigning Baseliner instances to nodes.
- Instance provisioning orchestration target (create tenant instance end-to-end from control plane).

### Out of scope (v0.1)

- Full RBAC/SSO production identity model.
- Automated reconciliation with cloud provider APIs.
- Complete migration of all ops scripts to k8s-native jobs.
- Multi-region active-active orchestration.

## Architecture

## Apps and responsibilities

- `server/` (existing): tenant/agent APIs, policy compilation, run ingestion.
- `control-plane/` (new): multi-instance operations API used by `control-ui`.
- `control-ui/` (existing): operator UI consuming control-plane API.

## Data ownership (v0)

The control plane owns its own schema/tables and does not mutate tenant operational tables in `server/` directly. Cross-app interactions should occur through:

- Baseliner tenant/admin HTTP APIs, or
- versioned integration adapters.

## Runtime model

- One control-plane API process.
- PostgreSQL for control-plane metadata.
- Optional Redis for queue/background tasks (future phase; optional in v0).
- Worker/executor process for long-running provisioning jobs (phase 2+).

## Infrastructure assumptions

- **Bootstrap phase**: one host/node runs all Baseliner customer instances.
- **Scale phase**: additional hosts are added to the control-plane inventory and used for placement.
- Control-plane is source-of-truth for:
  - node states (`active`, `draining`, `offline`, `decommissioned`),
  - instance placement (`instance -> node`),
  - provisioning job history.

## Naming and routing convention

Recommended baseline for customer instances:

- Customer base URL: `<slug>.baseliner.online`
- API path behind same host: `https://<slug>.baseliner.online/api`

Alternative (if split hostnames are preferred):

- UI: `https://<slug>.baseliner.online`
- API: `https://api.<slug>.baseliner.online`

Control plane itself should stay separate:

- `https://control.baseliner.online` (or internal-only equivalent)

## API Contract (v0)

The backend must implement the endpoint surface already expected by `control-ui`.

### Dashboard

- `GET /dashboard/metrics`
- `GET /dashboard/alerts`
- `GET /dashboard/activity`

### Instances

- `GET /instances`
- `GET /instances/{instance_id}`
- `POST /instances/{instance_id}/sync`
- `POST /instances/{instance_id}/freeze`

### Library

- `GET /library/software`
- `GET /library/software/{item_id}`
- `GET /library/script`
- `GET /library/script/{item_id}`

### Feed

- `GET /feed/revisions`
- `GET /feed/revisions/{channel}/{revision}`
- `POST /feed/revisions`
- `POST /feed/revisions/{revision}/publish`

### Audit and users

- `GET /audit`
- `GET /users`
- `POST /users/invite`
- `POST /users/{user_id}/role`

### Settings

- `GET /settings`
- `GET /settings/api-tokens` (feature-flagged)

### Ops

- `GET /healthz`
- `GET /readyz`

## API Contract Extension (cluster and provisioning)

These endpoints are required to activate node growth and instance creation workflows.

### Nodes

- `GET /nodes`
- `GET /nodes/{node_id}`
- `POST /nodes/register`
- `POST /nodes/{node_id}/drain`
- `POST /nodes/{node_id}/activate`
- `POST /nodes/{node_id}/decommission`

### Instance provisioning

- `POST /instances/provision`
- `GET /instances/{instance_id}/placement`
- `POST /instances/{instance_id}/move`
- `GET /provisioning/jobs`
- `GET /provisioning/jobs/{job_id}`
- `POST /provisioning/jobs/{job_id}/retry`

## Security Model (v0)

- Shared admin header: `X-Control-Admin-Key`.
- Environment variable: `CONTROL_ADMIN_KEY`.
- Reject missing/invalid key with `401`.
- CORS allows `control-ui` origin(s).

## Data Model (v0 minimal)

- `cp_instances`: identity, region, env, health, channel, revision, sync/freeze state.
- `cp_instance_events`: per-instance timeline events.
- `cp_feed_revisions`: revision metadata/status/channel/signature.
- `cp_feed_revision_items`: revision item list (software/scripts + versions).
- `cp_audit_events`: actor/action/timestamp/metadata.
- `cp_users`: operator records and role.
- `cp_api_tokens`: optional token metadata.

## Data Model Extension (cluster + provisioning)

- `cp_nodes`: node identity, address, provider, capacity, allocatable resources, status.
- `cp_node_events`: node lifecycle timeline.
- `cp_instance_placements`: instance-to-node mapping, desired/actual state.
- `cp_provisioning_jobs`: workflow state machine (`pending`, `running`, `failed`, `succeeded`), step logs, error payload.
- `cp_dns_records` (optional initial): requested hostname, status, provider reference.

## Deployment Spec

## Docker

- New image build from `control-plane/Dockerfile`.
- New compose service `control-plane` exposes `8100` (default).
- Service dependencies:
  - Postgres (existing `db` is acceptable for v0 with separate schema/prefix).

## Kubernetes baseline

- Namespace-scoped deployment:
  - `Deployment` for control-plane API.
  - `Service` (ClusterIP).
  - `ConfigMap` for non-secret env.
  - `Secret` refs for admin key and DB URL.
  - `Ingress` optional by environment.
- Liveness: `/healthz`
- Readiness: `/readyz`

## Provisioning flow (target behavior)

1. Operator requests `POST /instances/provision` with slug, environment, region, plan, and optional preferred node.
2. Control plane validates slug uniqueness and computes target URL (`<slug>.baseliner.online`).
3. Scheduler selects node based on capacity and policy.
4. Provisioning executor runs deployment workflow:
   - generate per-instance env/secrets,
   - deploy stack (Docker Compose profile now, Kubernetes later),
   - run DB migration/bootstrap,
   - register DNS/ingress,
   - verify `/readyz` and `/healthz`.
5. Instance becomes `active` and is visible in `/instances`.
6. Audit + provisioning job records are persisted for every step.

## Observability

- Structured logs (JSON or key-value).
- Request ID per inbound request.
- Basic metrics endpoint (`/metrics`) planned phase 2.

## Acceptance Criteria (v0.1)

1. `control-ui` runs with `VITE_CONTROL_API_ENABLED=true` and can load all major pages without mock mode.
2. `docker compose up --build` can include a running `control-plane` service.
3. `curl /healthz` and `/readyz` return success when dependencies are available.
4. Control-plane API key auth enforced on non-health endpoints.
5. API contract above is implemented and documented.
6. At least one node can be registered and listed via `/nodes`.
7. A provisioning request can create one new customer instance and mark job success/failure.
8. Provisioned instance gets deterministic hostname (`<slug>.baseliner.online` pattern).

## Delivery Phases

1. **Foundation**
   - Create app skeleton, config, health endpoints, auth middleware.
2. **Contract implementation**
   - Implement endpoint set with persistent model and seed data.
3. **Integration**
   - Wire `control-ui` to live API, fix contract mismatches.
4. **Operations hardening**
   - Add migrations, tests, container/k8s docs, backup/restore notes.
5. **Cluster management**
   - Implement node inventory, lifecycle actions, and placement model.
6. **Instance provisioning**
   - Implement provisioning jobs and deployment adapters (script-backed first).
