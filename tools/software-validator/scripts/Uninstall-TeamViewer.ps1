[CmdletBinding()]
param(
    [switch]$WhatIfOnly
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = "Stop"

function Write-Info {
    param([string]$Message)
    Write-Host "[teamviewer-uninstall] $Message"
}

function Invoke-External {
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [Parameter(Mandatory = $true)][string[]]$Arguments
    )
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $FilePath
    $psi.Arguments = [string]::Join(" ", $Arguments)
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true
    $p = New-Object System.Diagnostics.Process
    $p.StartInfo = $psi
    [void]$p.Start()
    $stdout = $p.StandardOutput.ReadToEnd()
    $stderr = $p.StandardError.ReadToEnd()
    $p.WaitForExit()
    return @{
        exit_code = [int]$p.ExitCode
        stdout = $stdout
        stderr = $stderr
        command = "$FilePath $($psi.Arguments)"
    }
}

function Get-TeamViewerRegistryEntries {
    $paths = @(
        "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*",
        "HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*"
    )
    $entries = @()
    foreach ($path in $paths) {
        $items = Get-ItemProperty -Path $path -ErrorAction SilentlyContinue
        foreach ($item in $items) {
            if (-not $item.PSObject.Properties["DisplayName"]) {
                continue
            }
            $display = [string]$item.PSObject.Properties["DisplayName"].Value
            if ([string]::IsNullOrWhiteSpace($display)) {
                continue
            }
            if ($display -match "TeamViewer") {
                $entries += $item
            }
        }
    }
    return @($entries)
}

function Test-TeamViewerInstalled {
    $entries = @(Get-TeamViewerRegistryEntries)
    if ($entries.Length -gt 0) {
        return $true
    }
    $detect = Invoke-External -FilePath "winget" -Arguments @("list","--id","TeamViewer.TeamViewer","--exact")
    if ($detect.exit_code -eq 0 -and $detect.stdout -match "TeamViewer\.TeamViewer") {
        return $true
    }
    return $false
}

function Invoke-WingetUninstall {
    Write-Info "Trying winget uninstall for TeamViewer.TeamViewer."
    return Invoke-External -FilePath "winget" -Arguments @(
        "uninstall",
        "--id", "TeamViewer.TeamViewer",
        "--exact",
        "--silent",
        "--disable-interactivity",
        "--source", "winget"
    )
}

function Stop-TeamViewerRuntime {
    Write-Info "Stopping TeamViewer service/processes before uninstall."
    try {
        $svc = Get-Service -Name "TeamViewer" -ErrorAction SilentlyContinue
        if ($null -ne $svc) {
            try {
                & sc.exe config TeamViewer start= disabled | Out-Null
            } catch {
            }
            try {
                Stop-Service -Name "TeamViewer" -Force -ErrorAction SilentlyContinue
            } catch {
            }
            Start-Sleep -Seconds 2
        }
    } catch {
    }

    $procs = Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.ProcessName -like "TeamViewer*" }
    foreach ($proc in $procs) {
        try {
            Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
        } catch {
        }
    }
    Start-Sleep -Seconds 1
}

function Invoke-RegistryUninstall {
    $entries = @(Get-TeamViewerRegistryEntries)
    $results = @()
    foreach ($entry in $entries) {
        $display = ""
        if ($entry.PSObject.Properties["DisplayName"]) {
            $display = [string]$entry.PSObject.Properties["DisplayName"].Value
        }
        $uninstallString = ""
        if ($entry.PSObject.Properties["UninstallString"]) {
            $uninstallString = [string]$entry.PSObject.Properties["UninstallString"].Value
        }
        $quietString = ""
        if ($entry.PSObject.Properties["QuietUninstallString"]) {
            $quietString = [string]$entry.PSObject.Properties["QuietUninstallString"].Value
        }
        if (-not [string]::IsNullOrWhiteSpace($quietString)) {
            $uninstallString = $quietString
        }
        if ([string]::IsNullOrWhiteSpace($uninstallString)) {
            continue
        }
        Write-Info ("Registry uninstall candidate: " + $display)
        if ($uninstallString -match "MsiExec(\.exe)?") {
            $productCode = $null
            if ($uninstallString -match "\{[A-Fa-f0-9\-]+\}") {
                $productCode = $matches[0]
            }
            if ($null -ne $productCode) {
                $result = Invoke-External -FilePath "msiexec.exe" -Arguments @("/x", $productCode, "/qn", "REBOOT=ReallySuppress")
                $results += $result
                continue
            }
        }

        $commandToRun = $uninstallString
        if ($commandToRun -notmatch "/S" -and $commandToRun -notmatch "/quiet" -and $commandToRun -notmatch "/qn") {
            $commandToRun = "$commandToRun /S"
        }
        $result = Invoke-External -FilePath "cmd.exe" -Arguments @("/c", $commandToRun)
        $results += $result
    }
    return $results
}

$summary = [ordered]@{
    started_at = (Get-Date).ToUniversalTime().ToString("o")
    what_if = [bool]$WhatIfOnly
    before_installed = $false
    after_installed = $false
    winget_uninstall = $null
    registry_uninstall = @()
    outcome = "unknown"
}

$summary.before_installed = Test-TeamViewerInstalled
if (-not $summary.before_installed) {
    Write-Info "TeamViewer already absent."
    $summary.outcome = "already_absent"
    $summary.after_installed = $false
    $summary | ConvertTo-Json -Depth 6
    exit 0
}

if ($WhatIfOnly) {
    Write-Info "WhatIfOnly specified; no uninstall changes applied."
    $summary.outcome = "whatif_only"
    $summary.after_installed = Test-TeamViewerInstalled
    $summary | ConvertTo-Json -Depth 6
    exit 0
}

Stop-TeamViewerRuntime
$wingetResult = Invoke-WingetUninstall
$summary.winget_uninstall = $wingetResult

$midInstalled = Test-TeamViewerInstalled
if ($midInstalled) {
    Write-Info "TeamViewer still detected after winget uninstall; trying registry uninstall fallback."
    Stop-TeamViewerRuntime
    $regResults = Invoke-RegistryUninstall
    $summary.registry_uninstall = $regResults
}

$summary.after_installed = Test-TeamViewerInstalled
if (-not $summary.after_installed) {
    $summary.outcome = "uninstalled"
    $summary | ConvertTo-Json -Depth 6
    exit 0
}

$summary.outcome = "failed_still_installed"
$summary | ConvertTo-Json -Depth 6
exit 1
