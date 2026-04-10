# Agent Feed 0.19.2 Promotion - 2026-04-08

- Component: `public agent feed publishing / DB Check tenant activation`
- Instance: `inst-783131dc`
- Tenant: `b1002faf-9dae-4f94-a233-e9d51224d0aa`
- Feed root: `/opt/baseliner/feed-data/agent`

## Summary

- `0.19.2` was already present on disk at both:
  - `/opt/baseliner/feed-data/agent/latest`
  - `/opt/baseliner/feed-data/agent/releases/0.19.2`
- The two published trees are byte-identical.
- Public verification confirmed the live feed already serves the `0.19.2` updater and payload.
- DB Check tenant activation was completed by registering `0.19.2` as the new active stable release.

## Feed Verification

- Local tree verification:
  - `diff -qr /opt/baseliner/feed-data/agent/latest /opt/baseliner/feed-data/agent/releases/0.19.2` -> no diff
- Public URL verification:
  - `https://feed.baseliner.online/agent/latest/manifest.txt` -> `200`
  - `https://feed.baseliner.online/agent/releases/0.19.2/manifest.txt` -> `200`
  - `https://feed.baseliner.online/agent/latest/baseliner-agent.exe` first bytes -> `4d 5a`
- Updater hash verification:
  - local `releases/0.19.2/Update-BaselinerAgent.ps1` -> `fb35589eea34ef1e05655df290bae2c031705e616c76d21dbb0b8076e055a0c5`
  - public `latest` updater -> same hash
  - public `releases/0.19.2` updater -> same hash

## DB Check Activation

- Created DB Check tenant release with:
  - `POST https://api-dbcheck1771548489.baseliner.online/api/v1/admin/agent-releases`
  - headers:
    - `X-Admin-Key: <dbcheck tenant admin key>`
    - `X-Tenant-ID: b1002faf-9dae-4f94-a233-e9d51224d0aa`
- New active release:
  - `id: f266c623-1fc7-4854-ad41-618675dcc168`
  - `version: 0.19.2`
  - `channel: stable`
  - `artifact_storage_key: https://feed.baseliner.online/agent/releases/0.19.2/Update-BaselinerAgent.ps1`
- Automatic deactivation:
  - `0.19.1` -> `active: false`

## Post-Activation Verification

- `GET https://api-dbcheck1771548489.baseliner.online/api/v1/admin/agent-releases?limit=200&offset=0`
- Result:
  - `0.19.2` -> `active: true`
  - `0.19.1` -> `active: false`

## Follow-up

- Live edge responses for both updater URLs still report `content-type: application/json` even though the body is the correct PowerShell script.
- Tracked separately in `BUG-20260408-001`.
