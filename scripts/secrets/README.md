# Bitwarden Secrets Migration Helpers

This directory contains local helper scripts used to offload plaintext `.env` secrets
to Bitwarden Secrets Manager and wire Baseliner runtime resolution.

## 1) Sync `.env` secrets to Bitwarden

```bash
cd /home/dn/baseliner
python3 scripts/secrets/sync_env_to_bitwarden.py \
  --env-file .env \
  --token-file /etc/baseliner/secrets/control_bitwarden_access_token \
  --project-name baseliner-control-plane \
  --map-file scripts/secrets/bitwarden-control-plane.map \
  --export-json /etc/baseliner/secrets/bitwarden-control-plane-export.json
```

Outputs:
- `scripts/secrets/bitwarden-control-plane.map` (env var -> secret UUID)
- `/etc/baseliner/secrets/bitwarden-control-plane-export.json` (Bitwarden JSON payload with values, mode `0600`)

## 2) Rewrite `.env` for prerunner resolution

```bash
cd /home/dn/baseliner
python3 scripts/secrets/rewrite_env_for_bitwarden.py \
  --env-file .env \
  --map-file scripts/secrets/bitwarden-control-plane.map \
  --token-file /etc/baseliner/secrets/control_bitwarden_access_token \
  --bws-bin /usr/local/bin/bws
```

This:
- creates a timestamped `.env` backup
- blanks discovered secret values in `.env`
- ensures these runtime controls are present:
  - `CONTROL_BITWARDEN_ENABLED=true`
  - `CONTROL_BITWARDEN_CLI_BIN=/usr/local/bin/bws`
  - `CONTROL_BITWARDEN_MAP_FILE=scripts/secrets/bitwarden-control-plane.map`
  - `CONTROL_BITWARDEN_ACCESS_TOKEN_FILE=/etc/baseliner/secrets/control_bitwarden_access_token`
