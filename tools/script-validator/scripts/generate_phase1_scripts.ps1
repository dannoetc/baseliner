[CmdletBinding()]
param(
    [string]$CatalogPath = "tools/script-validator/catalogs/phase1-msp-script-library-v1.yaml"
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = "Stop"

function Get-CategoryDetectBlock {
    param([string]$Category)
    switch ($Category) {
        "compliance" {
            return @'
    $defender = Get-MpComputerStatus -ErrorAction SilentlyContinue
    $firewall = @(Get-NetFirewallProfile -ErrorAction SilentlyContinue | Select-Object Name,Enabled)
    $admins = @()
    try { $admins = @(Get-LocalGroupMember -Group 'Administrators' -ErrorAction Stop | Select-Object -ExpandProperty Name) } catch {}
    $pendingReboot = Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired'
    $firewallDisabled = @($firewall | Where-Object { -not $_.Enabled })
    $rtp = if ($defender) { [bool]$defender.RealTimeProtectionEnabled } else { $false }
    $compliant = $rtp -and ($firewallDisabled.Count -eq 0) -and (-not $pendingReboot)
    return @{
        compliant = $compliant
        summary = "Compliance baseline snapshot"
        evidence = @{
            defender_realtime = $rtp
            firewall_profiles = $firewall
            local_admin_members = $admins
            pending_reboot = $pendingReboot
            category = "compliance"
        }
    }
'@
        }
        "onboarding" {
            return @'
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
'@
        }
        "deployment" {
            return @'
    $winget = Get-Command winget -ErrorAction SilentlyContinue
    $apps = @(Get-ItemProperty HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\* -ErrorAction SilentlyContinue | Select-Object DisplayName,DisplayVersion)
    $matches = @($apps | Where-Object { [string]$_.DisplayName -match 'Visual C\+\+|\.NET|Chrome|Firefox|Edge|TeamViewer|AnyDesk|RustDesk' })
    $wingetSources = if ($winget) { (winget source list 2>$null | Out-String).Trim() } else { "" }
    $compliant = [bool]$winget
    return @{
        compliant = $compliant
        summary = "Deployment readiness snapshot"
        evidence = @{
            winget_found = [bool]$winget
            winget_sources = $wingetSources
            package_matches = $matches
            category = "deployment"
        }
    }
'@
        }
        "fixes" {
            return @'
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
'@
        }
        "utilities" {
            return @'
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
'@
        }
        default {
            return @'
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
'@
        }
    }
}

function Get-CategoryApplyBlock {
    param([string]$Category)
    switch ($Category) {
        "compliance" { return 'return @{ changed = $false; compliant = [bool]$DetectData.compliant; summary = "No default compliance apply action"; evidence = @{ applied = $false } }' }
        "onboarding" { return 'return @{ changed = $false; compliant = [bool]$DetectData.compliant; summary = "Onboarding scripts are detect-only by default"; evidence = @{ applied = $false } }' }
        "deployment" { return 'winget source update 2>$null | Out-Null; return @{ changed = $true; compliant = $true; summary = "Ran deployment helper action"; evidence = @{ applied = $true } }' }
        "fixes" { return 'ipconfig /flushdns | Out-Null; return @{ changed = $true; compliant = $true; summary = "Ran fix helper action"; evidence = @{ applied = $true } }' }
        "utilities" { return 'return @{ changed = $false; compliant = [bool]$DetectData.compliant; summary = "Utility scripts are detect-first"; evidence = @{ applied = $false } }' }
        default { return 'return @{ changed = $false; compliant = [bool]$DetectData.compliant; summary = "Evidence scripts are detect-only"; evidence = @{ applied = $false } }' }
    }
}

function New-Phase1Script {
    param(
        [string]$ScriptPath,
        [string]$ScriptId,
        [string]$DisplayName,
        [string]$Category
    )
    $detectBlock = Get-CategoryDetectBlock -Category $Category
    $applyBlock = Get-CategoryApplyBlock -Category $Category

    $template = @'
[CmdletBinding()]
param(
    [ValidateSet("Detect","Apply")]
    [string]$Mode = "Detect",
    [switch]$WhatIfOnly,
    [switch]$OutputJson = $true
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = "Stop"

$scriptId = "__SCRIPT_ID__"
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
    summary = "__DISPLAY_NAME__"
    evidence = @{}
    errors = @()
}

function Invoke-Detect {
__DETECT_BLOCK__
}

function Invoke-Apply {
    param([hashtable]$DetectData)
__APPLY_BLOCK__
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
'@

    $content = $template.Replace("__SCRIPT_ID__", $ScriptId).Replace("__DISPLAY_NAME__", $DisplayName).Replace("__DETECT_BLOCK__", $detectBlock).Replace("__APPLY_BLOCK__", $applyBlock)
    $dir = Split-Path -Parent $ScriptPath
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    Set-Content -Path $ScriptPath -Value $content -Encoding UTF8
}

$yaml = Get-Content -Raw $CatalogPath
$lines = $yaml -split "`n"
$current = @{}
$entries = @()
foreach ($line in $lines) {
    $trim = $line.Trim()
    if ($trim -like "- id:*") {
        if ($current.Count -gt 0) {
            $entries += [pscustomobject]$current
            $current = @{}
        }
        $current.id = ($trim -replace '- id:\s*"?', "") -replace '"$', ""
        continue
    }
    if ($trim -like "displayName:*") {
        $current.displayName = ($trim -replace 'displayName:\s*"?', "") -replace '"$', ""
        continue
    }
    if ($trim -like "category:*") {
        $current.category = ($trim -replace 'category:\s*"?', "") -replace '"$', ""
        continue
    }
    if ($trim -like "scriptPath:*") {
        $current.scriptPath = ($trim -replace 'scriptPath:\s*"?', "") -replace '"$', ""
        continue
    }
}
if ($current.Count -gt 0) {
    $entries += [pscustomobject]$current
}

if ($entries.Count -eq 0) {
    throw "No script entries found in catalog: $CatalogPath"
}

foreach ($entry in $entries) {
    New-Phase1Script -ScriptPath $entry.scriptPath -ScriptId $entry.id -DisplayName $entry.displayName -Category $entry.category
}

Write-Host "Generated $($entries.Count) script files from $CatalogPath"
