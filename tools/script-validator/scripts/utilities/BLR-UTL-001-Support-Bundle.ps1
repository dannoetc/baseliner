[CmdletBinding()]
param(
    [ValidateSet("Detect","Apply")]
    [string]$Mode = "Detect",
    [switch]$WhatIfOnly,
    [switch]$OutputJson = $true
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = "Stop"

$scriptId = "BLR-UTL-001"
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
    summary = "Baseliner Support Bundle Collector"
    evidence = @{}
    errors = @()
}

function Invoke-Detect {
    $logDir = 'C:\ProgramData\Baseliner\logs'
    $logExists = Test-Path $logDir
    $temp = $env:TEMP
    $tempCount = @(Get-ChildItem $temp -ErrorAction SilentlyContinue).Count
    $services = @('wuauserv','BITS','WinDefend') | ForEach-Object {
        $svc = Get-Service -Name $_ -ErrorAction SilentlyContinue
        if ($svc) { [pscustomobject]@{ name = $svc.Name; status = $svc.Status } }
    }
    return @{
        compliant = $true
        summary = "Utility snapshot"
        evidence = @{
            baseliner_logs_exists = $logExists
            temp_path = $temp
            temp_item_count = $tempCount
            service_states = $services
            category = "utilities"
        }
    }
}

function Invoke-Apply {
    param([hashtable]$DetectData)
return @{ changed = $false; compliant = [bool]$DetectData.compliant; summary = "Utility scripts are detect-first"; evidence = @{ applied = $false } }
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
