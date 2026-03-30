# Agent

The Baseliner agent is a Windows-first MVP that:

- Enrolls to the Baseliner server using a one-time enroll token
- Fetches the device's effective policy, applies it, and posts a detailed run report (`run_kind=apply`)
- Optionally posts lightweight **heartbeat** runs between applies (`run_kind=heartbeat`)
- Polls for **device commands** and executes them on schedule

## Install and update (Windows)

Installation is service-first: the installer configures and manages the
`BaselinerAgent` Windows service.

The packaging bundle contains:

- `baseliner-agent\...` (PyInstaller onedir output)
- `Install-BaselinerAgent.ps1`
- `Uninstall-BaselinerAgent.ps1`
- `Update-BaselinerAgent.ps1` (in-place upgrade from the feed)
- `Repair-BaselinerAgent.ps1` — repairs service registration and ACLs without reinstalling

### Build + bundle

From `agent\`:

```powershell
pwsh -File .\packaging\Build-Agent.ps1 -Bundle
```

Output:

- `agent\out\baseliner-agent-bundle.zip`

### Install from the bundle

Extract the bundle zip. If PowerShell warns that scripts came from the internet, unblock them:

```powershell
Get-ChildItem -Path . -Recurse -Filter *.ps1 | Unblock-File
```

Then run:

```powershell
pwsh -File .\Install-BaselinerAgent.ps1 `
  -ServerUrl "http://localhost:8000" `
  -EnrollToken "<one-time-token>" `
  -DeviceKey $env:COMPUTERNAME `
  -Tags "env=dev,site=denver" `
  -IntervalSeconds 900 `
  -HeartbeatIntervalSeconds 60 `
  -JitterSeconds 60

Bulk token enrollment (reusable tokens) uses `-BulkTokenId` + `-BulkSecret` instead of `-EnrollToken`:

```powershell
pwsh -File .\Install-BaselinerAgent.ps1 `
  -ServerUrl "http://localhost:8000" `
  -BulkTokenId "<bulk-token-id>" `
  -BulkSecret "<bulk-secret>" `
  -DeviceKey $env:COMPUTERNAME
```

By default this installs:

- Binaries: `C:\\Program Files\\Baseliner\\`
- State/config/logs: `C:\\ProgramData\\Baseliner\\`
- Windows Service: `BaselinerAgent` (runs as `LocalSystem` by default)

### What the service runs

The installed service launches a **single long-lived** agent process:

- `baseliner-agent run-loop`

The cadence is controlled by `C:\\ProgramData\\Baseliner\\agent.toml`:

- `poll_interval_seconds` (apply cadence)
- `heartbeat_interval_seconds` (set `0` to disable)
- `command_poll_interval_seconds` (device command poll interval)
- `jitter_seconds` (also used as a one-time startup jitter)

To change the schedule:

1. Edit `C:\\ProgramData\\Baseliner\\agent.toml`
2. Restart the service (`Restart-Service -Name BaselinerAgent`) or reboot

## Logs

There are two useful logs:

- Run-loop stdout/stderr (captured by service supervision):
  - `C:\\ProgramData\\Baseliner\\logs\\run-loop.log`
- Structured agent event log (local troubleshooting / support bundles):
  - `C:\\ProgramData\\Baseliner\\logs\\agent.log`

## State and configuration

Default locations:

- Config: `C:\\ProgramData\\Baseliner\\agent.toml`
- Encrypted device token: `C:\\ProgramData\\Baseliner\\device_token.dpapi`
- Health file: `C:\\ProgramData\\Baseliner\\health.json`

### Token protection model

`device_token.dpapi` is protected with Windows DPAPI machine scope (`LocalMachine`), which allows
the agent to run as `LocalSystem` while still reading the token. This protection depends on NTFS ACLs:
the token file and queue/log directories must be restricted to `SYSTEM` and `Administrators`.

The agent supports overriding configuration via environment variables; see `docs\\reference\\configuration.md`.

Tenant-aware deployments can set `tenant_id` in `agent.toml` (or `BASELINER_TENANT_ID`)
to enroll into a specific tenant.

## Running manually

From an elevated terminal (or a terminal with access to the state directory):

```powershell
$Exe = "C:\\Program Files\\Baseliner\\baseliner-agent.exe"
$State = "C:\\ProgramData\\Baseliner"
$Cfg = Join-Path $State "agent.toml"

# Apply once
& $Exe --config $Cfg --state-dir $State run-once --server "http://localhost:8000"

# Run continuously (defaults come from agent.toml)
& $Exe --config $Cfg --state-dir $State run-loop --server "http://localhost:8000"

# Local health
& $Exe --config $Cfg --state-dir $State health show
```

### Health checks and forcing updates

To inspect the current local health snapshot:

```powershell
& $Exe --config $Cfg --state-dir $State health show
```

To force an immediate apply run:

```powershell
& $Exe --config $Cfg --state-dir $State run-once --server "http://localhost:8000"
```

To force a heartbeat (without waiting for the default schedule), run a short-lived loop with a
heartbeat interval:

```powershell
& $Exe --config $Cfg --state-dir $State run-loop --server "http://localhost:8000" `
  --interval 3600 --heartbeat-interval 60 --jitter 0
```

## Support bundle

To collect troubleshooting artifacts (recent logs/state/redacted config) into a zip:

```powershell
$Exe = "C:\\Program Files\\Baseliner\\baseliner-agent.exe"
$State = "C:\\ProgramData\\Baseliner"
$Cfg = Join-Path $State "agent.toml"

& $Exe --config $Cfg --state-dir $State support-bundle --since-hours 24
```

The command prints the created zip path.

## Repair

If the `BaselinerAgent` service is broken but the binary is intact (wrong `binPath`, degraded
ACLs), run the repair script from an elevated terminal. It is included in the bundle and published
next to the updater in the feed:

```powershell
pwsh -File "C:\Path\To\Repair-BaselinerAgent.ps1"
```

The script: stops the service if running, verifies the binary exists, re-creates or reconfigures
the service registration, resets failure recovery actions, repairs NTFS ACLs on the install and
data directories, and restarts the service.

If the binary is missing, a full reinstall via the bundle is required.

## Support bundle — diagnostics

The `support-bundle` command includes a `diagnostics/tray.json` entry that records whether the
agent tray app startup entry is registered in
`HKLM\Software\Microsoft\Windows\CurrentVersion\Run`. This is useful for verifying managed
deployments where the tray is expected (or explicitly not expected).

## Script and software library resolution

When policies reference `script_library` or `software.library_item` resources, the agent resolves
script bodies on-demand using device auth:

- `GET /api/v1/device/script-library/{item_id}/body`
- `GET /api/v1/device/software-library/items/{item_id}/script?kind=<kind>`

Resolved scripts are cached locally with ETags to minimize network traffic.
