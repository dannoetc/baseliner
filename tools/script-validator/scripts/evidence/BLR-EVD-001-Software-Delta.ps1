[CmdletBinding()]
param(
    [ValidateSet("Detect","Apply")]
    [string]$Mode = "Detect",
    [switch]$WhatIfOnly,
    [switch]$OutputJson = $true
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = "Stop"

$scriptId = "BLR-EVD-001"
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
    summary = "Installed Software Delta Report"
    evidence = @{}
    errors = @()
}

function Invoke-Detect {
    $software = @(Get-ItemProperty HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\* -ErrorAction SilentlyContinue | Select-Object -First 100 DisplayName,DisplayVersion)
    $securityEvents = @()
    try {
        $since = (Get-Date).AddHours(-24)
        $securityEvents = @(Get-WinEvent -FilterHashtable @{ LogName='Security'; StartTime=$since; Id=@(4624,4625,4672,4720,4728,4732) } -ErrorAction Stop | Select-Object -First 50 Id,TimeCreated)
    } catch {}
    return @{
        compliant = $true
        summary = "Evidence snapshot"
        evidence = @{
            software_sample = $software
            security_events_sample = $securityEvents
            category = "evidence"
        }
    }
}

function Invoke-Apply {
    param([hashtable]$DetectData)
return @{ changed = $false; compliant = [bool]$DetectData.compliant; summary = "Evidence scripts are detect-only"; evidence = @{ applied = $false } }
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
