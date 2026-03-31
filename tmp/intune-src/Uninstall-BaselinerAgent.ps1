[CmdletBinding()]
param(
    [string]$TaskName = "Baseliner Agent",

    # Remove ProgramData state/config/logs too.
    [switch]$PurgeData
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

function Test-IsAdministrator {
    $current = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($current)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

if (-not (Test-IsAdministrator)) {
    throw "Uninstall must be run as Administrator."
}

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
    try { if ($svc.Status -eq 'Running') { Stop-Service -Name $svcName -Force -ErrorAction SilentlyContinue } } catch { }
    try { sc.exe delete $svcName | Out-Null } catch { }
}

if (Test-Path -LiteralPath $InstallDir) {
    Write-Host "== removing binaries =="
    try { Remove-Item -Recurse -Force -LiteralPath $InstallDir } catch { }
}

Write-Host "== removing tray startup registration =="
try { Remove-ItemProperty -Path $trayRunKey -Name $trayRunValue -ErrorAction SilentlyContinue } catch { }

if ($PurgeData -and (Test-Path -LiteralPath $DataDir)) {
    Write-Host "== removing data =="
    try { Remove-Item -Recurse -Force -LiteralPath $DataDir } catch { }
}

Write-Host "[OK] done"
