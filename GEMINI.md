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
- **Managed Instance (DB Check):** `inst-783131dc` (dbcheck1771548489) is the primary dev/validation instance.
- **Remote Context:** Another server hosts a second control plane.

### Operational Procedures & Release Workflows
- **NEVER** use `deploy_baseliner.sh --mode control-plane --rebuild` to release tenant changes. This can break the control-plane stack (see `BUG-20260330-001`).
- **Release to DB Check Workflow:**
  1. Commit all changes first (Required).
  2. Resolve `CONTROL_ADMIN_KEY` via Bitwarden if needed (see `docs/ops/repo-workflow.md`).
  3. Run the release script:
     ```bash
     ./scripts/release_instance_images.sh --environment prod --instance-id inst-783131dc --reason "<describe changes>"
     ```
  4. Verify via control-plane API or `k3s kubectl` (see `docs/status/control-plane-stack-recovery-2026-03-30.md`).
- **Control Plane Host Mandates:**
  - Keep local tenant services (`api` and `ui`) **stopped by default** on this host.
  - Targeting tenant changes **must** go through control-plane workflows (provisioning/sync/release scripts) rather than running tenant app services directly.
- Always update `BUGS.md` when discovering or fixing bugs.
- Always update `docs/ops/environment-map.yaml` when environment assumptions change.
- Capture architectural decisions in `docs/adr/`.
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
- Verify changes against the live dev instance (DB Check) using the correct release workflow.
