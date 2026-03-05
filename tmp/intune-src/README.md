# Agent Packaging (PyInstaller)

This folder contains a pragmatic MVP packaging flow for the **Baseliner Windows agent**.

Goals:
- Produce a self-contained agent binary (`baseliner-agent.exe`) via PyInstaller.
- Produce a separate user-session tray binary (`baseliner-tray.exe`) via PyInstaller (windowed/no console).
- Provide install/uninstall PowerShell scripts suitable for:
  - RMM execution
  - Intune Win32 app install/uninstall command lines
- Run the agent via a **Windows service** (`BaselinerAgent`).

## Build (PyInstaller)

From `agent\`:

```powershell
pwsh -File .\packaging\Build-Agent.ps1
```

Outputs (onedir build):
- `agent\dist\baseliner-agent\baseliner-agent.exe` (and supporting files)
- `agent\dist\baseliner-agent\baseliner-tray.exe` (merged from tray build output)

### Build + Bundle

```powershell
pwsh -File .\packaging\Build-Agent.ps1 -Bundle
```

Outputs:
- `agent\out\baseliner-agent-bundle.zip`

Bundle contents:
- `baseliner-agent.exe` + supporting files (PyInstaller onedir output, flat in the zip)
- `Install-BaselinerAgent.ps1`
- `Uninstall-BaselinerAgent.ps1`
- `README.md`

## Update Agent rollout artifact

`Update Agent` rollouts expect a single downloadable installer artifact + SHA256.
Use `scripts/agent/Update-BaselinerAgent.ps1` as that artifact; it pulls this
`tmp/intune-src` bundle from `<server-url>/agent/latest` (auto-derived from
the enrolled agent server URL), then runs
`Install-BaselinerAgent.ps1` in upgrade mode.

To refresh the payload manifest and print a release payload JSON:

```bash
scripts/agent/prepare-agent-release.sh
```

The script:
- regenerates `tmp/intune-src/manifest.txt`
- publishes payload + updater script under `feed-data/agent/latest`
- computes SHA256 for `scripts/agent/Update-BaselinerAgent.ps1`
- emits JSON suitable for `POST /api/v1/admin/agent-releases`

## Install (RMM / manual)

Unblock scripts if they came from a zip download (Mark-of-the-Web prompt):

```powershell
Get-ChildItem -Path . -Recurse -Filter *.ps1 | Unblock-File
```

Run install from the extracted bundle directory:

```powershell
pwsh -File .\Install-BaselinerAgent.ps1 `
  -ServerUrl "http://localhost:8000" `
  -TenantId "<tenant-id>" `
  -EnrollToken "<one-time-token>" `
  -DeviceKey $env:COMPUTERNAME `
  -Tags "env=dev,site=denver" `
  -IntervalSeconds 900 `
  -HeartbeatIntervalSeconds 60 `
  -JitterSeconds 30
```

Bulk token enrollment (alternative to `-EnrollToken`):

```powershell
pwsh -File .\Install-BaselinerAgent.ps1 `
  -ServerUrl "http://localhost:8000" `
  -TenantId "<tenant-id>" `
  -BulkTokenId "<token-id>" `
  -BulkSecret "<secret>" `
  -DeviceKey $env:COMPUTERNAME
```

Installs:
- Binaries: `C:\\Program Files\\Baseliner\\`
- State/config/logs: `C:\\ProgramData\\Baseliner\\`
- Windows service: `BaselinerAgent` (LocalSystem by default)
- All-users tray startup registration: `HKLM\\Software\\Microsoft\\Windows\\CurrentVersion\\Run\\BaselinerAgentTray`

### What the service runs

The installed service launches a **single long-lived** agent process using:

- `baseliner-agent run-loop`

The cadence is controlled by `C:\\ProgramData\\Baseliner\\agent.toml`:

- `poll_interval_seconds`
- `heartbeat_interval_seconds` (set `0` to disable)
- `jitter_seconds` (also used as a one-time startup jitter)

To change cadence:

1. Edit `agent.toml`
2. Restart the service (`Restart-Service -Name BaselinerAgent`) or reboot

### Tray launch model

- The tray companion is a separate executable: `baseliner-tray.exe`.
- Installer registers it for all users at logon via HKLM Run.
- Service-side direct tray spawn is disabled by default; broker remains service-hosted.

### Logs

There are two useful logs:

- Run-loop stdout/stderr captured by service supervision:
  - `C:\\ProgramData\\Baseliner\\logs\\run-loop.log`
- Structured agent event log (used by support bundles):
  - `C:\\ProgramData\\Baseliner\\logs\\agent.log`

## Intune Win32 App

Use the same scripts.

Install command (example):

```text
%SystemRoot%\Sysnative\WindowsPowerShell\v1.0\powershell.exe -ExecutionPolicy Bypass -File Install-BaselinerAgent.ps1 -ServerUrl https://server.example -EnrollToken <token> -DeviceKey %COMPUTERNAME% -Tags "env=prod,site=nyc"
```

Uninstall command:

```text
%SystemRoot%\Sysnative\WindowsPowerShell\v1.0\powershell.exe -ExecutionPolicy Bypass -File Uninstall-BaselinerAgent.ps1
```

Detection rule suggestion:
- File exists: `C:\\Program Files\\Baseliner\\baseliner-agent.exe`

## Notes / Gotchas

### Editing `agent.toml`

The installer **upserts** schedule keys into `agent.toml` if they are missing.
This is safe to run on top of an existing install without blowing away unrelated keys.

### Running PyInstaller as admin

PyInstaller prints a warning if you build as Administrator. Prefer running `Build-Agent.ps1` from a non-admin terminal.
