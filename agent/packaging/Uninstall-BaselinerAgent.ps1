[CmdletBinding()]
param(
    [string]$TaskName = "Baseliner Agent",

    # Remove ProgramData state/config/logs too.
    [switch]$PurgeData
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
$script:UninstallTranscriptStarted = $false
$script:UninstallTranscriptPath = ""

function Start-UninstallTranscriptIfPossible {
    param([Parameter(Mandatory)][string]$Path)
    try {
        $dir = Split-Path -Parent $Path
        if ($dir -and -not (Test-Path -LiteralPath $dir)) {
            New-Item -ItemType Directory -Force -Path $dir | Out-Null
        }
        Start-Transcript -Path $Path -Force | Out-Null
        $script:UninstallTranscriptStarted = $true
        $script:UninstallTranscriptPath = $Path
        Write-Host "[INFO] Uninstall transcript: $Path"
    }
    catch {
        Write-Host "[WARN] Failed to start uninstall transcript: $_"
    }
}

function Stop-UninstallTranscriptIfStarted {
    if (-not $script:UninstallTranscriptStarted) {
        return
    }
    try {
        Stop-Transcript | Out-Null
    }
    catch {
    }
    finally {
        $script:UninstallTranscriptStarted = $false
    }
}

trap {
    Stop-UninstallTranscriptIfStarted
    throw
}

function Test-IsAdministrator {
    $current = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($current)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

if (-not (Test-IsAdministrator)) {
    throw "Uninstall must be run as Administrator."
}

$bootstrapProgramData = [Environment]::GetFolderPath("CommonApplicationData")
if (-not $bootstrapProgramData) { $bootstrapProgramData = "C:\ProgramData" }
$bootstrapLogsDir = Join-Path $bootstrapProgramData "Baseliner\logs"
$bootstrapTranscriptPath = Join-Path $bootstrapLogsDir ("uninstall-" + (Get-Date -Format "yyyyMMdd-HHmmss") + ".log")
Start-UninstallTranscriptIfPossible -Path $bootstrapTranscriptPath

$programFiles = [Environment]::GetFolderPath("ProgramFiles")
$programData = [Environment]::GetFolderPath("CommonApplicationData")

$InstallDir = Join-Path $programFiles "Baseliner"
$DataDir = Join-Path $programData  "Baseliner"
$trayRunKey = "HKLM:\Software\Microsoft\Windows\CurrentVersion\Run"
$trayRunValue = "BaselinerAgentTray"

Write-Host "== Baseliner Agent uninstall =="
Write-Host "task : $TaskName"
Write-Host "purge: $($PurgeData.IsPresent)"

$existing = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($existing) {
    Write-Host "== removing scheduled task =="
    try { Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue } catch { }
    try { Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false } catch { }
}

# Also stop/delete the Windows service if present (migration path)
$svcName = "BaselinerAgent"
$svc = Get-Service -Name $svcName -ErrorAction SilentlyContinue
if ($svc) {
    Write-Host "== removing Windows service: $svcName =="
    try {
        if ($svc.Status -eq 'Running') {
            Stop-Service -Name $svcName -Force -ErrorAction SilentlyContinue
            Start-Sleep -Seconds 3
        }
    } catch { Write-Host "[WARN] Could not stop service $svcName cleanly: ""$($Error[0])""" }
    
    try {
        $svcObj = Get-WmiObject -Class Win32_Service -Filter "Name='$svcName'"
        if ($svcObj) { $svcObj.delete() | Out-Null }
        else { sc.exe delete $svcName | Out-Null }
        Start-Sleep -Seconds 2
    } catch {
        try { sc.exe delete $svcName | Out-Null } catch { }
    }
}
else {
    Write-Host "== Windows service $svcName not found, skipping =="
}

if (Test-Path -LiteralPath $InstallDir) {
    Write-Host "== removing binaries =="
    try { Remove-Item -Recurse -Force -LiteralPath $InstallDir } catch { }
}

Write-Host "== removing tray startup registration =="
try { Remove-ItemProperty -Path $trayRunKey -Name $trayRunValue -ErrorAction SilentlyContinue } catch { }

if ($script:UninstallTranscriptPath) {
    Write-Host "transcript: $script:UninstallTranscriptPath"
}
Write-Host "[OK] done"
Stop-UninstallTranscriptIfStarted

if ($PurgeData -and (Test-Path -LiteralPath $DataDir)) {
    Write-Host "== removing data =="
    try { Remove-Item -Recurse -Force -LiteralPath $DataDir } catch { }
}
else {
    $logsDir = Join-Path $DataDir "logs"
    if (Test-Path -LiteralPath $logsDir) {
        Write-Host "== PurgeData not set: retaining logs in $logsDir =="
    }
}

exit 0
