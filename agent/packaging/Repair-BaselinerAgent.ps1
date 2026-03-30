[CmdletBinding()]
param(
    [string]$InstallDir = "C:\Program Files\Baseliner",
    [string]$StateDir = "$env:ProgramData\Baseliner"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$svcName = "BaselinerAgent"
$svcDisplay = "Baseliner Agent"
$svcDesc = "Baseliner device agent (Python)."

function Test-IsAdministrator {
    $currentIdentity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($currentIdentity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Ensure-Dir {
    param([Parameter(Mandatory)][string]$Path)
    if (-not (Test-Path -LiteralPath $Path)) {
        New-Item -ItemType Directory -Path $Path -Force | Out-Null
    }
}

function Set-RestrictedAcl {
    param(
        [Parameter(Mandatory)][string]$Path,
        [switch]$Directory
    )
    if (-not (Test-Path -LiteralPath $Path)) { return }
    try {
        if ($Directory) {
            icacls $Path /inheritance:r /grant:r "SYSTEM:(OI)(CI)(F)" "Administrators:(OI)(CI)(F)" | Out-Null
        }
        else {
            icacls $Path /inheritance:r /grant:r "SYSTEM:(F)" "Administrators:(F)" | Out-Null
        }
    }
    catch {
        Write-Host "[WARN] Failed to harden ACL on $Path $_"
    }
}

function Invoke-ScOrThrow {
    param(
        [Parameter(Mandatory)][string[]]$Arguments,
        [Parameter(Mandatory)][string]$Action
    )
    $escaped = $Arguments | ForEach-Object {
        if ($_ -match '[\s"]') {
            '"' + ($_.Replace('"', '\"')) + '"'
        }
        else {
            $_
        }
    }
    $cmd = "sc.exe " + ($escaped -join " ")
    $output = & cmd.exe /d /s /c $cmd 2>&1
    if ($LASTEXITCODE -ne 0) {
        $text = (($output | ForEach-Object { $_.ToString() }) -join [Environment]::NewLine).Trim()
        throw "sc.exe $Action failed (exit_code=$LASTEXITCODE). Command: $cmd`nOutput:`n$text"
    }
}

function Stop-ServiceIfPresent {
    param([Parameter(Mandatory)][string]$ServiceName)

    $svc = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
    if (-not $svc) {
        return
    }

    try {
        if ($svc.Status -ne "Stopped") {
            Stop-Service -Name $ServiceName -Force -ErrorAction SilentlyContinue
            $svc.WaitForStatus("Stopped", [TimeSpan]::FromSeconds(20))
        }
    }
    catch {
        Write-Host "[WARN] Failed to stop service $ServiceName $_"
    }
}

if (-not (Test-IsAdministrator)) {
    throw "Repair must be run from an elevated (Administrator) PowerShell."
}

Write-Host "== Baseliner Agent repair =="
Write-Host "install: $InstallDir"
Write-Host "state:   $StateDir"

$exePath = Join-Path $InstallDir "baseliner-agent.exe"
if (-not (Test-Path -LiteralPath $exePath)) {
    Write-Host "[FAIL] Agent binary not found at $exePath. A full reinstall is required."
    exit 1
}

$logsDir = Join-Path $StateDir "logs"
$queueDir = Join-Path $StateDir "queue"
$runLogsDir = Join-Path $logsDir "runs"
$tokenPath = Join-Path $StateDir "device_token.dpapi"

Ensure-Dir -Path $InstallDir
Ensure-Dir -Path $StateDir
Ensure-Dir -Path $logsDir
Ensure-Dir -Path $queueDir
Ensure-Dir -Path $runLogsDir

Set-RestrictedAcl -Path $InstallDir -Directory
Set-RestrictedAcl -Path $StateDir -Directory
Set-RestrictedAcl -Path $logsDir -Directory
Set-RestrictedAcl -Path $queueDir -Directory
Set-RestrictedAcl -Path $runLogsDir -Directory
if (Test-Path -LiteralPath $tokenPath) {
    Set-RestrictedAcl -Path $tokenPath
}

Stop-ServiceIfPresent -ServiceName $svcName

$binPath = '"' + $exePath + '" --service'
try {
    $existingSvc = Get-Service -Name $svcName -ErrorAction SilentlyContinue
    if ($existingSvc) {
        Write-Host "[INFO] Service exists; repairing configuration"
        Invoke-ScOrThrow -Arguments @("config", $svcName, "binPath=", $binPath, "start=", "auto", "DisplayName=", $svcDisplay) -Action "config"
        Invoke-ScOrThrow -Arguments @("description", $svcName, $svcDesc) -Action "description"
    }
    else {
        Write-Host "[INFO] Service missing; recreating"
        Invoke-ScOrThrow -Arguments @("create", $svcName, "binPath=", $binPath, "start=", "auto", "DisplayName=", $svcDisplay) -Action "create"
        Invoke-ScOrThrow -Arguments @("description", $svcName, $svcDesc) -Action "description"
    }
    Invoke-ScOrThrow -Arguments @("failure", $svcName, "reset=", "86400", "actions=", "restart/60000/restart/60000/restart/60000") -Action "failure"
}
catch {
    Write-Host "[FAIL] Service registration repair failed: ""$($Error[0])"""
    exit 1
}

$regPath = "HKLM:\SYSTEM\CurrentControlSet\Services\$svcName"
New-Item -Path "$regPath\Environment" -Force | Out-Null
Set-ItemProperty -Path "$regPath\Environment" -Name "BASELINER_RUN_AS_SERVICE" -Value "1" | Out-Null
Set-ItemProperty -Path "$regPath\Environment" -Name "BASELINER_TRAY_LAUNCH_MODE" -Value "disabled" | Out-Null

Write-Host "[INFO] Starting service..."
try {
    Start-Service -Name $svcName
    (Get-Service -Name $svcName).WaitForStatus("Running", [TimeSpan]::FromSeconds(30))
    if ((Get-Service -Name $svcName).Status -ne "Running") {
        Write-Host "[FAIL] Service did not reach Running state."
        exit 1
    }
}
catch {
    Write-Host "[FAIL] Service failed to start: ""$($Error[0])"""
    exit 1
}

Write-Host "[OK] Repair complete."
exit 0
