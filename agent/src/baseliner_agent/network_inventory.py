from __future__ import annotations

import json
from typing import Any

from .powershell import run_ps

# PS 5.1-compatible script to collect network info
_NETWORK_INFO_SCRIPT = r"""
$ErrorActionPreference = 'Continue'

$result = @{
    adapters = @()
    ip_addresses = @()
    dns_servers = @()
    errors = @()
}

$maxItems = [int]$env:MAX_ITEMS
if (-not $maxItems -or $maxItems -le 0) { $maxItems = 50 }

# Try Get-NetAdapter (available on Win8+/Server 2012+)
$allAdapters = @()
try {
    $allAdapters = @(Get-NetAdapter -ErrorAction Stop | Select-Object Name, InterfaceDescription, Status, MacAddress, LinkSpeed)
} catch {
    $result.errors += "Get-NetAdapter failed: $($_.Exception.Message)"
}

# Try Get-NetIPAddress
try {
    $ips = Get-NetIPAddress -ErrorAction Stop | Select-Object -First ($maxItems * 3) InterfaceAlias, AddressFamily, IPAddress, PrefixLength
    $result.ip_addresses = @($ips | Where-Object {
        $_.IPAddress -and
        $_.IPAddress -notlike '169.254.*' -and
        $_.IPAddress -ne '::1' -and
        $_.IPAddress -notlike 'fe80::*'
    } | ForEach-Object {
        @{
            interface_alias = $_.InterfaceAlias
            address_family = $_.AddressFamily
            ip_address = $_.IPAddress
            prefix_length = $_.PrefixLength
        }
    } | Select-Object -First $maxItems)
} catch {
    $result.errors += "Get-NetIPAddress failed: $($_.Exception.Message)"
}

# Prefer adapters that are active, have an IP, or are wireless-like names.
$ipAliases = @($result.ip_addresses | ForEach-Object { $_.interface_alias } | Where-Object { $_ } | Select-Object -Unique)
$preferredAdapters = @($allAdapters | Where-Object {
    $_.Status -eq 'Up' -or
    $ipAliases -contains $_.Name -or
    $_.Name -match '(?i)wi-?fi|wireless|wlan' -or
    $_.InterfaceDescription -match '(?i)wi-?fi|wireless|wlan'
})
if ($preferredAdapters.Count -eq 0) {
    $preferredAdapters = $allAdapters
}
$result.adapters = @($preferredAdapters | Select-Object -First $maxItems | ForEach-Object {
        @{
            name = $_.Name
            interface_description = $_.InterfaceDescription
            status = $_.Status
            mac_address = $_.MacAddress
            link_speed = $_.LinkSpeed
        }
    })

$result.total_adapters = $allAdapters.Count
$result.filtered_inactive_count = [Math]::Max(0, $allAdapters.Count - $result.adapters.Count)

# Try Get-DnsClientServerAddress
try {
    $dns = Get-DnsClientServerAddress -ErrorAction Stop | Where-Object { $_.ServerAddresses } | Select-Object -First $maxItems InterfaceAlias, AddressFamily, ServerAddresses
    $result.dns_servers = @($dns | ForEach-Object {
        @{
            interface_alias = $_.InterfaceAlias
            address_family = $_.AddressFamily
            server_addresses = @($_.ServerAddresses)
        }
    })
} catch {
    $result.errors += "Get-DnsClientServerAddress failed: $($_.Exception.Message)"
}

# Fallback: if all cmdlets failed, run ipconfig /all
if ($result.adapters.Count -eq 0 -and $result.ip_addresses.Count -eq 0) {
    try {
        $ipconfig = & ipconfig /all 2>&1 | Out-String
        $result.raw_ipconfig = $ipconfig.Substring(0, [Math]::Min(4096, $ipconfig.Length))
    } catch {
        $result.errors += "ipconfig fallback failed: $($_.Exception.Message)"
    }
}

$result | ConvertTo-Json -Depth 6 -Compress
"""


def get_network_info(*, max_items: int = 50) -> dict[str, Any]:
    """
    Collect network info: adapters, IP addresses, DNS servers.
    PS 5.1 compatible. Provides fallback to ipconfig /all if cmdlets unavailable.
    Returns dict with adapters, ip_addresses, dns_servers, and optional errors.
    """
    import os
    import platform

    if platform.system() != "Windows":
        return {
            "adapters": [],
            "ip_addresses": [],
            "dns_servers": [],
            "errors": ["not_windows"],
        }

    try:
        # Set max_items via env for the script
        old_val = os.environ.get("MAX_ITEMS")
        os.environ["MAX_ITEMS"] = str(max_items)
        try:
            res = run_ps(_NETWORK_INFO_SCRIPT, timeout_s=30)
        finally:
            if old_val is None:
                os.environ.pop("MAX_ITEMS", None)
            else:
                os.environ["MAX_ITEMS"] = old_val

        if res.exit_code != 0:
            return {
                "adapters": [],
                "ip_addresses": [],
                "dns_servers": [],
                "errors": [f"powershell_exit_{res.exit_code}"],
            }

        # Parse JSON output
        output = (res.stdout or "").strip()
        if not output:
            return {
                "adapters": [],
                "ip_addresses": [],
                "dns_servers": [],
                "errors": ["no_output"],
            }

        data = json.loads(output)
        return data

    except json.JSONDecodeError as e:
        return {
            "adapters": [],
            "ip_addresses": [],
            "dns_servers": [],
            "errors": [f"json_parse_error: {e}"],
        }
    except Exception as e:
        return {
            "adapters": [],
            "ip_addresses": [],
            "dns_servers": [],
            "errors": [str(e)],
        }
