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

## Notes
- DPAPI encryption uses the *current Windows user context*. For a service later,
  run the agent consistently under the same account (e.g., LocalSystem) or switch to machine DPAPI.
- Winget diagnostics now capture resolution attempts and can be made verbose via
  `BASELINER_WINGET_DIAGNOSTICS_VERBOSE=1` for larger stdout/stderr tails.
- When winget is missing, the agent can surface a bootstrap plan for installing
  DesktopAppInstaller. By default (`admin_approve`), it reports the plan but will not
  install until explicitly approved via configuration.

**Windows Service**

- **Install**: use the installer script in `agent/packaging/Install-BaselinerAgent.ps1`. Run from an elevated PowerShell and pass required args:

```powershell
cd agent/packaging
#.\Install-BaselinerAgent.ps1 -ServerUrl https://your-server -EnrollToken <TOKEN> -StartNow
```

- The installer will migrate and remove the legacy Scheduled Task `Baseliner Agent` (if present), copy the bundled `baseliner-agent.exe` to `C:\Program Files\Baseliner\`, write configuration under `%ProgramData%\Baseliner\agent.toml`, and install a Windows Service named `BaselinerAgent` (binPath runs the exe with `--service`).

- **Start / Stop / Status**:

```powershell
Get-Service -Name BaselinerAgent
Start-Service -Name BaselinerAgent
Stop-Service -Name BaselinerAgent
```

- **Logs**: service logs are written to `%ProgramData%\Baseliner\logs\service.log`. The agent's run-loop runner (if used) continues to write `%ProgramData%\Baseliner\logs\run-loop.log`.

- **Uninstall**: use `agent/packaging/Uninstall-BaselinerAgent.ps1` (run elevated). The script will stop and delete `BaselinerAgent` service and remove the legacy Scheduled Task if present. Use `-PurgeData` to remove `%ProgramData%\Baseliner`.

- **Verification**: after install (with `-StartNow`):
  - Confirm the Scheduled Task `Baseliner Agent` is absent.
  - Confirm `BaselinerAgent` service exists and is set to `Automatic` and is `Running`.
  - Check `%ProgramData%\Baseliner\logs\service.log` and `%ProgramData%\Baseliner\logs\run-loop.log` for activity.

Note: the service runs as `LocalSystem` by default; DPAPI-encrypted device token behavior remains user-scoped. To avoid DPAPI issues, run the service under a consistent account or switch to machine DPAPI in a later task.

**Packaging / pywin32 notes**

- Building the Windows service exe requires `pywin32` to be available at build time so PyInstaller can collect the necessary DLLs and modules. The PyInstaller spec includes hidden imports for `win32service`, `win32serviceutil`, `win32event`, and `pywintypes` to ensure the frozen bundle contains the pywin32 bits.
- On the build host install `pywin32` in the build environment (e.g., `pip install pywin32`) before running the `Build-Agent.ps1` packaging script.
