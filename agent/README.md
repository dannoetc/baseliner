# Baseliner Agent (Windows MVP)

This is the first Windows-focused Baseliner agent scaffold. It supports:
- one-time enrollment (`enroll`) to obtain a device token
- fetch effective policy (`run-once`) and compare `effective_policy_hash`
- execute `winget.package` resources (detect + install/upgrade)
- submit a run report (items + logs) to the Baseliner server
- simple local state + an offline report queue

## Requirements
- Windows 10/11 or Windows Server with `winget` installed
- Python 3.12+

## Setup (dev)
From `repo_root/agent`:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Configuration

Configuration is resolved in this order: defaults → `agent.toml` → environment variables → CLI overrides. The default config path is `%ProgramData%\Baseliner\agent.toml` and supports either top-level keys or an `[agent]` table.

Environment variable overrides:
- `BASELINER_SERVER_URL`
- `BASELINER_ENROLL_TOKEN`
- `BASELINER_BULK_TOKEN_ID`
- `BASELINER_BULK_SECRET`
- `BASELINER_TENANT_ID`
- `BASELINER_POLL_INTERVAL_SECONDS`
- `BASELINER_LOG_LEVEL`
- `BASELINER_STATE_DIR`
- `BASELINER_TAGS`
- `BASELINER_WINGET_PATH`
- `BASELINER_WINGET_DIAGNOSTICS_VERBOSE`
- `BASELINER_WINGET_BOOTSTRAP_MODE` (never|admin_approve|always)
- `BASELINER_WINGET_BOOTSTRAP_URL`
- `BASELINER_WINGET_BOOTSTRAP_SHA256`
- `BASELINER_WINGET_BOOTSTRAP_LOCAL_PATH`
- `BASELINER_WINGET_BOOTSTRAP_ALLOW_INSECURE`
- `BASELINER_UNINSTALL_HARDENING_ENABLED` (true/false; enables bounded uninstall retries)
- `BASELINER_DETECT_STRICT_MODE` (`shadow` or `enforce`; default `shadow`)

Tags can be supplied via `BASELINER_TAGS` using comma-separated values such as `role=workstation,team=it`.

## Commands

### Enroll (one-time)
```powershell
python -m baseliner_agent enroll --server http://localhost:8000 --tenant-id <TENANT_ID> --enroll-token <TOKEN> --device-key TEST-DEVICE-001
```

### Enroll (bulk token + secret)
```powershell
python -m baseliner_agent enroll --server http://localhost:8000 --tenant-id <TENANT_ID> --bulk-token-id <TOKEN_ID> --bulk-secret <SECRET> --device-key TEST-DEVICE-001
```

### Enroll (bulk token + secret)
```powershell
python -m baseliner_agent enroll --server http://localhost:8000 --bulk-token-id <TOKEN_ID> --bulk-secret <SECRET> --device-key TEST-DEVICE-001
```

### Run once
```powershell
python -m baseliner_agent run-once --server http://localhost:8000
```

### Tray companion (Windows user session)
```powershell
# Runs the tray icon + lightweight status UI (broker-backed)
python -m baseliner_agent tray

# Print the tray snapshot data as JSON (or --text)
python -m baseliner_agent tray-status

# Query the local service UI broker directly
python -m baseliner_agent ui-broker --method Ping
python -m baseliner_agent ui-broker --method GetSnapshot
python -m baseliner_agent ui-broker --method CreateSupportBundle
```

### Policy lifecycle + reporting smoketest
Run this on your Windows dev box to exercise the admin/device contract end-to-end (policy upsert → assign → agent run → run detail diagnostics → winget assertions). It walks through the PuTTY/7-Zip/Firefox phases described in the PRD and pauses after each policy so you can trigger a single agent execution.

```powershell
cd scripts
./policy-lifecycle-smoketest.ps1 -Server http://localhost:8000 -AdminKey <ADMIN_KEY> -DeviceKey <YOUR_DEVICE_KEY>
```

## State files
Default path: `%ProgramData%\Baseliner\`
- `state.json` (device_id, device_key, last_policy_hash, etc.)
- `device_token.dpapi` (DPAPI-encrypted device bearer token)
- `queue\*.json` (queued reports if the server is unreachable)
If `state.json` is corrupted, the agent renames it to `state.json.bad-<timestamp>`, restores from `state.json.bak` when available, or resets to defaults if no backup exists.

## Notes
- DPAPI encryption uses the *current Windows user context*. For a service later,
  run the agent consistently under the same account (e.g., LocalSystem) or switch to machine DPAPI.
- Winget diagnostics now capture resolution attempts and can be made verbose via
  `BASELINER_WINGET_DIAGNOSTICS_VERBOSE=1` for larger stdout/stderr tails.
- When winget is missing, the agent can surface a bootstrap plan for installing
  DesktopAppInstaller. By default (`admin_approve`), it reports the plan but will not
  install until explicitly approved via configuration.
- Uninstall hardening is opt-in behind `BASELINER_UNINSTALL_HARDENING_ENABLED=1` and
  supports per-resource policy knobs:
  `uninstall_retry_max_attempts`, `uninstall_retry_backoff_seconds`,
  `uninstall_retry_backoff_multiplier`, `uninstall_retry_jitter_seconds`,
  `uninstall_timeout_seconds`, and `uninstall_terminal_exit_codes`.
- Detection strict mode defaults to `shadow`: the agent computes install-signal
  confidence and transition evidence while preserving legacy compliance outcomes.
  Set `BASELINER_DETECT_STRICT_MODE=enforce` to require corroborating install
  signals for `winget.package` resources with `ensure=present`.

**Windows Service**

- **Install**: use the installer script in `agent/packaging/Install-BaselinerAgent.ps1`. Run from an elevated PowerShell and pass required args:

```powershell
cd agent/packaging
#.\Install-BaselinerAgent.ps1 -ServerUrl https://your-server -EnrollToken <TOKEN> -StartNow
```

- The installer will migrate and remove the legacy Scheduled Task `Baseliner Agent` (if present), copy the bundled `baseliner-agent.exe` to `C:\Program Files\Baseliner\`, write configuration under `%ProgramData%\Baseliner\agent.toml`, and install a Windows Service named `BaselinerAgent` (binPath runs the exe directly; service mode is enabled via `BASELINER_RUN_AS_SERVICE=1` in the service environment).

- **Start / Stop / Status**:

```powershell
Get-Service -Name BaselinerAgent
Start-Service -Name BaselinerAgent
Stop-Service -Name BaselinerAgent
```

- **Logs**: service logs are written to `%ProgramData%\Baseliner\logs\service.log`. The agent's run-loop runner (if used) continues to write `%ProgramData%\Baseliner\logs\run-loop.log`.
- The service also hosts a local named-pipe UI broker at `\\.\pipe\BaselinerAgent.Ui.v1` for user-session UI clients.
- The broker supports `Ping`, `GetSnapshot`, `GetDiagnostics`, and `CreateSupportBundle`.
- Service-side tray launch is disabled by default; tray is expected to start in user context at logon.

- **Uninstall**: use `agent/packaging/Uninstall-BaselinerAgent.ps1` (run elevated). The script will stop and delete `BaselinerAgent` service and remove the legacy Scheduled Task if present. Use `-PurgeData` to remove `%ProgramData%\Baseliner`.

- **Verification**: after install (with `-StartNow`):
  - Confirm the Scheduled Task `Baseliner Agent` is absent.
  - Confirm `BaselinerAgent` service exists and is set to `Automatic` and is `Running`.
  - Check `%ProgramData%\Baseliner\logs\service.log` and `%ProgramData%\Baseliner\logs\run-loop.log` for activity.
  - Check `%ProgramData%\Baseliner\logs\installer-<timestamp>.log` for a full installer transcript.

**Tray companion (opt-in)**

- Tray mode is a separate interactive process and does not run inside the Windows service session.
- Preferred build target is now a Windows-native Rust tray client published as `baseliner-tray.exe`. If no Rust toolchain is available on the build host, packaging falls back to the older `.NET 8` desktop client, then to the legacy Python tray build.
- Installer-managed deployments register all-users startup for `baseliner-tray.exe` via `HKLM\Software\Microsoft\Windows\CurrentVersion\Run\BaselinerAgentTray`.
- Tray enforces a single-instance mutex per user session to avoid duplicate icons.
- Tray mode is broker-first: it fetches data from the service UI broker and only falls back to local snapshot reads if broker access fails.
- If the service broker is unavailable, the tray keeps checking for recovery on its normal refresh interval but limits local fallback command launches to once per minute. The tray shows an offline state if the fallback command also fails.
- Start it manually from an interactive user shell:

```powershell
baseliner-tray.exe
```

- Enable or disable per-user startup from the tray menu (`Start at Login`), which writes to `HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run`.
- Tray logs are written per-user to `%LOCALAPPDATA%\Baseliner\logs\tray.log` (fallback `%APPDATA%\Baseliner\logs\tray.log`).
- Broker logs are written to `%ProgramData%\Baseliner\logs\broker.log`.

Note: the service runs as `LocalSystem` by default; DPAPI-encrypted device token behavior remains user-scoped. To avoid DPAPI issues, run the service under a consistent account or switch to machine DPAPI in a later task.

**Packaging / pywin32 notes**

- Building the Windows service exe requires `pywin32` to be available at build time so PyInstaller can collect the necessary DLLs and modules. The PyInstaller spec includes hidden imports for service/eventlog modules and named-pipe broker modules (`win32pipe`, `win32file`, `win32security`, `win32api`) to ensure the frozen bundle contains the required pywin32 bits.
- Building the preferred native tray companion requires a Rust toolchain with `cargo`. `Build-Agent.ps1` will build the Rust client when available, fall back to the older `.NET 8` client when an SDK is present, and only then fall back to the legacy Python tray build.
- On the build host install `pywin32` in the build environment (e.g., `pip install pywin32`) before running the `Build-Agent.ps1` packaging script.
- Use `agent/scripts/smoke-agent-lifecycle.ps1` for a local pilot-style install -> broker -> support-bundle -> uninstall verification pass.

## Observability for MSPs

### Agent Status Command

Check agent health, enrollment, and configuration at a glance:

```powershell
# Human-readable status
baseliner-agent.exe status

# JSON output for automation
baseliner-agent.exe status --json
```

The status command shows:
- Agent version and service state
- Enrollment status (device ID, device key)
- Last policy run and health metrics
- Configuration summary (server URL, intervals, tags)
- Queued report count
- File paths (state, config, logs)

### Windows Event Log Integration

The agent emits structured, low-noise events to the Windows Application Event Log (source: `BaselinerAgent`). MSPs can monitor these events in Event Viewer or via centralized logging tools.

**Event Taxonomy:**

| Event ID | Level       | Description |
|----------|-------------|-------------|
| 1000     | Information | Agent service started |
| 1001     | Information | Agent service stopped |
| 1100     | Information | Device enrollment succeeded |
| 1101     | Error       | Device enrollment failed |
| 1600     | Warning     | State file corrupted; recovered from backup |
| 1601     | Error       | State file corrupted; reset to defaults |
| 1200     | Information | Policy fetch succeeded |
| 1201     | Error       | Policy fetch failed |
| 1300     | Information | Policy run succeeded (includes item counts, duration, queue depth) |
| 1301     | Error       | Policy run failed (includes reason, error details) |
| 1400     | Information | Report submitted successfully |
| 1401     | Warning     | Report submit failed; queued locally |
| 1500     | Information | Heartbeat (optional, disabled by default) |

**Configuration:**

Control EventLog behavior via `agent.toml` or environment variables:

```toml
# agent.toml
eventlog_enabled = true
eventlog_level = "info"  # error|warning|info
eventlog_heartbeat_enabled = false
eventlog_min_run_summary_interval_seconds = 300  # throttle repeated run summaries
```

Environment variables:
- `BASELINER_EVENTLOG_ENABLED` (true/false)
- `BASELINER_EVENTLOG_LEVEL` (error|warning|info)
- `BASELINER_EVENTLOG_HEARTBEAT_ENABLED` (true/false)
- `BASELINER_EVENTLOG_MIN_RUN_SUMMARY_INTERVAL_SECONDS` (int)

**Best practices:**
- EventLog emission is conservative by design to avoid Defender noise
- Run summaries (1300/1301) are throttled to prevent spam during tight loops
- Heartbeat events (1500) are disabled by default; enable only if needed for monitoring
- Events include compact JSON payloads for structured data (e.g., policy hash, error details)

### Support Bundles

Generate a comprehensive diagnostic bundle for troubleshooting:

```powershell
baseliner-agent.exe support-bundle
# Creates: %ProgramData%\Baseliner\support-bundle-<hostname>-<timestamp>.zip
```

The bundle includes:
- `status.json` - Full agent status output
- `state.json` - Local agent state (enrollment, policy hashes, run metadata)
- `health.json` - Agent health metrics
- `config/redacted.json` - Configuration with secrets removed
- `logs/` - Recent run logs and agent logs
- `queue/` - Queued report files (if any)
- `diagnostics/eventlog.json` - Recent Windows Event Log entries for BaselinerAgent
- `diagnostics/winget.json` - Winget diagnostics
- `manifest.json` - Bundle metadata and file listing

Options:
- `--since-hours N` - Include only files modified in last N hours (default: 24)
- `--max-run-logs N` - Limit run log count (default: 50)
- `--no-queue` - Exclude queued reports

