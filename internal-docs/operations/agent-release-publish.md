# Agent Release Publish + Tenant Registration

Use this runbook when a newer agent payload exists in `tmp/intune-src` and must be promoted as the latest release for a tenant (for example DB Check).

## Preconditions

- New payload files exist in `tmp/intune-src` (`baseliner-agent.exe`, `baseliner-tray.exe`, `_internal/`).
- Agent version has been bumped in `agent/src/baseliner_agent/__init__.py`.
- You have access to `CONTROL_ADMIN_KEY` (Bitwarden-backed on this host).

## 1) Publish payload to feed data

Run from repo root:

```bash
BASELINER_AGENT_ARTIFACT_URL="https://feed.baseliner.online/agent/latest/Update-BaselinerAgent.ps1" \
  ./scripts/agent/prepare-agent-release.sh > /tmp/agent-release.json
```

What this does:

- Rebuilds `tmp/intune-src/manifest.txt`
- Copies payload into `feed-data/agent/latest/`
- Copies `scripts/agent/Update-BaselinerAgent.ps1` into `feed-data/agent/latest/`
- Emits JSON payload for `/api/v1/admin/agent-releases`

## 2) Resolve control admin key

```bash
TOKEN="$(cat /etc/baseliner/secrets/control_bitwarden_access_token)"
KEY_ID="$(bws secret list --access-token "$TOKEN" --output json \
  | jq -r '.[] | select(.key=="CONTROL_ADMIN_KEY") | .id' | head -n1)"
CONTROL_ADMIN_KEY="$(bws secret get "$KEY_ID" --access-token "$TOKEN" --output json | jq -r '.value')"
export CONTROL_ADMIN_KEY
```

## 3) Register/activate in tenant API

Example tenant API base for DB Check:

```bash
TENANT_API="https://api-dbcheck1771548489.baseliner.online/api/v1"
```

Create the new release (or patch if it already exists):

```bash
curl -sS -X POST \
  -H "X-Admin-Key: ${CONTROL_ADMIN_KEY}" \
  -H "Content-Type: application/json" \
  --data @/tmp/agent-release.json \
  "${TENANT_API}/admin/agent-releases"
```

Confirm release list and IDs:

```bash
curl -sS -H "X-Admin-Key: ${CONTROL_ADMIN_KEY}" \
  "${TENANT_API}/admin/agent-releases?limit=200&offset=0" | jq .
```

Recommended state:

- New version `active: true`
- Previous version `active: false`
- `artifact_storage_key` points to `https://feed.baseliner.online/agent/latest/Update-BaselinerAgent.ps1`

## 4) Accessibility verification (required)

```bash
curl -sS -I https://feed.baseliner.online/agent/latest/Update-BaselinerAgent.ps1
curl -sS -I https://feed.baseliner.online/agent/latest/manifest.txt
curl -sS -r 0-1 https://feed.baseliner.online/agent/latest/baseliner-agent.exe | xxd -p -l 2
```

Expected:

- HTTP `200` for updater and manifest
- EXE first bytes `4d5a` (`MZ`)

## Notes

- Do not use tenant web UI hostnames for `artifact_storage_key` unless they are explicitly configured to serve static agent artifacts. On DB Check, `/agent/latest/*` currently resolves to SPA HTML, not binaries/scripts.
- `prepare-agent-release.sh` defaults to `https://baselinerops.com/...`; override with `BASELINER_AGENT_ARTIFACT_URL` unless that domain is confirmed live for feed serving.
