# Rebuild Preparation — 2026-12-04

## Rebuild results — 2026-12-07

- Dependabot PR #240 was merged as `e4e0449e`; the additional runtime fixes are on `main` as `32f19d46` (Prometheus shim Gauge API) and `ce78ae3b` (nginx host-gateway resolution).
- VPS `34.30.194.38` runs Debian 13. The attached 30 GiB disk at `/opt/baseliner` holds Docker and k3s containerd data; the 9.7 GiB root disk is no longer carrying containerd storage.
- The control plane is available at `https://baseliner.online`; the Keycloak control realm and the `dan.nelson@outlook.com` provider superadmin account are configured.
- Provisioning job `job-e2787f367c` succeeded for instance `inst-c88a5bbb`, slug `dev`, namespace `baseliner-dev`, tenant ID `00000000-0000-0000-0000-000000000001`, database `baseliner_dev`, on node `instance-20261128-224701`.
- Tenant API image: `baseliner-api:32f19d46`. Tenant UI image: `baseliner-ui:e4e0449e`. Control-plane and nginx images were built from `e4e0449e` and `ce78ae3b` respectively.
- Live checks returned HTTP 200 for control-plane health/readiness, `https://api-dev.baseliner.online/healthz`, `https://api-dev.baseliner.online/readyz`, and the development UI root `https://dev.baseliner.online/`.
- The original provisioning attempt timed out because its API image lacked `Gauge.set()`; after fixing it, a second immutable provisioning job completed. The nginx tenant upstream fix was deployed and verified against the default host-gateway alias.
- Agent 0.19.3 bundle was built from the committed source. SHA-256: agent `24b2771d9f29dd4aa6fa9961c2ada2fb6c04c0d297504f3c6d331ba66275b723`, tray `56b5ef234108685854f438a29925c7c1041b6e6b84660f687de63c265d0908f7`, bundle `797c50c561253338ac6ac556d85bdb16742b7184a13d7e2f2eabb26b21fab386`.
- The laptop re-enrollment has not completed. Its existing `BaselinerAgent` service remains stopped and disabled. The authorized attempt to run the installer was rejected by the command execution policy, so the service and enrollment state were left untouched. An unused, single-use token was revoked. Re-enrollment still needs to be run from an allowed elevated PowerShell session.
- The local drafts `CLAUDE.md`, `internal-docs/README.md`, `.claude/settings.local.json`, and `internal-docs/gtm/` remain uncommitted and untouched.

The remaining sections preserve the preparation snapshot and planned sequence from December 4. The December 7 results above supersede the environment and endpoint statements below.

## Pre-rebuild source and endpoint snapshot — 2026-12-04

- The old development server is gone. No current tenant or control-plane runtime was verified during this review.
- GitHub `main` was verified at `8b7d2174` before local cleanup. The Windows checkout was fast-forwarded to that commit without disturbing existing documentation drafts.
- Local source commits after that point:
  - `66da7958`: bound the Windows tray's broker fallback and hid console child processes; agent source version `0.19.3`.
  - `bf941853`: restored the repository's Ruff lint and formatting gates with a separate style-only change.
- These commits are source changes. No `0.19.3` agent payload has been installed, published to the feed, or registered in a tenant.
- The installed local `0.19.2` service is currently stopped and disabled. Installed binary hashes match the old local build artifacts:
  - `baseliner-agent.exe`: `52e998b04021d3ff3fa3bc2ef3170740458d725663991a8837b81a7829157bf4`
  - `baseliner-tray.exe`: `1dc4bc74747947e255c611d2c39c91399c93623e7aea866062214fc867e7dc42`
- `CLAUDE.md`, `internal-docs/README.md`, `.claude/settings.local.json`, and `internal-docs/gtm/` are pre-existing local drafts/configuration. They were not included in either source commit.

## Agent offline behavior

- `BUG-20261204-001` tracks repeated console windows when the server is unavailable.
- Source inspection identified a broker-failure path that launched `baseliner-agent.exe tray-status` every five seconds. That command also launched `sc query` and `sc qc` without hidden-process flags.
- The `0.19.3` source fix checks for broker recovery at the normal interval, limits fallback command launches to once per minute, and hides the agent and `sc` subprocess windows.
- Verification so far: `186` agent Python tests, `5` Rust tray tests, Rust release build, and changed-file Ruff checks passed. An interactive offline smoke with the packaged `0.19.3` binaries is still required before publishing.

## New VPS planned sequence (completed or updated above)

1. Decide whether the replacement is a fresh development environment or a restoration of old tenant/control-plane data. Locate and validate database and feed backups before provisioning if restoration is required.
2. Record the new VPS provider, OS, host identity, SSH access, DNS targets, and intended control-plane versus tenant runtime topology in `docs/ops/environment-map.yaml`.
3. Resolve runtime secrets through the supported secret store and rotate credentials that belonged to the lost host. Do not copy historical `.env` files or machine credentials blindly.
4. Provision from a pinned Git commit and run migrations, readiness checks, worker checks, and tenant smoke tests. Keep local tenant `api`/`ui` stopped on a control-plane-only host.
5. Build/package agent `0.19.3`, run broker-loss and server-loss Windows smoke tests, then publish a versioned feed artifact and register it with the replacement validation tenant.
6. Update this status note with actual host, commit, backup/restore result, image tags, agent artifact hashes, and verification evidence after the rebuild.

Historical April DB Check and feed notes are evidence of what ran then, not proof of what exists now.
