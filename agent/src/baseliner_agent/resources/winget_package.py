from __future__ import annotations

import hashlib
import json
import os
import re
import time
from typing import Any, Callable

from baseliner_agent.engine import ItemResult
from baseliner_agent.powershell import run_ps
from baseliner_agent.reporting import truncate, utcnow_iso
from baseliner_agent.uninstall_hardening import build_uninstall_policy, execute_with_retry
from baseliner_agent.winget import (
    WingetResult,
    install_package,
    list_packages_in_scope,
    package_id_exists_ex,
    parse_list_entry_output,
    parse_version_from_list_output,
    uninstall_package,
    uninstall_package_in_scope,
    upgrade_package,
    winget_resolution_actionable_message,
    winget_resolution_summary,
    winget_resolution_to_dict,
)
from baseliner_agent.winget import (
    list_package as _list_package_compat,
)
from baseliner_agent.winget import (
    list_package_in_scope as _list_package_in_scope_compat,
)
from baseliner_agent.winget_bootstrap import (
    execute_winget_bootstrap,
    needs_winget_bootstrap,
    plan_winget_bootstrap,
)

list_package = _list_package_compat
list_package_in_scope = _list_package_in_scope_compat

_VERSION_RE = re.compile(r"\d+(?:\.\d+)*")

_DEFAULT_REMEDIATE_TIMEOUT_S = 900
_DEFAULT_SCRIPT_TIMEOUT_S = 120
_MIN_SCRIPT_TIMEOUT_S = 30
_MAX_SCRIPT_TIMEOUT_S = 7200
_DEFAULT_SOURCE_PREFLIGHT_TIMEOUT_S = 15
_DEFAULT_RESOURCE_WALL_TIMEOUT_S = 120
_MIN_RESOURCE_WALL_TIMEOUT_S = 30
_MAX_RESOURCE_WALL_TIMEOUT_S = 1800
_DETECT_STRICT_MODE_ENV = "BASELINER_DETECT_STRICT_MODE"
_DETECT_STRICT_MODE_SHADOW = "shadow"
_DETECT_STRICT_MODE_ENFORCE = "enforce"

_LOCAL_FOOTPRINT_PROBE_SCRIPT = r"""
$ErrorActionPreference = 'Continue'
$target = $env:BASELINER_FOOTPRINT_DISPLAY_NAME

if (-not $target) {
    @{ status = 'skipped'; reason = 'missing_display_name' } | ConvertTo-Json -Depth 6 -Compress
    return
}

$paths = @(
    'HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*',
    'HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*',
    'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*',
    'HKCU:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*'
)

function Extract-ExePath([string]$value) {
    if (-not $value) { return $null }
    $v = $value.Trim()
    if ($v -match '"([^"]+\.exe)"') { return $matches[1] }
    if ($v -match '^([A-Za-z]:\\[^ ]+\.exe)') { return $matches[1] }
    return $null
}

$matches = @()
foreach ($path in $paths) {
    try {
        $entries = Get-ItemProperty -Path $path -ErrorAction SilentlyContinue | Where-Object {
            $_.DisplayName -and $_.DisplayName.Trim() -ieq $target
        }
        if ($entries) { $matches += @($entries) }
    } catch { }
}

$rows = @()
foreach ($m in $matches) {
    $probes = @()
    $installLocationPath = $null
    $installLocationExists = $false
    $installLocationHasExe = $false
    $installLocationExeCount = 0
    if ($m.InstallLocation) {
        $loc = [string]$m.InstallLocation
        if ($loc.Trim()) {
            $installLocationPath = $loc
            $installLocationExists = (Test-Path $loc)
            if ($installLocationExists) {
                try {
                    $installLocationExeCount = @(
                        Get-ChildItem -LiteralPath $loc -Filter '*.exe' -File -ErrorAction SilentlyContinue
                    ).Count
                    $installLocationHasExe = ($installLocationExeCount -gt 0)
                } catch { }
            }
        }
    }
    $iconPath = Extract-ExePath ([string]$m.DisplayIcon)
    if ($iconPath) {
        $probes += @{
            source = 'display_icon'
            path = $iconPath
            exists = (Test-Path $iconPath)
        }
    }
    $uninstallPath = Extract-ExePath ([string]$m.UninstallString)
    if ($uninstallPath) {
        $probes += @{
            source = 'uninstall_string'
            path = $uninstallPath
            exists = (Test-Path $uninstallPath)
        }
    }

    $has_probe = @($probes).Count -gt 0 -or $installLocationPath
    $any_probe_exists = @($probes | Where-Object { $_.exists }).Count -gt 0
    $all_missing = $false
    if (@($probes).Count -gt 0) {
        $all_missing = (@($probes | Where-Object { -not $_.exists }).Count -eq @($probes).Count)
    }
    $no_executable_signal = (-not $any_probe_exists) -and (-not $installLocationHasExe)

    $rows += @{
        display_name = $m.DisplayName
        display_version = $m.DisplayVersion
        publisher = $m.Publisher
        install_location = $installLocationPath
        install_location_exists = $installLocationExists
        install_location_has_exe = $installLocationHasExe
        install_location_exe_count = $installLocationExeCount
        probes = @($probes)
        has_probe = $has_probe
        any_probe_exists = $any_probe_exists
        all_probe_paths_missing = $all_missing
        no_executable_signal = $no_executable_signal
    }
}

$orphaned = (@($rows | Where-Object { $_.has_probe -and $_.no_executable_signal }).Count -gt 0)

@{
    status = 'ok'
    display_name = $target
    matched_count = @($rows).Count
    orphaned = $orphaned
    matches = @($rows)
} | ConvertTo-Json -Depth 8 -Compress
"""

_APPX_PRESENCE_PROBE_SCRIPT = r"""
$ErrorActionPreference = 'Continue'
$packageId = $env:BASELINER_WINGET_PACKAGE_ID
$displayName = $env:BASELINER_WINGET_DISPLAY_NAME

if (-not $packageId) {
    @{ status = 'skipped'; reason = 'missing_package_id' } | ConvertTo-Json -Depth 8 -Compress
    return
}

$tokens = @($packageId -split '\.')
$queries = @()
if ($tokens.Count -gt 0) { $queries += $tokens[0] }
if ($tokens.Count -gt 1) { $queries += $tokens[1] }
if ($displayName) { $queries += $displayName }
$queries += $packageId
$queries = @($queries | Where-Object { $_ -and $_.Trim() } | Select-Object -Unique)

$pkgs = @()
foreach ($q in $queries) {
    try { $pkgs += @(Get-AppxPackage -AllUsers *$q* -ErrorAction SilentlyContinue) } catch { }
}
$pkgs = @($pkgs | Group-Object PackageFullName | ForEach-Object { $_.Group[0] })

$matches = @()
foreach ($p in $pkgs) {
    $name = [string]$p.Name
    $full = [string]$p.PackageFullName
    $location = [string]$p.InstallLocation
    $locationExists = $false
    if ($location) { $locationExists = Test-Path $location }
    $matches += @{
        name = $name
        package_full_name = $full
        version = [string]$p.Version
        signature_kind = [string]$p.SignatureKind
        install_location = $location
        install_location_exists = $locationExists
    }
}

@{
    status = 'ok'
    package_id = $packageId
    display_name = $displayName
    matched_count = @($matches).Count
    installed = (@($matches).Count -gt 0)
    matches = @($matches)
} | ConvertTo-Json -Depth 8 -Compress
"""

_REGISTRY_TOKEN_PRESENCE_PROBE_SCRIPT = r"""
$ErrorActionPreference = 'Continue'
$raw = $env:BASELINER_PACKAGE_TOKENS
if (-not $raw) {
    @{ status = 'skipped'; reason = 'missing_tokens' } | ConvertTo-Json -Depth 8 -Compress
    return
}
$tokens = @($raw -split ',' | ForEach-Object { $_.Trim() } | Where-Object { $_ })
if (@($tokens).Count -eq 0) {
    @{ status = 'skipped'; reason = 'empty_tokens' } | ConvertTo-Json -Depth 8 -Compress
    return
}

$roots = @(
    'HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*',
    'HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*',
    'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*',
    'HKCU:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*'
)

try {
    $userHives = Get-ChildItem Registry::HKEY_USERS -ErrorAction SilentlyContinue |
        Where-Object { $_.PSChildName -match '^S-\d-\d+-(\d+-){1,}\d+$' } |
        Select-Object -ExpandProperty PSChildName
    foreach ($sid in $userHives) {
        $roots += "Registry::HKEY_USERS\$sid\Software\Microsoft\Windows\CurrentVersion\Uninstall\*"
        $roots += "Registry::HKEY_USERS\$sid\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*"
    }
} catch { }

$matches = New-Object System.Collections.Generic.List[object]
$matchDisplayNames = New-Object System.Collections.Generic.List[string]
foreach ($root in ($roots | Select-Object -Unique)) {
    try {
        $entries = Get-ItemProperty -Path $root -ErrorAction SilentlyContinue | Where-Object { $_.DisplayName }
        foreach ($entry in $entries) {
            $display = [string]$entry.DisplayName
            $matchToken = $null
            foreach ($token in $tokens) {
                if ($display -match [regex]::Escape($token)) {
                    $matchToken = $token
                    break
                }
            }
            if ($matchToken) {
                $matches.Add([pscustomobject]@{
                    root = $root
                    display_name = $display
                    display_version = [string]$entry.DisplayVersion
                    publisher = [string]$entry.Publisher
                    uninstall_string = [string]$entry.UninstallString
                    quiet_uninstall_string = [string]$entry.QuietUninstallString
                    token = $matchToken
                })
                $matchDisplayNames.Add($display)
            }
        }
    } catch { }
}

[pscustomobject]@{
    status = 'ok'
    tokens = @($tokens | ForEach-Object { [string]$_ })
    matched_count = @($matches).Count
    installed = (@($matches).Count -gt 0)
    match_display_names = @($matchDisplayNames | Select-Object -First 25 | ForEach-Object { [string]$_ })
} | ConvertTo-Json -Depth 8 -Compress
"""


def _get_timeout_seconds(res: dict[str, Any]) -> int:
    """Get per-resource remediation timeout.

    Policy keys supported (first match wins):
      - timeout_seconds / timeoutSeconds
      - remediation_timeout_seconds / remediationTimeoutSeconds
      - timeout_s / timeout

    Fallback: env BASELINER_WINGET_TIMEOUT_SECONDS, else 900s.
    """
    candidates = [
        res.get("remediation_timeout_seconds"),
        res.get("remediationTimeoutSeconds"),
        res.get("timeout_seconds"),
        res.get("timeoutSeconds"),
        res.get("timeout_s"),
        res.get("timeout"),
    ]

    v = None
    for c in candidates:
        if c is None:
            continue
        v = c
        break

    if v is None:
        env = (os.environ.get("BASELINER_WINGET_TIMEOUT_SECONDS") or "").strip()
        if env:
            v = env

    try:
        s = int(float(v)) if v is not None else _DEFAULT_REMEDIATE_TIMEOUT_S
    except Exception:
        s = _DEFAULT_REMEDIATE_TIMEOUT_S

    # Clamp to sane bounds.
    if s < 30:
        s = 30
    if s > 7200:
        s = 7200
    return s


def _normalize_version_str(v: str | None) -> str | None:
    if not v:
        return None
    s = str(v).strip()
    if not s:
        return None
    # Extract first version-ish token when winget outputs extra text
    m = _VERSION_RE.search(s)
    return m.group(0) if m else s


def _pick_script(res: dict[str, Any], *keys: str) -> str | None:
    for k in keys:
        v = res.get(k)
        if isinstance(v, str) and v.strip():
            return v
    return None


def _pick_timeout(res: dict[str, Any], *keys: str, default: int) -> int:
    for k in keys:
        v = res.get(k)
        if v is None:
            continue
        try:
            t = int(float(v))
        except Exception:
            continue
        if t > 0:
            default = t
            break
    if default < _MIN_SCRIPT_TIMEOUT_S:
        default = _MIN_SCRIPT_TIMEOUT_S
    if default > _MAX_SCRIPT_TIMEOUT_S:
        default = _MAX_SCRIPT_TIMEOUT_S
    return default


def _verify_sha(script: str, expected: str | None) -> tuple[bool, str]:
    actual = hashlib.sha256(script.encode("utf-8")).hexdigest()
    if expected and actual != expected:
        return False, actual
    return True, actual


def _get_resource_wall_timeout_seconds(
    res: dict[str, Any], *, remediation_timeout_seconds: int
) -> int:
    candidates = [
        res.get("execution_timeout_seconds"),
        res.get("executionTimeoutSeconds"),
        res.get("item_timeout_seconds"),
        res.get("itemTimeoutSeconds"),
        res.get("resource_timeout_seconds"),
        res.get("resourceTimeoutSeconds"),
        res.get("max_runtime_seconds"),
        res.get("maxRuntimeSeconds"),
    ]

    value = None
    for candidate in candidates:
        if candidate is None:
            continue
        value = candidate
        break

    try:
        timeout_s = (
            int(float(value))
            if value is not None
            else min(remediation_timeout_seconds, _DEFAULT_RESOURCE_WALL_TIMEOUT_S)
        )
    except Exception:
        timeout_s = min(remediation_timeout_seconds, _DEFAULT_RESOURCE_WALL_TIMEOUT_S)

    return max(_MIN_RESOURCE_WALL_TIMEOUT_S, min(_MAX_RESOURCE_WALL_TIMEOUT_S, timeout_s))


def _remaining_budget_timeout(
    deadline_monotonic: float, requested_timeout_s: int, *, minimum_timeout_s: int = 5
) -> int:
    remaining_s = int(deadline_monotonic - time.monotonic())
    if remaining_s <= 0:
        return 0
    if remaining_s < minimum_timeout_s:
        return remaining_s
    return max(1, min(int(requested_timeout_s), remaining_s))


def _budget_exhausted_result(label: str, *, wall_timeout_seconds: int) -> WingetResult:
    return WingetResult(
        exit_code=124,
        stdout="",
        stderr=(
            f"{label} skipped: resource wall-clock budget exhausted "
            f"(budget={wall_timeout_seconds}s)"
        ),
    )


def _probe_local_install_footprint(display_name: str | None) -> dict[str, Any] | None:
    if not display_name or not str(display_name).strip():
        return None

    old_target = os.environ.get("BASELINER_FOOTPRINT_DISPLAY_NAME")
    os.environ["BASELINER_FOOTPRINT_DISPLAY_NAME"] = str(display_name).strip()
    try:
        try:
            ps = run_ps(_LOCAL_FOOTPRINT_PROBE_SCRIPT, timeout_s=30)
        except RuntimeError as exc:
            return {
                "status": "error",
                "display_name": display_name,
                "error": str(exc),
            }
    finally:
        if old_target is None:
            os.environ.pop("BASELINER_FOOTPRINT_DISPLAY_NAME", None)
        else:
            os.environ["BASELINER_FOOTPRINT_DISPLAY_NAME"] = old_target

    if ps.exit_code != 0:
        return {
            "status": "error",
            "display_name": display_name,
            "error": f"powershell_exit_{ps.exit_code}",
            "stderr": truncate(ps.stderr),
        }

    out = (ps.stdout or "").strip()
    if not out:
        return {
            "status": "error",
            "display_name": display_name,
            "error": "no_output",
        }

    try:
        payload = json.loads(out)
    except Exception as e:
        return {
            "status": "error",
            "display_name": display_name,
            "error": f"json_parse_error: {e}",
            "stdout": truncate(out),
        }

    if not isinstance(payload, dict):
        return {
            "status": "error",
            "display_name": display_name,
            "error": "invalid_payload_type",
        }
    # Guard against false positives where registry probe reports orphaned while
    # install location still exists (for example product executable in subfolders).
    if payload.get("status") == "ok" and payload.get("orphaned") is True:
        matches = payload.get("matches")
        if isinstance(matches, list):
            if any(
                isinstance(entry, dict) and entry.get("install_location_exists") is True
                for entry in matches
            ):
                payload["orphaned"] = False
                payload["orphaned_suppressed_reason"] = "install_location_exists"
    return payload


def _detect_strict_mode() -> str:
    raw = (os.environ.get(_DETECT_STRICT_MODE_ENV) or "").strip().lower()
    if raw == _DETECT_STRICT_MODE_ENFORCE:
        return _DETECT_STRICT_MODE_ENFORCE
    return _DETECT_STRICT_MODE_SHADOW


def _run_appx_probe(package_id: str, display_name: str | None) -> dict[str, Any] | None:
    old_package_id = os.environ.get("BASELINER_WINGET_PACKAGE_ID")
    old_display_name = os.environ.get("BASELINER_WINGET_DISPLAY_NAME")
    os.environ["BASELINER_WINGET_PACKAGE_ID"] = package_id
    if display_name and str(display_name).strip():
        os.environ["BASELINER_WINGET_DISPLAY_NAME"] = str(display_name).strip()
    else:
        os.environ.pop("BASELINER_WINGET_DISPLAY_NAME", None)
    try:
        try:
            ps = run_ps(_APPX_PRESENCE_PROBE_SCRIPT, timeout_s=30)
        except RuntimeError as exc:
            return {
                "status": "error",
                "package_id": package_id,
                "display_name": display_name,
                "error": str(exc),
            }
    finally:
        if old_package_id is None:
            os.environ.pop("BASELINER_WINGET_PACKAGE_ID", None)
        else:
            os.environ["BASELINER_WINGET_PACKAGE_ID"] = old_package_id
        if old_display_name is None:
            os.environ.pop("BASELINER_WINGET_DISPLAY_NAME", None)
        else:
            os.environ["BASELINER_WINGET_DISPLAY_NAME"] = old_display_name

    if ps.exit_code != 0:
        return {
            "status": "error",
            "package_id": package_id,
            "display_name": display_name,
            "error": f"powershell_exit_{ps.exit_code}",
            "stderr": truncate(ps.stderr),
        }
    out = (ps.stdout or "").strip()
    if not out:
        return {
            "status": "error",
            "package_id": package_id,
            "display_name": display_name,
            "error": "no_output",
        }
    try:
        payload = json.loads(out)
    except Exception as e:
        return {
            "status": "error",
            "package_id": package_id,
            "display_name": display_name,
            "error": f"json_parse_error: {e}",
            "stdout": truncate(out),
        }
    if not isinstance(payload, dict):
        return {
            "status": "error",
            "package_id": package_id,
            "display_name": display_name,
            "error": "invalid_payload_type",
        }
    return payload


def _footprint_has_local_signal(footprint: dict[str, Any] | None) -> bool:
    if not isinstance(footprint, dict):
        return False
    if footprint.get("status") != "ok":
        return False
    matches = footprint.get("matches")
    if not isinstance(matches, list) or not matches:
        return False
    for entry in matches:
        if not isinstance(entry, dict):
            continue
        if bool(entry.get("any_probe_exists")):
            return True
        if bool(entry.get("install_location_exists")):
            return True
    return False


def _appx_has_local_signal(appx: dict[str, Any] | None) -> bool:
    if not isinstance(appx, dict):
        return False
    if appx.get("status") != "ok":
        return False
    if not bool(appx.get("installed")):
        return False
    matches = appx.get("matches")
    if not isinstance(matches, list) or not matches:
        return False
    return True


def _package_tokens(package_id: str, display_name: str | None) -> list[str]:
    tokens: list[str] = []
    for part in re.split(r"[.\-_ ]+", package_id or ""):
        p = part.strip()
        if len(p) >= 4 and p.lower() not in {"community", "package", "installer", "software"}:
            tokens.append(p)
    for part in re.split(r"[.\-_ ]+", display_name or ""):
        p = part.strip()
        if len(p) >= 4 and p.lower() not in {"community", "package", "installer", "software"}:
            tokens.append(p)
    seen: set[str] = set()
    out: list[str] = []
    for tok in tokens:
        key = tok.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(tok)
    return out[:8]


def _probe_registry_token_presence(
    package_id: str, display_name: str | None
) -> dict[str, Any] | None:
    tokens = _package_tokens(package_id, display_name)
    if not tokens:
        return None

    old_tokens = os.environ.get("BASELINER_PACKAGE_TOKENS")
    os.environ["BASELINER_PACKAGE_TOKENS"] = ",".join(tokens)
    try:
        ps = run_ps(_REGISTRY_TOKEN_PRESENCE_PROBE_SCRIPT, timeout_s=45)
    except Exception as exc:
        return {
            "status": "error",
            "tokens": tokens,
            "error": f"probe_exec_error: {exc}",
        }
    finally:
        if old_tokens is None:
            os.environ.pop("BASELINER_PACKAGE_TOKENS", None)
        else:
            os.environ["BASELINER_PACKAGE_TOKENS"] = old_tokens

    if ps.exit_code != 0:
        return {
            "status": "error",
            "tokens": tokens,
            "error": f"powershell_exit_{ps.exit_code}",
            "stderr": truncate(ps.stderr),
        }
    out = (ps.stdout or "").strip()
    if not out:
        return {
            "status": "error",
            "tokens": tokens,
            "error": "no_output",
        }
    try:
        payload = json.loads(out)
    except Exception as e:
        return {
            "status": "error",
            "tokens": tokens,
            "error": f"json_parse_error: {e}",
            "stdout": truncate(out),
        }
    if not isinstance(payload, dict):
        return {
            "status": "error",
            "tokens": tokens,
            "error": "invalid_payload_type",
        }
    return payload


def _build_presence_signals(
    *,
    winget_installed: bool,
    winget_version: str | None,
    display_name: str | None,
    footprint: dict[str, Any] | None,
    stale_registration_detected: bool,
    appx: dict[str, Any] | None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    footprint_signal = _footprint_has_local_signal(footprint)
    appx_signal = _appx_has_local_signal(appx)

    corroborating_count = int(footprint_signal) + int(appx_signal)
    has_two_signal = bool(winget_installed) and corroborating_count >= 1

    reasons: list[str] = []
    if winget_installed:
        reasons.append("winget_reports_installed")
    else:
        reasons.append("winget_reports_not_installed")
    if appx_signal:
        reasons.append("appx_match_found")
    if footprint_signal:
        reasons.append("local_footprint_match_found")
    if stale_registration_detected:
        reasons.append("stale_registration_detected")
    if winget_installed and corroborating_count == 0:
        reasons.append("weak_install_signals")

    score = 0
    if winget_installed:
        score += 60
    if appx_signal:
        score += 25
    if footprint_signal:
        score += 25
    if stale_registration_detected:
        score -= 40
    if score < 0:
        score = 0
    if score > 100:
        score = 100

    if score >= 80:
        level = "high"
    elif score >= 50:
        level = "medium"
    else:
        level = "low"

    signals = {
        "winget": {
            "installed": bool(winget_installed),
            "version": winget_version,
            "display_name": display_name,
        },
        "appx": appx,
        "registry_filesystem": {
            "footprint": footprint,
            "has_local_signal": footprint_signal,
        },
        "stale_registration_detected": bool(stale_registration_detected),
        "corroborating_signal_count": corroborating_count,
        "two_signal_satisfied": has_two_signal,
    }
    confidence = {
        "score": score,
        "level": level,
        "reasons": reasons,
    }
    return signals, confidence


def _version_eq(a: str | None, b: str | None) -> bool:
    a_n = _normalize_version_str(a)
    b_n = _normalize_version_str(b)
    if not a_n or not b_n:
        return False
    return a_n == b_n


def _version_lt(a: str | None, b: str | None) -> bool:
    """
    True iff version a < version b using semantic-ish comparison.
    Uses packaging.version when available; falls back to numeric tuple compare.
    """
    a_n = _normalize_version_str(a)
    b_n = _normalize_version_str(b)
    if not a_n or not b_n:
        return False

    # Preferred: packaging.version (PEP 440)
    try:
        from packaging.version import Version  # type: ignore

        return Version(a_n) < Version(b_n)
    except Exception:
        # Fallback: numeric tuple compare (good for 0.83.0.0, 25.01, etc.)
        def tup(s: str) -> tuple[int, ...]:
            parts: list[int] = []
            for p in s.split("."):
                try:
                    parts.append(int(p))
                except Exception:
                    parts.append(0)
            return tuple(parts)

        ta = tup(a_n)
        tb = tup(b_n)
        n = max(len(ta), len(tb))
        ta = ta + (0,) * (n - len(ta))
        tb = tb + (0,) * (n - len(tb))
        return ta < tb


def _get_winget_catalog_id(res: dict[str, Any]) -> str:
    """
    Policy conventions:
      - res["id"]         = stable Baseliner resource id (e.g. "7zip")
      - res["package_id"] = winget catalog id (e.g. "7zip.7zip")

    Fall back to res["id"] for older policies that don't have package_id yet.
    """
    for k in ("package_id", "packageId", "winget_id", "wingetId", "package"):
        v = res.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    v = res.get("id")
    return str(v).strip() if v is not None else ""


def _get_policy_source_hint(res: dict[str, Any]) -> str | None:
    # Optional policy hint: "winget" or "msstore"
    v = res.get("source")
    if isinstance(v, str) and v.strip():
        return v.strip()
    return None


class WingetPackageHandler:
    resource_type = "winget.package"

    def __init__(self, progress_cb: Callable[[dict[str, Any]], None] | None = None) -> None:
        self._progress_cb = progress_cb
        self._source_preflight_cache: dict[str, tuple[bool, str | None]] = {}
        self._inventory_cache: dict[tuple[str, str], WingetResult] = {}

    def _emit_progress(
        self,
        *,
        ordinal: int,
        resource_id: str,
        package_id: str,
        stage: str,
        source: str | None = None,
        scope: str | None = None,
        cache_hit: bool | None = None,
        exit_code: int | None = None,
    ) -> None:
        if self._progress_cb is None:
            return
        payload: dict[str, Any] = {
            "phase": "resource_detail",
            "resource_type": self.resource_type,
            "resource_id": resource_id,
            "ordinal": ordinal,
            "package_id": package_id,
            "stage": stage,
            "ts": utcnow_iso(),
        }
        if source is not None:
            payload["source"] = source
        if scope is not None:
            payload["scope"] = scope
        if cache_hit is not None:
            payload["cache_hit"] = cache_hit
        if exit_code is not None:
            payload["exit_code"] = exit_code
        try:
            self._progress_cb(payload)
        except Exception:
            pass

    def _clone_result(self, result: WingetResult) -> WingetResult:
        return WingetResult(
            exit_code=int(result.exit_code),
            stdout=str(result.stdout or ""),
            stderr=str(result.stderr or ""),
        )

    def _inventory_cache_key(self, *, source: str | None, scope: str | None) -> tuple[str, str]:
        return ((source or "").strip().lower(), (scope or "").strip().lower() or "machine")

    def _invalidate_inventory_cache(
        self, *, source: str | None = None, scopes: list[str] | None = None
    ) -> None:
        scope_filter = {
            str(scope or "").strip().lower() for scope in (scopes or []) if str(scope or "").strip()
        }
        keys_to_drop: list[tuple[str, str]] = []
        for key_source, key_scope in self._inventory_cache.keys():
            if source is not None and key_source != (source or "").strip().lower():
                continue
            if scope_filter and key_scope not in scope_filter:
                continue
            keys_to_drop.append((key_source, key_scope))
        for key in keys_to_drop:
            self._inventory_cache.pop(key, None)

    def _inventory_snapshot(
        self,
        *,
        ordinal: int,
        resource_id: str,
        package_id: str,
        source: str | None,
        scope: str,
        stage: str,
        deadline_monotonic: float,
        wall_timeout_seconds: int,
        requested_timeout_s: int,
    ) -> WingetResult:
        cache_key = self._inventory_cache_key(source=source, scope=scope)
        cached = self._inventory_cache.get(cache_key)
        if cached is not None:
            self._emit_progress(
                ordinal=ordinal,
                resource_id=resource_id,
                package_id=package_id,
                stage=f"{stage}_inventory_cached",
                source=source,
                scope=scope,
                cache_hit=True,
                exit_code=cached.exit_code,
            )
            return self._clone_result(cached)

        self._emit_progress(
            ordinal=ordinal,
            resource_id=resource_id,
            package_id=package_id,
            stage=f"{stage}_inventory_start",
            source=source,
            scope=scope,
            cache_hit=False,
        )
        result = self._run_budgeted_winget(
            label=f"winget inventory ({scope})",
            deadline_monotonic=deadline_monotonic,
            wall_timeout_seconds=wall_timeout_seconds,
            requested_timeout_s=requested_timeout_s,
            operation=lambda timeout_s, inventory_scope=scope: list_packages_in_scope(
                source=source,
                scope=inventory_scope,
                timeout_s=timeout_s,
            ),
        )
        if result.exit_code != 124:
            self._inventory_cache[cache_key] = self._clone_result(result)
        self._emit_progress(
            ordinal=ordinal,
            resource_id=resource_id,
            package_id=package_id,
            stage=f"{stage}_inventory_complete",
            source=source,
            scope=scope,
            cache_hit=False,
            exit_code=result.exit_code,
        )
        return self._clone_result(result)

    def _resolve_source_preflight(
        self,
        package_id: str,
        *,
        timeout_s: int,
    ) -> tuple[bool, str | None, WingetResult | None, bool]:
        cache_key = package_id.strip().lower()
        if cache_key in self._source_preflight_cache:
            exists, source = self._source_preflight_cache[cache_key]
            return exists, source, None, True
        exists, source, result = package_id_exists_ex(package_id, timeout_s=timeout_s)
        if result is None or result.exit_code != 124:
            self._source_preflight_cache[cache_key] = (exists, source)
        return exists, source, result, False

    def _run_budgeted_winget(
        self,
        *,
        label: str,
        deadline_monotonic: float,
        wall_timeout_seconds: int,
        requested_timeout_s: int,
        operation,
    ) -> WingetResult:
        effective_timeout_s = _remaining_budget_timeout(deadline_monotonic, requested_timeout_s)
        if effective_timeout_s <= 0:
            return _budget_exhausted_result(label, wall_timeout_seconds=wall_timeout_seconds)
        return operation(effective_timeout_s)

    def run(self, res: dict[str, Any], *, ordinal: int, mode: str) -> ItemResult:
        # Stable identifier (for reports / hashing / debugging)
        rid = str(res.get("id") or "").strip() or "winget"
        name = res.get("name") or rid

        # Actual winget catalog identifier
        package_id = _get_winget_catalog_id(res)
        if not package_id:
            started_at = utcnow_iso()
            ended_at = utcnow_iso()
            item = {
                "resource_type": self.resource_type,
                "resource_id": rid,
                "name": name,
                "ordinal": ordinal,
                "compliant_before": None,
                "compliant_after": None,
                "changed": False,
                "reboot_required": False,
                "status_detect": "failed",
                "status_remediate": "skipped",
                "status_validate": "skipped",
                "started_at": started_at,
                "ended_at": ended_at,
                "evidence": {},
                "error": {
                    "type": "invalid_resource",
                    "message": "winget.package missing package_id",
                },
            }
            error_logs = [
                {
                    "ts": ended_at,
                    "level": "error",
                    "message": "winget.package missing package_id",
                    "data": {"id": rid},
                    "run_item_ordinal": ordinal,
                }
            ]
            return ItemResult(item=item, logs=error_logs, success=False)

        ensure = (res.get("ensure") or "present").lower().strip()
        if ensure not in ("present", "absent"):
            ensure = "present"
        resource_scope = str(res.get("scope") or "").strip().lower()
        if resource_scope not in {"machine", "user", "any"}:
            resource_scope = "any" if ensure == "absent" else "machine"

        allow_upgrade = bool(res.get("allowUpgrade") or res.get("allow_upgrade") or False)
        min_version = res.get("minVersion") or res.get("min_version")
        min_version = str(min_version).strip() if min_version is not None else None
        if min_version == "":
            min_version = None

        pinned_version = res.get("version") or res.get("pin_version") or res.get("pinned_version")
        pinned_version = str(pinned_version).strip() if pinned_version is not None else None
        if pinned_version == "":
            pinned_version = None
        uninstall_override = (
            res.get("uninstall_override")
            or res.get("uninstallOverride")
            or res.get("uninstall_arguments")
        )
        uninstall_override = (
            str(uninstall_override).strip() if uninstall_override is not None else None
        )
        if uninstall_override == "":
            uninstall_override = None

        log_entries: list[dict[str, Any]] = []
        started_at = utcnow_iso()

        remediate_timeout_s = _get_timeout_seconds(res)
        resource_wall_timeout_s = _get_resource_wall_timeout_seconds(
            res, remediation_timeout_seconds=remediate_timeout_s
        )
        item_deadline_monotonic = time.monotonic() + resource_wall_timeout_s
        uninstall_policy = build_uninstall_policy(res, fallback_timeout_seconds=remediate_timeout_s)
        detect_timeout_s = min(45, remediate_timeout_s, resource_wall_timeout_s)
        validate_timeout_s = detect_timeout_s
        absent_scopes = ["machine", "user"] if resource_scope == "any" else [resource_scope]
        present_scope = resource_scope if resource_scope in {"machine", "user"} else "machine"
        preflight_timeout_s = min(
            _DEFAULT_SOURCE_PREFLIGHT_TIMEOUT_S,
            detect_timeout_s,
            resource_wall_timeout_s,
        )

        # Determine which catalog source to use (winget vs msstore).
        # Policy can override; otherwise do a short cached preflight.
        source = _get_policy_source_hint(res)
        source_preflight: dict[str, Any] | None = None
        if not source:
            self._emit_progress(
                ordinal=ordinal,
                resource_id=rid,
                package_id=package_id,
                stage="source_preflight_start",
            )
            exists, src, preflight_result, cache_hit = self._resolve_source_preflight(
                package_id,
                timeout_s=preflight_timeout_s,
            )
            source = src or "winget"
            source_preflight = {
                "cache_hit": cache_hit,
                "exists": bool(exists),
                "resolved_source": source,
                "timeout_seconds": preflight_timeout_s,
            }
            if preflight_result is not None:
                source_preflight.update(
                    {
                        "exit_code": preflight_result.exit_code,
                        "stdout": truncate(preflight_result.stdout),
                        "stderr": truncate(preflight_result.stderr),
                        "timed_out": preflight_result.exit_code == 124,
                    }
                )
            self._emit_progress(
                ordinal=ordinal,
                resource_id=rid,
                package_id=package_id,
                stage="source_preflight_complete",
                source=source,
                cache_hit=cache_hit,
                exit_code=(preflight_result.exit_code if preflight_result is not None else 0),
            )
        else:
            source_preflight = {
                "cache_hit": False,
                "exists": True,
                "resolved_source": source,
                "timeout_seconds": 0,
                "policy_hint": True,
            }
            self._emit_progress(
                ordinal=ordinal,
                resource_id=rid,
                package_id=package_id,
                stage="source_preflight_skipped",
                source=source,
            )

        detect_scope_results: list[dict[str, Any]] = []
        self._emit_progress(
            ordinal=ordinal,
            resource_id=rid,
            package_id=package_id,
            stage="detect_start",
            source=source,
        )
        if ensure == "absent":
            for sc in absent_scopes:
                r = self._inventory_snapshot(
                    ordinal=ordinal,
                    resource_id=rid,
                    package_id=package_id,
                    source=source,
                    scope=sc,
                    stage="detect",
                    deadline_monotonic=item_deadline_monotonic,
                    wall_timeout_seconds=resource_wall_timeout_s,
                    requested_timeout_s=detect_timeout_s,
                )
                detect_scope_results.append({"scope": sc, "result": r})
        else:
            detect_scope_results.append(
                {
                    "scope": present_scope,
                    "result": self._inventory_snapshot(
                        ordinal=ordinal,
                        resource_id=rid,
                        package_id=package_id,
                        source=source,
                        scope=present_scope,
                        stage="detect",
                        deadline_monotonic=item_deadline_monotonic,
                        wall_timeout_seconds=resource_wall_timeout_s,
                        requested_timeout_s=detect_timeout_s,
                    ),
                }
            )
        detect = detect_scope_results[0]["result"]
        self._emit_progress(
            ordinal=ordinal,
            resource_id=rid,
            package_id=package_id,
            stage="detect_complete",
            source=source,
            exit_code=detect.exit_code,
        )

        detect_list_entry = parse_list_entry_output(detect.stdout, package_id) or {}
        detect_display_name = detect_list_entry.get("name")
        installed_ver = parse_version_from_list_output(detect.stdout, package_id)
        winget_detect_installed = bool(installed_ver) and detect.exit_code == 0
        # NOTE: for some packages, list output may not include a version even when installed.
        # Fall back to a presence check by scanning tokens if parse returns None.
        if not winget_detect_installed and detect.exit_code == 0:
            pid = package_id.strip().lower()
            winget_detect_installed = any(
                pid == (tok.lower())
                for ln in (detect.stdout or "").splitlines()
                for tok in ln.split()
            )

        detect_footprint = (
            _probe_local_install_footprint(detect_display_name) if winget_detect_installed else None
        )
        detect_orphaned = bool(
            isinstance(detect_footprint, dict)
            and detect_footprint.get("status") == "ok"
            and detect_footprint.get("orphaned") is True
        )
        detect_appx = (
            _run_appx_probe(package_id, detect_display_name) if winget_detect_installed else None
        )
        installed = bool(winget_detect_installed)
        if detect_orphaned:
            installed = False

        installed_scopes_detect: list[str] = []
        if ensure == "absent":
            installed = False
            installed_ver = None
            detect_display_name = None
            detect_orphaned = False
            detect_footprint = None
            detect_appx = None
            for entry in detect_scope_results:
                scope_name = str(entry.get("scope"))
                res_scope = entry.get("result")
                if not isinstance(res_scope, WingetResult):
                    continue
                scope_list_entry = parse_list_entry_output(res_scope.stdout, package_id) or {}
                scope_display = scope_list_entry.get("name")
                scope_version = parse_version_from_list_output(res_scope.stdout, package_id)
                scope_installed = bool(scope_version) and res_scope.exit_code == 0
                if not scope_installed and res_scope.exit_code == 0:
                    pid = package_id.strip().lower()
                    scope_installed = any(
                        pid == (tok.lower())
                        for ln in (res_scope.stdout or "").splitlines()
                        for tok in ln.split()
                    )
                scope_footprint = (
                    _probe_local_install_footprint(scope_display) if scope_installed else None
                )
                scope_orphaned = bool(
                    isinstance(scope_footprint, dict)
                    and scope_footprint.get("status") == "ok"
                    and scope_footprint.get("orphaned") is True
                )
                if scope_orphaned:
                    scope_installed = False
                if scope_installed:
                    installed_scopes_detect.append(scope_name)
                    installed = True
                    if installed_ver is None:
                        installed_ver = scope_version
                    if detect_display_name is None:
                        detect_display_name = scope_display
                    if detect_footprint is None:
                        detect_footprint = scope_footprint
                    if detect_appx is None:
                        detect_appx = _run_appx_probe(package_id, scope_display)
                detect_scope_payload = {
                    "scope": scope_name,
                    "exit_code": res_scope.exit_code,
                    "stdout": truncate(res_scope.stdout),
                    "stderr": truncate(res_scope.stderr),
                    "installed": bool(scope_installed),
                    "version": scope_version,
                    "display_name": scope_display,
                    "stale_registration_detected": scope_orphaned,
                }
                if scope_footprint is not None:
                    detect_scope_payload["local_install_footprint"] = scope_footprint
                entry["evidence"] = detect_scope_payload
                detect_orphaned = detect_orphaned or scope_orphaned
            detect_registry_token_probe = None
            if not installed:
                detect_registry_token_probe = _probe_registry_token_presence(package_id, name)
                if (
                    isinstance(detect_registry_token_probe, dict)
                    and detect_registry_token_probe.get("status") == "ok"
                    and bool(detect_registry_token_probe.get("installed"))
                ):
                    installed = True
                    installed_scopes_detect.append("registry_token")
                    detect_scope_results.append(
                        {
                            "scope": "registry_token",
                            "evidence": {
                                "scope": "registry_token",
                                "exit_code": 0,
                                "stdout": "",
                                "stderr": "",
                                "installed": True,
                                "version": None,
                                "display_name": None,
                                "stale_registration_detected": False,
                                "registry_token_probe": detect_registry_token_probe,
                            },
                        }
                    )
            winget_detect_installed = installed

        detect_signals, detect_confidence = _build_presence_signals(
            winget_installed=winget_detect_installed,
            winget_version=installed_ver,
            display_name=detect_display_name,
            footprint=detect_footprint,
            stale_registration_detected=detect_orphaned,
            appx=detect_appx,
        )

        if ensure == "present":
            if pinned_version:
                compliant_before = bool(installed) and _version_eq(installed_ver, pinned_version)
            elif allow_upgrade and min_version and installed and installed_ver:
                compliant_before = not _version_lt(installed_ver, min_version)
            else:
                compliant_before = bool(installed)
        else:
            compliant_before = not bool(installed)

        evidence: dict[str, Any] = {
            "software_provenance": {
                "software_item_id": res.get("software_item_id"),
                "software_version_id": res.get("software_version_id"),
                "definition_sha256": res.get("definition_sha256"),
                "scope": res.get("software_scope"),
            },
            "detect": {
                "requested_package_id": package_id,
                "source": source,
                "scope": resource_scope,
                "exit_code": detect.exit_code,
                "stdout": truncate(detect.stdout),
                "stderr": truncate(detect.stderr),
                "installed": installed,
                "version": installed_ver,
                "display_name": detect_display_name,
                "pinned_version": pinned_version,
                "min_version": min_version,
                "allow_upgrade": allow_upgrade,
                "uninstall_override": uninstall_override,
                "timeout_seconds": detect_timeout_s,
                "resource_wall_timeout_seconds": resource_wall_timeout_s,
                "signals": detect_signals,
                "confidence": detect_confidence,
            },
        }
        if source_preflight is not None:
            evidence["source_preflight"] = source_preflight
        if ensure == "absent":
            evidence["detect"]["scopes"] = [
                entry.get("evidence")
                for entry in detect_scope_results
                if isinstance(entry.get("evidence"), dict)
            ]
            if (
                "detect_registry_token_probe" in locals()
                and detect_registry_token_probe is not None
            ):
                evidence["detect"]["registry_token_probe"] = detect_registry_token_probe
        if detect_footprint is not None:
            evidence["detect"]["local_install_footprint"] = detect_footprint
            evidence["detect"]["stale_registration_detected"] = detect_orphaned
        if detect_appx is not None:
            evidence["detect"]["appx"] = detect_appx

        if ensure == "absent":
            status_detect = (
                "ok"
                if all(
                    isinstance(entry.get("result"), WingetResult)
                    and int(entry["result"].exit_code) == 0
                    for entry in detect_scope_results
                )
                else "fail"
            )
        else:
            status_detect = "ok" if detect.exit_code == 0 else "fail"
        status_remediate = "skipped"
        status_validate = "skipped"
        changed = False
        reboot_required = False
        error: dict[str, Any] = {}
        success = True

        # If winget couldn't even run, stop here but report it.
        if detect.exit_code != 0 and (detect.stderr or "").strip():
            err_text = detect.stderr.strip()
            err_type = "timeout" if detect.exit_code == 124 else "winget_unavailable"
            resolution = None
            resolution_summary = None
            actionable = None
            bootstrap_info: dict[str, Any] | None = None
            if err_type == "winget_unavailable":
                needed, diag = needs_winget_bootstrap()
                resolution = winget_resolution_to_dict(diag)
                resolution_summary = winget_resolution_summary(diag)
                actionable = winget_resolution_actionable_message(diag)
                plan = plan_winget_bootstrap()
                bootstrap_info = execute_winget_bootstrap(
                    plan=plan,
                    allow_execute=(mode != "audit"),
                )
                evidence["winget_resolution"] = resolution
                evidence["winget_bootstrap"] = bootstrap_info
            error = {
                "type": err_type,
                "message": "winget detect timed out"
                if err_type == "timeout"
                else "winget failed to execute (often happens under SYSTEM/session 0)",
                "detail": truncate(err_text),
                "exit_code": detect.exit_code,
            }
            if err_type == "winget_unavailable" and bootstrap_info:
                error["type"] = "winget_missing_bootstrap_available" if bootstrap_info else err_type
                if actionable:
                    error["message"] = actionable
            ended_at = utcnow_iso()
            item = {
                "resource_type": self.resource_type,
                "resource_id": rid,
                "name": name,
                "ordinal": ordinal,
                "compliant_before": compliant_before,
                "compliant_after": None,
                "changed": False,
                "reboot_required": reboot_required,
                "status_detect": status_detect,
                "status_remediate": status_remediate,
                "status_validate": status_validate,
                "started_at": started_at,
                "ended_at": ended_at,
                "evidence": evidence,
                "error": error,
            }
            log_entries.append(
                {
                    "ts": utcnow_iso(),
                    "level": "error",
                    "message": "winget.package detect failed",
                    "data": {
                        "id": rid,
                        "package_id": package_id,
                        "source": source,
                        "stderr": truncate(err_text),
                        "exit_code": detect.exit_code,
                        "timeout_seconds": detect_timeout_s,
                        "winget_resolution_summary": resolution_summary,
                        "winget_resolution_actionable": actionable,
                    },
                    "run_item_ordinal": ordinal,
                }
            )
            return ItemResult(item=item, logs=log_entries, success=False)

        def need_remediate_present() -> tuple[bool, str | None]:
            if not installed:
                return (True, "install_pinned" if pinned_version else "install")

            if pinned_version:
                # Installed, but we require an exact version
                if not _version_eq(installed_ver, pinned_version):
                    return (True, "reinstall_pinned")  # uninstall -> install --version --force
                return (False, None)

            if allow_upgrade and min_version and installed_ver:
                if _version_lt(installed_ver, min_version):
                    return (True, "upgrade")

            return (False, None)

        def need_remediate_absent() -> tuple[bool, str | None]:
            if installed:
                return (True, "uninstall")
            return (False, None)

        need, action = need_remediate_present() if ensure == "present" else need_remediate_absent()

        pre_install_script = _pick_script(res, "pre_install_script", "preInstallScript")
        post_install_script = _pick_script(res, "post_install_script", "postInstallScript")
        pre_install_timeout_s = _pick_timeout(
            res,
            "pre_install_timeout_seconds",
            "preInstallTimeoutSeconds",
            default=_DEFAULT_SCRIPT_TIMEOUT_S,
        )
        post_install_timeout_s = _pick_timeout(
            res,
            "post_install_timeout_seconds",
            "postInstallTimeoutSeconds",
            default=_DEFAULT_SCRIPT_TIMEOUT_S,
        )
        pre_install_expected_sha = (res.get("pre_install_expected_sha256") or "").strip() or None
        post_install_expected_sha = (res.get("post_install_expected_sha256") or "").strip() or None
        pre_install_ref_error = res.get("pre_install_ref_error")
        post_install_ref_error = res.get("post_install_ref_error")

        pre_script_evidence: dict[str, Any] | None = None
        post_script_evidence: dict[str, Any] | None = None

        if mode == "audit":
            log_entries.append(
                {
                    "ts": utcnow_iso(),
                    "level": "info",
                    "message": "Audit mode; skipping remediation",
                    "data": {
                        "id": rid,
                        "package_id": package_id,
                        "source": source,
                        "ensure": ensure,
                    },
                    "run_item_ordinal": ordinal,
                }
            )
            status_remediate = "skipped"
        else:
            rem: WingetResult | None = None
            uninstall_exec = None

            if need and action:
                self._emit_progress(
                    ordinal=ordinal,
                    resource_id=rid,
                    package_id=package_id,
                    stage="remediate_start",
                    source=source,
                )
                proceed_with_winget = True

                if pre_install_ref_error:
                    proceed_with_winget = False
                    success = False
                    status_remediate = "fail"
                    error = {
                        "type": "pre_install_failed",
                        "message": str(pre_install_ref_error),
                    }
                    pre_script_evidence = {
                        "error": truncate(str(pre_install_ref_error)),
                        "timeout_seconds": pre_install_timeout_s,
                    }
                elif pre_install_script:
                    ok_sha, actual_sha = _verify_sha(pre_install_script, pre_install_expected_sha)
                    pre_ps = None
                    if not ok_sha:
                        proceed_with_winget = False
                        success = False
                        status_remediate = "fail"
                        pre_script_evidence = {
                            "exit_code": 1,
                            "stdout": "",
                            "stderr": "pre_install script sha256 mismatch",
                            "timeout_seconds": pre_install_timeout_s,
                            "sha256": actual_sha,
                            "expected_sha256": pre_install_expected_sha,
                        }
                        error = {
                            "type": "pre_install_failed",
                            "message": "pre_install script sha256 mismatch",
                        }
                    else:
                        pre_ps = run_ps(pre_install_script, timeout_s=pre_install_timeout_s)
                        pre_script_evidence = {
                            "exit_code": pre_ps.exit_code,
                            "stdout": truncate(pre_ps.stdout),
                            "stderr": truncate(pre_ps.stderr),
                            "timeout_seconds": pre_install_timeout_s,
                            "sha256": actual_sha,
                        }
                        if pre_ps.exit_code != 0:
                            proceed_with_winget = False
                            success = False
                            status_remediate = "fail"
                            error = {
                                "type": "pre_install_failed",
                                "message": "pre_install script failed",
                                "exit_code": pre_ps.exit_code,
                            }

                if proceed_with_winget:
                    if action == "install":
                        rem = install_package(
                            package_id,
                            source=source,
                            timeout_s=max(
                                1,
                                _remaining_budget_timeout(
                                    item_deadline_monotonic, remediate_timeout_s
                                ),
                            ),
                        )

                    elif action == "install_pinned":
                        rem = install_package(
                            package_id,
                            source=source,
                            version=pinned_version,
                            force=True,
                            timeout_s=max(
                                1,
                                _remaining_budget_timeout(
                                    item_deadline_monotonic, remediate_timeout_s
                                ),
                            ),
                        )

                    elif action == "reinstall_pinned":
                        uninstall_exec = execute_with_retry(
                            operation=lambda timeout_s: uninstall_package(
                                package_id,
                                source=source,
                                override=uninstall_override,
                                timeout_s=min(
                                    timeout_s,
                                    max(
                                        1,
                                        _remaining_budget_timeout(
                                            item_deadline_monotonic, timeout_s
                                        ),
                                    ),
                                ),
                            ),
                            policy=uninstall_policy,
                            get_exit_code=lambda r: r.exit_code,
                            get_stdout=lambda r: r.stdout,
                            get_stderr=lambda r: r.stderr,
                            clean_output=truncate,
                        )
                        rem1 = uninstall_exec.result
                        rem2 = install_package(
                            package_id,
                            source=source,
                            version=pinned_version,
                            force=True,
                            timeout_s=max(
                                1,
                                _remaining_budget_timeout(
                                    item_deadline_monotonic, remediate_timeout_s
                                ),
                            ),
                        )

                        rem = WingetResult(
                            exit_code=(
                                0
                                if (rem1.exit_code == 0 and rem2.exit_code == 0)
                                else (rem2.exit_code or rem1.exit_code or 1)
                            ),
                            stdout=(
                                (rem1.stdout or "")
                                + ("\n---\n" if (rem1.stdout and rem2.stdout) else "")
                                + (rem2.stdout or "")
                            ),
                            stderr=(
                                (rem1.stderr or "")
                                + ("\n---\n" if (rem1.stderr and rem2.stderr) else "")
                                + (rem2.stderr or "")
                            ),
                        )
                        evidence["remediate_steps"] = [
                            {
                                "requested_package_id": package_id,
                                "source": source,
                                "action": "uninstall",
                                "override": uninstall_override,
                                "exit_code": rem1.exit_code,
                                "stdout": truncate(rem1.stdout),
                                "stderr": truncate(rem1.stderr),
                            },
                            {
                                "requested_package_id": package_id,
                                "source": source,
                                "action": f"install --version {pinned_version}",
                                "exit_code": rem2.exit_code,
                                "stdout": truncate(rem2.stdout),
                                "stderr": truncate(rem2.stderr),
                            },
                        ]
                        evidence["uninstall_attempts"] = uninstall_exec.attempts
                        evidence["uninstall_summary"] = {
                            "attempts_total": len(uninstall_exec.attempts),
                            "final_exit_code": uninstall_exec.final_exit_code,
                            "final_classification": uninstall_exec.final_classification,
                            "exhausted_retries": uninstall_exec.exhausted_retries,
                            "timeout_seconds": uninstall_policy.timeout_seconds,
                            "retry_max_attempts": uninstall_policy.max_attempts,
                            "hardening_enabled": uninstall_policy.enabled,
                        }

                    elif action == "upgrade":
                        rem = upgrade_package(
                            package_id,
                            source=source,
                            timeout_s=max(
                                1,
                                _remaining_budget_timeout(
                                    item_deadline_monotonic, remediate_timeout_s
                                ),
                            ),
                        )

                    elif action == "uninstall":
                        target_scopes = installed_scopes_detect or (
                            absent_scopes if ensure == "absent" else ["machine"]
                        )
                        per_scope_results: list[dict[str, Any]] = []
                        all_attempts: list[dict[str, Any]] = []
                        exhausted_any = False
                        final_codes: list[int] = []
                        final_classifications: list[str] = []
                        for target_scope in target_scopes:
                            uninstall_exec_scope = execute_with_retry(
                                operation=lambda timeout_s, s=target_scope: (
                                    uninstall_package_in_scope(
                                        package_id,
                                        source=source,
                                        override=uninstall_override,
                                        scope=s,
                                        timeout_s=min(
                                            timeout_s,
                                            max(
                                                1,
                                                _remaining_budget_timeout(
                                                    item_deadline_monotonic, timeout_s
                                                ),
                                            ),
                                        ),
                                    )
                                ),
                                policy=uninstall_policy,
                                get_exit_code=lambda r: r.exit_code,
                                get_stdout=lambda r: r.stdout,
                                get_stderr=lambda r: r.stderr,
                                clean_output=truncate,
                            )
                            scope_result = uninstall_exec_scope.result
                            per_scope_results.append(
                                {
                                    "scope": target_scope,
                                    "exit_code": scope_result.exit_code,
                                    "stdout": truncate(scope_result.stdout),
                                    "stderr": truncate(scope_result.stderr),
                                    "classification": uninstall_exec_scope.final_classification,
                                    "exhausted_retries": uninstall_exec_scope.exhausted_retries,
                                }
                            )
                            final_codes.append(int(uninstall_exec_scope.final_exit_code))
                            final_classifications.append(
                                str(uninstall_exec_scope.final_classification or "unknown")
                            )
                            exhausted_any = exhausted_any or uninstall_exec_scope.exhausted_retries
                            for attempt in uninstall_exec_scope.attempts:
                                enriched = dict(attempt)
                                enriched["scope"] = target_scope
                                all_attempts.append(enriched)
                        overall_exit = (
                            0
                            if all(code == 0 for code in final_codes)
                            else (next((code for code in final_codes if code != 0), 1))
                        )
                        rem = WingetResult(
                            exit_code=overall_exit,
                            stdout="\n---\n".join(
                                f"[scope={r['scope']}] {r['stdout']}" for r in per_scope_results
                            ),
                            stderr="\n---\n".join(
                                f"[scope={r['scope']}] {r['stderr']}" for r in per_scope_results
                            ),
                        )
                        uninstall_exec = type(
                            "ScopedUninstallExec",
                            (),
                            {
                                "attempts": all_attempts,
                                "final_exit_code": overall_exit,
                                "final_classification": ",".join(final_classifications),
                                "exhausted_retries": exhausted_any,
                                "result": rem,
                            },
                        )()
                        evidence["uninstall_attempts"] = all_attempts
                        evidence["remediate_scopes"] = per_scope_results
                        evidence["uninstall_summary"] = {
                            "attempts_total": len(all_attempts),
                            "final_exit_code": overall_exit,
                            "final_classification": ",".join(final_classifications),
                            "exhausted_retries": exhausted_any,
                            "timeout_seconds": uninstall_policy.timeout_seconds,
                            "retry_max_attempts": uninstall_policy.max_attempts,
                            "hardening_enabled": uninstall_policy.enabled,
                            "scopes": target_scopes,
                        }

                    else:
                        rem = None
                    if rem is None:
                        success = False
                        status_remediate = "fail"
                        error = {
                            "type": "invalid_action",
                            "message": f"Unknown remediation action: {action}",
                        }
                    else:
                        status_remediate = "ok" if rem.exit_code == 0 else "fail"
                        evidence["remediate"] = {
                            "requested_package_id": package_id,
                            "source": source,
                            "action": action,
                            "override": uninstall_override if action == "uninstall" else None,
                            "exit_code": rem.exit_code,
                            "stdout": truncate(getattr(rem, "stdout", "")),
                            "stderr": truncate(getattr(rem, "stderr", "")),
                            "pinned_version": pinned_version,
                            "timeout_seconds": (
                                uninstall_policy.timeout_seconds
                                if action == "uninstall"
                                else remediate_timeout_s
                            ),
                        }
                        changed = rem.exit_code == 0
                        self._emit_progress(
                            ordinal=ordinal,
                            resource_id=rid,
                            package_id=package_id,
                            stage="remediate_complete",
                            source=source,
                            exit_code=rem.exit_code,
                        )
                        if changed:
                            invalidate_scopes = (
                                absent_scopes if ensure == "absent" else [present_scope]
                            )
                            self._invalidate_inventory_cache(
                                source=source,
                                scopes=invalidate_scopes,
                            )

                        if rem.exit_code != 0:
                            success = False
                            if (
                                action in {"uninstall", "reinstall_pinned"}
                                and uninstall_exec is not None
                                and uninstall_exec.exhausted_retries
                                and uninstall_exec.final_exit_code != 0
                            ):
                                error = {
                                    "type": "uninstall_retry_exhausted",
                                    "message": f"winget uninstall exhausted retries (attempts={len(uninstall_exec.attempts)})",
                                    "exit_code": uninstall_exec.final_exit_code,
                                    "detail": truncate(getattr(rem, "stderr", "")),
                                }
                            elif rem.exit_code == 124:
                                error = {
                                    "type": "timeout",
                                    "message": f"winget {action} timed out",
                                    "exit_code": rem.exit_code,
                                    "detail": truncate(getattr(rem, "stderr", "")),
                                }
                            else:
                                error = {
                                    "type": "winget_failed",
                                    "message": f"winget {action} failed",
                                    "exit_code": rem.exit_code,
                                    "detail": truncate(getattr(rem, "stderr", "")),
                                }

                    if rem is not None and rem.exit_code == 0 and post_install_script:
                        if post_install_ref_error:
                            post_script_evidence = {
                                "error": truncate(str(post_install_ref_error)),
                                "timeout_seconds": post_install_timeout_s,
                            }
                            success = False
                            status_remediate = "fail"
                            error = {
                                "type": "post_install_failed",
                                "message": str(post_install_ref_error),
                            }
                        else:
                            ok_sha_post, actual_sha_post = _verify_sha(
                                post_install_script, post_install_expected_sha
                            )
                            if not ok_sha_post:
                                post_script_evidence = {
                                    "exit_code": 1,
                                    "stdout": "",
                                    "stderr": "post_install script sha256 mismatch",
                                    "timeout_seconds": post_install_timeout_s,
                                    "sha256": actual_sha_post,
                                    "expected_sha256": post_install_expected_sha,
                                }
                                success = False
                                status_remediate = "fail"
                                error = {
                                    "type": "post_install_failed",
                                    "message": "post_install script sha256 mismatch",
                                }
                            else:
                                post_ps = run_ps(
                                    post_install_script, timeout_s=post_install_timeout_s
                                )
                                post_script_evidence = {
                                    "exit_code": post_ps.exit_code,
                                    "stdout": truncate(post_ps.stdout),
                                    "stderr": truncate(post_ps.stderr),
                                    "timeout_seconds": post_install_timeout_s,
                                    "sha256": actual_sha_post,
                                }
                                if post_ps.exit_code != 0:
                                    success = False
                                    status_remediate = "fail"
                                    error = {
                                        "type": "post_install_failed",
                                        "message": "post_install script failed",
                                        "exit_code": post_ps.exit_code,
                                    }
            else:
                status_remediate = "skipped"

        if pre_script_evidence is not None:
            evidence["pre_install_script"] = pre_script_evidence
        if post_script_evidence is not None:
            evidence["post_install_script"] = post_script_evidence

        # Validate (re-list)
        validate_scope_results: list[dict[str, Any]] = []
        validate_reused_detect = status_remediate == "skipped"
        self._emit_progress(
            ordinal=ordinal,
            resource_id=rid,
            package_id=package_id,
            stage="validate_start",
            source=source,
        )
        if validate_reused_detect:
            if ensure == "absent":
                for entry in detect_scope_results:
                    scope_name = str(entry.get("scope") or "")
                    result = entry.get("result")
                    if not isinstance(result, WingetResult):
                        continue
                    validate_scope_results.append(
                        {"scope": scope_name, "result": self._clone_result(result)}
                    )
                val = validate_scope_results[0]["result"]
            else:
                val = self._clone_result(detect)
        else:
            if ensure == "absent":
                for sc in absent_scopes:
                    vr = self._inventory_snapshot(
                        ordinal=ordinal,
                        resource_id=rid,
                        package_id=package_id,
                        source=source,
                        scope=sc,
                        stage="validate",
                        deadline_monotonic=item_deadline_monotonic,
                        wall_timeout_seconds=resource_wall_timeout_s,
                        requested_timeout_s=validate_timeout_s,
                    )
                    validate_scope_results.append({"scope": sc, "result": vr})
                val = validate_scope_results[0]["result"]
            else:
                val = self._inventory_snapshot(
                    ordinal=ordinal,
                    resource_id=rid,
                    package_id=package_id,
                    source=source,
                    scope=present_scope,
                    stage="validate",
                    deadline_monotonic=item_deadline_monotonic,
                    wall_timeout_seconds=resource_wall_timeout_s,
                    requested_timeout_s=validate_timeout_s,
                )
        val_list_entry = parse_list_entry_output(val.stdout, package_id) or {}
        val_display_name = val_list_entry.get("name")
        ver_after = parse_version_from_list_output(val.stdout, package_id)
        winget_validate_installed = bool(ver_after) and val.exit_code == 0
        if not winget_validate_installed and val.exit_code == 0:
            pid = package_id.strip().lower()
            winget_validate_installed = any(
                pid == (tok.lower()) for ln in (val.stdout or "").splitlines() for tok in ln.split()
            )

        validate_footprint = (
            _probe_local_install_footprint(val_display_name) if winget_validate_installed else None
        )
        validate_orphaned = bool(
            isinstance(validate_footprint, dict)
            and validate_footprint.get("status") == "ok"
            and validate_footprint.get("orphaned") is True
        )
        validate_appx = (
            _run_appx_probe(package_id, val_display_name) if winget_validate_installed else None
        )
        installed_after = bool(winget_validate_installed)
        if validate_orphaned:
            installed_after = False
        self._emit_progress(
            ordinal=ordinal,
            resource_id=rid,
            package_id=package_id,
            stage="validate_complete",
            source=source,
            exit_code=val.exit_code,
        )

        if ensure == "absent":
            installed_after = False
            ver_after = None
            val_display_name = None
            validate_orphaned = False
            validate_footprint = None
            validate_appx = None
            for entry in validate_scope_results:
                scope_name = str(entry.get("scope"))
                res_scope = entry.get("result")
                if not isinstance(res_scope, WingetResult):
                    continue
                scope_list_entry = parse_list_entry_output(res_scope.stdout, package_id) or {}
                scope_display = scope_list_entry.get("name")
                scope_version = parse_version_from_list_output(res_scope.stdout, package_id)
                scope_installed = bool(scope_version) and res_scope.exit_code == 0
                if not scope_installed and res_scope.exit_code == 0:
                    pid = package_id.strip().lower()
                    scope_installed = any(
                        pid == (tok.lower())
                        for ln in (res_scope.stdout or "").splitlines()
                        for tok in ln.split()
                    )
                scope_footprint = (
                    _probe_local_install_footprint(scope_display) if scope_installed else None
                )
                scope_orphaned = bool(
                    isinstance(scope_footprint, dict)
                    and scope_footprint.get("status") == "ok"
                    and scope_footprint.get("orphaned") is True
                )
                if scope_orphaned:
                    scope_installed = False
                if scope_installed:
                    installed_after = True
                    if ver_after is None:
                        ver_after = scope_version
                    if val_display_name is None:
                        val_display_name = scope_display
                    if validate_footprint is None:
                        validate_footprint = scope_footprint
                    if validate_appx is None:
                        validate_appx = _run_appx_probe(package_id, scope_display)
                entry["evidence"] = {
                    "scope": scope_name,
                    "exit_code": res_scope.exit_code,
                    "stdout": truncate(res_scope.stdout),
                    "stderr": truncate(res_scope.stderr),
                    "installed": bool(scope_installed),
                    "version": scope_version,
                    "display_name": scope_display,
                    "stale_registration_detected": scope_orphaned,
                }
                if scope_footprint is not None:
                    entry["evidence"]["local_install_footprint"] = scope_footprint
                validate_orphaned = validate_orphaned or scope_orphaned
            validate_registry_token_probe = None
            if not installed_after:
                validate_registry_token_probe = _probe_registry_token_presence(package_id, name)
                if (
                    isinstance(validate_registry_token_probe, dict)
                    and validate_registry_token_probe.get("status") == "ok"
                    and bool(validate_registry_token_probe.get("installed"))
                ):
                    installed_after = True
                    validate_scope_results.append(
                        {
                            "scope": "registry_token",
                            "evidence": {
                                "scope": "registry_token",
                                "exit_code": 0,
                                "stdout": "",
                                "stderr": "",
                                "installed": True,
                                "version": None,
                                "display_name": None,
                                "stale_registration_detected": False,
                                "registry_token_probe": validate_registry_token_probe,
                            },
                        }
                    )
            winget_validate_installed = installed_after

        validate_signals, validate_confidence = _build_presence_signals(
            winget_installed=winget_validate_installed,
            winget_version=ver_after,
            display_name=val_display_name,
            footprint=validate_footprint,
            stale_registration_detected=validate_orphaned,
            appx=validate_appx,
        )
        strict_mode = _detect_strict_mode()
        strict_signal_failed = False
        strict_signal_warning = False
        if ensure == "present" and installed_after:
            if not bool(validate_signals.get("two_signal_satisfied")):
                if strict_mode == _DETECT_STRICT_MODE_ENFORCE:
                    strict_signal_failed = True
                    installed_after = False
                else:
                    strict_signal_warning = True

        if ensure == "present":
            if pinned_version:
                compliant_after = bool(installed_after) and _version_eq(ver_after, pinned_version)
            elif allow_upgrade and min_version and installed_after and ver_after:
                compliant_after = not _version_lt(ver_after, min_version)
            else:
                compliant_after = bool(installed_after)
        else:
            compliant_after = not bool(installed_after)

        if ensure == "absent":
            status_validate = (
                "ok"
                if all(
                    isinstance(entry.get("result"), WingetResult)
                    and int(entry["result"].exit_code) == 0
                    for entry in validate_scope_results
                )
                else "fail"
            )
        else:
            status_validate = "ok" if val.exit_code == 0 else "fail"
        evidence["validate"] = {
            "requested_package_id": package_id,
            "source": source,
            "exit_code": val.exit_code,
            "stdout": truncate(val.stdout),
            "stderr": truncate(val.stderr),
            "installed": installed_after,
            "version": ver_after,
            "display_name": val_display_name,
            "pinned_version": pinned_version,
            "min_version": min_version,
            "allow_upgrade": allow_upgrade,
            "timeout_seconds": validate_timeout_s,
            "resource_wall_timeout_seconds": resource_wall_timeout_s,
            "signals": validate_signals,
            "confidence": validate_confidence,
            "strict_mode": strict_mode,
            "reused_detect": validate_reused_detect,
        }
        if ensure == "absent":
            evidence["validate"]["scopes"] = [
                entry.get("evidence")
                for entry in validate_scope_results
                if isinstance(entry.get("evidence"), dict)
            ]
            if (
                "validate_registry_token_probe" in locals()
                and validate_registry_token_probe is not None
            ):
                evidence["validate"]["registry_token_probe"] = validate_registry_token_probe
        if validate_footprint is not None:
            evidence["validate"]["local_install_footprint"] = validate_footprint
            evidence["validate"]["stale_registration_detected"] = validate_orphaned
        if validate_appx is not None:
            evidence["validate"]["appx"] = validate_appx
        if strict_signal_warning:
            evidence["validate"]["signal_warning"] = "weak_install_signals_shadow_mode"
        if strict_signal_failed:
            evidence["validate"]["signal_error"] = "insufficient_install_signals_enforce_mode"

        # Final success gate
        if ensure == "present":
            if not installed_after:
                success = False
                if strict_signal_failed:
                    error = error or {
                        "type": "insufficient_install_signals_after",
                        "message": "Package present per winget but corroborating local install signals are insufficient",
                    }
                elif validate_orphaned:
                    error = error or {
                        "type": "stale_registration_detected_after",
                        "message": "winget reports package installed but local install footprint is missing",
                    }
                else:
                    error = error or {
                        "type": "not_installed_after",
                        "message": "Package still not installed after remediation",
                    }
            elif pinned_version and not _version_eq(ver_after, pinned_version):
                success = False
                error = error or {
                    "type": "wrong_version_after",
                    "message": f"Package version '{ver_after}' does not match pinned '{pinned_version}' after remediation",
                }
            elif (
                allow_upgrade and min_version and ver_after and _version_lt(ver_after, min_version)
            ):
                success = False
                error = error or {
                    "type": "below_min_version_after",
                    "message": f"Package version '{ver_after}' is below min_version '{min_version}' after remediation",
                }

        if ensure == "absent" and installed_after:
            success = False
            error = error or {
                "type": "still_installed_after",
                "message": "Package still installed after remediation",
            }

        ended_at = utcnow_iso()

        item = {
            "resource_type": self.resource_type,
            "resource_id": rid,
            "name": name,
            "ordinal": ordinal,
            "compliant_before": compliant_before,
            "compliant_after": compliant_after,
            "changed": changed,
            "reboot_required": reboot_required,
            "status_detect": status_detect,
            "status_remediate": status_remediate,
            "status_validate": status_validate,
            "started_at": started_at,
            "ended_at": ended_at,
            "evidence": evidence,
            "error": error,
        }

        log_entries.append(
            {
                "ts": utcnow_iso(),
                "level": "info" if success else "error",
                "message": "winget.package processed",
                "data": {
                    "id": rid,
                    "package_id": package_id,
                    "source": source,
                    "ensure": ensure,
                    "success": success,
                    "changed": changed,
                    "pinned_version": pinned_version,
                    "min_version": min_version,
                    "allow_upgrade": allow_upgrade,
                    "stale_registration_detected_detect": detect_orphaned,
                    "stale_registration_detected_validate": validate_orphaned,
                    "detect_confidence_level": detect_confidence.get("level"),
                    "validate_confidence_level": validate_confidence.get("level"),
                    "strict_mode": strict_mode,
                    "strict_signal_warning": strict_signal_warning,
                },
                "run_item_ordinal": ordinal,
            }
        )

        if strict_signal_warning:
            log_entries.append(
                {
                    "ts": utcnow_iso(),
                    "level": "warning",
                    "message": "winget.package weak install signals (shadow mode)",
                    "data": {
                        "id": rid,
                        "package_id": package_id,
                        "strict_mode": strict_mode,
                        "confidence": validate_confidence,
                    },
                    "run_item_ordinal": ordinal,
                }
            )

        return ItemResult(item=item, logs=log_entries, success=success)
