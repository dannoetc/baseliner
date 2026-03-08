# GEMINI.md

## Foundational Mandates

### Environment Awareness
- This repository is a monorepo for Baseliner (Windows compliance platform).
- **Current Host Role:** Control Plane + Dev Instance host.
- **Service Ports (Local):**
  - Control-plane API: `8100`
  - Tenant API: `8000`
  - Tenant UI: `8080`
  - Postgres: `5432`
- **Managed Instance:** `inst-783131dc` (dbcheck1771548489) is the primary dev/validation instance.
- **Remote Context:** Another server hosts a second control plane.

### Operational Procedures
- Prefer releasing tenant updates through control-plane or k3s deployment workflows.
- Do not run ad-hoc local `ui`/`api` processes on the control-plane host unless explicitly debugging; use the containers.
- Always update `BUGS.md` when discovering or fixing bugs.
- Always update `docs/ops/environment-map.yaml` when environment assumptions change.
- capture architectural decisions in `docs/adr/`.
- Capture operational state in `docs/status/`.

## Migration Status (GCP Lift+Shift)
- **Target Host:** `34.31.11.141` (`baseliner-control`)
- **Status:** In Progress
- **Completed:** 
  - Repo workspace sync (`rsync`)
  - Foundational tools installed (Docker, k3s, rsync, git)
  - Secrets sync (`control_bitwarden_access_token`)
  - Database snapshot transfer and restore
- **Pending:**
  - Control-plane bring-up (`deploy_baseliner.sh --mode control-plane`)
  - DNS cutover (`baseliner.online` -> `34.31.11.141`)
  - TLS certificates issuance on new host
  - Tenant instance re-provisioning in new k3s context

### Development Standards
- Follow the Research -> Strategy -> Execution lifecycle.
- Add regression tests for all bug fixes.
- Verify changes against the live dev instance when applicable.
