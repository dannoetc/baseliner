from __future__ import annotations

import json
from typing import Any

from .powershell import run_ps

# PS 5.1-compatible script to collect installed software from registry
_REGISTRY_SOFTWARE_SCRIPT = r"""
$ErrorActionPreference = 'Continue'

$paths = @(
    'HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*',
    'HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*',
    'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*',
    'HKCU:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*'
)

$items = @()
foreach ($path in $paths) {
    try {
        $entries = Get-ItemProperty -Path $path -ErrorAction SilentlyContinue | Where-Object {
            $_.DisplayName -and $_.DisplayName.Trim()
        } | Select-Object @{N='name';E={$_.DisplayName}},
                          @{N='version';E={$_.DisplayVersion}},
                          @{N='publisher';E={$_.Publisher}},
                          @{N='install_date';E={$_.InstallDate}},
                          @{N='uninstall_string';E={$_.UninstallString}}
        if ($entries) {
            $items += @($entries)
        }
    } catch {
        # Ignore registry access errors
    }
}

$sorted = $items | Sort-Object name, version
$total = $sorted.Count
$maxItems = [int]$env:MAX_ITEMS
if (-not $maxItems -or $maxItems -le 0) { $maxItems = 200 }

$returned = [Math]::Min($total, $maxItems)
$truncated = $total -gt $maxItems
$limited = $sorted | Select-Object -First $maxItems

$result = @{
    method = 'registry'
    total_found = $total
    returned = $returned
    truncated = $truncated
    items = @($limited)
}

$result | ConvertTo-Json -Depth 6 -Compress
"""


def get_installed_software(*, max_items: int = 200) -> dict[str, Any]:
    """
    Collect installed software from Windows registry uninstall keys.
    Returns a dict with method, total_found, returned, truncated, and items.
    PS 5.1 compatible; fast (avoids Win32_Product).
    """
    import os
    import platform

    if platform.system() != "Windows":
        return {
            "method": "registry",
            "error": "not_windows",
            "total_found": 0,
            "returned": 0,
            "truncated": False,
            "items": [],
        }

    try:
        # Set max_items via env for the script
        old_val = os.environ.get("MAX_ITEMS")
        os.environ["MAX_ITEMS"] = str(max_items)
        try:
            res = run_ps(_REGISTRY_SOFTWARE_SCRIPT, timeout_s=30)
        finally:
            if old_val is None:
                os.environ.pop("MAX_ITEMS", None)
            else:
                os.environ["MAX_ITEMS"] = old_val

        if res.exit_code != 0:
            return {
                "method": "registry",
                "error": f"powershell_exit_{res.exit_code}",
                "total_found": 0,
                "returned": 0,
                "truncated": False,
                "items": [],
            }

        # Parse JSON output
        output = (res.stdout or "").strip()
        if not output:
            return {
                "method": "registry",
                "error": "no_output",
                "total_found": 0,
                "returned": 0,
                "truncated": False,
                "items": [],
            }

        data = json.loads(output)
        return data

    except json.JSONDecodeError as e:
        return {
            "method": "registry",
            "error": f"json_parse_error: {e}",
            "total_found": 0,
            "returned": 0,
            "truncated": False,
            "items": [],
        }
    except Exception as e:
        return {
            "method": "registry",
            "error": str(e),
            "total_found": 0,
            "returned": 0,
            "truncated": False,
            "items": [],
        }
