#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
from dataclasses import dataclass
from typing import Any

import requests


@dataclass(frozen=True)
class ResourceTemplate:
    resource_id: str
    package_id: str
    name: str


BASE_RESOURCES: list[ResourceTemplate] = [
    ResourceTemplate(
        resource_id="microsoft.teams",
        package_id="Microsoft.Teams",
        name="Microsoft Teams",
    ),
    ResourceTemplate(
        resource_id="notepad++.notepad++",
        package_id="Notepad++.Notepad++",
        name="Notepad++",
    ),
    ResourceTemplate(
        resource_id="mozilla.firefox",
        package_id="Mozilla.Firefox",
        name="Mozilla Firefox",
    ),
]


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
        "description": (
            "Starter baseline mapped to CIS Controls v8. "
            "Review package resources and adjust to your fleet before assignment."
        ),
        "schema_version": "1",
        "resources": {
            "microsoft.teams": _controls(
                (
                    "CIS-Controls-v8",
                    "1.1",
                    "Establish and Maintain Detailed Enterprise Asset Inventory",
                    "medium",
                ),
                (
                    "CIS-Controls-v8",
                    "2.7",
                    "Allowlist Authorized Software",
                    "high",
                ),
            ),
            "notepad++.notepad++": _controls(
                (
                    "CIS-Controls-v8",
                    "4.1",
                    "Establish and Maintain a Secure Configuration Process",
                    "high",
                ),
                (
                    "CIS-Controls-v8",
                    "7.2",
                    "Establish and Maintain a Remediation Process",
                    "high",
                ),
            ),
            "mozilla.firefox": _controls(
                (
                    "CIS-Controls-v8",
                    "12.1",
                    "Ensure Network Infrastructure is Up-to-Date",
                    "medium",
                ),
                (
                    "CIS-Controls-v8",
                    "16.11",
                    "Perform Application Software Security Testing",
                    "medium",
                ),
            ),
        },
    },
    {
        "name": "Baseline Pack - NIST 800-53 (Starter)",
        "description": (
            "Starter baseline mapped to NIST 800-53 controls for software posture and patching."
        ),
        "schema_version": "1",
        "resources": {
            "microsoft.teams": _controls(
                ("NIST-800-53", "CM-6", "Configuration Settings", "medium"),
                ("NIST-800-53", "SI-2", "Flaw Remediation", "high"),
            ),
            "notepad++.notepad++": _controls(
                ("NIST-800-53", "CM-7", "Least Functionality", "medium"),
                ("NIST-800-53", "RA-5", "Vulnerability Monitoring and Scanning", "high"),
            ),
            "mozilla.firefox": _controls(
                ("NIST-800-53", "SI-7", "Software, Firmware, and Information Integrity", "high"),
                ("NIST-800-53", "SA-22", "Unsupported System Components", "high"),
            ),
        },
    },
    {
        "name": "Baseline Pack - ISO 27001 (Starter)",
        "description": ("Starter baseline mapped to ISO/IEC 27001:2022 Annex A controls."),
        "schema_version": "1",
        "resources": {
            "microsoft.teams": _controls(
                ("ISO-27001", "A.5.15", "Access control", "high"),
                ("ISO-27001", "A.8.16", "Monitoring activities", "medium"),
            ),
            "notepad++.notepad++": _controls(
                ("ISO-27001", "A.8.8", "Management of technical vulnerabilities", "high"),
                ("ISO-27001", "A.8.9", "Configuration management", "high"),
            ),
            "mozilla.firefox": _controls(
                ("ISO-27001", "A.8.19", "Installation of software on operational systems", "high"),
                ("ISO-27001", "A.8.32", "Change management", "medium"),
            ),
        },
    },
    {
        "name": "Baseline Pack - PCI DSS 4.0 (Starter)",
        "description": (
            "Starter baseline mapped to PCI DSS v4.0 software and logging related requirements."
        ),
        "schema_version": "1",
        "resources": {
            "microsoft.teams": _controls(
                (
                    "PCI-DSS-4.0",
                    "2.2",
                    "System components are configured and managed securely",
                    "high",
                ),
                (
                    "PCI-DSS-4.0",
                    "10.2",
                    "Audit logs are implemented",
                    "medium",
                ),
            ),
            "notepad++.notepad++": _controls(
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
            "mozilla.firefox": _controls(
                (
                    "PCI-DSS-4.0",
                    "7.2",
                    "Access to system components and cardholder data is defined and assigned",
                    "high",
                ),
                (
                    "PCI-DSS-4.0",
                    "11.3.1",
                    "Internal vulnerability scans are performed",
                    "medium",
                ),
            ),
        },
    },
    {
        "name": "Baseline Pack - SOC 2 TSC (Starter)",
        "description": (
            "Starter baseline mapped to SOC 2 Trust Services Criteria "
            "(Security / Availability focused checkpoints)."
        ),
        "schema_version": "1",
        "resources": {
            "microsoft.teams": _controls(
                (
                    "SOC2-TSC",
                    "CC6.1",
                    "Logical and physical access controls are implemented",
                    "high",
                ),
                ("SOC2-TSC", "CC6.7", "Data transmission and disposal are protected", "medium"),
            ),
            "notepad++.notepad++": _controls(
                ("SOC2-TSC", "CC7.1", "System operations are monitored", "medium"),
                ("SOC2-TSC", "CC7.2", "System components are monitored for anomalies", "high"),
            ),
            "mozilla.firefox": _controls(
                (
                    "SOC2-TSC",
                    "CC8.1",
                    "Change management process is authorized and tested",
                    "medium",
                ),
                ("SOC2-TSC", "A1.2", "Availability commitments are monitored", "medium"),
            ),
        },
    },
]


def _build_document(pack: dict[str, Any]) -> dict[str, Any]:
    controls_by_resource = pack["resources"]
    resources: list[dict[str, Any]] = []
    frameworks = sorted(
        {
            str(control.get("framework")).strip()
            for controls in controls_by_resource.values()
            for control in controls
            if isinstance(control, dict) and str(control.get("framework") or "").strip()
        }
    )
    for template in BASE_RESOURCES:
        controls = controls_by_resource.get(template.resource_id, [])
        resources.append(
            {
                "type": "winget.package",
                "id": template.resource_id,
                "name": template.name,
                "package_id": template.package_id,
                "ensure": "present",
                "allow_upgrade": True,
                "controls": controls,
            }
        )
    return {
        "schema_version": "1",
        "baseline_pack": {"frameworks": frameworks},
        "resources": resources,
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
