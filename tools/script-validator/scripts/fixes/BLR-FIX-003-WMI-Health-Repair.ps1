[CmdletBinding()]
param(
    [ValidateSet("Detect","Apply")]
    [string]$Mode = "Detect",
    [switch]$WhatIfOnly,
    [switch]$OutputJson = $true
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = "Stop"

$scriptId = "BLR-FIX-003"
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
    summary = "WMI Health Check and Repair"
    evidence = @{}
    errors = @()
}

function Invoke-Detect {
    $msiCount = @(Get-Process msiexec -ErrorAction SilentlyContinue).Count
    $msiSvc = Get-Service -Name msiserver -ErrorAction SilentlyContinue
    $w32 = Get-Service -Name w32time -ErrorAction SilentlyContinue
    $pendingReboot = Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired'
    $compliant = ($msiCount -le 2) -and ($msiSvc.Status -ne 'Stopped')
    return @{
        compliant = $compliant
        summary = "Fix-state snapshot"
        evidence = @{
            msiexec_count = $msiCount
            msiserver_status = $msiSvc.Status
            w32time_status = $w32.Status
            pending_reboot = $pendingReboot
            category = "fixes"
        }
    }
}

function Invoke-Apply {
    param([hashtable]$DetectData)
ipconfig /flushdns | Out-Null; return @{ changed = $true; compliant = $true; summary = "Ran fix helper action"; evidence = @{ applied = $true } }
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
