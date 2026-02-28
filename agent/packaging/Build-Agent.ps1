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

Push-Location $agentRoot
try {
    if ($Clean) {
        foreach ($p in @("build", "dist", "out", ".venv-build")) {
            if (Test-Path -LiteralPath $p) { Remove-Item -Recurse -Force -LiteralPath $p }
        }
    }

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
            # --upgrade-deps ensures pip/setuptools are refreshed (Python 3.12+)
            $code = Invoke-Python -Py $Py -Args @("-m", "venv", "--upgrade-deps", $VenvDir)
            if ($code -ne 0) { throw "venv creation failed (exit $code)" }
        }

        # (Re)bootstrap pip via ensurepip, then force-reinstall pip/setuptools/wheel.
        # This fixes cases where the venv's pip vendored deps are partially upgraded.
        Invoke-Checked -Exe $VenvPy -Args @("-m", "ensurepip", "--upgrade") -What "ensurepip"
        Invoke-Checked -Exe $VenvPy -Args @("-m", "pip", "install", "--upgrade", "--force-reinstall", "pip", "setuptools", "wheel") -What "pip bootstrap"

        if (-not (Test-PipHealthy -VenvPy $VenvPy)) {
            throw "pip is still unhealthy after bootstrap"
        }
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

    Write-Host "[INFO] Building tray companion binary with PyInstaller"
    & $venvPy -m PyInstaller --noconfirm --clean packaging/baseliner-tray.spec
    if ($LASTEXITCODE -ne 0) { throw "Tray PyInstaller build failed (exit $LASTEXITCODE)" }

    $trayDir = Join-Path $agentRoot "dist\baseliner-tray"
    $trayExe = Join-Path $trayDir "baseliner-tray.exe"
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
        Copy-Item -Force -LiteralPath (Join-Path $agentRoot "packaging\README.md") -Destination (Join-Path $stage "README.md")

        $zipPath = Join-Path $outDir "baseliner-agent-bundle.zip"
        if (Test-Path -LiteralPath $zipPath) { Remove-Item -Force -LiteralPath $zipPath }
        Compress-Archive -Path (Join-Path $stage "*") -DestinationPath $zipPath

        Write-Host "[OK] Bundle: $zipPath"
    }
}
finally {
    Pop-Location
}
