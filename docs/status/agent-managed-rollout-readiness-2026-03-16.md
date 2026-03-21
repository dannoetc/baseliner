# Agent Managed Rollout Readiness - 2026-03-16

- Component: `agent server/control-plane readiness for Intune/RMM rollout validation`
- Scope:
  - `server/src/baseliner_server/api/v1/admin/agent_releases.py`
  - `server/src/baseliner_server/services/agent_rollouts.py`
  - `server/src/baseliner_server/api/v1/admin/devices.py`
  - `scripts/agent/prepare-agent-release.sh`
  - `scripts/agent/Update-BaselinerAgent.ps1`

## Done

- Basic tenant agent release CRUD already exists in `main`.
- Basic rollout CRUD already exists in `main`:
  - create
  - detail/list
  - pause/resume/cancel
- Rollout-created `agent_update` commands are traceable:
  - `AgentReleaseRolloutTarget.command_id`
  - `DeviceCommand.payload.source=agent_rollout`
  - `DeviceCommandEvent` enqueue record
  - admin audit events for rollout lifecycle actions
- Installer ZIP generation already exists and fails explicitly when payload prerequisites are missing:
  - unset payload dir
  - missing payload dir
  - missing `baseliner-agent.exe`
  - oversize payload
- Feed latest endpoints are currently live:
  - `https://feed.baseliner.online/agent/latest/Update-BaselinerAgent.ps1` -> `200`
  - `https://feed.baseliner.online/agent/latest/manifest.txt` -> `200`
- Live versioned agent payload endpoints are now live too:
  - `https://feed.baseliner.online/agent/releases/0.18.3/Update-BaselinerAgent.ps1` -> `200`
  - `https://feed.baseliner.online/agent/releases/0.18.3/manifest.txt` -> `200`
- Fixed in this batch:
  - release activation now deactivates earlier active releases on the same channel
  - release metadata is normalized for managed rollout URLs
  - rollout-created `agent_update` commands now include explicit updater args:
    - `-ServerUrl`
    - `-PayloadBaseUrl`
    - `-ManifestUrl`
    - `-HashManifestUrl`
  - powershell installer rollouts now fail early if the release metadata cannot support managed update execution
  - `prepare-agent-release.sh` now publishes both versioned and latest payload trees
  - `Update-BaselinerAgent.ps1` now fails closed instead of silently falling back to GitHub raw content
  - active DB Check release `0.18.3` now points at the immutable versioned updater URL and carries explicit:
    - `server_url`
    - `payload_base_url`
    - `manifest_url`
    - `hash_manifest_url`

## Not Done

- There is still no first-class checked-in control-plane workflow for agent release publishing/tenant activation.
  - Current supported process remains:
    - publish with `scripts/agent/prepare-agent-release.sh`
    - register in tenant API via `/api/v1/admin/agent-releases`
- The general control-plane sync path is still broken live by the kubeconfig permission issue tracked in `BUG-20260315-002`.

## Acceptance Criteria Check

- `A release can be created and promoted without manual database/file-system repair.`
  - Met for the current supported script + tenant API workflow.
  - Still not a one-click control-plane-managed flow.
- `Server-generated release URLs and feed URLs are consistent with updater expectations.`
  - Met in code and now met live for DB Check `0.18.3`.
- `Installer bundle generation is deterministic and points at the correct payload.`
  - Met.
  - Existing endpoint tests already cover payload inclusion and explicit failure behavior.
- `Rollout state is observable and auditable enough for Intune/RMM troubleshooting.`
  - Met for current rollout API/command history scope.
  - Still no richer control-plane orchestration surface for agent publishing.

## Verification

- Automated:
  - `ENV=test PYTHONPATH=/opt/baseliner/server/src /opt/baseliner/.venv/bin/pytest -q server/tests/test_agent_release_rollouts_api.py server/tests/test_agent_installer_endpoint.py server/tests/test_prepare_agent_release_script.py`
  - `/opt/baseliner/.venv/bin/ruff check server/src/baseliner_server/api/v1/admin/agent_releases.py server/src/baseliner_server/services/agent_rollouts.py server/tests/test_agent_release_rollouts_api.py server/tests/test_prepare_agent_release_script.py`
  - `python3 -m py_compile server/src/baseliner_server/api/v1/admin/agent_releases.py server/src/baseliner_server/services/agent_rollouts.py server/tests/test_agent_release_rollouts_api.py server/tests/test_prepare_agent_release_script.py`
  - `git diff --check`
- Live probes:
  - `agent/latest` updater -> `200`
  - `agent/latest` manifest -> `200`
  - `agent/releases/0.18.3` updater -> `200`
  - `agent/releases/0.18.3` manifest -> `200`
- Live DB Check tenant release record:
  - active `0.18.3` release `6670bd31-9464-4986-84cd-82903b9190b5`
  - `artifact_storage_key=https://feed.baseliner.online/agent/releases/0.18.3/Update-BaselinerAgent.ps1`
  - metadata includes `server_url`, `payload_base_url`, `manifest_url`, and `hash_manifest_url`
