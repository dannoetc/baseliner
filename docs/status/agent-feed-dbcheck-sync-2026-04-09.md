# Agent Feed / DB Check Sync

- Date: `2026-04-09`
- Tenant: `DB Check`
- Release id: `f266c623-1fc7-4854-ad41-618675dcc168`
- Version: `0.19.2`
- Status: `synced`

## Feed

- `https://feed.baseliner.online/agent/releases/0.19.2/Update-BaselinerAgent.ps1`
  - `sha256`: `0739ef46c01fd80858f5437b1000199c86b880a68b02842cc913cc2190cd264a`
  - `size_bytes`: `15962`
- `https://feed.baseliner.online/agent/latest/Update-BaselinerAgent.ps1`
  - `sha256`: `0739ef46c01fd80858f5437b1000199c86b880a68b02842cc913cc2190cd264a`
  - `size_bytes`: `15962`
- `manifest.sha256` entries for `Install-BaselinerAgent.ps1` and `Update-BaselinerAgent.ps1` match the staged feed files.

## DB Check

- Active release row `f266c623-1fc7-4854-ad41-618675dcc168` now reports:
  - `sha256`: `0739ef46c01fd80858f5437b1000199c86b880a68b02842cc913cc2190cd264a`
  - `size_bytes`: `15962`
  - `active`: `true`

## Verification

- `curl -skI https://feed.baseliner.online/agent/releases/0.19.2/manifest.txt` -> `HTTP/2 200`
- Tenant release read-back confirmed DB Check active `0.19.2` metadata matches the feed updater hash and size.
