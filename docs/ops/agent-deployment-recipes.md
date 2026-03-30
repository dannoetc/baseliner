# Agent Deployment Recipes

This document outlines the canonical deployment recipes for the Baseliner Windows agent when using managed endpoints via Microsoft Intune or RMM (Remote Monitoring and Management) platforms.

## General Requirements
- Target OS: Windows 10/11 or Windows Server.
- Context: System/Administrator (the service runs as `LocalSystem` by default).
- Network: Ability to reach the Baseliner server API over HTTPS.

## Method 1: Microsoft Intune (Win32 App)

When deploying Baseliner as a Win32 App in Intune, you wrap the agent installation bundle into an `.intunewin` file and configure Intune to execute the installation silently.

### 1. Preparation
Download or build an agent bundle (`baseliner-agent-bundle.zip`) and extract it to a source folder. Package this source folder into an `.intunewin` file using the [Microsoft Win32 Content Prep Tool](https://github.com/microsoft/Microsoft-Win32-Content-Prep-Tool), specifying `Install-BaselinerAgent.ps1` as the setup file.

### 2. Configuration in Endpoint Manager

#### Install Command
The install command passes your specific server URL and enrollment credentials. It explicitly invokes PowerShell in bypass mode to ensure script execution.

```text
%SystemRoot%\Sysnative\WindowsPowerShell\v1.0\powershell.exe -ExecutionPolicy Bypass -NoProfile -NonInteractive -File Install-BaselinerAgent.ps1 -ServerUrl "https://baseliner.yourdomain.com" -EnrollToken "<YOUR_ENROLL_TOKEN>" -StartNow
```
*(Optional args: `-Tags "env=prod,site=hq" -DeviceKey %COMPUTERNAME%`)*

#### Uninstall Command
Cleanly removes the service, scheduled tasks, tray startup registration, and binaries (`Uninstall-BaselinerAgent.ps1` with `-PurgeData` if you desire a total wipe including logs and state).

```text
%SystemRoot%\Sysnative\WindowsPowerShell\v1.0\powershell.exe -ExecutionPolicy Bypass -NoProfile -NonInteractive -File Uninstall-BaselinerAgent.ps1
```

#### Install Behavior
- **Install behavior:** `System`
- **Device restart behavior:** `No specific action`

#### Detection Rules
Intune requires a detection rule to determine if the installation succeeded and to prevent continuous re-installation attempts.
- **Rule format:** `File`
- **Path:** `C:\Program Files\Baseliner`
- **File or folder:** `baseliner-agent.exe`
- **Detection method:** `File or folder exists` (or `String (version)` equality if enforcing a specific required baseline build).

#### Return Codes
The installer emits robust non-zero exit codes upon failure, aligning with standard Win32 App handling. Intune maps `0` to Success.

---

## Method 2: RMM / Scripted Bulk Deployment

If you deploy via an RMM (Datto, ConnectWise, Ninja, etc.), you typically execute a PowerShell script that pulls the installer and executes it, reporting success or failure via the script output or exit codes.

### Recommended RMM Script Template

This script template downloads the updater from the feed and uses it in bootstrap mode. On a
device that is already enrolled, the updater preserves the existing enrollment and only refreshes
the installed payload. On a fresh device, you must provide enrollment material or the updater exits
before install.

```powershell
[CmdletBinding()]
param(
    [string]$ServerUrl = "https://baseliner.yourdomain.com",
    [string]$BulkTokenId = "<YOUR_BULK_TOKEN_ID>",
    [string]$BulkSecret = "<YOUR_BULK_SECRET>"
)

$ErrorActionPreference = "Stop"
$stamp = Get-Date -Format "yyyyMMddHHmmss"
$workDir = Join-Path $env:TEMP "baseliner-install-$stamp"

try {
    Write-Host "Creating temp directory $workDir"
    New-Item -ItemType Directory -Force -Path $workDir | Out-Null

    # The updater can refresh an enrolled agent or bootstrap a fresh install when
    # enrollment material is provided.
    $updaterUrl = "$ServerUrl/agent/latest/Update-BaselinerAgent.ps1"
    $updaterPath = Join-Path $workDir "Update-BaselinerAgent.ps1"
    
    Write-Host "Downloading bootstrap payload from $updaterUrl..."
    Invoke-WebRequest -UseBasicParsing -Uri $updaterUrl -OutFile $updaterPath

    Write-Host "Executing installer..."
    & $updaterPath `
        -ServerUrl $ServerUrl `
        -BulkTokenId $BulkTokenId `
        -BulkSecret $BulkSecret `
        -DeviceKey $env:COMPUTERNAME
    $exitCode = $LASTEXITCODE

    if ($exitCode -eq 0) {
        Write-Host "[OK] Baseliner Agent installed successfully."
    } else {
        Write-Error "[FAIL] Installer exited with code $exitCode."
        exit $exitCode
    }
} catch {
    Write-Error "[FAIL] Pre-install preparation failed: $_"
    exit 1
} finally {
    if (Test-Path -LiteralPath $workDir) {
        Remove-Item -Recurse -Force -LiteralPath $workDir -ErrorAction SilentlyContinue
    }
}
```

### Exit Code Reference
Updater/bootstrap exit codes:
- `0`: Success
- `1`: Enrollment input missing or invalid for bootstrap
- `2`: Network / payload download failure
- `3`: Payload hash validation failure
- `4`: Installer invocation failed (the bundled installer returned non-zero)

Installer exit codes propagated through the updater:
- `1`: Enrollment failed
- `5`: Service registration failed
- `6`: Service start verification failed

*Note: Errors in Tray App startup registration are treated as warnings and do not fail the overall managed deployment (exit code remains 0).*
