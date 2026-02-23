#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
from typing import Any

import requests


def _controls(*items: tuple[str, str, str, str]) -> list[dict[str, str]]:
    return [
        {
            "framework": framework,
            "control_id": control_id,
            "title": title,
            "severity": severity,
        }
        for framework, control_id, title, severity in items
    ]


PACKS: list[dict[str, Any]] = [
    {
        "name": "Baseline Pack - CIS Controls v8 (Starter)",
        "description": "Starter baseline mapped to CIS Controls v8 using concrete Windows hardening checks.",
        "schema_version": "1",
        "resources": [
            {
                "type": "windows.firewall.profile",
                "id": "cis-firewall-domain",
                "profile": "domain",
                "enabled": True,
                "default_inbound_action": "block",
                "default_outbound_action": "allow",
                "controls": _controls(
                    (
                        "CIS-Controls-v8",
                        "4.4",
                        "Implement and Manage a Firewall on Servers",
                        "high",
                    ),
                    (
                        "CIS-Controls-v8",
                        "12.3",
                        "Securely Manage Network Infrastructure",
                        "high",
                    ),
                ),
            },
            {
                "type": "windows.defender.preference",
                "id": "cis-defender-realtime",
                "setting_name": "DisableRealtimeMonitoring",
                "value": False,
                "ensure": "present",
                "controls": _controls(
                    (
                        "CIS-Controls-v8",
                        "10.1",
                        "Deploy and Maintain Anti-Malware Software",
                        "high",
                    ),
                    ("CIS-Controls-v8", "13.7", "Deploy Host-Based Detection", "medium"),
                ),
            },
            {
                "type": "winget.package",
                "id": "mozilla.firefox",
                "name": "Mozilla Firefox",
                "package_id": "Mozilla.Firefox",
                "ensure": "present",
                "allow_upgrade": True,
                "controls": _controls(
                    ("CIS-Controls-v8", "2.7", "Allowlist Authorized Software", "high"),
                    (
                        "CIS-Controls-v8",
                        "7.3",
                        "Perform Automated Operating System Patch Management",
                        "high",
                    ),
                ),
            },
        ],
    },
    {
        "name": "Baseline Pack - NIST 800-53 (Starter)",
        "description": "Starter baseline mapped to NIST 800-53 configuration and remediation controls.",
        "schema_version": "1",
        "resources": [
            {
                "type": "windows.service",
                "id": "nist-service-wuauserv",
                "service_name": "wuauserv",
                "startup_type": "auto",
                "state": "running",
                "ensure": "present",
                "controls": _controls(
                    ("NIST-800-53", "SI-2", "Flaw Remediation", "high"),
                    ("NIST-800-53", "CM-6", "Configuration Settings", "medium"),
                ),
            },
            {
                "type": "windows.audit_policy",
                "id": "nist-audit-logon",
                "subcategory": "Logon",
                "setting": "success_and_failure",
                "ensure": "present",
                "controls": _controls(
                    ("NIST-800-53", "AU-2", "Event Logging", "high"),
                    ("NIST-800-53", "AU-12", "Audit Record Generation", "high"),
                ),
            },
            {
                "type": "winget.package",
                "id": "notepad++.notepad++",
                "name": "Notepad++",
                "package_id": "Notepad++.Notepad++",
                "ensure": "present",
                "allow_upgrade": True,
                "controls": _controls(
                    ("NIST-800-53", "RA-5", "Vulnerability Monitoring and Scanning", "high"),
                    ("NIST-800-53", "SI-7", "Software Integrity", "high"),
                ),
            },
        ],
    },
    {
        "name": "Baseline Pack - ISO 27001 (Starter)",
        "description": "Starter baseline mapped to ISO/IEC 27001:2022 Annex A controls.",
        "schema_version": "1",
        "resources": [
            {
                "type": "windows.defender.preference",
                "id": "iso-defender-realtime",
                "setting_name": "DisableRealtimeMonitoring",
                "value": False,
                "ensure": "present",
                "controls": _controls(
                    ("ISO-27001", "A.8.7", "Protection against malware", "high"),
                    ("ISO-27001", "A.8.16", "Monitoring activities", "medium"),
                ),
            },
            {
                "type": "windows.firewall.profile",
                "id": "iso-firewall-private",
                "profile": "private",
                "enabled": True,
                "default_inbound_action": "block",
                "default_outbound_action": "allow",
                "controls": _controls(
                    ("ISO-27001", "A.8.20", "Network security", "high"),
                    ("ISO-27001", "A.8.9", "Configuration management", "high"),
                ),
            },
            {
                "type": "winget.package",
                "id": "microsoft.teams",
                "name": "Microsoft Teams",
                "package_id": "Microsoft.Teams",
                "ensure": "present",
                "allow_upgrade": True,
                "controls": _controls(
                    ("ISO-27001", "A.8.8", "Management of technical vulnerabilities", "high"),
                    ("ISO-27001", "A.8.19", "Software installation controls", "medium"),
                ),
            },
        ],
    },
    {
        "name": "Baseline Pack - PCI DSS 4.0 (Starter)",
        "description": "Starter baseline mapped to PCI DSS v4.0 hardening and audit logging controls.",
        "schema_version": "1",
        "resources": [
            {
                "type": "windows.audit_policy",
                "id": "pci-audit-logon",
                "subcategory": "Logon",
                "setting": "success_and_failure",
                "ensure": "present",
                "controls": _controls(
                    ("PCI-DSS-4.0", "10.2", "Audit logs are implemented", "high"),
                    ("PCI-DSS-4.0", "10.3", "Audit logs capture sufficient detail", "high"),
                ),
            },
            {
                "type": "windows.service",
                "id": "pci-service-wuauserv",
                "service_name": "wuauserv",
                "startup_type": "auto",
                "state": "running",
                "ensure": "present",
                "controls": _controls(
                    (
                        "PCI-DSS-4.0",
                        "6.3.3",
                        "Security vulnerabilities are identified and addressed",
                        "high",
                    ),
                    (
                        "PCI-DSS-4.0",
                        "6.4.2",
                        "Critical patches are installed in a timely manner",
                        "high",
                    ),
                ),
            },
            {
                "type": "windows.firewall.profile",
                "id": "pci-firewall-domain",
                "profile": "domain",
                "enabled": True,
                "default_inbound_action": "block",
                "default_outbound_action": "allow",
                "controls": _controls(
                    ("PCI-DSS-4.0", "1.2", "Inbound and outbound traffic is restricted", "high"),
                    ("PCI-DSS-4.0", "2.2", "System components are configured securely", "high"),
                ),
            },
        ],
    },
    {
        "name": "Baseline Pack - SOC 2 TSC (Starter)",
        "description": "Starter baseline mapped to SOC 2 Trust Services Criteria with operational evidence.",
        "schema_version": "1",
        "resources": [
            {
                "type": "windows.service",
                "id": "soc2-service-wuauserv",
                "service_name": "wuauserv",
                "startup_type": "auto",
                "state": "running",
                "ensure": "present",
                "controls": _controls(
                    ("SOC2-TSC", "A1.2", "Availability commitments are monitored", "high"),
                    ("SOC2-TSC", "CC7.2", "System components are monitored for anomalies", "high"),
                ),
            },
            {
                "type": "windows.defender.preference",
                "id": "soc2-defender-realtime",
                "setting_name": "DisableRealtimeMonitoring",
                "value": False,
                "ensure": "present",
                "controls": _controls(
                    ("SOC2-TSC", "CC6.1", "Logical access controls are implemented", "high"),
                    ("SOC2-TSC", "CC7.1", "System operations are monitored", "medium"),
                ),
            },
            {
                "type": "windows.audit_policy",
                "id": "soc2-audit-logon",
                "subcategory": "Logon",
                "setting": "success_and_failure",
                "ensure": "present",
                "controls": _controls(
                    ("SOC2-TSC", "CC5.2", "Control monitoring and reassessment", "medium"),
                    ("SOC2-TSC", "CC7.3", "Events are evaluated and acted on", "high"),
                ),
            },
        ],
    },
]


def _build_document(pack: dict[str, Any]) -> dict[str, Any]:
    raw_resources = list(pack["resources"])
    frameworks = sorted(
        {
            str(control.get("framework")).strip()
            for resource in raw_resources
            for control in resource.get("controls", [])
            if isinstance(control, dict) and str(control.get("framework") or "").strip()
        }
    )
    return {
        "schema_version": "1",
        "baseline_pack": {"frameworks": frameworks},
        "resources": raw_resources,
    }


def upsert_pack(
    *,
    api_base: str,
    admin_key: str,
    tenant_id: str,
    pack: dict[str, Any],
    dry_run: bool,
) -> dict[str, Any]:
    payload = {
        "name": pack["name"],
        "description": pack["description"],
        "schema_version": pack.get("schema_version", "1"),
        "is_active": True,
        "document": _build_document(pack),
    }
    if dry_run:
        return {"name": pack["name"], "status": "dry-run", "payload": payload}

    url = f"{api_base.rstrip('/')}/api/v1/admin/policies"
    headers = {
        "X-Admin-Key": admin_key,
        "X-Tenant-ID": tenant_id,
        "Content-Type": "application/json",
    }
    resp = requests.post(url, headers=headers, json=payload, timeout=30)
    if resp.status_code >= 400:
        raise RuntimeError(
            f"upsert failed for {pack['name']} ({resp.status_code}): {resp.text[:500]}"
        )
    body = resp.json()
    return {
        "name": pack["name"],
        "status": "upserted",
        "policy_id": body.get("policy_id"),
        "is_active": body.get("is_active"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate starter Baseliner Compliance Baseline Packs as policies."
    )
    parser.add_argument(
        "--api-base", default=os.getenv("BASELINER_API_BASE", "https://baseliner.online")
    )
    parser.add_argument("--tenant-id", default=os.getenv("BASELINER_TENANT_ID", ""))
    parser.add_argument("--admin-key", default=os.getenv("BASELINER_ADMIN_KEY", ""))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if not args.tenant_id:
        raise SystemExit("--tenant-id is required")
    if not args.admin_key:
        raise SystemExit("--admin-key is required")

    results: list[dict[str, Any]] = []
    for pack in PACKS:
        results.append(
            upsert_pack(
                api_base=args.api_base,
                admin_key=args.admin_key,
                tenant_id=args.tenant_id,
                pack=pack,
                dry_run=args.dry_run,
            )
        )

    print(json.dumps({"count": len(results), "results": results}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
