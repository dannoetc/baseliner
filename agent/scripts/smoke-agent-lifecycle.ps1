[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [string]$ServerUrl,

    [string]$PayloadDir = "",

    [string]$DeviceKey = $env:COMPUTERNAME,

    [string]$EnrollToken = "",

    [string]$BulkTokenId = "",

    [string]$BulkSecret = "",

    [string]$TenantId = "",

    [string]$Tags = "",

    [string]$Python = "python",

    [switch]$Build,

    [switch]$KeepInstalled,

    [switch]$PurgeData
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Test-IsAdministrator {
    $current = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($current)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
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

function Assert-PathExists {
    param([Parameter(Mandatory)][string]$Path)
    if (-not (Test-Path -LiteralPath $Path)) {
        throw "Expected path missing: $Path"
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

function Invoke-PowerShellScriptFile {
    param(
        [Parameter(Mandatory)][string]$ScriptPath,
        [Parameter(Mandatory)][string[]]$Arguments
    )

    $pwshExe = Join-Path $PSHOME "pwsh.exe"
    if (-not (Test-Path -LiteralPath $pwshExe)) {
        $pwshExe = "pwsh"
    }

    & $pwshExe -File $ScriptPath @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Script failed: $ScriptPath (exit_code=$LASTEXITCODE)"
    }
}

function Resolve-PayloadDir {
    param([Parameter(Mandatory)][string]$AgentRoot)

    if ($PayloadDir) {
        return (Resolve-Path -LiteralPath $PayloadDir).Path
    }

    $bundleDir = Join-Path $AgentRoot "out\bundle"
    if (Test-Path -LiteralPath $bundleDir) {
        return (Resolve-Path -LiteralPath $bundleDir).Path
    }

    $distDir = Join-Path $AgentRoot "dist\baseliner-agent"
    if (Test-Path -LiteralPath $distDir) {
        return (Resolve-Path -LiteralPath $distDir).Path
    }

    throw "Could not resolve payload dir. Pass -PayloadDir or run with -Build first."
}

function New-SmokeStage {
    param(
        [Parameter(Mandatory)][string]$AgentRoot,
        [Parameter(Mandatory)][string]$SourceDir
    )

    $stageRoot = Join-Path (Join-Path $AgentRoot ".tmp\smoke-agent-lifecycle") (Get-Date -Format "yyyyMMdd-HHmmss")
    New-Item -ItemType Directory -Force -Path $stageRoot | Out-Null

    Copy-Item -Recurse -Force -Path (Join-Path $SourceDir "*") -Destination $stageRoot

    foreach ($file in @("Install-BaselinerAgent.ps1", "Uninstall-BaselinerAgent.ps1", "README.md")) {
        $src = Join-Path $AgentRoot "packaging\$file"
        if (Test-Path -LiteralPath $src) {
            Copy-Item -Force -LiteralPath $src -Destination (Join-Path $stageRoot $file)
        }
    }

    return $stageRoot
}

if (-not (Test-IsAdministrator)) {
    throw "Run this smoke script from an elevated PowerShell session."
}

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$agentRoot = Split-Path -Parent $scriptDir

Push-Location $agentRoot
try {
    if ($Build) {
        Write-Host "[INFO] Building fresh agent payload"
        pwsh -File .\packaging\Build-Agent.ps1 -Python $Python
        if ($LASTEXITCODE -ne 0) {
            throw "Build-Agent.ps1 failed with exit code $LASTEXITCODE"
        }
    }

    $resolvedPayloadDir = Resolve-PayloadDir -AgentRoot $agentRoot
    $stageDir = New-SmokeStage -AgentRoot $agentRoot -SourceDir $resolvedPayloadDir
    $installer = Join-Path $stageDir "Install-BaselinerAgent.ps1"
    $uninstaller = Join-Path $stageDir "Uninstall-BaselinerAgent.ps1"

    Assert-PathExists -Path $installer
    Assert-PathExists -Path $uninstaller
    Assert-PathExists -Path (Join-Path $stageDir "baseliner-agent.exe")
    Assert-PathExists -Path (Join-Path $stageDir "baseliner-tray.exe")

    $installArgs = @(
        "-ServerUrl", $ServerUrl,
        "-DeviceKey", $DeviceKey,
        "-StartNow"
    )
    if ($TenantId) {
        $installArgs += @("-TenantId", $TenantId)
    }
    if ($Tags) {
        $installArgs += @("-Tags", $Tags)
    }
    if ($BulkTokenId -and $BulkSecret) {
        $installArgs += @("-BulkTokenId", $BulkTokenId, "-BulkSecret", $BulkSecret)
    }
    elseif ($EnrollToken) {
        $installArgs += @("-EnrollToken", $EnrollToken)
    }
    else {
        $installArgs += "-SkipEnroll"
    }

    Write-Host "[INFO] Installing smoke payload from $stageDir"
    Invoke-PowerShellScriptFile -ScriptPath $installer -Arguments $installArgs

    $programFiles = $env:ProgramW6432
    if (-not $programFiles) { $programFiles = $env:ProgramFiles }
    if (-not $programFiles) { $programFiles = "C:\Program Files" }
    $installDir = Join-Path $programFiles "Baseliner"

    $programData = $env:ProgramData
    if (-not $programData) { $programData = "C:\ProgramData" }
    $stateDir = Join-Path $programData "Baseliner"
    $configPath = Join-Path $stateDir "agent.toml"
    $logsDir = Join-Path $stateDir "logs"
    $agentExe = Join-Path $installDir "baseliner-agent.exe"
    $trayExe = Join-Path $installDir "baseliner-tray.exe"
    $trayRunKey = "HKLM:\Software\Microsoft\Windows\CurrentVersion\Run"
    $trayRunValueName = "BaselinerAgentTray"

    Assert-PathExists -Path $agentExe
    Assert-PathExists -Path $trayExe
    Assert-PathExists -Path $configPath
    Assert-PathExists -Path $logsDir

    $service = Get-Service -Name "BaselinerAgent" -ErrorAction SilentlyContinue
    Assert-True -Condition ($null -ne $service) -Message "BaselinerAgent service not found after install."
    $service.WaitForStatus("Running", [TimeSpan]::FromSeconds(30))
    Assert-True -Condition ($service.Status -eq "Running") -Message "BaselinerAgent service is not running."

    $runValue = (Get-ItemProperty -Path $trayRunKey -Name $trayRunValueName -ErrorAction SilentlyContinue).$trayRunValueName
    Assert-True -Condition (-not [string]::IsNullOrWhiteSpace($runValue)) -Message "Tray startup registry value missing."

    $brokerPing = Invoke-JsonCommand -Exe $agentExe -Arguments @(
        "--config", $configPath,
        "--state-dir", $stateDir,
        "ui-broker",
        "--method", "Ping"
    )
    Assert-True -Condition ([bool]$brokerPing.ok) -Message "Broker Ping failed."

    $brokerSnapshot = Invoke-JsonCommand -Exe $agentExe -Arguments @(
        "--config", $configPath,
        "--state-dir", $stateDir,
        "ui-broker",
        "--method", "GetSnapshot"
    )
    Assert-True -Condition ([bool]$brokerSnapshot.ok) -Message "Broker GetSnapshot failed."

    $bundleResult = Invoke-JsonCommand -Exe $agentExe -Arguments @(
        "--config", $configPath,
        "--state-dir", $stateDir,
        "ui-broker",
        "--method", "CreateSupportBundle"
    )
    Assert-True -Condition ([bool]$bundleResult.ok) -Message "Broker CreateSupportBundle failed."
    $bundlePath = [string]$bundleResult.result.path
    Assert-PathExists -Path $bundlePath

    Write-Host "[OK] Install validation passed"
    Write-Host "     Broker pipe: healthy"
    Write-Host "     Support bundle: $bundlePath"

    if (-not $KeepInstalled) {
        $uninstallArgs = @()
        if ($PurgeData) {
            $uninstallArgs += "-PurgeData"
        }

        Write-Host "[INFO] Uninstalling smoke payload"
        Invoke-PowerShellScriptFile -ScriptPath $uninstaller -Arguments $uninstallArgs

        $serviceAfter = Get-Service -Name "BaselinerAgent" -ErrorAction SilentlyContinue
        Assert-True -Condition ($null -eq $serviceAfter) -Message "Service still exists after uninstall."
        Assert-True -Condition (-not (Test-Path -LiteralPath $installDir)) -Message "Install dir still exists after uninstall."
        if ($PurgeData) {
            Assert-True -Condition (-not (Test-Path -LiteralPath $stateDir)) -Message "State dir still exists after purge uninstall."
        }

        Write-Host "[OK] Uninstall validation passed"
    }
    else {
        Write-Host "[INFO] KeepInstalled set; leaving payload installed for further testing."
    }

    Write-Host "[OK] Agent lifecycle smoke passed"
}
finally {
    Pop-Location
}
