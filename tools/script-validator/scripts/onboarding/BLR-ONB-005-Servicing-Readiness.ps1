[CmdletBinding()]
param(
    [ValidateSet("Detect","Apply")]
    [string]$Mode = "Detect",
    [switch]$WhatIfOnly,
    [switch]$OutputJson = $true
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = "Stop"

$scriptId = "BLR-ONB-005"
$scriptVersion = "1.0.0"

$result = [ordered]@{
    script_id = $scriptId
    script_version = $scriptVersion
    started_at = (Get-Date).ToUniversalTime().ToString("o")
    finished_at = $null
    mode = $Mode
    what_if = [bool]$WhatIfOnly
    compliant = $false
    changed = $false
    outcome = "unknown"
    summary = "Windows Update Servicing Readiness"
    evidence = @{}
    errors = @()
}

function Invoke-Detect {
    $os = Get-CimInstance Win32_OperatingSystem -ErrorAction SilentlyContinue
    $cs = Get-CimInstance Win32_ComputerSystem -ErrorAction SilentlyContinue
    $disk = Get-CimInstance Win32_LogicalDisk -Filter "DeviceID='C:'" -ErrorAction SilentlyContinue
    $freeGb = if ($disk) { [math]::Round($disk.FreeSpace / 1GB, 2) } else { 0 }
    $adapters = @(Get-NetAdapter -ErrorAction SilentlyContinue | Where-Object { $_.Status -eq 'Up' } | Select-Object Name,Status,LinkSpeed)
    $pendingReboot = Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired'
    $compliant = ($freeGb -ge 20) -and ($adapters.Count -gt 0)
    return @{
        compliant = $compliant
        summary = "Onboarding readiness snapshot"
        evidence = @{
            hostname = $env:COMPUTERNAME
            os_caption = $os.Caption
            os_build = $os.BuildNumber
            model = $cs.Model
            free_disk_gb = $freeGb
            active_adapters = $adapters
            pending_reboot = $pendingReboot
            category = "onboarding"
        }
    }
}

function Invoke-Apply {
    param([hashtable]$DetectData)
return @{ changed = $false; compliant = [bool]$DetectData.compliant; summary = "Onboarding scripts are detect-only by default"; evidence = @{ applied = $false } }
}

try {
    $detect = Invoke-Detect
    if (-not ($detect -is [hashtable])) {
        throw "Detect result must be hashtable"
    }
    $result.compliant = [bool]$detect.compliant
    if ($detect.ContainsKey("summary")) { $result.summary = [string]$detect.summary }
    if ($detect.ContainsKey("evidence") -and $detect.evidence -is [hashtable]) { $result.evidence = $detect.evidence }

    if ($Mode -eq "Apply") {
        if ($WhatIfOnly) {
            $result.outcome = "what_if_no_changes"
        } elseif (-not $result.compliant) {
            $apply = Invoke-Apply -DetectData $detect
            if ($apply -is [hashtable]) {
                if ($apply.ContainsKey("changed")) { $result.changed = [bool]$apply.changed }
                if ($apply.ContainsKey("compliant")) { $result.compliant = [bool]$apply.compliant }
                if ($apply.ContainsKey("summary")) { $result.summary = [string]$apply.summary }
                if ($apply.ContainsKey("evidence") -and $apply.evidence -is [hashtable]) {
                    foreach ($k in $apply.evidence.Keys) { $result.evidence[$k] = $apply.evidence[$k] }
                }
            }
            $result.outcome = if ($result.compliant) { "remediated" } else { "apply_failed" }
        } else {
            $result.outcome = "already_compliant"
        }
    } else {
        $result.outcome = if ($result.compliant) { "compliant" } else { "non_compliant" }
    }
}
catch {
    $result.errors += [string]$_.Exception.Message
    $result.outcome = "error"
}
finally {
    $result.finished_at = (Get-Date).ToUniversalTime().ToString("o")
    if ($OutputJson) {
        $result | ConvertTo-Json -Depth 10
    } else {
        Write-Host ($result | ConvertTo-Json -Depth 10)
    }
}

if ($result.errors.Count -gt 0) { exit 2 }
if ([bool]$result.compliant) { exit 0 }
exit 1
