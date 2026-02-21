# TODO

Backlog for deferred engineering follow-ups.

## Hardening

- [ ] Run control-plane as non-root in containers (k8s + compose)
  - Scope:
    - Add non-root user in `control-plane/Dockerfile`.
    - Set pod/container security context in `deploy/k8s/control-plane/deployment.yaml` (`runAsNonRoot`, explicit UID/GID).
    - Align compose service runtime user for `control-plane` where feasible.
  - Why:
    - Current observed process runs as UID 0 in container (`uvicorn baseliner_server.main:app` on this host).
  - Acceptance:
    - `id -u` in control-plane container is non-zero.
    - k8s manifest enforces non-root execution and deploys cleanly.

- [ ] Add baseline container hardening controls for control-plane
  - Scope:
    - `allowPrivilegeEscalation: false`
    - Drop all Linux capabilities and add only required ones (prefer none).
    - `seccompProfile: RuntimeDefault`
    - `readOnlyRootFilesystem: true` with writable tmp path only where needed.
  - Acceptance:
    - k8s deployment includes these controls and app still passes health checks.

- [ ] Remove production-unsafe auto-reload flags from runtime commands
  - Scope:
    - Replace `uvicorn --reload` in production compose control-plane/api commands with non-reload startup.
  - Acceptance:
    - Production compose paths start without `--reload`.

- [ ] Reduce secret exposure in environment variables
  - Scope:
    - Move sensitive values (`CONTROL_ADMIN_KEY`, OIDC secrets, registry creds, DNS provider tokens) to docker/k8s secrets sources.
    - Ensure secrets are not logged or echoed by startup scripts.
  - Acceptance:
    - Runtime env dumps/logs do not expose secret values.

- [ ] Minimize Kubernetes credential blast radius for control-plane
  - Scope:
    - Avoid broad host-level kubeconfig bind mounts where possible.
    - Prefer scoped service account/RBAC or minimally privileged kubeconfig for control-plane operations.
  - Acceptance:
    - Documented least-privilege RBAC and successful provisioning flows with reduced permissions.
