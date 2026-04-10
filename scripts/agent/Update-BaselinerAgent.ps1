[CmdletBinding()]
param(
    [string]$ServerUrl = "",
    [switch]$SkipEnroll,
    [string]$PayloadBaseUrl = "",
    [string]$ManifestUrl = "",
    [string]$HashManifestUrl = "",
    [string]$FeedBaseUrl = "",
    [string]$LocalPayloadDir = "",
    [string]$Repository = "dannoetc/baseliner",
    [string]$CommitRef = "main",
    [string]$TranscriptPath = "",
    [string]$EnrollToken = "",
    [string]$BulkTokenId = "",
    [string]$BulkSecret = "",
    [string]$DeviceKey = $env:COMPUTERNAME,
    [string]$TenantId = "",
    [string]$Tags = "",
    [switch]$ReEnroll
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
$script:UpdateTranscriptStarted = $false

function Start-UpdateTranscriptIfPossible {
    param([Parameter(Mandatory)][string]$Path)
    try {
        $dir = Split-Path -Parent $Path
        if ($dir -and -not (Test-Path -LiteralPath $dir)) {
            New-Item -ItemType Directory -Force -Path $dir | Out-Null
        }
        Start-Transcript -Path $Path -Force | Out-Null
        $script:UpdateTranscriptStarted = $true
        Write-Host "[INFO] Update transcript: $Path"
    }
    catch {
        Write-Host ("[WARN] Failed to start update transcript: " + $_)
    }
}

function Stop-UpdateTranscriptIfStarted {
    if (-not $script:UpdateTranscriptStarted) {
        return
    }
    try {
        Stop-Transcript | Out-Null
    }
    catch {
    }
    finally {
        $script:UpdateTranscriptStarted = $false
    }
}

trap {
    Stop-UpdateTranscriptIfStarted
    throw
}

function Get-ServerUrlFromConfig {
    $cfg = "C:\ProgramData\Baseliner\agent.toml"
    if (-not (Test-Path -LiteralPath $cfg)) { return "" }
    foreach ($line in Get-Content -LiteralPath $cfg) {
        if ($line -match '^\s*server_url\s*=\s*"([^"]+)"\s*$') {
            return $Matches[1]
        }
    }
    return ""
}

function Download-File {
    param(
        [Parameter(Mandatory)][string]$Url,
        [Parameter(Mandatory)][string]$Destination
    )
    $destDir = Split-Path -Parent $Destination
    if ($destDir -and -not (Test-Path -LiteralPath $destDir)) {
        New-Item -ItemType Directory -Force -Path $destDir | Out-Null
    }
    Invoke-WebRequest -UseBasicParsing -Uri $Url -OutFile $Destination
}

function Get-CommonProgramDataRoot {
    $programData = [Environment]::GetFolderPath("CommonApplicationData")
    if (-not $programData) { $programData = "C:\ProgramData" }
    return $programData
}

function Write-Utf8NoBom {
    param(
        [Parameter(Mandatory)][string]$Path,
        [Parameter(Mandatory)][string]$Content
    )
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($Path, $Content, $utf8NoBom)
}

function Get-PowerShellHostPath {
    try {
        $pwsh = Get-Command pwsh -ErrorAction SilentlyContinue
        if ($pwsh -and $pwsh.Source) {
            return $pwsh.Source
        }
    }
    catch {
    }

    $systemRoot = $env:SystemRoot
    if (-not $systemRoot) { $systemRoot = "C:\Windows" }
    $windowsPowerShell = Join-Path $systemRoot "System32\WindowsPowerShell\v1.0\powershell.exe"
    if (Test-Path -LiteralPath $windowsPowerShell) {
        return $windowsPowerShell
    }
    return "powershell.exe"
}

function Try-Download-File {
    param(
        [Parameter(Mandatory)][string]$Url,
        [Parameter(Mandatory)][string]$Destination
    )
    try {
        Download-File -Url $Url -Destination $Destination
        return $true
    }
    catch {
        return $false
    }
}

function Resolve-HashManifestUrl {
    if ($HashManifestUrl) {
        return $HashManifestUrl
    }
    if ($ManifestUrl) {
        if ($ManifestUrl.EndsWith("manifest.txt")) {
            return ($ManifestUrl.Substring(0, $ManifestUrl.Length - "manifest.txt".Length) + "manifest.sha256")
        }
        return ($ManifestUrl.TrimEnd("/") + "/manifest.sha256")
    }
    return ""
}

function Parse-HashManifest {
    param([Parameter(Mandatory)][string]$Path)

    $map = @{}
    if (-not (Test-Path -LiteralPath $Path)) {
        return $map
    }

    foreach ($line in Get-Content -LiteralPath $Path) {
        $trimmed = ($line ?? "").Trim()
        if (-not $trimmed) { continue }
        $parts = $trimmed -split '\s+', 2
        if ($parts.Count -lt 2) { continue }
        $hash = ($parts[0] ?? "").Trim().ToLowerInvariant()
        $rel = ($parts[1] ?? "").Trim().TrimStart('*')
        if (-not $hash -or -not $rel) { continue }
        if ($rel -in @("manifest.txt", "manifest.sha256")) { continue }
        $map[$rel] = $hash
    }

    return $map
}

function Get-FileSha256Hex {
    param([Parameter(Mandatory)][string]$Path)
    return (Get-FileHash -Algorithm SHA256 -LiteralPath $Path).Hash.ToLowerInvariant()
}

function Parse-Sha256File {
    param([Parameter(Mandatory)][string]$Path)

    if (-not (Test-Path -LiteralPath $Path)) {
        return ""
    }

    $line = (Get-Content -LiteralPath $Path -TotalCount 1 | ForEach-Object { $_.Trim() })
    if (-not $line) {
        return ""
    }

    $parts = $line -split '\s+', 2
    if ($parts.Count -lt 1) {
        return ""
    }
    return ($parts[0] ?? "").Trim().ToLowerInvariant()
}

function Assert-ManifestHashes {
    param(
        [Parameter(Mandatory)][string]$RootDir,
        [Parameter(Mandatory)][string]$HashManifestPath
    )

    $hashes = Parse-HashManifest -Path $HashManifestPath
    if ($hashes.Count -eq 0) {
        Write-Host "[WARN] Hash manifest missing or empty; skipping payload hash verification."
        return
    }

    foreach ($entry in $hashes.GetEnumerator()) {
        $target = Join-Path $RootDir $entry.Key
        if (-not (Test-Path -LiteralPath $target)) {
            throw "Hash verification target missing: $($entry.Key)"
        }
        $actual = Get-FileSha256Hex -Path $target
        if ($actual -ne $entry.Value) {
            throw "Hash verification failed for $($entry.Key): expected=$($entry.Value) actual=$actual"
        }
    }

    Write-Host "[OK] Payload hash verification passed"
}

function Copy-LocalPayload {
    param(
        [Parameter(Mandatory)][string]$SourceDir,
        [Parameter(Mandatory)][string]$DestinationDir
    )

    if (-not (Test-Path -LiteralPath $SourceDir)) {
        throw "Local payload directory not found: $SourceDir"
    }
    Copy-Item -Recurse -Force -Path (Join-Path $SourceDir "*") -Destination $DestinationDir
}

function Quote-PowerShellSingleQuoted {
    param([Parameter(Mandatory)][string]$Value)
    return "'" + $Value.Replace("'", "''") + "'"
}

function Invoke-SchtasksOrThrow {
    param(
        [Parameter(Mandatory)][string[]]$Arguments,
        [Parameter(Mandatory)][string]$Action
    )

    $output = & schtasks.exe @Arguments 2>&1
    if ($LASTEXITCODE -ne 0) {
        $text = (($output | ForEach-Object { $_.ToString() }) -join [Environment]::NewLine).Trim()
        throw "schtasks.exe $Action failed (exit_code=$LASTEXITCODE). Args: $($Arguments -join ' ')`nOutput:`n$text"
    }
}

function Start-DeferredServiceUpdateTask {
    param(
        [Parameter(Mandatory)][string]$InstallerPath,
        [Parameter(Mandatory)][string[]]$InstallerArgs,
        [Parameter(Mandatory)][string]$WorkDir,
        [Parameter(Mandatory)][string]$Stamp
    )

    $programData = Get-CommonProgramDataRoot
    $logsDir = Join-Path $programData "Baseliner\logs"
    if (-not (Test-Path -LiteralPath $logsDir)) {
        New-Item -ItemType Directory -Force -Path $logsDir | Out-Null
    }

    $taskName = "Baseliner Agent Update $Stamp"
    if (-not (Test-Path -LiteralPath $WorkDir)) {
        New-Item -ItemType Directory -Force -Path $WorkDir | Out-Null
    }
    $helperPath = Join-Path $WorkDir "Continue-BaselinerAgentUpdate.ps1"
    $helperTranscriptPath = Join-Path $logsDir ("deferred-update-" + $Stamp + ".log")
    $installerPathLiteral = Quote-PowerShellSingleQuoted -Value $InstallerPath
    $helperTranscriptLiteral = Quote-PowerShellSingleQuoted -Value $helperTranscriptPath
    $taskNameLiteral = Quote-PowerShellSingleQuoted -Value $taskName
    $installerArgsJson = ConvertTo-Json -Compress -Depth 8 $InstallerArgs
    $installerArgsJsonLiteral = Quote-PowerShellSingleQuoted -Value $installerArgsJson

    $helper = @"
[CmdletBinding()]
param()

Set-StrictMode -Version Latest
`$ErrorActionPreference = 'Stop'
`$taskName = $taskNameLiteral
`$installerPath = $installerPathLiteral
`$helperTranscriptPath = $helperTranscriptLiteral
`$installerArgsJson = $installerArgsJsonLiteral
`$installerArgs = @()
foreach (`$value in @((`$installerArgsJson | ConvertFrom-Json))) {
    `$installerArgs += [string]`$value
}
`$transcriptStarted = `$false

try {
    `$transcriptDir = Split-Path -Parent `$helperTranscriptPath
    if (`$transcriptDir -and -not (Test-Path -LiteralPath `$transcriptDir)) {
        New-Item -ItemType Directory -Force -Path `$transcriptDir | Out-Null
    }
    Start-Transcript -Path `$helperTranscriptPath -Force | Out-Null
    `$transcriptStarted = `$true
}
catch {
    Write-Host ('[WARN] Failed to start deferred update transcript: ' + `$_)
}

try {
    Write-Host ('[INFO] Deferred service update helper starting: ' + `$taskName)
    Start-Sleep -Seconds 15
    & `$installerPath @installerArgs
    `$exitCode = `$LASTEXITCODE
    Write-Host ('[INFO] Deferred installer exit code: ' + `$exitCode)
    exit `$exitCode
}
catch {
    Write-Host ('[FAIL] Deferred installer threw: ' + `$_)
    exit 1
}
finally {
    try {
        & schtasks.exe /Delete /TN `$taskName /F 2>`$null | Out-Null
    }
    catch {
    }
    if (`$transcriptStarted) {
        try {
            Stop-Transcript | Out-Null
        }
        catch {
        }
    }
}
"@

    Write-Utf8NoBom -Path $helperPath -Content $helper

    $powerShellExe = Get-PowerShellHostPath
    $startAt = (Get-Date).AddMinutes(5)
    $scheduledDate = $startAt.ToString("MM/dd/yyyy")
    $scheduledTime = $startAt.ToString("HH:mm")
    $taskCommand = '"' + $powerShellExe + '" -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' + $helperPath + '"'

    & schtasks.exe /Delete /TN $taskName /F 2>$null | Out-Null
    Invoke-SchtasksOrThrow -Action "create" -Arguments @(
        "/Create",
        "/TN", $taskName,
        "/SC", "ONCE",
        "/SD", $scheduledDate,
        "/ST", $scheduledTime,
        "/RU", "SYSTEM",
        "/RL", "HIGHEST",
        "/TR", $taskCommand,
        "/F"
    )
    Invoke-SchtasksOrThrow -Action "run" -Arguments @("/Run", "/TN", $taskName)

    return @{
        task_name = $taskName
        helper_path = $helperPath
        transcript_path = $helperTranscriptPath
    }
}

function Try-Expand-RemoteBundlePayload {
    param(
        [Parameter(Mandatory)][string]$PayloadBaseUrl,
        [Parameter(Mandatory)][string]$DestinationDir
    )

    $bundleUrl = "$PayloadBaseUrl/baseliner-agent-bundle.zip"
    $bundlePath = Join-Path $DestinationDir "baseliner-agent-bundle.zip"
    $bundleHashUrl = "$bundleUrl.sha256"
    $bundleHashPath = "$bundlePath.sha256"

    Write-Host "[INFO] Attempting bundled payload download: $bundleUrl"
    if (-not (Try-Download-File -Url $bundleUrl -Destination $bundlePath)) {
        Write-Host "[WARN] Bundled payload unavailable; falling back to manifest downloads."
        return $false
    }

    if (Try-Download-File -Url $bundleHashUrl -Destination $bundleHashPath) {
        $expectedBundleHash = Parse-Sha256File -Path $bundleHashPath
        if ($expectedBundleHash) {
            $actualBundleHash = Get-FileSha256Hex -Path $bundlePath
            if ($actualBundleHash -ne $expectedBundleHash) {
                throw "Bundled payload sha256 mismatch: expected=$expectedBundleHash actual=$actualBundleHash"
            }
            Write-Host "[OK] Bundled payload hash verification passed"
        }
    }
    else {
        Write-Host "[WARN] Bundled payload hash file unavailable; continuing without zip hash verification."
    }

    Expand-Archive -LiteralPath $bundlePath -DestinationPath $DestinationDir -Force
    $bundleManifest = Join-Path $DestinationDir "manifest.txt"
    $bundleHashManifest = Join-Path $DestinationDir "manifest.sha256"
    if (Test-Path -LiteralPath $bundleManifest) {
        if (Test-Path -LiteralPath $bundleHashManifest) {
            Assert-ManifestHashes -RootDir $DestinationDir -HashManifestPath $bundleHashManifest
        }
        else {
            Write-Host "[WARN] Bundled payload extracted without manifest.sha256; skipping extracted payload hash verification."
        }
    }
    else {
        throw "Bundled payload extracted without manifest.txt"
    }

    Write-Host "[OK] Bundled payload extracted"
    return $true
}

function Invoke-InstallerScript {
    param(
        [Parameter(Mandatory)][string]$InstallerPath,
        [Parameter(Mandatory)][string[]]$InstallerArgs
    )

    $powerShellExe = Get-PowerShellHostPath
    $argumentList = @(
        "-NoProfile",
        "-NonInteractive",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        $InstallerPath
    ) + $InstallerArgs

    $proc = Start-Process -FilePath $powerShellExe -ArgumentList $argumentList -Wait -PassThru
    return [int]$proc.ExitCode
}

if (-not $TranscriptPath) {
    $programData = Get-CommonProgramDataRoot
    $TranscriptPath = Join-Path $programData ("Baseliner\logs\update-" + (Get-Date -Format "yyyyMMdd-HHmmss") + ".log")
}
Start-UpdateTranscriptIfPossible -Path $TranscriptPath

if (-not $ServerUrl) {
    $ServerUrl = Get-ServerUrlFromConfig
}
if (-not $ServerUrl) {
    throw "ServerUrl is required (pass -ServerUrl or ensure C:\ProgramData\Baseliner\agent.toml contains server_url)."
}
if ($EnrollToken -and ($BulkTokenId -or $BulkSecret)) {
    Write-Host "[FAIL] Use either -EnrollToken or the -BulkTokenId/-BulkSecret pair."
    exit 1
}
if (($BulkTokenId -and -not $BulkSecret) -or ($BulkSecret -and -not $BulkTokenId)) {
    Write-Host "[FAIL] -BulkTokenId and -BulkSecret must be provided together."
    exit 1
}
if ($ReEnroll -and $SkipEnroll) {
    Write-Host "[FAIL] -SkipEnroll and -ReEnroll cannot be used together."
    exit 1
}

if (-not $LocalPayloadDir -and -not $PayloadBaseUrl) {
    $feed = ($FeedBaseUrl ?? "").Trim().TrimEnd("/")
    if (-not $feed) {
        try {
            $serverUri = [Uri]$ServerUrl
            $serverHost = $serverUri.Host
            if ($serverHost -like "api-*") {
                $serverHost = $serverHost.Substring(4)
            }
            $portPart = ""
            if (-not $serverUri.IsDefaultPort) {
                $portPart = ":" + $serverUri.Port
            }
            $feed = "$($serverUri.Scheme)://$serverHost$portPart/agent/latest"
        } catch {
            $feed = ""
        }
    }
    if ($feed) {
        $PayloadBaseUrl = $feed
    } else {
        throw "PayloadBaseUrl or FeedBaseUrl is required when the feed cannot be derived from ServerUrl."
    }
}

if (-not $ManifestUrl) {
    if ($LocalPayloadDir) {
        $ManifestUrl = Join-Path $LocalPayloadDir "manifest.txt"
    }
    else {
        $ManifestUrl = "$PayloadBaseUrl/manifest.txt"
    }
}
$HashManifestUrl = Resolve-HashManifestUrl

$stamp = Get-Date -Format "yyyyMMddHHmmss"
$programData = Get-CommonProgramDataRoot
$workRoot = Join-Path $programData "Baseliner\updates"
if (-not (Test-Path -LiteralPath $workRoot)) {
    New-Item -ItemType Directory -Force -Path $workRoot | Out-Null
}
$workDir = Join-Path $workRoot $stamp
if (Test-Path -LiteralPath $workDir) {
    Remove-Item -Recurse -Force -LiteralPath $workDir
}
New-Item -ItemType Directory -Force -Path $workDir | Out-Null

$manifestPath = Join-Path $workDir "manifest.txt"
$hashManifestPath = Join-Path $workDir "manifest.sha256"
$usedBundlePayload = $false
if ($LocalPayloadDir) {
    Write-Host "[INFO] Copying local payload from: $LocalPayloadDir"
    Copy-LocalPayload -SourceDir $LocalPayloadDir -DestinationDir $workDir
    if (-not (Test-Path -LiteralPath $manifestPath)) {
        Write-Host "[FAIL] Local payload missing manifest.txt: $LocalPayloadDir"
        exit 2
    }
}
else {
    $usedBundlePayload = Try-Expand-RemoteBundlePayload -PayloadBaseUrl $PayloadBaseUrl -DestinationDir $workDir
    if (-not $usedBundlePayload) {
        Write-Host "[INFO] Downloading payload manifest: $ManifestUrl"
        try {
            Download-File -Url $ManifestUrl -Destination $manifestPath
        }
        catch {
            Write-Host ("[FAIL] Failed to download payload manifest: " + $_)
            exit 2
        }

        if ($HashManifestUrl) {
            try {
                Write-Host "[INFO] Downloading payload hash manifest: $HashManifestUrl"
                Download-File -Url $HashManifestUrl -Destination $hashManifestPath
            }
            catch {
                Write-Host ("[WARN] Could not download hash manifest: " + $_)
            }
        }
    }
}

$entries = Get-Content -LiteralPath $manifestPath | ForEach-Object { $_.Trim() } | Where-Object {
    $_ -and -not $_.StartsWith("#") -and $_ -notin @("manifest.txt", "manifest.sha256")
}
if (-not $entries -or $entries.Count -lt 2) {
    Write-Host "[FAIL] Payload manifest is empty or invalid: $ManifestUrl"
    exit 2
}

if (-not $LocalPayloadDir -and -not $usedBundlePayload) {
    foreach ($rel in $entries) {
        $url = "$PayloadBaseUrl/$rel"
        $dest = Join-Path $workDir $rel
        Write-Host "[INFO] Downloading $rel"
        try {
            Download-File -Url $url -Destination $dest
        } catch {
            Write-Host ("[FAIL] Failed to download payload component " + $rel + ": " + $_)
            exit 2
        }
    }
}

try {
    Assert-ManifestHashes -RootDir $workDir -HashManifestPath $hashManifestPath
} catch {
    Write-Host ("[FAIL] Hash verification failed: " + $_)
    exit 3
}

$installer = Join-Path $workDir "Install-BaselinerAgent.ps1"
if (-not (Test-Path -LiteralPath $installer)) {
    Write-Host "[FAIL] Install-BaselinerAgent.ps1 not found in downloaded payload"
    exit 4
}

if (-not $DeviceKey) {
    $DeviceKey = $env:COMPUTERNAME
}
$tokenPath = Join-Path $programData "Baseliner\device_token.dpapi"
$hasExistingToken = Test-Path -LiteralPath $tokenPath
$hasEnrollmentMaterial = (-not [string]::IsNullOrWhiteSpace($EnrollToken)) -or (-not [string]::IsNullOrWhiteSpace($BulkTokenId))
$requiresEnrollment = $ReEnroll.IsPresent -or ((-not $SkipEnroll.IsPresent) -and (-not $hasExistingToken))

if ($SkipEnroll.IsPresent -and -not $hasExistingToken) {
    Write-Host "[WARN] -SkipEnroll was requested but no device token was found. The updater will proceed without bootstrap enrollment."
}

if ($requiresEnrollment -and -not $hasEnrollmentMaterial) {
    Write-Host "[FAIL] This device is not enrolled. Pass -EnrollToken or -BulkTokenId/-BulkSecret so the updater can complete bootstrap enrollment."
    exit 1
}

if ($requiresEnrollment) {
    Write-Host "[INFO] Running installer in bootstrap enrollment mode"
}
else {
    Write-Host "[INFO] Running installer in update mode (existing enrollment retained)"
}

if ($requiresEnrollment -and $ReEnroll.IsPresent) {
    Write-Host "[INFO] ReEnroll requested; device will be re-enrolled during update"
}

if ($requiresEnrollment -and -not $DeviceKey) {
    Write-Host "[FAIL] DeviceKey is required when bootstrap enrollment is needed."
    exit 1
}

if ($requiresEnrollment) {
    $installerArgs = @("-ServerUrl", $ServerUrl, "-StartNow", "-DeviceKey", $DeviceKey)
    if ($ReEnroll) {
        $installerArgs += "-ReEnroll"
    }
    if ($TenantId) {
        $installerArgs += @("-TenantId", $TenantId)
    }
    if ($Tags) {
        $installerArgs += @("-Tags", $Tags)
    }
    if ($BulkTokenId) {
        $installerArgs += @("-BulkTokenId", $BulkTokenId, "-BulkSecret", $BulkSecret)
    }
    else {
        $installerArgs += @("-EnrollToken", $EnrollToken)
    }
}
else {
    $installerArgs = @("-ServerUrl", $ServerUrl, "-SkipEnroll", "-StartNow")
    if ($TenantId) {
        $installerArgs += @("-TenantId", $TenantId)
    }
}

if (-not $requiresEnrollment) {
    $existingService = Get-Service -Name "BaselinerAgent" -ErrorAction SilentlyContinue
    if ($existingService) {
        Write-Host "[INFO] Scheduling deferred service update to avoid self-update file locking."
        try {
            $deferred = Start-DeferredServiceUpdateTask -InstallerPath $installer -InstallerArgs $installerArgs -WorkDir $workDir -Stamp $stamp
            Write-Host ("[OK] Deferred service update task started: " + $deferred.task_name)
            Write-Host ("[INFO] Deferred helper script: " + $deferred.helper_path)
            Write-Host ("[INFO] Deferred helper transcript: " + $deferred.transcript_path)
            Stop-UpdateTranscriptIfStarted
            exit 0
        }
        catch {
            Write-Host ("[WARN] Deferred service update scheduling failed; falling back to inline installer: " + $_)
        }
    }
}

Write-Host "[INFO] Invoking installer"
$installerExitCode = Invoke-InstallerScript -InstallerPath $installer -InstallerArgs $installerArgs
if ($installerExitCode -ne 0) {
    Write-Host "[FAIL] Installer exited with code $installerExitCode"
    exit 4
}

Write-Host "[OK] Agent update completed"
Stop-UpdateTranscriptIfStarted
