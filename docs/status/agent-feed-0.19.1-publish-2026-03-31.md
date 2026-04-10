# Agent Feed 0.19.1 Publish - 2026-03-31

- Component: `public agent feed publishing`
- Scope:
  - `scripts/agent/prepare-agent-release.sh`
  - `server/tests/test_prepare_agent_release_script.py`
  - host feed path `/opt/baseliner/feed-data/agent`
  - public host `https://feed.baseliner.online/agent/...`

## What happened

- A fresh `0.19.1` Windows agent payload was staged into `tmp/intune-src`.
- Publishing to `/opt/baseliner/feed-data/agent` succeeded locally and generated release JSON for:
  - `https://feed.baseliner.online/agent/releases/0.19.1/Update-BaselinerAgent.ps1`
- Public URL verification initially failed with `404` for:
  - `/agent/latest/manifest.txt`
  - `/agent/releases/0.19.1/manifest.txt`

## Root cause

- `prepare-agent-release.sh` used `cp -a` to preserve the payload tree exactly as staged.
- The staged payload directories were `0700`, so the published feed directories `agent/latest` and `agent/releases/0.19.1` also became `0700`.
- `baseliner-nginx-1` was correctly bind-mounted to `/opt/baseliner/feed-data`, but nginx could not traverse the private directories, so requests returned `404`.

## Fix

- Live feed permissions were normalized on:
  - `/opt/baseliner/feed-data/agent/latest`
  - `/opt/baseliner/feed-data/agent/releases/0.19.1`
- `prepare-agent-release.sh` now normalizes published tree permissions after copy:
  - directories -> `0755`
  - files -> `0644`
- Added regression coverage in `server/tests/test_prepare_agent_release_script.py` to prove private staged payload permissions do not leak into the published feed.

## Verification

- Local publish created:
  - `/opt/baseliner/feed-data/agent/latest`
  - `/opt/baseliner/feed-data/agent/releases/0.19.1`
- Staged payload hashes match both published locations for:
  - `baseliner-agent.exe`
  - `baseliner-tray.exe`
- Public verification after the permission fix:
  - `https://feed.baseliner.online/agent/latest/manifest.txt` -> `200`
  - `https://feed.baseliner.online/agent/releases/0.19.1/manifest.txt` -> `200`

## DB Check Tenant Activation

- Registered the new release in the DB Check tenant API:
  - `POST https://api-dbcheck1771548489.baseliner.online/api/v1/admin/agent-releases`
- New active release:
  - `id: f9f88a91-5fba-4d83-8f75-b5362e54e25a`
  - `version: 0.19.1`
  - `channel: stable`
  - `artifact_storage_key: https://feed.baseliner.online/agent/releases/0.19.1/Update-BaselinerAgent.ps1`
- Previous active release automatically deactivated:
  - `0.18.3` -> `active: false`

## Tenant Verification

- `GET https://api-dbcheck1771548489.baseliner.online/api/v1/admin/agent-releases?limit=200&offset=0`
- Result:
  - `0.19.1` is present and `active: true`
  - `0.18.3` is present and `active: false`

## April 2 Follow-up

- The public `0.19.1` feed still needed one more refresh because `Update-BaselinerAgent.ps1` on the feed was older than the fixed source script.
- Refreshing the feed also briefly reintroduced the private-directory `404` problem, so the published tree permissions were normalized again on:
  - `/opt/baseliner/feed-data/agent/latest`
  - `/opt/baseliner/feed-data/agent/releases/0.19.1`
- The feed now serves the fixed updater script at both:
  - `https://feed.baseliner.online/agent/latest/Update-BaselinerAgent.ps1`
  - `https://feed.baseliner.online/agent/releases/0.19.1/Update-BaselinerAgent.ps1`
- Verified public updater hash:
  - `1b49f32e4becf3b081b65721a6aac8f655ae553f4073686aba5c8b7e413ab417`
