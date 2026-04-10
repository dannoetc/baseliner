# Agent Packaging

This folder contains a pragmatic MVP packaging flow for the **Baseliner Windows agent**.

Goals:
- Produce a self-contained agent binary (`baseliner-agent.exe`) via PyInstaller.
- Produce a separate user-session tray binary (`baseliner-tray.exe`) with a preferred native Rust build, a `.NET 8` fallback, and a final Python fallback.
- Provide install/uninstall PowerShell scripts suitable for:
  - RMM execution
  - Intune Win32 app install/uninstall command lines
- Run the agent via a **Windows service** (`BaselinerAgent`).

## Build

From `agent\`:

```powershell
pwsh -File .\packaging\Build-Agent.ps1
```

Outputs (onedir build):
- `agent\dist\baseliner-agent\baseliner-agent.exe` (and supporting files)
- `agent\dist\baseliner-agent\baseliner-tray.exe` (merged from tray build output)

Build behavior:

- Service/runtime payload: always built with PyInstaller.
- Tray payload: built from `agent\desktop\baseliner-tray` with `cargo` when a Rust toolchain is available.
- If Rust is unavailable, `Build-Agent.ps1` falls back to `agent\desktop\Baseliner.AgentTray` when a `.NET 8 SDK` is present.
- If neither native toolchain is present, packaging still falls back to the legacy Python tray build.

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
- `Update-BaselinerAgent.ps1`
- `Repair-BaselinerAgent.ps1`
- `README.md`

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
- The desktop app is broker-first and falls back to local `tray-status` reads if the broker is unavailable.

### Logs

There are two useful logs:

- Run-loop stdout/stderr captured by service supervision:
  - `C:\\ProgramData\\Baseliner\\logs\\run-loop.log`
- Structured agent event log (used by support bundles):
  - `C:\\ProgramData\\Baseliner\\logs\\agent.log`
- Installer transcripts:
  - `C:\\ProgramData\\Baseliner\\logs\\installer-<timestamp>.log`
- Uninstall transcripts:
  - `C:\\ProgramData\\Baseliner\\logs\\uninstall-<timestamp>.log`

## Lifecycle smoke

Use the smoke harness on a Windows test box to verify the customer-pilot install path end to end:

```powershell
pwsh -File .\scripts\smoke-agent-lifecycle.ps1 -ServerUrl https://server.example -Build
```

What it checks:

- payload build or reuse
- install and service startup
- broker `Ping`
- broker `GetSnapshot`
- broker `CreateSupportBundle`
- tray startup registration
- uninstall cleanup unless `-KeepInstalled` is set

## Update smoke

Use the updater smoke harness to verify `Update-BaselinerAgent.ps1` against a staged payload:

```powershell
pwsh -File .\scripts\smoke-agent-update.ps1 -ServerUrl https://server.example
```

The updater now supports:

- deterministic update transcripts under `C:\\ProgramData\\Baseliner\\logs\\update-<timestamp>.log`
- deferred service-hosted updates via a one-shot SYSTEM scheduled task so the updater can finish before the running `baseliner-agent.exe` is replaced
- machine-wide payload staging under `C:\\ProgramData\\Baseliner\\updates\\<timestamp>` so deferred tasks do not depend on `%TEMP%`
- local payload validation with `-LocalPayloadDir`
- optional hash verification through `manifest.sha256`
- bootstrap enrollment when `-EnrollToken` or `-BulkTokenId/-BulkSecret` are provided on a not-yet-enrolled device
- fail-fast protection on fresh hosts when enrollment material is missing

When the updater detects an already-installed `BaselinerAgent` service in upgrade mode, it now stages
the payload and helper script under `C:\\ProgramData\\Baseliner\\updates\\<timestamp>`, runs the
actual install through a short-lived scheduled task, and writes a helper transcript to
`C:\\ProgramData\\Baseliner\\logs\\deferred-update-<timestamp>.log`.

## Repair

If the service registration or ACLs drift but the installed binary is still present, run:

```powershell
pwsh -File .\Repair-BaselinerAgent.ps1
```

The repair script re-applies the service `binPath`, service environment, failure actions, and
restricted ACLs used by the installer, then verifies the service can reach `Running`.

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

### Native tray prerequisite

To publish the preferred tray build, install a Rust toolchain with `cargo` on the build host.
If Rust is unavailable, a `.NET 8 SDK` still enables the older native fallback build.
