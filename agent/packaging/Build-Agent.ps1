[CmdletBinding()]
param(
    # Use a specific Python interpreter (defaults to `py -3.12` if available)
    [string]$Python = "",

    # If set, also produces a ready-to-ship zip bundle in agent/out
    [switch]$Bundle,

    # Clean build/dist/out before building
    [switch]$Clean
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

function Resolve-Python {
    param([string]$Py)

    if ($Py) {
        return (Get-Command $Py -ErrorAction Stop).Path
    }

    $py = Get-Command py -ErrorAction SilentlyContinue
    if ($py) {
        # Prefer Python 3.12 for our agent
        return "py -3.12"
    }

    $python = Get-Command python -ErrorAction SilentlyContinue
    if (-not $python) {
        throw "Python not found. Install Python 3.12+ or pass -Python <path>."
    }
    return $python.Path
}

function Invoke-Python {
    param(
        [Parameter(Mandatory)][string]$Py,
        [Parameter(Mandatory)][string[]]$Args
    )

    if ($Py -like "py *") {
        # When Resolve-Python returns "py -3.12"
        $parts = $Py.Split(" ", 2)
        $launcher = $parts[0]
        $ver = $parts[1]
        & $launcher $ver @Args
        return $LASTEXITCODE
    }

    & $Py @Args
    return $LASTEXITCODE
}

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$agentRoot = Split-Path -Parent $here
$repoRoot = Split-Path -Parent $agentRoot

Push-Location $agentRoot
$origTemp = $env:TEMP
$origTmp = $env:TMP
$sessionTemp = $null
try {
    function Invoke-CheckedPython {
        param(
            [Parameter(Mandatory)][string]$Py,
            [Parameter(Mandatory)][string[]]$Args,
            [Parameter(Mandatory)][string]$What
        )

        if ($Py -like "py *") {
            $parts = $Py.Split(" ", 2)
            & $parts[0] $parts[1] @Args
        }
        else {
            & $Py @Args
        }

        if ($LASTEXITCODE -ne 0) {
            throw "$What failed (exit $LASTEXITCODE)"
        }
    }

    function Ensure-WritableDirectory {
        param([Parameter(Mandatory)][string]$Path)

        if (-not (Test-Path -LiteralPath $Path)) {
            New-Item -ItemType Directory -Force -Path $Path | Out-Null
        }

        $probe = Join-Path $Path ".write-probe"
        Set-Content -LiteralPath $probe -Value "ok" -Encoding ascii
        Remove-Item -LiteralPath $probe -Force
    }

    if ($Clean) {
        foreach ($p in @("build", "dist", "out", ".venv-build", ".tmp\build-temp")) {
            if (Test-Path -LiteralPath $p) { Remove-Item -Recurse -Force -LiteralPath $p }
        }
    }

    $tempRoot = Join-Path $agentRoot ".tmp\build-temp"
    $sessionTemp = Join-Path $tempRoot ([guid]::NewGuid().ToString("N"))
    Ensure-WritableDirectory -Path $sessionTemp
    $env:TEMP = $sessionTemp
    $env:TMP = $sessionTemp
    Write-Host "[INFO] Build temp dir: $sessionTemp"

    $py = Resolve-Python -Py $Python
    Write-Host "[INFO] Using Python: $py"

    # Local build venv (kept in repo; ignore via .gitignore)
    $venvDir = Join-Path $agentRoot ".venv-build"
    $venvPy = Join-Path $venvDir "Scripts\python.exe"

    function Invoke-Checked {
        param(
            [Parameter(Mandatory)][string]$Exe,
            [Parameter(Mandatory)][string[]]$Args,
            [Parameter(Mandatory)][string]$What
        )

        & $Exe @Args
        if ($LASTEXITCODE -ne 0) {
            throw "$What failed (exit $LASTEXITCODE)"
        }
    }

    function Test-PipHealthy {
        param([Parameter(Mandatory)][string]$VenvPy)

        # NOTE: broken pip can emit a stack trace; suppress output.
        & $VenvPy -m pip --version *> $null
        return ($LASTEXITCODE -eq 0)
    }

    function Test-HostPipHealthy {
        param([Parameter(Mandatory)][string]$Py)

        if ($Py -like "py *") {
            $parts = $Py.Split(" ", 2)
            & $parts[0] $parts[1] -m pip --version *> $null
        }
        else {
            & $Py -m pip --version *> $null
        }

        return ($LASTEXITCODE -eq 0)
    }

    function Bootstrap-VenvPip {
        param(
            [Parameter(Mandatory)][string]$Py,
            [Parameter(Mandatory)][string]$VenvPy
        )

        if (Test-HostPipHealthy -Py $Py) {
            Write-Host "[INFO] Bootstrapping build venv pip via host pip"
            Invoke-CheckedPython -Py $Py -Args @(
                "-m",
                "pip",
                "--python",
                $VenvPy,
                "install",
                "--upgrade",
                "--force-reinstall",
                "pip",
                "setuptools",
                "wheel"
            ) -What "pip bootstrap"
            return
        }

        Write-Host "[WARN] Host pip unavailable; falling back to ensurepip in build venv"
        Invoke-Checked -Exe $VenvPy -Args @("-m", "ensurepip", "--upgrade") -What "ensurepip"
        Invoke-Checked -Exe $VenvPy -Args @(
            "-m",
            "pip",
            "install",
            "--upgrade",
            "--force-reinstall",
            "pip",
            "setuptools",
            "wheel"
        ) -What "pip bootstrap"
    }

    function Ensure-BuildVenv {
        param([string]$Py, [string]$VenvDir, [string]$VenvPy)

        $needsCreate = -not (Test-Path -LiteralPath $VenvPy)

        if (-not $needsCreate) {
            # If pip is broken/corrupted, recreate the venv.
            if (-not (Test-PipHealthy -VenvPy $VenvPy)) {
                Write-Host "[WARN] Build venv pip appears broken; recreating: $VenvDir"
                $needsCreate = $true
            }
        }

        if ($needsCreate) {
            if (Test-Path -LiteralPath $VenvDir) {
                Remove-Item -Recurse -Force -LiteralPath $VenvDir
            }

            Write-Host "[INFO] Creating build venv: $VenvDir"
            Invoke-CheckedPython -Py $Py -Args @("-m", "venv", "--without-pip", $VenvDir) -What "venv creation"
        }

        # Bootstrap pip from the host interpreter because ensurepip can fail on this host's temp ACLs.
        Bootstrap-VenvPip -Py $Py -VenvPy $VenvPy

        if (-not (Test-PipHealthy -VenvPy $VenvPy)) {
            throw "pip is still unhealthy after bootstrap"
        }
    }

    function Resolve-Dotnet {
        $localDotnet = Join-Path $agentRoot ".dotnet\dotnet.exe"
        if (Test-Path -LiteralPath $localDotnet) {
            return $localDotnet
        }

        $dotnet = Get-Command dotnet -ErrorAction SilentlyContinue
        if ($dotnet) {
            return $dotnet.Path
        }

        return ""
    }

    function Resolve-Cargo {
        $localCargo = Join-Path $env:USERPROFILE ".cargo\bin\cargo.exe"
        if (Test-Path -LiteralPath $localCargo) {
            return $localCargo
        }

        $cargo = Get-Command cargo -ErrorAction SilentlyContinue
        if ($cargo) {
            return $cargo.Path
        }

        return ""
    }

    function Test-DotnetSdkAvailable([string]$DotnetExe) {
        if (-not $DotnetExe) {
            return $false
        }

        $sdks = & $DotnetExe --list-sdks 2>$null
        if ($LASTEXITCODE -ne 0) {
            return $false
        }

        return -not [string]::IsNullOrWhiteSpace(($sdks | Out-String).Trim())
    }

    function Copy-TrayAssets {
        param([Parameter(Mandatory)][string]$DestinationDir)

        $assetDir = Join-Path $DestinationDir "baseliner_assets"
        New-Item -ItemType Directory -Force -Path $assetDir | Out-Null
        Copy-Item -Force `
            -LiteralPath (Join-Path $agentRoot "src\baseliner_agent\assets\tray_logo.png") `
            -Destination (Join-Path $assetDir "tray_logo.png")
    }

    Ensure-BuildVenv -Py $py -VenvDir $venvDir -VenvPy $venvPy

    Write-Host "[INFO] Installing build deps (pyinstaller + agent)"
    Invoke-Checked -Exe $venvPy -Args @("-m", "pip", "install", "--upgrade", "pyinstaller") -What "install pyinstaller"
    Invoke-Checked -Exe $venvPy -Args @("-m", "pip", "install", "--upgrade", "pywin32") -What "install pywin32"
    Invoke-Checked -Exe $venvPy -Args @("-m", "pip", "install", "-e", ".") -What "install agent"

    Write-Host "[INFO] Building agent service binary with PyInstaller"
    & $venvPy -m PyInstaller --noconfirm --clean packaging/baseliner-agent.spec
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed (exit $LASTEXITCODE)" }

    $outExe = Join-Path $agentRoot "dist\baseliner-agent\baseliner-agent.exe"
    if (-not (Test-Path -LiteralPath $outExe)) {
        throw "Build succeeded but expected exe missing: $outExe"
    }

    Write-Host "[OK] Built: $outExe"

    $trayDir = Join-Path $agentRoot "dist\baseliner-tray"
    $trayExe = Join-Path $trayDir "baseliner-tray.exe"
    $cargoExe = Resolve-Cargo
    $dotnetExe = Resolve-Dotnet
    if (Test-Path -LiteralPath $trayDir) {
        Remove-Item -Recurse -Force -LiteralPath $trayDir
    }
    New-Item -ItemType Directory -Force -Path $trayDir | Out-Null

    if ($cargoExe) {
        $cargoTargetDir = Join-Path $agentRoot ".tmp\cargo-target\baseliner-tray"
        Write-Host "[INFO] Building native tray companion with cargo build --release"
        & $cargoExe build `
            --release `
            --manifest-path "desktop\baseliner-tray\Cargo.toml" `
            --target-dir $cargoTargetDir
        if ($LASTEXITCODE -ne 0) { throw "Native tray cargo build failed (exit $LASTEXITCODE)" }

        $cargoTrayExe = Join-Path $cargoTargetDir "release\baseliner-tray.exe"
        if (-not (Test-Path -LiteralPath $cargoTrayExe)) {
            throw "Cargo build succeeded but expected tray exe missing: $cargoTrayExe"
        }

        Copy-Item -Force -LiteralPath $cargoTrayExe -Destination $trayExe
        Copy-TrayAssets -DestinationDir $trayDir
    }
    elseif (Test-DotnetSdkAvailable -DotnetExe $dotnetExe) {
        Write-Host "[WARN] Rust toolchain not found; falling back to dotnet publish"
        & $dotnetExe publish `
            "desktop\Baseliner.AgentTray\Baseliner.AgentTray.csproj" `
            -c Release `
            -r win-x64 `
            --self-contained true `
            -p:PublishSingleFile=true `
            -p:DebugType=none `
            -p:DebugSymbols=false `
            -o $trayDir
        if ($LASTEXITCODE -ne 0) { throw "Native tray publish failed (exit $LASTEXITCODE)" }
    }
    else {
        Write-Host "[WARN] Rust toolchain and dotnet SDK not found; falling back to Python tray build"
        & $venvPy -m PyInstaller --noconfirm --clean packaging/baseliner-tray.spec
        if ($LASTEXITCODE -ne 0) { throw "Tray PyInstaller build failed (exit $LASTEXITCODE)" }
    }

    if (-not (Test-Path -LiteralPath $trayExe)) {
        throw "Build succeeded but expected tray exe missing: $trayExe"
    }

    # Merge tray payload into the primary bundle consumed by installer scripts.
    Copy-Item -Recurse -Force -Path (Join-Path $trayDir "*") -Destination (Join-Path $agentRoot "dist\baseliner-agent")
    Write-Host "[OK] Built: $trayExe"

    if ($Bundle) {
        $outDir = Join-Path $agentRoot "out"
        New-Item -ItemType Directory -Force -Path $outDir | Out-Null

        $stage = Join-Path $outDir "bundle"
        if (Test-Path -LiteralPath $stage) { Remove-Item -Recurse -Force -LiteralPath $stage }
        New-Item -ItemType Directory -Force -Path $stage | Out-Null

        Copy-Item -Recurse -Force -Path (Join-Path $agentRoot "dist\baseliner-agent\*") -Destination $stage
        Copy-Item -Force -LiteralPath (Join-Path $agentRoot "packaging\Install-BaselinerAgent.ps1") -Destination (Join-Path $stage "Install-BaselinerAgent.ps1")
        Copy-Item -Force -LiteralPath (Join-Path $agentRoot "packaging\Uninstall-BaselinerAgent.ps1") -Destination (Join-Path $stage "Uninstall-BaselinerAgent.ps1")
        Copy-Item -Force -LiteralPath (Join-Path $repoRoot "scripts\agent\Update-BaselinerAgent.ps1") -Destination (Join-Path $stage "Update-BaselinerAgent.ps1")
        Copy-Item -Force -LiteralPath (Join-Path $agentRoot "packaging\Repair-BaselinerAgent.ps1") -Destination (Join-Path $stage "Repair-BaselinerAgent.ps1")
        Copy-Item -Force -LiteralPath (Join-Path $agentRoot "packaging\README.md") -Destination (Join-Path $stage "README.md")

        $zipPath = Join-Path $outDir "baseliner-agent-bundle.zip"
        if (Test-Path -LiteralPath $zipPath) { Remove-Item -Force -LiteralPath $zipPath }
        Compress-Archive -Path (Join-Path $stage "*") -DestinationPath $zipPath

        Write-Host "[OK] Bundle: $zipPath"
    }
}
finally {
    $env:TEMP = $origTemp
    $env:TMP = $origTmp
    if ($sessionTemp -and (Test-Path -LiteralPath $sessionTemp)) {
        Remove-Item -Recurse -Force -LiteralPath $sessionTemp -ErrorAction SilentlyContinue
    }
    Pop-Location
}
