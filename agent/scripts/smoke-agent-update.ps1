[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [string]$ServerUrl,

    [string]$PayloadDir = "",

    [string]$Python = "python",

    [switch]$Build
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Test-IsAdministrator {
    $current = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($current)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Resolve-PayloadDir {
    param([Parameter(Mandatory)][string]$RepoRoot)

    if ($PayloadDir) {
        return (Resolve-Path -LiteralPath $PayloadDir).Path
    }

    $default = Join-Path $RepoRoot "tmp\intune-src"
    if (Test-Path -LiteralPath $default) {
        return (Resolve-Path -LiteralPath $default).Path
    }

    throw "Could not resolve payload dir. Pass -PayloadDir or ensure tmp\\intune-src exists."
}

function Assert-True {
    param(
        [Parameter(Mandatory)][bool]$Condition,
        [Parameter(Mandatory)][string]$Message
    )
    if (-not $Condition) {
        throw $Message
    }
}

function Invoke-JsonCommand {
    param(
        [Parameter(Mandatory)][string]$Exe,
        [Parameter(Mandatory)][string[]]$Arguments
    )
    $raw = & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Command failed: $Exe $($Arguments -join ' ')"
    }
    return $raw | Out-String | ConvertFrom-Json
}

if (-not (Test-IsAdministrator)) {
    throw "Run this smoke script from an elevated PowerShell session."
}

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$repoRoot = Split-Path -Parent (Split-Path -Parent $scriptDir)

Push-Location $repoRoot
try {
    if ($Build) {
        Write-Host "[INFO] Rebuilding intune payload directory"
        pwsh -File .\agent\packaging\Build-Agent.ps1 -Python $Python
        if ($LASTEXITCODE -ne 0) {
            throw "Build-Agent.ps1 failed with exit code $LASTEXITCODE"
        }
    }

    $resolvedPayloadDir = Resolve-PayloadDir -RepoRoot $repoRoot
    $updater = Join-Path $repoRoot "scripts\agent\Update-BaselinerAgent.ps1"

    Write-Host "[INFO] Running updater against local payload: $resolvedPayloadDir"
    pwsh -File $updater -ServerUrl $ServerUrl -LocalPayloadDir $resolvedPayloadDir
    if ($LASTEXITCODE -ne 0) {
        throw "Update-BaselinerAgent.ps1 failed with exit code $LASTEXITCODE"
    }

    $programFiles = $env:ProgramW6432
    if (-not $programFiles) { $programFiles = $env:ProgramFiles }
    if (-not $programFiles) { $programFiles = "C:\Program Files" }
    $installDir = Join-Path $programFiles "Baseliner"
    $programData = $env:ProgramData
    if (-not $programData) { $programData = "C:\ProgramData" }
    $stateDir = Join-Path $programData "Baseliner"
    $configPath = Join-Path $stateDir "agent.toml"
    $agentExe = Join-Path $installDir "baseliner-agent.exe"

    $service = Get-Service -Name "BaselinerAgent" -ErrorAction SilentlyContinue
    Assert-True -Condition ($null -ne $service) -Message "BaselinerAgent service missing after update."
    $service.WaitForStatus("Running", [TimeSpan]::FromSeconds(30))
    Assert-True -Condition ($service.Status -eq "Running") -Message "BaselinerAgent service not running after update."

    $brokerPing = Invoke-JsonCommand -Exe $agentExe -Arguments @(
        "--config", $configPath,
        "--state-dir", $stateDir,
        "ui-broker",
        "--method", "Ping"
    )
    Assert-True -Condition ([bool]$brokerPing.ok) -Message "Broker Ping failed after update."

    $status = Invoke-JsonCommand -Exe $agentExe -Arguments @("status", "--json")
    Assert-True -Condition ($status.service.state -eq "RUNNING") -Message "Agent status does not report running service after update."

    Write-Host "[OK] Agent update smoke passed"
}
finally {
    Pop-Location
}
