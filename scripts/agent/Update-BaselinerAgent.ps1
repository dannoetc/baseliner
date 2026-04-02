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

if (-not $TranscriptPath) {
    $programData = [Environment]::GetFolderPath("CommonApplicationData")
    if (-not $programData) { $programData = "C:\ProgramData" }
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
$workDir = Join-Path $env:TEMP "baseliner-agent-update-$stamp"
if (Test-Path -LiteralPath $workDir) {
    Remove-Item -Recurse -Force -LiteralPath $workDir
}
New-Item -ItemType Directory -Force -Path $workDir | Out-Null

$manifestPath = Join-Path $workDir "manifest.txt"
$hashManifestPath = Join-Path $workDir "manifest.sha256"
if ($LocalPayloadDir) {
    Write-Host "[INFO] Copying local payload from: $LocalPayloadDir"
    Copy-LocalPayload -SourceDir $LocalPayloadDir -DestinationDir $workDir
    if (-not (Test-Path -LiteralPath $manifestPath)) {
        Write-Host "[FAIL] Local payload missing manifest.txt: $LocalPayloadDir"
        exit 2
    }
}
else {
    Write-Host "[INFO] Downloading payload manifest: $ManifestUrl"
    try {
        Download-File -Url $ManifestUrl -Destination $manifestPath
    } catch {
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

$entries = Get-Content -LiteralPath $manifestPath | ForEach-Object { $_.Trim() } | Where-Object {
    $_ -and -not $_.StartsWith("#") -and $_ -notin @("manifest.txt", "manifest.sha256")
}
if (-not $entries -or $entries.Count -lt 2) {
    Write-Host "[FAIL] Payload manifest is empty or invalid: $ManifestUrl"
    exit 2
}

if (-not $LocalPayloadDir) {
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
$programData = [Environment]::GetFolderPath("CommonApplicationData")
if (-not $programData) { $programData = "C:\ProgramData" }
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

Write-Host "[INFO] Invoking installer"
& $installer @installerArgs
if ($LASTEXITCODE -ne 0) {
    Write-Host "[FAIL] Installer exited with code $LASTEXITCODE"
    exit 4
}

Write-Host "[OK] Agent update completed"
Stop-UpdateTranscriptIfStarted
