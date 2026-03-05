[CmdletBinding()]
param(
    [string]$ServerUrl = "",
    [string]$PayloadBaseUrl = "",
    [string]$ManifestUrl = "",
    [string]$FeedBaseUrl = "",
    [string]$Repository = "dannoetc/baseliner",
    [string]$CommitRef = "main"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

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

if (-not $ServerUrl) {
    $ServerUrl = Get-ServerUrlFromConfig
}
if (-not $ServerUrl) {
    throw "ServerUrl is required (pass -ServerUrl or ensure C:\ProgramData\Baseliner\agent.toml contains server_url)."
}

if (-not $PayloadBaseUrl) {
    $feed = ($FeedBaseUrl ?? "").Trim().TrimEnd("/")
    if (-not $feed) {
        try {
            $serverUri = [Uri]$ServerUrl
            $host = $serverUri.Host
            if ($host -like "api-*") {
                $host = $host.Substring(4)
            }
            $portPart = ""
            if (-not $serverUri.IsDefaultPort) {
                $portPart = ":" + $serverUri.Port
            }
            $feed = "$($serverUri.Scheme)://$host$portPart/agent/latest"
        } catch {
            $feed = ""
        }
    }
    if ($feed) {
        $PayloadBaseUrl = $feed
    } else {
        $PayloadBaseUrl = "https://raw.githubusercontent.com/$Repository/$CommitRef/tmp/intune-src"
    }
}

if (-not $ManifestUrl) {
    $ManifestUrl = "$PayloadBaseUrl/manifest.txt"
}

$stamp = Get-Date -Format "yyyyMMddHHmmss"
$workDir = Join-Path $env:TEMP "baseliner-agent-update-$stamp"
if (Test-Path -LiteralPath $workDir) {
    Remove-Item -Recurse -Force -LiteralPath $workDir
}
New-Item -ItemType Directory -Force -Path $workDir | Out-Null

Write-Host "[INFO] Downloading payload manifest: $ManifestUrl"
$manifestPath = Join-Path $workDir "manifest.txt"
Download-File -Url $ManifestUrl -Destination $manifestPath

$entries = Get-Content -LiteralPath $manifestPath | ForEach-Object { $_.Trim() } | Where-Object {
    $_ -and -not $_.StartsWith("#")
}
if (-not $entries -or $entries.Count -lt 2) {
    throw "Payload manifest is empty or invalid: $ManifestUrl"
}

foreach ($rel in $entries) {
    $url = "$PayloadBaseUrl/$rel"
    $dest = Join-Path $workDir $rel
    Write-Host "[INFO] Downloading $rel"
    Download-File -Url $url -Destination $dest
}

$installer = Join-Path $workDir "Install-BaselinerAgent.ps1"
if (-not (Test-Path -LiteralPath $installer)) {
    throw "Install-BaselinerAgent.ps1 not found in downloaded payload"
}

Write-Host "[INFO] Running installer (upgrade mode)"
& $installer -ServerUrl $ServerUrl -SkipEnroll -StartNow
if ($LASTEXITCODE -ne 0) {
    throw "Installer exited with code $LASTEXITCODE"
}

Write-Host "[OK] Agent update completed"
