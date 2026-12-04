# Rebuild Preparation — 2026-12-04

## Current source and endpoint state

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

## New VPS decisions and sequence

1. Decide whether the replacement is a fresh development environment or a restoration of old tenant/control-plane data. Locate and validate database and feed backups before provisioning if restoration is required.
2. Record the new VPS provider, OS, host identity, SSH access, DNS targets, and intended control-plane versus tenant runtime topology in `docs/ops/environment-map.yaml`.
3. Resolve runtime secrets through the supported secret store and rotate credentials that belonged to the lost host. Do not copy historical `.env` files or machine credentials blindly.
4. Provision from a pinned Git commit and run migrations, readiness checks, worker checks, and tenant smoke tests. Keep local tenant `api`/`ui` stopped on a control-plane-only host.
5. Build/package agent `0.19.3`, run broker-loss and server-loss Windows smoke tests, then publish a versioned feed artifact and register it with the replacement validation tenant.
6. Update this status note with actual host, commit, backup/restore result, image tags, agent artifact hashes, and verification evidence after the rebuild.

Historical April DB Check and feed notes are evidence of what ran then, not proof of what exists now.
