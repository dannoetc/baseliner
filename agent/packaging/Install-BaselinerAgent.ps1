[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [string]$ServerUrl,

    # Single-use enroll token. Required if the device is not enrolled yet, or if -ReEnroll is set.
    [string]$EnrollToken = "",

    # Bulk enroll token id. Use with -BulkSecret instead of -EnrollToken.
    [string]$BulkTokenId = "",

    # Bulk enroll token secret. Use with -BulkTokenId instead of -EnrollToken.
    [string]$BulkSecret = "",

    # Default to hostname.
    [string]$DeviceKey = $env:COMPUTERNAME,

    # Optional: tenant id for multi-tenant enrollments.
    [string]$TenantId = "",

    # Comma-separated tags, e.g. "env=dev,site=denver"
    [string]$Tags = "",

    # Apply cadence (agent.toml: poll_interval_seconds)
    [int]$IntervalSeconds = 900,

    # Heartbeat cadence (agent.toml: heartbeat_interval_seconds). 0 disables heartbeat.
    [int]$HeartbeatIntervalSeconds = 60,

    # Jitter applied to scheduling (agent.toml: jitter_seconds). Also used as one-time startup jitter.
    [int]$JitterSeconds = 60,

    # If set, re-enroll even if a device token exists.
    [switch]$ReEnroll = $false,

    # Start the Windows service immediately after install.
    [switch]$StartNow = $false,

    # If set, do not attempt to enroll (useful if you are just updating files).
    [switch]$SkipEnroll = $false,

    # If set, do not register all-users tray startup at logon.
    [switch]$DisableTrayStartup = $false
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
$script:InstallerTranscriptStarted = $false
$script:InstallerTranscriptPath = ""

function Start-InstallerTranscriptIfPossible {
    param([Parameter(Mandatory)][string]$Path)
    try {
        $dir = Split-Path -Parent $Path
        if ($dir -and -not (Test-Path -LiteralPath $dir)) {
            New-Item -ItemType Directory -Force -Path $dir | Out-Null
        }
        Start-Transcript -Path $Path -Force | Out-Null
        $script:InstallerTranscriptStarted = $true
        $script:InstallerTranscriptPath = $Path
        Write-Host "[INFO] Installer transcript: $Path"
    }
    catch {
        Write-Host "[WARN] Failed to start installer transcript: $_"
    }
}

function Stop-InstallerTranscriptIfStarted {
    if (-not $script:InstallerTranscriptStarted) {
        return
    }
    try {
        Stop-Transcript | Out-Null
    }
    catch {
    }
    finally {
        $script:InstallerTranscriptStarted = $false
    }
}

trap {
    Stop-InstallerTranscriptIfStarted
    throw
}

function Test-IsAdministrator {
    $currentIdentity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($currentIdentity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Write-Utf8NoBom {
    param(
        [Parameter(Mandatory)][string]$Path,
        [Parameter(Mandatory)][string]$Content
    )
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($Path, $Content, $utf8NoBom)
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

function Stop-ExistingTaskIfAny {
    param([Parameter(Mandatory)][string]$TaskName)
    try {
        $info = Get-ScheduledTaskInfo -TaskName $TaskName -ErrorAction Stop
        if ($info.State -eq "Running") {
            Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue | Out-Null
            Start-Sleep -Seconds 2
        }
    }
    catch {
        # Task doesn't exist
    }
}

function Remove-ExistingTaskIfAny {
    param([Parameter(Mandatory)][string]$TaskName)
    try {
        Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction Stop | Out-Null
    }
    catch {
        # ignore
    }
}

function Set-MachineRunValue {
    param(
        [Parameter(Mandatory)][string]$ValueName,
        [Parameter(Mandatory)][string]$Command
    )
    $runKey = "HKLM:\Software\Microsoft\Windows\CurrentVersion\Run"
    New-Item -Path $runKey -Force | Out-Null
    Set-ItemProperty -Path $runKey -Name $ValueName -Value $Command | Out-Null
}

function Remove-MachineRunValue {
    param([Parameter(Mandatory)][string]$ValueName)
    $runKey = "HKLM:\Software\Microsoft\Windows\CurrentVersion\Run"
    try { Remove-ItemProperty -Path $runKey -Name $ValueName -ErrorAction SilentlyContinue } catch { }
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

function Stop-ProcessesByName {
    param([Parameter(Mandatory)][string[]]$Names)

    foreach ($name in $Names) {
        try {
            Get-Process -Name $name -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
        }
        catch {
            Write-Host "[WARN] Failed to stop process $name $_"
        }
    }
}

function Stop-InstalledAgentForUpgrade {
    param(
        [Parameter(Mandatory)][string]$ServiceName,
        [Parameter(Mandatory)][string[]]$ProcessNames
    )

    Stop-ServiceIfPresent -ServiceName $ServiceName
    Stop-ProcessesByName -Names $ProcessNames
    Start-Sleep -Seconds 2
}

function Invoke-ScOrThrow {
    param(
        [Parameter(Mandatory)][string[]]$Arguments,
        [Parameter(Mandatory)][string]$Action
    )
    # Route via cmd.exe to avoid PS 5.1 native argument quoting bugs with sc.exe.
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

function Resolve-AgentExe {
    param([Parameter(Mandatory)][string]$PackagingDir)

    # Prefer alongside this script (bundle extraction folder).
    $scriptExe = Join-Path $PackagingDir "baseliner-agent.exe"
    if (Test-Path -LiteralPath $scriptExe) { return (Resolve-Path -LiteralPath $scriptExe).Path }

    # Next, dev tree dist locations (when running installer from repo).
    $distDir = Join-Path $PackagingDir "..\dist"
    $exe1 = Join-Path $distDir "baseliner-agent\baseliner-agent.exe"
    $exe2 = Join-Path $distDir "baseliner-agent.exe"
    if (Test-Path -LiteralPath $exe1) { return (Resolve-Path -LiteralPath $exe1).Path }
    if (Test-Path -LiteralPath $exe2) { return (Resolve-Path -LiteralPath $exe2).Path }

    # Last resort: current working dir.
    $cwdExe = Join-Path (Get-Location) "baseliner-agent.exe"
    if (Test-Path -LiteralPath $cwdExe) { return (Resolve-Path -LiteralPath $cwdExe).Path }

    throw "Could not find baseliner-agent.exe. Expected it next to this installer (bundle), or in agent\dist."
}

function Copy-AgentPayload {
    param(
        [Parameter(Mandatory)][string]$PayloadExe,
        [Parameter(Mandatory)][string]$InstallDir
    )

    $payloadDir = Split-Path -Parent $PayloadExe
    if (-not (Test-Path -LiteralPath $payloadDir)) {
        throw "Payload directory not found: $payloadDir"
    }

    if (Test-Path -LiteralPath $InstallDir) {
        Get-ChildItem -LiteralPath $InstallDir -Force | ForEach-Object {
            Remove-Item -LiteralPath $_.FullName -Recurse -Force -ErrorAction SilentlyContinue
        }
    }

    $exclude = @(
        "Install-BaselinerAgent.ps1",
        "Uninstall-BaselinerAgent.ps1",
        "README.md"
    )
    Copy-Item -Path (Join-Path $payloadDir "*") -Destination $InstallDir -Recurse -Force -Exclude $exclude
}

function Escape-TomlString {
    param([Parameter(Mandatory)][string]$Value)
    # minimal TOML string escaping
    return $Value.Replace('\', '\\').Replace('"', '\"')
}

function Toml-StringLiteral {
    param([Parameter(Mandatory)][string]$Value)
    return '"' + (Escape-TomlString $Value) + '"'
}

function Set-TomlKey {
    <#
      Upsert a TOML key either at top-level or within [agent] if that section exists.
      - If key exists in target, replace its value.
      - If key does not exist, insert it at end of target section.
    #>
    param(
        [Parameter(Mandatory)][string]$Path,
        [Parameter(Mandatory)][string]$Key,
        [Parameter(Mandatory)][string]$ValueLiteral
    )

    $text = ""
    if (Test-Path -LiteralPath $Path) {
        $text = Get-Content -LiteralPath $Path -Raw -ErrorAction SilentlyContinue
        if ($null -eq $text) { $text = "" }
    }

    # Normalize newlines to \n for processing
    $text = $text -replace "`r`n", "`n"
    $lines = $text -split "`n", 0, "SimpleMatch"

    $agentHeader = -1
    for ($i = 0; $i -lt $lines.Count; $i++) {
        if ($lines[$i] -match '^\s*\[agent\]\s*$') { $agentHeader = $i; break }
    }

    $targetStart = 0
    $targetEnd = $lines.Count

    if ($agentHeader -ge 0) {
        $targetStart = $agentHeader + 1
        $targetEnd = $lines.Count
        for ($j = $targetStart; $j -lt $lines.Count; $j++) {
            if ($lines[$j] -match '^\s*\[.*\]\s*$') { $targetEnd = $j; break }
        }
    }

    $keyRegex = '^\s*' + [regex]::Escape($Key) + '\s*='
    $replaced = $false
    for ($i = $targetStart; $i -lt $targetEnd; $i++) {
        if ($lines[$i] -match $keyRegex) {
            $lines[$i] = "$Key = $ValueLiteral"
            $replaced = $true
            break
        }
    }

    if (-not $replaced) {
        # Insert before targetEnd
        $newLines = New-Object System.Collections.Generic.List[string]
        for ($i = 0; $i -lt $lines.Count; $i++) {
            if ($i -eq $targetEnd) {
                $newLines.Add("$Key = $ValueLiteral")
            }
            $newLines.Add($lines[$i])
        }
        if ($targetEnd -ge $lines.Count) {
            $newLines.Add("$Key = $ValueLiteral")
        }
        $lines = $newLines.ToArray()
    }

    $final = ($lines -join "`r`n").TrimEnd() + "`r`n"
    Write-Utf8NoBom -Path $Path -Content $final
}

if (-not (Test-IsAdministrator)) {
    throw "This installer must be run from an elevated (Administrator) PowerShell."
}

$bootstrapProgramData = $env:ProgramData
if (-not $bootstrapProgramData) { $bootstrapProgramData = "C:\ProgramData" }
$bootstrapLogsDir = Join-Path $bootstrapProgramData "Baseliner\logs"
$bootstrapTranscriptPath = Join-Path $bootstrapLogsDir ("installer-" + (Get-Date -Format "yyyyMMdd-HHmmss") + ".log")
Start-InstallerTranscriptIfPossible -Path $bootstrapTranscriptPath

if ($IntervalSeconds -lt 30) { throw "IntervalSeconds must be >= 30 (got $IntervalSeconds)" }
if ($HeartbeatIntervalSeconds -lt 0) { throw "HeartbeatIntervalSeconds must be >= 0 (got $HeartbeatIntervalSeconds)" }
if ($JitterSeconds -lt 0) { throw "JitterSeconds must be >= 0 (got $JitterSeconds)" }
if ($EnrollToken -and ($BulkTokenId -or $BulkSecret)) {
    throw "Use either -EnrollToken or the -BulkTokenId/-BulkSecret pair."
}
if (($BulkTokenId -and -not $BulkSecret) -or ($BulkSecret -and -not $BulkTokenId)) {
    throw "-BulkTokenId and -BulkSecret must be provided together."
}

$PackagingDir = Split-Path -Parent $MyInvocation.MyCommand.Path

$programFiles = $env:ProgramW6432
if (-not $programFiles) { $programFiles = $env:ProgramFiles }
if (-not $programFiles) { $programFiles = "C:\Program Files" }
$installDir = Join-Path $programFiles "Baseliner"
$exePath = Join-Path $installDir "baseliner-agent.exe"
$trayExePath = Join-Path $installDir "baseliner-tray.exe"
$runnerPath = Join-Path $installDir "baseliner-agent-run.ps1"

$programData = $env:ProgramData
if (-not $programData) { $programData = "C:\ProgramData" }
$stateDir = Join-Path $programData "Baseliner"
$configPath = Join-Path $stateDir "agent.toml"
$logsDir = Join-Path $stateDir "logs"
$queueDir = Join-Path $stateDir "queue"
$runLogsDir = Join-Path $logsDir "runs"
$runLoopLog = Join-Path $logsDir "run-loop.log"
$taskName = "Baseliner Agent"
$trayRunValueName = "BaselinerAgentTray"
$svcName = "BaselinerAgent"
$svcDisplay = "Baseliner Agent"
$svcDesc = "Baseliner device agent (Python)."

Write-Host "[INFO] InstallDir:   $installDir"
Write-Host "[INFO] StateDir:     $stateDir"
Write-Host "[INFO] Config:       $configPath"
Write-Host "[INFO] Run-loop log: $runLoopLog"
Write-Host "[INFO] TaskName:     $taskName"

Ensure-Dir -Path $installDir
Ensure-Dir -Path $stateDir
Ensure-Dir -Path $logsDir
Ensure-Dir -Path $queueDir
Ensure-Dir -Path $runLogsDir
Set-RestrictedAcl -Path $logsDir -Directory
Set-RestrictedAcl -Path $queueDir -Directory
Set-RestrictedAcl -Path $runLogsDir -Directory

# Migrate old Scheduled Task if present: stop and remove it.
Stop-ExistingTaskIfAny -TaskName $taskName
Remove-ExistingTaskIfAny -TaskName $taskName
Stop-InstalledAgentForUpgrade -ServiceName $svcName -ProcessNames @("baseliner-agent", "baseliner-tray")

# Copy agent payload (onedir output)
$payloadExe = Resolve-AgentExe -PackagingDir $PackagingDir
Write-Host "[INFO] PayloadExe:  $payloadExe"
Copy-AgentPayload -PayloadExe $payloadExe -InstallDir $installDir
Write-Host "[OK] Copied agent payload: $installDir"

if ($DisableTrayStartup) {
    Remove-MachineRunValue -ValueName $trayRunValueName
    Write-Host "[INFO] Tray startup disabled by installer parameter."
}
else {
    if (Test-Path -LiteralPath $trayExePath) {
        $trayCommand = '"' + $trayExePath + '"'
        Set-MachineRunValue -ValueName $trayRunValueName -Command $trayCommand
        Write-Host "[OK] Registered all-users tray startup: $trayRunValueName"
    }
    else {
        Write-Host "[WARN] Tray companion executable not found; startup registration skipped: $trayExePath"
        Remove-MachineRunValue -ValueName $trayRunValueName
    }
}

# Ensure/Upsert agent.toml scheduling knobs
if (-not (Test-Path -LiteralPath $configPath)) {
    $base = @"
# Baseliner agent configuration
# Edit this file and restart the BaselinerAgent service to apply changes.

server_url = $(Toml-StringLiteral -Value $ServerUrl)
poll_interval_seconds = $IntervalSeconds
heartbeat_interval_seconds = $HeartbeatIntervalSeconds
jitter_seconds = $JitterSeconds
log_level = "info"
"@
    Write-Utf8NoBom -Path $configPath -Content $base
    Write-Host "[OK] Created agent.toml"
}
else {
    Write-Host "[INFO] Updating agent.toml (upsert keys)"
}

Set-TomlKey -Path $configPath -Key "server_url" -ValueLiteral (Toml-StringLiteral -Value $ServerUrl)
Set-TomlKey -Path $configPath -Key "poll_interval_seconds" -ValueLiteral "$IntervalSeconds"
Set-TomlKey -Path $configPath -Key "heartbeat_interval_seconds" -ValueLiteral "$HeartbeatIntervalSeconds"
Set-TomlKey -Path $configPath -Key "jitter_seconds" -ValueLiteral "$JitterSeconds"
if ($TenantId) {
    Set-TomlKey -Path $configPath -Key "tenant_id" -ValueLiteral (Toml-StringLiteral -Value $TenantId)
}

# Runner script: runs run-loop and appends output to dedicated log (with simple rotation)
$runner = @'
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Exe,
    [Parameter(Mandatory)][string]$Config,
    [Parameter(Mandatory)][string]$State,
    [Parameter(Mandatory)][string]$LogPath
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Ensure-Dir([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) {
        New-Item -ItemType Directory -Path $Path -Force | Out-Null
    }
}

function Rotate-LogIfNeeded([string]$Path, [int64]$MaxBytes = 10485760, [int]$Keep = 5) {
    if (-not (Test-Path -LiteralPath $Path)) { return }
    try {
        $len = (Get-Item -LiteralPath $Path).Length
        if ($len -lt $MaxBytes) { return }

        $ts = Get-Date -Format "yyyyMMdd-HHmmss"
        $dir = Split-Path -Parent $Path
        $base = [System.IO.Path]::GetFileNameWithoutExtension($Path)
        $rot = Join-Path $dir ("$base-$ts.log")
        Rename-Item -LiteralPath $Path -NewName $rot -Force

        $pattern = "$base-*.log"
        $files = Get-ChildItem -LiteralPath $dir -Filter $pattern -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending
        if ($files.Count -gt $Keep) {
            $files | Select-Object -Skip $Keep | ForEach-Object {
                Remove-Item -LiteralPath $_.FullName -Force -ErrorAction SilentlyContinue
            }
        }
    } catch { }
}

Ensure-Dir (Split-Path -Parent $LogPath)
Ensure-Dir $State
Rotate-LogIfNeeded $LogPath

try { chcp 65001 | Out-Null } catch {}
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"

"$(Get-Date -Format o) [runner] starting: $Exe --config $Config --state-dir $State run-loop" | Out-File -FilePath $LogPath -Append -Encoding utf8

try {
    & $Exe --config $Config --state-dir $State run-loop 2>&1 | Tee-Object -FilePath $LogPath -Append | Out-Null
    $code = $LASTEXITCODE
} catch {
    "$(Get-Date -Format o) [runner] exception: $($_.Exception.Message)" | Out-File -FilePath $LogPath -Append -Encoding utf8
    $code = 1
}

"$(Get-Date -Format o) [runner] exit_code=$code" | Out-File -FilePath $LogPath -Append -Encoding utf8
exit $code
'@

Write-Utf8NoBom -Path $runnerPath -Content $runner
Write-Host "[OK] Wrote runner: $runnerPath"

# Enroll if needed
$tokenPath = Join-Path $stateDir "device_token.dpapi"
$hasToken = Test-Path -LiteralPath $tokenPath

if (-not $SkipEnroll) {
    if ($ReEnroll -or (-not $hasToken)) {
        if (-not $EnrollToken -and -not $BulkTokenId) {
            Write-Host "[FAIL] EnrollToken or BulkTokenId/BulkSecret is required for initial enrollment (or ReEnroll)."
            exit 1
        }
        Write-Host "[INFO] Enrolling device..."
        $enrollArgs = @(
            "--config", $configPath,
            "--state-dir", $stateDir,
            "enroll",
            "--server", $ServerUrl,
            "--device-key", $DeviceKey
        )
        if ($BulkTokenId) {
            $enrollArgs += @("--bulk-token-id", $BulkTokenId, "--bulk-secret", $BulkSecret)
        }
        else {
            $enrollArgs += @("--enroll-token", $EnrollToken)
        }
        if (-not [string]::IsNullOrWhiteSpace($Tags)) {
            $enrollArgs += @("--tags", $Tags)
        }
        & $exePath @enrollArgs
        if ($LASTEXITCODE -ne 0) {
            Write-Host "[FAIL] Enroll failed: exit_code=$LASTEXITCODE"
            exit 1
        }
        Write-Host "[OK] Enrolled."
    }
    else {
        Write-Host "[INFO] Device token exists; skipping enroll (use -ReEnroll to force)."
    }
}
else {
    Write-Host "[INFO] SkipEnroll set; not enrolling."
}

if (Test-Path -LiteralPath $tokenPath) {
    Set-RestrictedAcl -Path $tokenPath
}

# Install Windows Service instead of Scheduled Task
Write-Host "[INFO] Installing Windows Service: $svcName"

# Register EventLog source (only if not already registered)
$eventSource = "BaselinerAgent"
$eventLog = "Application"
try {
    if (-not [System.Diagnostics.EventLog]::SourceExists($eventSource)) {
        Write-Host "[INFO] Registering EventLog source: $eventSource"
        [System.Diagnostics.EventLog]::CreateEventSource($eventSource, $eventLog)
        Write-Host "[OK] EventLog source registered."
    }
    else {
        Write-Host "[INFO] EventLog source already exists: $eventSource"
    }
}
catch {
    Write-Host "[WARN] Could not register EventLog source (non-fatal): $_"
}

# Compose binPath - include --service to force service mode
$binPath = '"' + $exePath + '" --service'

try {
    # If service exists, update config; otherwise create it.
    $existingSvc = Get-Service -Name $svcName -ErrorAction SilentlyContinue
    if ($existingSvc) {
        Write-Host "[INFO] Service exists; updating configuration"
        try {
            if ($existingSvc.Status -eq 'Running') { Stop-Service -Name $svcName -Force -ErrorAction SilentlyContinue; Start-Sleep -Seconds 2 }
        }
        catch { }
        Invoke-ScOrThrow -Arguments @("config", $svcName, "binPath=", $binPath, "start=", "auto") -Action "config"
        Invoke-ScOrThrow -Arguments @("description", $svcName, "$svcDesc") -Action "description"
    }
    else {
        Invoke-ScOrThrow -Arguments @("create", $svcName, "binPath=", $binPath, "start=", "auto", "DisplayName=", "$svcDisplay") -Action "create"
        Invoke-ScOrThrow -Arguments @("description", $svcName, "$svcDesc") -Action "description"
    }
} catch {
    Write-Host "[FAIL] Service registration failed: ""$($Error[0])"""
    exit 5
}

$svcCheck = Get-Service -Name $svcName -ErrorAction SilentlyContinue
if (-not $svcCheck) {
    Write-Host "[FAIL] Service $svcName was not found after install/update."
    exit 5
}

# Set environment variable for service to know it should run in service mode
$regPath = "HKLM:\SYSTEM\CurrentControlSet\Services\$svcName"
New-Item -Path "$regPath\Environment" -Force | Out-Null
Set-ItemProperty -Path "$regPath\Environment" -Name "BASELINER_RUN_AS_SERVICE" -Value "1" | Out-Null
Set-ItemProperty -Path "$regPath\Environment" -Name "BASELINER_TRAY_LAUNCH_MODE" -Value "disabled" | Out-Null

# Configure failure recovery: restart on first/second/third failure, reset after 1 day
Invoke-ScOrThrow -Arguments @("failure", $svcName, "reset=", "86400", "actions=", "restart/60000/restart/60000/restart/60000") -Action "failure"

Write-Host "[OK] Service installed/updated: $svcName"

if ($StartNow) {
    Write-Host "[INFO] Starting service..."
    try {
        Start-Service -Name $svcName
        # Verify it actually reached Running state
        $runningError = $null
        try {
            (Get-Service -Name $svcName).WaitForStatus('Running', [TimeSpan]::FromSeconds(30))
        } catch {
            $runningError = $_
        }
        $finalState = (Get-Service -Name $svcName).Status
        if ($finalState -eq 'Running') {
            Write-Host "[OK] Started."
        } else {
            Write-Host "[FAIL] Service start failed or timed out. Final state: $finalState. Error: $runningError"
            exit 6
        }
    } catch {
        Write-Host "[FAIL] Service start failed: ""$($Error[0])"""
        exit 6
    }
}

Write-Host ""
Write-Host "[OK] Install complete."
Write-Host "    Config:       $configPath"
Write-Host "    State:        $stateDir"
Write-Host "    Run-loop log: $runLoopLog"
if ($script:InstallerTranscriptPath) {
    Write-Host "    Transcript:   $script:InstallerTranscriptPath"
}
if ($DisableTrayStartup) {
    Write-Host "    Tray startup: disabled"
}
else {
    Write-Host "    Tray startup: HKLM\\...\\Run\\$trayRunValueName"
}

Stop-InstallerTranscriptIfStarted
