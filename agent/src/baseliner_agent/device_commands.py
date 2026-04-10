from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import tempfile
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Callable
from urllib import request as urllib_request
from urllib.parse import urlparse

from .http_client import ApiClient
from .local_logging import agent_log_path
from .network_inventory import get_network_info
from .powershell import run_ps, run_ps_file
from .reporting import utcnow_iso
from .software_inventory import get_installed_software
from .state import AgentState
from .winget import (
    resolve_winget_with_diagnostics,
    scan_available_upgrades,
    winget_resolution_actionable_message,
    winget_resolution_to_dict,
)
from .winget_bootstrap import needs_winget_bootstrap

# Keep in sync with server-side max_output_bytes/defaults.
_MAX_TEXT_BYTES = 64 * 1024
_RUN_LIBRARY_SCRIPT_DEFAULT_TIMEOUT_SECONDS = 300
_RUN_LIBRARY_SCRIPT_MAX_TIMEOUT_SECONDS = 1800
_AGENT_UPDATE_MAX_TIMEOUT_SECONDS = 7200
_COMMAND_COMPLETION_RETRY_LIMIT = 20
_UPDATE_ERROR_TAIL_CHARS = 600
_AGENT_UPDATE_STDOUT_BYTES = 4 * 1024
_AGENT_UPDATE_STDERR_BYTES = 16 * 1024
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_SPINNER_LINE_RE = re.compile(r"^\s*[-\\|/]\s*$")
_PROGRESS_HINT_RE = re.compile(r"MB\s*/\s*MB|KB\s*/\s*MB|KB\s*/\s*KB", re.IGNORECASE)
_BLOCK_CHARS_RE = re.compile(r"[█▓▒░]+")
_GARBLED_BLOCK_RE = re.compile(r"(?:Γû[êÆ]){3,}", re.IGNORECASE)
ProgressFn = Callable[[str, str, str, dict[str, Any] | None], None]


def _sha256_file(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(8192)
            if not chunk:
                break
            hasher.update(chunk)
    return hasher.hexdigest().lower()


def _download_file(url: str, dest: Path, *, timeout_s: int) -> int:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with urllib_request.urlopen(url, timeout=timeout_s) as resp, dest.open("wb") as out:
        total = 0
        while True:
            chunk = resp.read(64 * 1024)
            if not chunk:
                break
            out.write(chunk)
            total += len(chunk)
    return total


def _normalize_agent_update_timeout_seconds(payload: dict[str, Any]) -> int:
    raw = payload.get("timeout_seconds")
    if raw is None:
        return 900
    if isinstance(raw, bool):
        raise RuntimeError("timeout_seconds must be an integer")
    try:
        timeout = int(raw)
    except Exception:
        raise RuntimeError("timeout_seconds must be an integer") from None
    if timeout < 30:
        return 30
    return min(timeout, _AGENT_UPDATE_MAX_TIMEOUT_SECONDS)


def _run_agent_update_installer(
    *,
    installer_path: Path,
    installer_kind: str,
    install_args: list[str],
    timeout_s: int,
) -> dict[str, Any]:
    quoted_path = installer_path.as_posix().replace("'", "''")
    quoted_args = " ".join(shlex.quote(arg) for arg in install_args)

    if installer_kind == "powershell_installer":
        command = f"& '{quoted_path}' {quoted_args}".strip()
    elif installer_kind == "msi":
        command = (
            f"Start-Process -FilePath msiexec.exe "
            f"-ArgumentList @('/i','{quoted_path}'{',' if quoted_args else ''}{quoted_args}) "
            "-PassThru -Wait | Select-Object -ExpandProperty ExitCode"
        )
    elif installer_kind == "exe":
        command = (
            f"$p = Start-Process -FilePath '{quoted_path}' -ArgumentList @({','.join(repr(a) for a in install_args)}) "
            "-PassThru -Wait; $p.ExitCode"
        )
    else:
        raise RuntimeError(f"Unsupported installer_kind: {installer_kind}")

    res = run_ps(command, timeout_s=timeout_s)
    exit_code = int(res.exit_code or 0)
    reboot_required = exit_code in {1641, 3010}
    succeeded = exit_code == 0 or reboot_required
    return {
        "exit_code": exit_code,
        "stdout": res.stdout,
        "stderr": res.stderr,
        "engine": res.engine,
        "reboot_required": reboot_required,
        "succeeded": succeeded,
    }


def _truncate_utf8(text: str, limit_bytes: int = _MAX_TEXT_BYTES) -> str:
    if text is None:
        return ""
    b = text.encode("utf-8", errors="replace")
    if len(b) <= limit_bytes:
        return text
    return b[:limit_bytes].decode("utf-8", errors="ignore")


def _truncate_utf8_keep_head_and_tail(text: str, limit_bytes: int) -> tuple[str, bool]:
    raw = str(text or "")
    encoded = raw.encode("utf-8", errors="replace")
    if len(encoded) <= limit_bytes:
        return raw, False

    marker = "\n...[truncated; showing beginning and end]...\n"
    marker_bytes = marker.encode("utf-8")
    if limit_bytes <= len(marker_bytes):
        return _truncate_utf8(raw, limit_bytes=limit_bytes), True

    budget = limit_bytes - len(marker_bytes)
    head_bytes = budget // 2
    tail_bytes = budget - head_bytes
    head = encoded[:head_bytes].decode("utf-8", errors="ignore").rstrip()
    tail = encoded[-tail_bytes:].decode("utf-8", errors="ignore").lstrip()
    return f"{head}{marker}{tail}", True


def _extract_transcript_path(text: str, label: str) -> str | None:
    raw = str(text or "")
    if not raw:
        return None
    needle = f"{label}: "
    idx = raw.find(needle)
    if idx < 0:
        return None
    start = idx + len(needle)
    end = raw.find(".log", start)
    if end < 0:
        return None
    return raw[start : end + 4].strip()


def _build_agent_update_output(
    *,
    version: str,
    download_url: str,
    installer_kind: str,
    install_args: list[str],
    bytes_downloaded: int,
    sha256_actual: str,
    install: dict[str, Any],
    cached_path: str,
) -> str:
    stdout_raw = str(install.get("stdout") or "")
    stderr_raw = str(install.get("stderr") or "")
    stdout_text, stdout_truncated = _truncate_utf8_keep_head_and_tail(
        stdout_raw,
        limit_bytes=_AGENT_UPDATE_STDOUT_BYTES,
    )
    stderr_text, stderr_truncated = _truncate_utf8_keep_head_and_tail(
        stderr_raw,
        limit_bytes=_AGENT_UPDATE_STDERR_BYTES,
    )
    payload = {
        "version": version,
        "download_url": download_url,
        "installer_kind": installer_kind,
        "install_args": install_args,
        "bytes_downloaded": bytes_downloaded,
        "sha256": sha256_actual,
        "exit_code": install.get("exit_code"),
        "stdout": stdout_text,
        "stdout_truncated": stdout_truncated,
        "stdout_tail": _tail_text(stdout_raw, max_chars=2000),
        "stderr": stderr_text,
        "stderr_truncated": stderr_truncated,
        "stderr_tail": _tail_text(stderr_raw, max_chars=4000),
        "engine": install.get("engine"),
        "reboot_required": bool(install.get("reboot_required")),
        "cached_path": cached_path,
        "update_transcript_path": _extract_transcript_path(stderr_raw, "Update transcript"),
        "installer_transcript_path": _extract_transcript_path(stderr_raw, "Installer transcript"),
    }
    return json.dumps(payload, sort_keys=True)


def _collect_diagnostics(state: AgentState) -> dict[str, Any]:
    # NOTE: do NOT include device_token or other secrets.
    return {
        "device_id": state.device_id,
        "device_key": state.device_key,
        "agent_version": state.agent_version,
        "last_server_url": state.last_server_url,
        "last_run_at": state.last_run_at,
        "last_success_at": state.last_success_at,
        "last_failed_at": state.last_failed_at,
        "consecutive_failures": state.consecutive_failures,
        "last_http_ok_at": state.last_http_ok_at,
        "last_heartbeat_at": state.last_heartbeat_at,
        "last_heartbeat_status": state.last_heartbeat_status,
        "last_policy_poll_at": state.last_policy_poll_at,
        "last_polled_policy_hash": state.last_polled_policy_hash,
        "last_applied_policy_hash": state.last_applied_policy_hash,
        "last_reported_policy_hash": state.last_reported_policy_hash,
        "last_full_sweep_at": state.last_full_sweep_at,
        "last_full_sweep_policy_hash": state.last_full_sweep_policy_hash,
        "last_quick_run_at": state.last_quick_run_at,
        "last_observed_state_hash": state.last_observed_state_hash,
        "drift_suspected": state.drift_suspected,
        "drift_reasons": list(state.drift_reasons or []),
        "force_full_sweep_pending": state.force_full_sweep_pending,
        "apply_interval_seconds": state.apply_interval_seconds,
        "heartbeat_interval_seconds": state.heartbeat_interval_seconds,
        "next_apply_due_at": state.next_apply_due_at,
        "next_heartbeat_due_at": state.next_heartbeat_due_at,
    }


def _dump_json_under_limit(payload: dict[str, Any], limit_bytes: int = _MAX_TEXT_BYTES) -> str:
    """
    Serialize payload to JSON while ensuring output stays under limit.
    Progressively shrinks large collections to maintain valid JSON.
    Prioritizes: diagnostics > winget > network > installed_software
    """

    def _try_dump() -> tuple[str, int]:
        s = json.dumps(payload, sort_keys=True)
        return s, len(s.encode("utf-8", errors="replace"))

    s, size = _try_dump()
    if size <= limit_bytes:
        return s

    # Strategy 1: Aggressively reduce installed_software.items (largest section)
    if "installed_software" in payload and isinstance(payload["installed_software"], dict):
        sw = payload["installed_software"]
        if "items" in sw and isinstance(sw["items"], list) and len(sw["items"]) > 0:
            for target in [50, 20, 10, 5, 2, 0]:
                sw["items"] = sw["items"][:target]
                sw["truncated"] = True
                sw["returned"] = len(sw["items"])
                s, size = _try_dump()
                if size <= limit_bytes:
                    return s

    # Strategy 2: Drop entire installed_software section if still too big
    if "installed_software" in payload:
        payload.pop("installed_software", None)
        s, size = _try_dump()
        if size <= limit_bytes:
            return s

    # Strategy 3: Reduce winget.resolution.attempts
    if "winget" in payload and isinstance(payload["winget"], dict):
        wg = payload["winget"]
        if "resolution" in wg and isinstance(wg["resolution"], dict):
            res = wg["resolution"]
            if "attempts" in res and isinstance(res["attempts"], list) and len(res["attempts"]) > 1:
                res["attempts"] = res["attempts"][:1]
                s, size = _try_dump()
                if size <= limit_bytes:
                    return s
            # Remove scan_details if still too big
            if "scan_details" in res:
                res.pop("scan_details", None)
                s, size = _try_dump()
                if size <= limit_bytes:
                    return s

    # Strategy 4: Drop raw_ipconfig from network
    if "network" in payload and isinstance(payload["network"], dict):
        net = payload["network"]
        if "raw_ipconfig" in net:
            net.pop("raw_ipconfig", None)
            s, size = _try_dump()
            if size <= limit_bytes:
                return s
        # Reduce adapters/ips/dns
        for key in ["adapters", "ip_addresses", "dns_servers"]:
            if key in net and isinstance(net[key], list) and len(net[key]) > 5:
                net[key] = net[key][:5]
                s, size = _try_dump()
                if size <= limit_bytes:
                    return s

    # Final fallback: return minimal error payload
    return json.dumps(
        {
            "error": "preflight_summary too large",
            "note": "truncated to fit size limit",
            "collected_at": payload.get("collected_at"),
            "diagnostics": {
                "device_id": payload.get("diagnostics", {}).get("device_id"),
                "agent_version": payload.get("diagnostics", {}).get("agent_version"),
            },
        },
        sort_keys=True,
    )


def _parse_json_result(stdout: str) -> dict[str, Any]:
    text = (stdout or "").strip()
    if not text:
        return {}
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    for line in reversed(lines):
        if not (line.startswith("{") and line.endswith("}")):
            continue
        try:
            payload = json.loads(line)
        except Exception:
            continue
        if isinstance(payload, dict):
            return payload
    return {}


def _ps_single_quoted(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _ps_winget_upgrade_items() -> str:
    return r"""
function Get-BaselinerWingetUpgradeItems {
  param([string]$WingetPath)

  function Get-BaselinerColumnValue {
    param(
      [string]$Text,
      [int]$Start,
      [int]$End = -1
    )

    if (-not $Text) {
      return ''
    }
    if ($Start -lt 0 -or $Start -ge $Text.Length) {
      return ''
    }
    if ($End -lt 0 -or $End -gt $Text.Length) {
      $End = $Text.Length
    }
    if ($End -le $Start) {
      return ''
    }
    return $Text.Substring($Start, $End - $Start).Trim()
  }

  $wingetOutput = & $WingetPath upgrade --accept-source-agreements --disable-interactivity 2>&1
  $wingetExit = $LASTEXITCODE
  if ($wingetExit -ne 0) {
    throw "winget upgrade scan failed with exit code $wingetExit"
  }

  $ansiPattern = [string]([char]27) + '\[[0-9;?]*[ -/]*[@-~]'
  $cleanLines = @()
  foreach ($line in @($wingetOutput)) {
    $text = [string]$line
    if (-not $text) {
      continue
    }
    $text = [regex]::Replace($text, $ansiPattern, '')
    $text = $text.Replace("`r", '')
    $trimmed = $text.Trim()
    if (-not $trimmed) {
      continue
    }
    if ($trimmed -match '^[\\/\|\-]+$') {
      continue
    }
    $cleanLines += $trimmed
  }

  $headerIndex = -1
  for ($i = 0; $i -lt $cleanLines.Count; $i++) {
    if (
      $cleanLines[$i].Contains('Name') -and
      $cleanLines[$i].Contains('Id') -and
      $cleanLines[$i].Contains('Version') -and
      $cleanLines[$i].Contains('Available') -and
      $cleanLines[$i].Contains('Source')
    ) {
      $headerIndex = $i
      break
    }
  }
  if ($headerIndex -lt 0) {
    return @()
  }

  $headerLine = $cleanLines[$headerIndex]
  $idStart = $headerLine.IndexOf('Id')
  $versionStart = $headerLine.IndexOf('Version')
  $availableStart = $headerLine.IndexOf('Available')
  $sourceStart = $headerLine.IndexOf('Source')
  if ($idStart -lt 1 -or $versionStart -le $idStart -or $availableStart -le $versionStart -or $sourceStart -le $availableStart) {
    return @()
  }

  $items = @()
  for ($i = $headerIndex + 1; $i -lt $cleanLines.Count; $i++) {
    $line = $cleanLines[$i]
    if ($line -match '^-{5,}$') {
      continue
    }
    if ($line -match '^\d+\s+upgrades available\.?$') {
      break
    }
    $title = Get-BaselinerColumnValue -Text $line -Start 0 -End $idStart
    $updateKey = Get-BaselinerColumnValue -Text $line -Start $idStart -End $versionStart
    $currentVersion = Get-BaselinerColumnValue -Text $line -Start $versionStart -End $availableStart
    $availableVersion = Get-BaselinerColumnValue -Text $line -Start $availableStart -End $sourceStart
    $source = Get-BaselinerColumnValue -Text $line -Start $sourceStart
    if (-not $title -or -not $updateKey -or -not $currentVersion -or -not $availableVersion -or -not $source) {
      continue
    }
    $items += @{
      update_key = $updateKey
      title = $title
      classification = 'software'
      kb_ids = @()
      current_version = $currentVersion
      available_version = $availableVersion
      reboot_required = $false
      status = 'available'
      raw = @{
        source = $source
        line = $line
      }
    }
  }

  return @($items)
}
"""


def _update_scan_script(
    *, winget_path: str | None, sources: list[str], windows_classes: list[str]
) -> str:
    winget_path_value = json.dumps(winget_path or "")
    sources_value = _ps_single_quoted(json.dumps(sources))
    windows_classes_value = _ps_single_quoted(json.dumps(windows_classes))
    return f"""
$ErrorActionPreference = 'Stop'
{_ps_winget_upgrade_items()}
$wingetPath = {winget_path_value}
$sources = {sources_value} | ConvertFrom-Json
$windowsClasses = {windows_classes_value} | ConvertFrom-Json
$offersBySource = @{{ winget = @(); windows_update = @() }}

if ($sources -contains 'winget') {{
  if (-not $wingetPath) {{
    throw 'winget is not available'
  }}
  $offersBySource['winget'] = @(Get-BaselinerWingetUpgradeItems -WingetPath $wingetPath)
}}

if ($sources -contains 'windows_update') {{
  $session = New-Object -ComObject Microsoft.Update.Session
  $searcher = $session.CreateUpdateSearcher()
  $searchResult = $searcher.Search("IsInstalled=0 and Type='Software' and IsHidden=0")
  $items = @()
  foreach ($update in @($searchResult.Updates)) {{
    $classification = 'quality'
    $categoryNames = @()
    foreach ($category in @($update.Categories)) {{
      if ($category -and $category.Name) {{
        $categoryNames += [string]$category.Name
      }}
    }}
    $joinedCategories = ($categoryNames -join ' ').ToLowerInvariant()
    $titleLower = ([string]$update.Title).ToLowerInvariant()
    if ($joinedCategories.Contains('security') -or $titleLower.Contains('security')) {{
      $classification = 'security'
    }}
    if (-not ($windowsClasses -contains $classification)) {{
      continue
    }}
    $kbIds = @()
    foreach ($kb in @($update.KBArticleIDs)) {{
      if ($kb) {{
        $kbIds += "KB$kb"
      }}
    }}
    $updateId = [string]$update.Identity.UpdateID
    $items += @{{
      update_key = if ($updateId) {{ $updateId }} else {{ [string]$update.Title }}
      title = [string]$update.Title
      classification = $classification
      kb_ids = $kbIds
      current_version = $null
      available_version = $null
      reboot_required = [bool]$update.RebootRequired
      status = 'available'
      raw = @{{
        msrcSeverity = $update.MsrcSeverity
        categories = $categoryNames
      }}
    }}
  }}
  $offersBySource['windows_update'] = $items
}}

$available = @($offersBySource['winget']).Count + @($offersBySource['windows_update']).Count
$result = @{{
  counts = @{{
    available = $available
    installed = 0
    failed = 0
    remaining = $available
  }}
  offers_by_source = $offersBySource
}}
$result | ConvertTo-Json -Depth 10 -Compress
"""


def _update_install_script(
    *,
    winget_path: str | None,
    sources: list[str],
    windows_classes: list[str],
    reboot_policy: str,
) -> str:
    winget_path_value = json.dumps(winget_path or "")
    sources_value = _ps_single_quoted(json.dumps(sources))
    windows_classes_value = _ps_single_quoted(json.dumps(windows_classes))
    reboot_policy_value = json.dumps(reboot_policy)
    return f"""
$ErrorActionPreference = 'Stop'
{_ps_winget_upgrade_items()}
$wingetPath = {winget_path_value}
$sources = {sources_value} | ConvertFrom-Json
$windowsClasses = {windows_classes_value} | ConvertFrom-Json
$rebootPolicy = {reboot_policy_value}
$installed = 0
$failed = 0
$rebootRequired = $false
$offersBySource = @{{ winget = @(); windows_update = @() }}

if ($sources -contains 'winget') {{
  if (-not $wingetPath) {{
    throw 'winget is not available'
  }}
  & $wingetPath upgrade --all --silent --accept-package-agreements --accept-source-agreements --disable-interactivity
  $wingetExit = $LASTEXITCODE
  if ($wingetExit -eq 0) {{
    $installed += 1
  }} elseif ($wingetExit -in @(3010, 1641)) {{
    $installed += 1
    $rebootRequired = $true
  }} else {{
    $failed += 1
  }}
}}

if ($sources -contains 'windows_update') {{
  $session = New-Object -ComObject Microsoft.Update.Session
  $searcher = $session.CreateUpdateSearcher()
  $searchResult = $searcher.Search("IsInstalled=0 and Type='Software' and IsHidden=0")
  $toInstall = New-Object -ComObject Microsoft.Update.UpdateColl
  foreach ($update in @($searchResult.Updates)) {{
    $classification = 'quality'
    $categoryNames = @()
    foreach ($category in @($update.Categories)) {{
      if ($category -and $category.Name) {{
        $categoryNames += [string]$category.Name
      }}
    }}
    $joinedCategories = ($categoryNames -join ' ').ToLowerInvariant()
    $titleLower = ([string]$update.Title).ToLowerInvariant()
    if ($joinedCategories.Contains('security') -or $titleLower.Contains('security')) {{
      $classification = 'security'
    }}
    if ($windowsClasses -contains $classification) {{
      [void]$toInstall.Add($update)
    }}
  }}
  if ($toInstall.Count -gt 0) {{
    $installer = $session.CreateUpdateInstaller()
    $installer.Updates = $toInstall
    $result = $installer.Install()
    if ($result -and $result.ResultCode -in @(2,3)) {{
      $installed += [int]$toInstall.Count
    }} else {{
      $failed += [int]$toInstall.Count
    }}
    if ($result -and $result.RebootRequired) {{
      $rebootRequired = $true
    }}
  }}
}}

if ($sources -contains 'winget') {{
  if (-not $wingetPath) {{
    throw 'winget is not available'
  }}
  $offersBySource['winget'] = @(Get-BaselinerWingetUpgradeItems -WingetPath $wingetPath)
}}

if ($sources -contains 'windows_update') {{
  $session = New-Object -ComObject Microsoft.Update.Session
  $searcher = $session.CreateUpdateSearcher()
  $searchResult = $searcher.Search("IsInstalled=0 and Type='Software' and IsHidden=0")
  $items = @()
  foreach ($update in @($searchResult.Updates)) {{
    $classification = 'quality'
    $categoryNames = @()
    foreach ($category in @($update.Categories)) {{
      if ($category -and $category.Name) {{
        $categoryNames += [string]$category.Name
      }}
    }}
    $joinedCategories = ($categoryNames -join ' ').ToLowerInvariant()
    $titleLower = ([string]$update.Title).ToLowerInvariant()
    if ($joinedCategories.Contains('security') -or $titleLower.Contains('security')) {{
      $classification = 'security'
    }}
    if (-not ($windowsClasses -contains $classification)) {{
      continue
    }}
    $kbIds = @()
    foreach ($kb in @($update.KBArticleIDs)) {{
      if ($kb) {{
        $kbIds += "KB$kb"
      }}
    }}
    $updateId = [string]$update.Identity.UpdateID
    $items += @{{
      update_key = if ($updateId) {{ $updateId }} else {{ [string]$update.Title }}
      title = [string]$update.Title
      classification = $classification
      kb_ids = $kbIds
      current_version = $null
      available_version = $null
      reboot_required = [bool]$update.RebootRequired
      status = 'available'
      raw = @{{
        msrcSeverity = $update.MsrcSeverity
        categories = $categoryNames
      }}
    }}
  }}
  $offersBySource['windows_update'] = $items
}}

$remaining = @($offersBySource['winget']).Count + @($offersBySource['windows_update']).Count
$result = @{{
  counts = @{{
    available = $remaining
    installed = $installed
    failed = $failed
    remaining = $remaining
  }}
  reboot_required = $rebootRequired
  reboot_policy = $rebootPolicy
  offers_by_source = $offersBySource
}}
$result | ConvertTo-Json -Depth 10 -Compress
"""


def _collect_windows_update_status(*, winget_path: str | None) -> dict[str, Any]:
    res = run_ps(
        _update_scan_script(
            winget_path=winget_path,
            sources=["windows_update"],
            windows_classes=["security", "quality"],
        ),
        timeout_s=120,
    )
    payload = _parse_json_result(res.stdout)
    reboot_res = run_ps(
        "if (Test-Path 'HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\WindowsUpdate\\Auto Update\\RebootRequired') { Write-Output '{\"reboot_pending\":true}' } else { Write-Output '{\"reboot_pending\":false}' }",
        timeout_s=20,
    )
    reboot_payload = _parse_json_result(reboot_res.stdout)
    offers: list[dict[str, Any]] = []
    if isinstance(payload.get("offers_by_source"), dict):
        offers = payload["offers_by_source"].get("windows_update") or []
    return {
        "scan_exit_code": int(res.exit_code or 0),
        "available_count": len(offers) if isinstance(offers, list) else 0,
        "reboot_pending": bool(reboot_payload.get("reboot_pending")),
        "scan_result": payload,
    }


def _update_source_label(source: str) -> str:
    normalized = str(source or "").strip().lower()
    if normalized == "windows_update":
        return "Windows Update"
    if normalized == "winget":
        return "Winget"
    return normalized or "Update"


def _tail_text(text: str, *, max_chars: int = _UPDATE_ERROR_TAIL_CHARS) -> str:
    raw = str(text or "").strip()
    if not raw:
        return ""
    if len(raw) <= max_chars:
        return raw
    return f"...{raw[-max_chars:]}"


def _clean_update_terminal_output(text: str) -> str:
    raw = str(text or "")
    if not raw:
        return ""

    normalized = _ANSI_RE.sub("", raw)
    lines: list[str] = []
    for entry in normalized.splitlines():
        line = (entry or "").rstrip()
        if not line:
            lines.append("")
            continue
        if _SPINNER_LINE_RE.match(line):
            continue
        if _PROGRESS_HINT_RE.search(line) and (
            _BLOCK_CHARS_RE.search(line) or _GARBLED_BLOCK_RE.search(line)
        ):
            continue
        if (_BLOCK_CHARS_RE.search(line) or _GARBLED_BLOCK_RE.search(line)) and len(line) > 40:
            continue
        lines.append(line)

    collapsed: list[str] = []
    for line in lines:
        if line == "" and collapsed and collapsed[-1] == "":
            continue
        collapsed.append(line)
    return "\n".join(collapsed).strip()


def _sanitize_update_output_payload(value: Any) -> Any:
    if isinstance(value, list):
        return [_sanitize_update_output_payload(item) for item in value]
    if not isinstance(value, dict):
        return value

    cleanable_keys = {"stdout", "stderr", "stdout_tail", "stderr_tail", "error"}
    sanitized: dict[str, Any] = {}
    for key, item in value.items():
        if isinstance(item, str) and str(key).strip().lower() in cleanable_keys:
            sanitized[key] = _clean_update_terminal_output(item)
            continue
        sanitized[key] = _sanitize_update_output_payload(item)
    return sanitized


def _format_update_action_failure(*, op: str, source: str, res: Any) -> str:
    primary = _clean_update_terminal_output(str(res.stderr or res.stdout or "")).strip()
    stderr_tail = _tail_text(_clean_update_terminal_output(str(res.stderr or "")))
    stdout_tail = _tail_text(_clean_update_terminal_output(str(res.stdout or "")))

    message = f"{op} source={source} exit_code={int(res.exit_code or 0)}"
    if primary:
        message = f"{message}: {primary}"

    details: list[str] = []
    if stderr_tail and stderr_tail != primary:
        details.append(f"stderr_tail={stderr_tail}")
    if stdout_tail and stdout_tail != primary:
        details.append(f"stdout_tail={stdout_tail}")
    if details:
        message = f"{message} | {' | '.join(details)}"
    return message


def _execute_update_action(
    payload: dict[str, Any], *, install: bool, progress: ProgressFn | None = None
) -> dict[str, Any]:
    sources = [
        str(item).strip().lower() for item in (payload.get("sources") or []) if str(item).strip()
    ]
    if not sources:
        sources = ["winget", "windows_update"]
    windows_classes = [
        str(item).strip().lower()
        for item in (payload.get("windows_classifications") or [])
        if str(item).strip()
    ]
    if not windows_classes:
        windows_classes = ["security", "quality"]
    reboot_policy = str(payload.get("reboot_policy") or "defer").strip().lower()
    _report_progress(
        progress,
        phase="prepare",
        message="Resolving update sources and policy.",
        data={
            "install": install,
            "sources": sources,
            "windows_classifications": windows_classes,
            "reboot_policy": reboot_policy,
        },
    )
    winget_path = None
    if "winget" in sources:
        winget_diag = resolve_winget_with_diagnostics()
        winget_path = winget_diag.resolved_path
    if not install:
        offers_by_source: dict[str, list[dict[str, Any]]] = {"winget": [], "windows_update": []}
        stdout_parts: list[str] = []
        stderr_parts: list[str] = []
        engine: str | None = None

        if "winget" in sources:
            if not winget_path:
                raise RuntimeError("update_scan exit_code=1: winget is not available")
            _report_progress(
                progress,
                phase="execute",
                message="Scanning winget upgrades.",
                data={"source": "winget"},
            )
            winget_offers, winget_res = scan_available_upgrades(
                winget_path=winget_path, timeout_s=300
            )
            if winget_res.exit_code != 0:
                raise RuntimeError(
                    f"update_scan exit_code={winget_res.exit_code}: {winget_res.stderr.strip() or winget_res.stdout.strip()}"
                )
            offers_by_source["winget"] = winget_offers
            _report_progress(
                progress,
                phase="collect",
                message=f"Winget scan complete: {len(winget_offers)} offer(s) found.",
                data={"source": "winget", "available": len(winget_offers)},
            )
            if winget_res.stdout:
                stdout_parts.append(winget_res.stdout)
            if winget_res.stderr:
                stderr_parts.append(winget_res.stderr)

        if "windows_update" in sources:
            _report_progress(
                progress,
                phase="execute",
                message="Scanning Windows Update catalog.",
                data={"source": "windows_update", "classifications": windows_classes},
            )
            res = run_ps(
                _update_scan_script(
                    winget_path=None,
                    sources=["windows_update"],
                    windows_classes=windows_classes,
                ),
                timeout_s=300,
            )
            output = _parse_json_result(res.stdout)
            if res.exit_code != 0 and not output:
                stderr_text = _clean_update_terminal_output(str(res.stderr or "")).strip()
                stdout_text = _clean_update_terminal_output(str(res.stdout or "")).strip()
                raise RuntimeError(
                    f"update_scan exit_code={res.exit_code}: {stderr_text or stdout_text}"
                )
            engine = res.engine
            if isinstance(output.get("offers_by_source"), dict):
                offers_by_source["windows_update"] = (
                    output["offers_by_source"].get("windows_update") or []
                )
            _report_progress(
                progress,
                phase="collect",
                message=(
                    "Windows Update scan complete: "
                    f"{len(offers_by_source['windows_update'])} offer(s) found."
                ),
                data={
                    "source": "windows_update",
                    "available": len(offers_by_source["windows_update"]),
                },
            )
            cleaned_stdout = _clean_update_terminal_output(str(res.stdout or ""))
            cleaned_stderr = _clean_update_terminal_output(str(res.stderr or ""))
            if cleaned_stdout:
                stdout_parts.append(cleaned_stdout)
            if cleaned_stderr:
                stderr_parts.append(cleaned_stderr)

        available = len(offers_by_source["winget"]) + len(offers_by_source["windows_update"])
        _report_progress(
            progress,
            phase="collect",
            message=f"Update scan summarized: {available} available update(s).",
            data={
                "counts": {
                    "available": available,
                    "installed": 0,
                    "failed": 0,
                    "remaining": available,
                }
            },
        )
        scan_output: dict[str, Any] = {
            "counts": {
                "available": available,
                "installed": 0,
                "failed": 0,
                "remaining": available,
            },
            "offers_by_source": offers_by_source,
            "exit_code": 0,
            "stdout": _truncate_utf8("\n".join(part for part in stdout_parts if part)),
            "stderr": _truncate_utf8("\n".join(part for part in stderr_parts if part)),
        }
        if engine:
            scan_output["engine"] = engine
        return scan_output

    aggregate_counts = {"available": 0, "installed": 0, "failed": 0, "remaining": 0}
    aggregate_output: dict[str, Any] = {
        "counts": aggregate_counts,
        "reboot_required": False,
        "reboot_policy": reboot_policy,
        "offers_by_source": {"winget": [], "windows_update": []},
    }
    install_stdout_parts: list[str] = []
    install_stderr_parts: list[str] = []
    install_engine: str | None = None

    for source in sources:
        label = _update_source_label(source)
        _report_progress(
            progress,
            phase="execute",
            message=f"Installing updates from {label}.",
            data={"source": source, "windows_classifications": windows_classes},
        )
        res = run_ps(
            _update_install_script(
                winget_path=winget_path,
                sources=[source],
                windows_classes=windows_classes,
                reboot_policy=reboot_policy,
            ),
            timeout_s=1800,
        )
        source_output = _sanitize_update_output_payload(_parse_json_result(res.stdout))
        if res.exit_code != 0 and not source_output:
            raise RuntimeError(
                _format_update_action_failure(
                    op="update_install",
                    source=source,
                    res=res,
                )
            )
        if source_output.get("engine") is None and res.engine:
            source_output["engine"] = res.engine
        source_output.setdefault("exit_code", int(res.exit_code or 0))
        cleaned_stderr = _clean_update_terminal_output(str(res.stderr or ""))
        cleaned_stdout = _clean_update_terminal_output(str(res.stdout or ""))
        source_output.setdefault("stderr", _truncate_utf8(cleaned_stderr))
        source_output.setdefault("stdout", _truncate_utf8(cleaned_stdout))
        if cleaned_stdout:
            install_stdout_parts.append(f"[{source}]\n{cleaned_stdout}")
        if cleaned_stderr:
            install_stderr_parts.append(f"[{source}]\n{cleaned_stderr}")
        if install_engine is None and res.engine:
            install_engine = res.engine

        source_counts_raw = source_output.get("counts")
        source_counts: dict[str, Any] = (
            source_counts_raw if isinstance(source_counts_raw, dict) else {}
        )
        aggregate_counts["installed"] += int(source_counts.get("installed") or 0)
        aggregate_counts["failed"] += int(source_counts.get("failed") or 0)
        aggregate_output["reboot_required"] = bool(
            aggregate_output.get("reboot_required") or source_output.get("reboot_required")
        )

        source_offers_by_source_raw = source_output.get("offers_by_source")
        source_offers_by_source: dict[str, Any] = (
            source_offers_by_source_raw if isinstance(source_offers_by_source_raw, dict) else {}
        )
        source_offers = source_offers_by_source.get(source)
        aggregate_output["offers_by_source"][source] = (
            source_offers if isinstance(source_offers, list) else []
        )
        remaining = len(aggregate_output["offers_by_source"][source])
        _report_progress(
            progress,
            phase="collect",
            message=(
                f"{label} install phase complete: "
                f"{int(source_counts.get('installed') or 0)} installed, "
                f"{int(source_counts.get('failed') or 0)} failed, "
                f"{remaining} remaining."
            ),
            data={
                "source": source,
                "counts": {
                    "installed": int(source_counts.get("installed") or 0),
                    "failed": int(source_counts.get("failed") or 0),
                    "remaining": remaining,
                },
                "reboot_required": bool(source_output.get("reboot_required")),
            },
        )

    aggregate_counts["remaining"] = sum(
        len(items)
        for items in aggregate_output["offers_by_source"].values()
        if isinstance(items, list)
    )
    aggregate_counts["available"] = aggregate_counts["remaining"]
    if install_engine:
        aggregate_output["engine"] = install_engine
    aggregate_output["stdout"] = _truncate_utf8(
        "\n".join(part for part in install_stdout_parts if part)
    )
    aggregate_output["stderr"] = _truncate_utf8(
        "\n".join(part for part in install_stderr_parts if part)
    )
    aggregate_output["exit_code"] = 0 if int(aggregate_counts["failed"] or 0) == 0 else 1
    if install and reboot_policy == "defer":
        aggregate_output["reboot_deferred"] = bool(aggregate_output.get("reboot_required"))
    _report_progress(
        progress,
        phase="collect",
        message=(
            "Install results collected: "
            f"{int(aggregate_counts.get('installed') or 0)} installed, "
            f"{int(aggregate_counts.get('failed') or 0)} failed, "
            f"{int(aggregate_counts.get('remaining') or 0)} remaining."
        ),
        data={
            "counts": aggregate_counts,
            "reboot_required": bool(aggregate_output.get("reboot_required")),
            "reboot_deferred": bool(aggregate_output.get("reboot_deferred")),
        },
    )
    return aggregate_output


def _collect_preflight_summary(state: AgentState) -> dict[str, Any]:
    """
    Collect a comprehensive preflight snapshot for MSP onboarding.
    Includes diagnostics, winget status, installed software, and network info.
    """
    collected_at = utcnow_iso()
    diagnostics = _collect_diagnostics(state)

    # Winget status
    winget_diag = resolve_winget_with_diagnostics()
    needs_bootstrap, _ = needs_winget_bootstrap(winget_diag)
    actionable_message = winget_resolution_actionable_message(winget_diag) or None
    winget_info = {
        "available": winget_diag.resolved_path is not None,
        "needs_bootstrap": needs_bootstrap,
        "actionable_message": actionable_message,
        "resolution": winget_resolution_to_dict(winget_diag),
    }
    windows_update = _collect_windows_update_status(winget_path=winget_diag.resolved_path)

    # Installed software inventory
    installed_software = get_installed_software(max_items=200)

    # Network inventory
    network = get_network_info(max_items=50)

    return {
        "collected_at": collected_at,
        "diagnostics": diagnostics,
        "winget": winget_info,
        "windows_update": windows_update,
        "installed_software": installed_software,
        "network": network,
    }


def _fetch_script_library_body(
    client: ApiClient, script_id: str, correlation_id: str
) -> tuple[str, str | None]:
    resp = client.request_json(
        "GET",
        f"/api/v1/device/script-library/{script_id}/body",
        expected_statuses={200, 404},
        correlation_id=correlation_id,
    )
    if resp.status == 404:
        raise RuntimeError(f"script {script_id!r} not found")
    data = resp.data or {}
    body = data.get("body") if isinstance(data, dict) else None
    if not isinstance(body, str) or not body.strip():
        raise RuntimeError(f"script {script_id!r} body missing")
    sha256 = data.get("sha256") if isinstance(data, dict) else None
    sha256_str = str(sha256).strip().lower() if sha256 is not None else None
    return body, (sha256_str or None)


def _run_library_script(
    script_body: str, params: dict[str, Any], *, timeout_s: int
) -> dict[str, Any]:
    params_json = json.dumps(params or {}, sort_keys=True)
    with tempfile.TemporaryDirectory(prefix="baseliner-lib-script-") as tmp_dir:
        temp_root = Path(tmp_dir)
        script_path = temp_root / "script.ps1"
        wrapper_path = temp_root / "runner.ps1"

        script_path.write_text(script_body, encoding="utf-8", newline="\n")
        script_ref = script_path.as_posix().replace("'", "''")
        wrapper_script = (
            "$BaselinerParamsJson = @'\n"
            f"{params_json}\n"
            "'@\n"
            "$BaselinerParams = $null\n"
            "try { $BaselinerParams = $BaselinerParamsJson | ConvertFrom-Json -Depth 10 } catch { }\n"
            f"& '{script_ref}'\n"
        )
        wrapper_path.write_text(wrapper_script, encoding="utf-8", newline="\n")

        res = run_ps_file(str(wrapper_path), timeout_s=timeout_s)
    return {
        "exit_code": res.exit_code,
        "stdout": res.stdout,
        "stderr": res.stderr,
        "engine": res.engine,
    }


def _normalize_timeout_seconds(payload: dict[str, Any]) -> int:
    raw = payload.get("timeout_seconds")
    if raw is None:
        return _RUN_LIBRARY_SCRIPT_DEFAULT_TIMEOUT_SECONDS

    timeout: int
    if isinstance(raw, bool):
        raise RuntimeError("timeout_seconds must be an integer when provided")
    if isinstance(raw, int):
        timeout = raw
    elif isinstance(raw, str) and raw.strip():
        try:
            timeout = int(raw.strip())
        except Exception:
            raise RuntimeError("timeout_seconds must be an integer when provided") from None
    else:
        raise RuntimeError("timeout_seconds must be an integer when provided")

    if timeout <= 0:
        raise RuntimeError("timeout_seconds must be greater than 0")
    return min(timeout, _RUN_LIBRARY_SCRIPT_MAX_TIMEOUT_SECONDS)


def _command_completion_queue_dir(state_dir: str) -> Path:
    queue_dir = Path(state_dir) / "queue" / "command-completions"
    queue_dir.mkdir(parents=True, exist_ok=True)
    return queue_dir


def _append_agent_evidence(state_dir: str, *, event: str, data: dict[str, Any]) -> None:
    try:
        path = agent_log_path(state_dir)
        payload = {
            "ts": utcnow_iso(),
            "level": "warning" if event.endswith("failed") else "info",
            "event": event,
            **(data or {}),
        }
        with path.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(payload, sort_keys=True) + "\n")
    except Exception:
        pass


def _queue_command_completion(
    *,
    state_dir: str,
    command_id: str,
    correlation_id: str,
    body: dict[str, Any],
    reason: str,
) -> Path:
    queue_dir = _command_completion_queue_dir(state_dir)
    queued_at = utcnow_iso()
    payload = {
        "queued_at": queued_at,
        "command_id": command_id,
        "correlation_id": correlation_id,
        "reason": reason,
        "body": body,
    }
    path = queue_dir / f"{queued_at.replace(':', '-')}__{command_id}__{uuid.uuid4().hex}.json"
    path.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
    _append_agent_evidence(
        state_dir,
        event="command_complete_queued",
        data={"command_id": command_id, "queued_path": str(path), "reason": reason},
    )
    return path


def _emit_command_progress(
    *,
    client: ApiClient,
    command_id: str,
    correlation_id: str,
    phase: str,
    level: str,
    message: str,
    data: dict[str, Any] | None = None,
) -> None:
    payload = {
        "phase": phase,
        "level": level,
        "message": message,
        "data": data or {},
        "ts": datetime.fromisoformat(utcnow_iso().replace("Z", "+00:00")).isoformat(),
    }
    try:
        client.request_json(
            "POST",
            f"/api/v1/device/commands/{command_id}/progress",
            payload=payload,
            expected_statuses={200, 404, 409},
            correlation_id=correlation_id,
        )
    except Exception:
        # Progress reporting is best-effort and must never break command execution.
        pass


def _report_progress(
    progress: ProgressFn | None,
    *,
    phase: str,
    message: str,
    level: str = "info",
    data: dict[str, Any] | None = None,
) -> None:
    if progress is None:
        return
    try:
        progress(phase, level, message, data)
    except Exception:
        pass


def _submit_command_completion(
    *,
    client: ApiClient,
    state_dir: str,
    command_id: str,
    correlation_id: str,
    body: dict[str, Any],
) -> bool:
    try:
        resp = client.request_json(
            "POST",
            f"/api/v1/device/commands/{command_id}/complete",
            payload=body,
            expected_statuses={200, 404, 409},
            correlation_id=correlation_id,
        )
        _append_agent_evidence(
            state_dir,
            event="command_complete_posted",
            data={
                "command_id": command_id,
                "status_code": resp.status,
                "request_id": resp.request_id,
            },
        )
        return True
    except Exception as exc:
        _queue_command_completion(
            state_dir=state_dir,
            command_id=command_id,
            correlation_id=correlation_id,
            body=body,
            reason=str(exc),
        )
        _append_agent_evidence(
            state_dir,
            event="command_complete_failed",
            data={"command_id": command_id, "error": str(exc)},
        )
        try:
            from . import windows_eventlog

            windows_eventlog.emit_warning(
                1701,
                "Command completion submit failed; queued for retry",
                {"command_id": command_id, "error": str(exc)},
            )
        except Exception:
            pass
        return False


def flush_pending_command_completions(
    *,
    server: str,
    state_dir: str,
    client: ApiClient | None = None,
    max_items: int = _COMMAND_COMPLETION_RETRY_LIMIT,
) -> dict[str, int]:
    queue_dir = _command_completion_queue_dir(state_dir)
    files = sorted(
        [p for p in queue_dir.glob("*.json") if p.is_file()],
        key=lambda path: path.stat().st_mtime,
    )[: max(1, int(max_items))]
    if not files:
        return {"attempted": 0, "flushed": 0, "kept": 0}

    state = AgentState.load(state_dir)
    token = state.load_device_token(state_dir)
    corr = f"cmd-retry-{uuid.uuid4()}"
    client = client or ApiClient(server, device_token=token, correlation_id=corr)

    attempted = 0
    flushed = 0
    kept = 0
    for path in files:
        attempted += 1
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            command_id = str(payload.get("command_id") or "").strip()
            body = payload.get("body") if isinstance(payload.get("body"), dict) else {}
            correlation_id = str(payload.get("correlation_id") or corr)
            if not command_id or not body:
                path.unlink(missing_ok=True)
                continue

            resp = client.request_json(
                "POST",
                f"/api/v1/device/commands/{command_id}/complete",
                payload=body,
                expected_statuses={200, 404, 409},
                correlation_id=correlation_id,
            )
            _append_agent_evidence(
                state_dir,
                event="command_complete_replay_posted",
                data={
                    "command_id": command_id,
                    "status_code": resp.status,
                    "request_id": resp.request_id,
                },
            )
            path.unlink(missing_ok=True)
            flushed += 1
        except Exception as exc:
            _append_agent_evidence(
                state_dir,
                event="command_complete_replay_failed",
                data={"queued_path": str(path), "error": str(exc)},
            )
            kept += 1
    return {"attempted": attempted, "flushed": flushed, "kept": kept}


def process_device_commands_once(
    *,
    server: str,
    state_dir: str,
    client: ApiClient | None = None,
    trigger_run_fn: Callable[[str, str], None] | None = None,
    allow_run_library_script_commands: bool = False,
) -> bool:
    """Fetch at most one queued command, lease it, execute, and report completion.

    Returns True if a command was processed (success or failure), otherwise False.
    """
    state = AgentState.load(state_dir)
    token = state.load_device_token(state_dir)

    corr = f"cmd-{uuid.uuid4()}"
    client = client or ApiClient(server, device_token=token, correlation_id=corr)

    # 1) Fetch next command (204 if none)
    nxt = client.request_json(
        "GET",
        "/api/v1/device/commands/next",
        expected_statuses={200, 204},
        correlation_id=corr,
    )
    if nxt.status == 204 or not nxt.data:
        return False

    cmd = nxt.data
    cmd_id = cmd.get("id")
    if not cmd_id:
        return False

    # 2) Lease
    lease = client.request_json(
        "POST",
        f"/api/v1/device/commands/{cmd_id}/lease",
        payload={},
        expected_statuses={200, 404, 409},
        correlation_id=corr,
    )
    if lease.status != 200:
        return False

    def report_progress(
        phase: str, level: str, message: str, data: dict[str, Any] | None = None
    ) -> None:
        _emit_command_progress(
            client=client,
            command_id=cmd_id,
            correlation_id=corr,
            phase=phase,
            level=level,
            message=message,
            data=data,
        )

    started_at = utcnow_iso()
    status = "succeeded"
    output: str | None = None
    error: str | None = None

    # 3) Execute (MVP: trigger_run, one_off.collect_diagnostics)
    try:
        ctype = cmd.get("type")
        payload = cmd.get("payload") if isinstance(cmd.get("payload"), dict) else {}

        if ctype == "trigger_run":
            _emit_command_progress(
                client=client,
                command_id=cmd_id,
                correlation_id=corr,
                phase="execute",
                level="info",
                message="Queueing on-demand policy run.",
            )
            state.force_full_sweep_pending = True
            state.save(state_dir)
            if trigger_run_fn is None:
                from .agent import run_once

                run_once(server=server, state_dir=state_dir, force=True)
            else:
                trigger_run_fn(server, state_dir)
            output = json.dumps({"message": "trigger_run queued"}, sort_keys=True)
        elif ctype == "force_full_sweep":
            _emit_command_progress(
                client=client,
                command_id=cmd_id,
                correlation_id=corr,
                phase="execute",
                level="info",
                message="Queueing intensive full sweep.",
            )
            state.force_full_sweep_pending = True
            state.mark_drift("force_full_sweep_requested")
            state.save(state_dir)
            if trigger_run_fn is None:
                from .agent import run_once

                run_once(server=server, state_dir=state_dir, force=True)
            else:
                trigger_run_fn(server, state_dir)
            output = json.dumps({"message": "force_full_sweep queued"}, sort_keys=True)
        elif ctype == "one_off":
            op = payload.get("op") if isinstance(payload, dict) else None
            report_progress(
                "prepare",
                "info",
                "Preparing one-off command.",
                {"op": str(op or "")},
            )
            if op == "collect_diagnostics":
                report_progress(
                    "collect",
                    "info",
                    "Collecting diagnostics snapshot.",
                    {"op": "collect_diagnostics"},
                )
                diag = _collect_diagnostics(state)
                report_progress(
                    "collect", "info", "Diagnostics snapshot ready.", {"op": "collect_diagnostics"}
                )
                output = json.dumps(diag, sort_keys=True)
            elif op == "preflight_summary":
                report_progress(
                    "collect", "info", "Collecting preflight summary.", {"op": "preflight_summary"}
                )
                preflight = _collect_preflight_summary(state)
                report_progress(
                    "collect", "info", "Preflight summary ready.", {"op": "preflight_summary"}
                )
                output = _dump_json_under_limit(preflight)
            elif op == "update_scan":
                result = _execute_update_action(payload, install=False, progress=report_progress)
                output = _dump_json_under_limit(result)
            elif op == "update_install":
                result = _execute_update_action(payload, install=True, progress=report_progress)
                output = _dump_json_under_limit(result)
            else:
                raise RuntimeError(f"Unsupported one_off op: {op!r}")
        elif ctype == "run_library_script":
            report_progress("prepare", "info", "Preparing script execution.")
            if not allow_run_library_script_commands:
                raise RuntimeError(
                    "run_library_script is disabled by agent configuration "
                    "(allow_run_library_script_commands=false)"
                )
            script_id = payload.get("script_id") if isinstance(payload, dict) else None
            if not isinstance(script_id, str) or not script_id.strip():
                raise RuntimeError("script_id is required for run_library_script")
            script_sha256 = payload.get("script_sha256") if isinstance(payload, dict) else None
            if not isinstance(script_sha256, str) or not script_sha256.strip():
                raise RuntimeError("script_sha256 is required for run_library_script")
            expected_sha256 = script_sha256.strip().lower()
            if len(expected_sha256) != 64 or any(
                c not in "0123456789abcdef" for c in expected_sha256
            ):
                raise RuntimeError("script_sha256 must be a 64-character lowercase hex digest")

            script_version_id = (
                payload.get("script_version_id") if isinstance(payload, dict) else None
            )
            if not isinstance(script_version_id, str) or not script_version_id.strip():
                raise RuntimeError("script_version_id is required for run_library_script")

            params = payload.get("params") if isinstance(payload, dict) else {}
            params = params if isinstance(params, dict) else {}
            timeout_seconds = _normalize_timeout_seconds(payload)

            script_body, server_sha256 = _fetch_script_library_body(client, script_id.strip(), corr)
            body_sha256 = hashlib.sha256(script_body.encode("utf-8")).hexdigest().lower()
            if server_sha256 and server_sha256 != body_sha256:
                raise RuntimeError(
                    "fetched script body sha256 mismatch (server metadata vs content)"
                )
            if expected_sha256 != body_sha256:
                raise RuntimeError(
                    "fetched script body sha256 mismatch (command payload vs content)"
                )

            report_progress(
                "execute",
                "info",
                "Running PowerShell script.",
                {"script_id": script_id, "script_version_id": script_version_id},
            )
            res = _run_library_script(script_body, params, timeout_s=timeout_seconds)
            report_progress(
                "collect",
                "info",
                f"Script execution finished with exit code {int(res.get('exit_code') or 0)}.",
                {"exit_code": int(res.get("exit_code") or 0), "script_id": script_id},
            )

            status = "succeeded" if int(res.get("exit_code") or 0) == 0 else "failed"
            output = json.dumps(
                {
                    "script_id": script_id,
                    "script_version_id": script_version_id,
                    "script_sha256": expected_sha256,
                    "timeout_seconds": timeout_seconds,
                    "exit_code": res.get("exit_code"),
                    "stdout": res.get("stdout"),
                    "stderr": res.get("stderr"),
                    "engine": res.get("engine"),
                },
                sort_keys=True,
            )
            if status == "failed" and not error:
                error = f"run_library_script exit_code={res.get('exit_code')}"
        elif ctype == "agent_update":
            report_progress("prepare", "info", "Preparing agent update.")
            version = str(payload.get("version") or "").strip()
            download_url = str(payload.get("download_url") or "").strip()
            sha256_expected = str(payload.get("sha256") or "").strip().lower()
            installer_kind = str(payload.get("installer_kind") or "powershell_installer").strip()
            install_args_raw = payload.get("install_args")
            install_args = (
                [str(item) for item in install_args_raw]
                if isinstance(install_args_raw, list)
                else []
            )
            timeout_seconds = _normalize_agent_update_timeout_seconds(payload)

            if not version:
                raise RuntimeError("agent_update payload missing version")
            if len(sha256_expected) != 64 or any(
                c not in "0123456789abcdef" for c in sha256_expected
            ):
                raise RuntimeError(
                    "agent_update payload sha256 must be a 64-character lowercase hex digest"
                )
            parsed = urlparse(download_url)
            if parsed.scheme.lower() not in {"https", "http"} or not parsed.netloc:
                raise RuntimeError("agent_update download_url must be an absolute http(s) URL")
            if parsed.scheme.lower() == "http" and parsed.hostname not in {
                "127.0.0.1",
                "localhost",
            }:
                raise RuntimeError(
                    "agent_update download_url must use https (localhost http allowed for tests)"
                )

            state_path = Path(state_dir)
            update_dir = state_path / "updates"
            update_dir.mkdir(parents=True, exist_ok=True)
            ext = os.path.splitext(parsed.path or "")[1] or ".bin"
            target_path = update_dir / f"agent-update-{version}-{cmd_id}{ext}"

            report_progress(
                "execute",
                "info",
                "Downloading update artifact.",
                {"version": version, "download_url": download_url},
            )
            bytes_downloaded = _download_file(download_url, target_path, timeout_s=120)
            sha256_actual = _sha256_file(target_path)
            if sha256_actual != sha256_expected:
                raise RuntimeError("agent_update payload sha256 mismatch after download")

            report_progress(
                "execute",
                "info",
                "Launching update installer.",
                {"installer_kind": installer_kind, "bytes_downloaded": bytes_downloaded},
            )
            install = _run_agent_update_installer(
                installer_path=target_path,
                installer_kind=installer_kind,
                install_args=install_args,
                timeout_s=timeout_seconds,
            )
            report_progress(
                "collect",
                "info",
                f"Installer finished with exit code {int(install.get('exit_code') or 0)}.",
                {
                    "exit_code": int(install.get("exit_code") or 0),
                    "reboot_required": bool(install.get("reboot_required")),
                },
            )
            status = "succeeded" if bool(install.get("succeeded")) else "failed"
            output = _build_agent_update_output(
                version=version,
                download_url=download_url,
                installer_kind=installer_kind,
                install_args=install_args,
                bytes_downloaded=bytes_downloaded,
                sha256_actual=sha256_actual,
                install=install,
                cached_path=str(target_path),
            )
            if status == "failed" and not error:
                error = f"agent_update exit_code={install.get('exit_code')}"
        else:
            raise RuntimeError(f"Unsupported command type: {ctype!r}")
    except Exception as e:
        status = "failed"
        error = str(e)
        report_progress("execute", "error", "Command execution failed.", {"error": str(e)})

    if status == "succeeded" and ctype in {"run_library_script", "agent_update"}:
        state.mark_drift(f"{ctype}_succeeded")
        state.save(state_dir)

    finished_at = utcnow_iso()

    # 4) Complete (best-effort; don't throw)
    try:
        body: dict[str, Any] = {
            "status": status,
            "started_at": started_at,
            "finished_at": finished_at,
        }
        if output:
            body["output"] = _truncate_utf8(output)
        if error:
            body["error"] = _truncate_utf8(error)
        report_progress("upload", "info", "Submitting command completion.", {"status": status})
        _submit_command_completion(
            client=client,
            state_dir=state_dir,
            command_id=cmd_id,
            correlation_id=corr,
            body=body,
        )
    except Exception:
        pass

    return True
