# Configuration reference

Baseliner is configured primarily via environment variables. In dev, we typically use a `.env` file
(or `docker compose` environment) and in prod we inject env vars via the host/secret manager.

## Server (FastAPI)

These values are loaded by the server settings object (`server/src/baseliner_server/core/config.py`).

### Core secrets

- `ENV` (default `dev`)
  Deployment mode. Any value other than `dev`, `development`, `test`, `ci`, or `local` enables the
  production safety gate that rejects placeholder secrets and sqlite. Use `ENV=production` for
  customer instances.
- `DATABASE_URL`
  SQLAlchemy DB URL. Example (docker compose):
  `postgresql+psycopg://baseliner:baseliner@db:5432/baseliner`
- `BASELINER_ADMIN_KEY`
  Admin API key. Sent as the `X-Admin-Key` header for admin routes.
- `BASELINER_TOKEN_PEPPER`
  Secret pepper used when hashing enroll + device tokens.
- `SERVICE_API_KEY_PEPPER`
  Secret pepper used for service API keys.
- `BASELINER_SESSION_SECRET`
  Secret used to sign Baseliner user sessions (required for production safety gate).
- `BASELINER_BULK_SECRET_KEY` (optional)
  Fernet key required for bulk enroll token creation/rotation.

### Operational toggles

- `PUBLIC_BASE_URL` (optional): override public URL advertised to agents/installers.
- `READYZ_REQUIRE_DB` (default `true`)
- `READYZ_REQUIRE_ALEMBIC` (default `true`)
- `METRICS_ENABLED` (default `false`): enables `/metrics`.
- `ENFORCE_DEVICE_KEY_UNIQUENESS` (default `false`): block enroll if device_key already exists.

### CORS (browser UI)

- `CORS_ALLOWED_ORIGINS` (comma-separated list)
- `CORS_ALLOW_ALL` (default `false`)

### Request hardening (app layer)

- `MAX_REQUEST_BODY_BYTES_DEFAULT`
- `MAX_REQUEST_BODY_BYTES_DEVICE_REPORTS`
- `RATE_LIMIT_ENABLED`
- `RATE_LIMIT_REPORTS_PER_MINUTE`
- `RATE_LIMIT_REPORTS_BURST`
- `RATE_LIMIT_REPORTS_IP_PER_MINUTE`
- `RATE_LIMIT_REPORTS_IP_BURST`
- `RATE_LIMIT_BACKEND` (default `in_memory`, set to `redis` to share across instances)
- `RATE_LIMIT_REDIS_URL` (required when `RATE_LIMIT_BACKEND=redis`)
- `RATE_LIMIT_REDIS_KEY_PREFIX` (default `baseliner:rate_limit:`)
- `RATE_LIMIT_REDIS_STALE_SECONDS` (default `3600`)
- `RATE_LIMIT_REDIS_SOCKET_TIMEOUT_SECONDS` (default `2.0`)

### OIDC (optional)

- `OIDC_ENABLED`
- `OIDC_REQUIRED_FOR_ADMIN`
- `ALLOW_ADMIN_KEYS_WITH_OIDC`
- `ALLOW_OIDC_ADMIN_KEY_FALLBACK`
- `OIDC_ISSUER`
- `OIDC_AUDIENCE`
- `OIDC_JWKS_URL`
- `OIDC_DISCOVERY_URL`
- `OIDC_TENANT_HEADER` (default `X-Baseliner-Tenant`)
- `OIDC_JWKS_CACHE_SECONDS`
- `OIDC_CLOCK_SKEW_SECONDS`
- `OIDC_SUPERADMIN_GROUPS` (optional, comma-separated group names that grant superadmin)
- `OIDC_SUPERADMIN_CLAIM` (optional, dot-path claim to treat as superadmin signal; e.g. `realm_access.roles`)

### Tooling convenience

- `BASELINER_SERVER_URL`
  Used by helper scripts like `server/scripts/seed_dev.py` and some PowerShell wrappers.
  Defaults to `http://localhost:8000` if not set.

### Example `.env`

```bash
ENV=production
DATABASE_URL=postgresql+psycopg://baseliner:baseliner@db:5432/baseliner
BASELINER_ADMIN_KEY=replace-with-strong-admin-key
BASELINER_TOKEN_PEPPER=replace-with-strong-pepper
SERVICE_API_KEY_PEPPER=replace-with-strong-pepper
BASELINER_SESSION_SECRET=replace-with-strong-session-secret
```

## Agent (Windows)

The agent reads configuration from (lowest precedence to highest):

1. Built-in defaults
2. Config file (TOML) at `C:\ProgramData\Baseliner\agent.toml`
3. Environment variables
4. CLI flags

### Agent config file keys (`agent.toml`)

These are parsed by `agent/src/baseliner_agent/config.py`. Both top-level keys and a `[agent]`
table are supported.

- `server_url` (string)
- `enroll_token` (string, optional; usually only used for initial enrollment)
- `bulk_token_id` / `bulk_secret` (strings, optional; derive enroll token)
- `tenant_id` (string, optional)

**Run-loop scheduling**

- `poll_interval_seconds` (int; apply cadence)
- `heartbeat_interval_seconds` (int; set `0` to disable)
- `command_poll_interval_seconds` (int; device command poll cadence)
- `jitter_seconds` (int; random 0..jitter sleep used at startup and between cycles)

Other:

- `log_level` (string)
- `tags` (table/dict of key/value pairs)
- `state_dir` (string; defaults to `C:\ProgramData\Baseliner`)
- `winget_path` (string; optional override for `winget.exe` when running as SYSTEM)
- `winget_diagnostics_verbose` (bool; include richer winget resolution diagnostics)
- `winget_bootstrap_mode` (string; defaults to `admin_approve`)
- `winget_bootstrap_url` (string; optional)
- `winget_bootstrap_sha256` (string; optional)
- `winget_bootstrap_local_path` (string; optional)
- `winget_bootstrap_allow_insecure` (bool; defaults `false`)

**Windows Event Log**

- `eventlog_enabled` (bool; defaults `true`)
- `eventlog_level` (string; defaults `info`)
- `eventlog_heartbeat_enabled` (bool; defaults `false`)
- `eventlog_min_run_summary_interval_seconds` (int; defaults `300`)

**Device command hardening**

- `allow_run_library_script_commands` (bool; defaults `false`)
- `allowed_server_urls` (list/string; optional explicit allowlist of valid server base URLs)

**Queue backlog warning thresholds**

- `queue_warn_depth` (int; defaults `100`, set `0` to disable depth warnings)
- `queue_warn_oldest_seconds` (int; defaults `7200`, set `0` to disable age warnings)

Example:

```toml
server_url = "https://api.example.com"
poll_interval_seconds = 900
heartbeat_interval_seconds = 60
command_poll_interval_seconds = 15
jitter_seconds = 30
log_level = "info"

[tags]
env = "prod"
site = "nyc"
```

### Agent environment variables

These override config file values when set:

- `BASELINER_SERVER_URL`
- `BASELINER_ENROLL_TOKEN`
- `BASELINER_BULK_TOKEN_ID`
- `BASELINER_BULK_SECRET`
- `BASELINER_TENANT_ID`
- `BASELINER_POLL_INTERVAL_SECONDS`
- `BASELINER_HEARTBEAT_INTERVAL_SECONDS`
- `BASELINER_COMMAND_POLL_INTERVAL_SECONDS`
- `BASELINER_JITTER_SECONDS`
- `BASELINER_LOG_LEVEL`
- `BASELINER_STATE_DIR`
- `BASELINER_TAGS` (comma-separated `k=v` pairs)
- `BASELINER_WINGET_PATH`
- `BASELINER_WINGET_DIAGNOSTICS_VERBOSE`
- `BASELINER_WINGET_BOOTSTRAP_MODE`
- `BASELINER_WINGET_BOOTSTRAP_URL`
- `BASELINER_WINGET_BOOTSTRAP_SHA256`
- `BASELINER_WINGET_BOOTSTRAP_LOCAL_PATH`
- `BASELINER_WINGET_BOOTSTRAP_ALLOW_INSECURE`
- `BASELINER_EVENTLOG_ENABLED`
- `BASELINER_EVENTLOG_LEVEL`
- `BASELINER_EVENTLOG_HEARTBEAT_ENABLED`
- `BASELINER_EVENTLOG_MIN_RUN_SUMMARY_INTERVAL_SECONDS`
- `BASELINER_ALLOW_RUN_LIBRARY_SCRIPT_COMMANDS`
- `BASELINER_ALLOWED_SERVER_URLS` (comma-separated base URLs)
- `BASELINER_QUEUE_WARN_DEPTH`
- `BASELINER_QUEUE_WARN_OLDEST_SECONDS`

The agent also supports:

- `BASELINER_CONFIG` to point at a non-default config file path.

### Scheduling knobs

When installed via `agent/packaging/Install-BaselinerAgent.ps1`, the installer places the
agent under `C:\Program Files\Baseliner` and installs a Windows Service named
`BaselinerAgent` that runs the long-lived agent process (equivalent to `baseliner-agent run-loop`).

The cadence is controlled by `agent.toml`:

- `poll_interval_seconds`
- `heartbeat_interval_seconds`
- `command_poll_interval_seconds`
- `jitter_seconds`

To change the cadence:

1. Edit `C:\ProgramData\Baseliner\agent.toml`
2. Restart the service: `Restart-Service -Name BaselinerAgent` or reboot

## TLS reverse proxy overlay (nginx + certbot)

When using `docker-compose.nginx-certbot.yml`:

### Required

- `BASELINER_UI_DOMAIN`
  UI DNS name (e.g. `ui.example.com`).
- `BASELINER_DOMAIN`
  API DNS name (e.g. `api.example.com`).
- `CERTBOT_EMAIL`
  Email for Let’s Encrypt registration / expiry notices.

See `docs/operations/nginx-certbot.md` for full deployment and verification steps.

## Request hardening (rate limits, size limits)

Baseliner supports optional controls to protect report ingestion from accidental or malicious overload.

Because these knobs can vary by deployment, use these as the “where to look” pointers:

- **Nginx layer**: `docs/operations/nginx-certbot.md` (optional `limit_req` / `limit_conn` configuration)
- **App layer**: middleware under `server/src/baseliner_server/middleware/` (request size + rate limiting)

If you enable both, nginx typically handles bulk load-shaping, while app-layer limits provide a second line of defense
and better per-device semantics.
