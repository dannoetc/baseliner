from __future__ import annotations

from collections import defaultdict
from typing import Any

from baseliner_server.services.defender_software_mappings import match_defender_software

_SEVERITY_ORDER = {
    "critical": 4,
    "high": 3,
    "medium": 2,
    "low": 1,
    "info": 0,
    "informational": 0,
}


def normalize_defender_severity(value: Any) -> str:
    normalized = str(value or "").strip().lower()
    if normalized in _SEVERITY_ORDER:
        if normalized == "informational":
            return "info"
        return normalized
    if normalized in {"sev1", "p1"}:
        return "critical"
    if normalized in {"sev2", "p2"}:
        return "high"
    if normalized in {"sev3", "p3"}:
        return "medium"
    if normalized in {"sev4", "p4"}:
        return "low"
    return "medium"


def _canonical_text(value: Any) -> str:
    return " ".join(str(value or "").strip().split())


def _insight_status_on_upsert(current_status: str | None) -> str:
    normalized = str(current_status or "").strip().lower()
    if normalized in {"accepted", "remediating"}:
        return normalized
    return "open"


def normalize_defender_assets(
    *,
    inventory: dict[str, list[dict[str, Any]]],
    machine_matches: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for item in inventory.get("defender_machines", []):
        if not isinstance(item, dict):
            continue
        machine_id = str(item.get("id") or item.get("machineId") or "").strip()
        if not machine_id:
            continue
        machine_name = str(
            item.get("computerDnsName")
            or item.get("computerName")
            or item.get("deviceName")
            or machine_id
        ).strip()
        status = str(item.get("healthStatus") or item.get("riskScore") or "active").strip().lower()
        match = machine_matches.get(machine_id, {})
        rows.append(
            {
                "asset_type": "defender_machine",
                "external_id": machine_id,
                "display_name": machine_name or machine_id,
                "status": status or "active",
                "raw": {
                    **item,
                    "matched_device_id": match.get("device_id"),
                    "matched_hostname": match.get("hostname"),
                },
            }
        )
    return rows


def normalize_defender_findings(
    *,
    inventory: dict[str, list[dict[str, Any]]],
    machine_matches: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    for item in inventory.get("defender_machine_vulnerabilities", []):
        if not isinstance(item, dict):
            continue
        machine_id = str(item.get("machineId") or item.get("id") or "").strip()
        if not machine_id:
            continue
        vendor = _canonical_text(item.get("productVendor"))
        product_name = _canonical_text(item.get("productName"))
        if not product_name:
            continue
        product_version = _canonical_text(item.get("productVersion"))
        recommended_version = _canonical_text(
            item.get("recommendedVersion") or item.get("fixingKbId")
        )
        cve_id = _canonical_text(item.get("cveId") or item.get("cve"))
        severity = normalize_defender_severity(
            item.get("severity") or item.get("vulnerabilitySeverityLevel")
        )
        mapping = match_defender_software(vendor=vendor, product_name=product_name)
        machine_name = _canonical_text(
            item.get("computerDnsName")
            or item.get("deviceName")
            or item.get("machineName")
            or machine_id
        )
        match = machine_matches.get(machine_id, {})
        title = f"{product_name} requires update"
        if cve_id:
            title = f"{product_name} vulnerable ({cve_id})"
        finding_key = ":".join(
            part
            for part in (
                "defender",
                machine_id,
                vendor.lower() or "unknown-vendor",
                product_name.lower(),
                product_version.lower() or "unknown-version",
                recommended_version.lower() or "unknown-target",
                cve_id.lower() or "software-update",
            )
        )
        findings.append(
            {
                "finding_key": finding_key[:255],
                "control_id": cve_id or "DEFENDER-SOFTWARE-UPDATE",
                "title": title,
                "severity": severity,
                "status": "open",
                "asset_external_id": machine_id,
                "evidence": {
                    "source": "defender",
                    "machine_id": machine_id,
                    "machine_name": machine_name or machine_id,
                    "matched_device_id": match.get("device_id"),
                    "matched_hostname": match.get("hostname"),
                    "product_vendor": vendor or None,
                    "product_name": product_name,
                    "product_version": product_version or None,
                    "recommended_version": recommended_version or None,
                    "cve_id": cve_id or None,
                    "severity": severity,
                    "exploitability": item.get("exploitabilityLevel"),
                    "fixing_kb_id": item.get("fixingKbId"),
                    "recommended_package_id": (
                        mapping.winget_package_id if mapping is not None else None
                    ),
                    "recommended_software_key": (
                        mapping.canonical_key if mapping is not None else None
                    ),
                    "defender_raw_ref": {
                        "id": item.get("id"),
                        "machineId": item.get("machineId"),
                        "cveId": item.get("cveId"),
                    },
                },
            }
        )
    return findings


def build_defender_insights(*, findings: list[Any]) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str, str], list[Any]] = defaultdict(list)
    for row in findings:
        evidence = dict(getattr(row, "evidence", {}) or {})
        product_name = _canonical_text(evidence.get("product_name"))
        if not product_name:
            continue
        product_vendor = _canonical_text(evidence.get("product_vendor"))
        recommended_version = _canonical_text(evidence.get("recommended_version"))
        grouped[(product_vendor, product_name, recommended_version)].append(row)

    insights: list[dict[str, Any]] = []
    for (vendor, product_name, recommended_version), grouped_findings in grouped.items():
        if not grouped_findings:
            continue
        mapping = match_defender_software(vendor=vendor, product_name=product_name)
        asset_ids = {
            str(getattr(row, "asset_external_id", "") or "").strip()
            for row in grouped_findings
            if str(getattr(row, "asset_external_id", "") or "").strip()
        }
        matched_device_ids = {
            str(dict(getattr(row, "evidence", {}) or {}).get("matched_device_id") or "").strip()
            for row in grouped_findings
            if str(dict(getattr(row, "evidence", {}) or {}).get("matched_device_id") or "").strip()
        }
        cves = {
            str(dict(getattr(row, "evidence", {}) or {}).get("cve_id") or "").strip()
            for row in grouped_findings
            if str(dict(getattr(row, "evidence", {}) or {}).get("cve_id") or "").strip()
        }
        machine_names = [
            str(dict(getattr(row, "evidence", {}) or {}).get("machine_name") or "").strip()
            for row in grouped_findings
            if str(dict(getattr(row, "evidence", {}) or {}).get("machine_name") or "").strip()
        ]
        sample_assets: list[dict[str, str]] = []
        seen_sample_assets: set[tuple[str, str, str]] = set()
        for row in grouped_findings:
            row_evidence = dict(getattr(row, "evidence", {}) or {})
            device_id = str(row_evidence.get("matched_device_id") or "").strip()
            machine_name = str(row_evidence.get("machine_name") or "").strip()
            asset_external_id = str(getattr(row, "asset_external_id", "") or "").strip()
            dedupe_key = (device_id, asset_external_id, machine_name)
            if dedupe_key in seen_sample_assets:
                continue
            if not any(dedupe_key):
                continue
            seen_sample_assets.add(dedupe_key)
            sample_asset: dict[str, str] = {}
            if device_id:
                sample_asset["device_id"] = device_id
            if asset_external_id:
                sample_asset["asset_external_id"] = asset_external_id
            if machine_name:
                sample_asset["display_name"] = machine_name
            sample_assets.append(sample_asset)
        version_samples = {
            str(dict(getattr(row, "evidence", {}) or {}).get("product_version") or "").strip()
            for row in grouped_findings
            if str(dict(getattr(row, "evidence", {}) or {}).get("product_version") or "").strip()
        }
        max_severity = max(
            (
                normalize_defender_severity(getattr(row, "severity", "medium"))
                for row in grouped_findings
            ),
            key=lambda item: _SEVERITY_ORDER.get(item, 2),
        )
        severity_score = _SEVERITY_ORDER.get(max_severity, 2) * 25
        exploitability_bonus = (
            10
            if any(
                str(dict(getattr(row, "evidence", {}) or {}).get("exploitability") or "").strip()
                for row in grouped_findings
            )
            else 0
        )
        browser_bonus = (
            10
            if mapping
            and mapping.canonical_key
            in {
                "google_chrome",
                "microsoft_edge",
                "mozilla_firefox",
            }
            else 0
        )
        fixability_bonus = 10 if mapping is not None else 0
        priority_score = min(
            100,
            severity_score
            + exploitability_bonus
            + browser_bonus
            + fixability_bonus
            + min(20, len(asset_ids) * 3),
        )
        device_count = len(asset_ids)
        cve_count = len(cves)
        version_summary = ", ".join(sorted(version_samples)[:3]) or "unknown versions"
        summary_bits = [
            f"Detected on {device_count} device{'s' if device_count != 1 else ''}.",
            f"Observed versions: {version_summary}.",
        ]
        if recommended_version:
            summary_bits.append(f"Recommended target: {recommended_version}.")
        if cve_count:
            summary_bits.append(
                f"Defender reported {cve_count} CVE-backed exposure{'s' if cve_count != 1 else ''}."
            )
        recommended_action_type = "assign_policy" if mapping is not None else "manual_review"
        recommended_action_payload = {
            "resource_type": "winget.package" if mapping is not None else None,
            "package_id": mapping.winget_package_id if mapping is not None else None,
            "software_key": mapping.canonical_key if mapping is not None else None,
            "display_name": mapping.display_name if mapping is not None else product_name,
        }
        insight_key = ":".join(
            part
            for part in (
                "defender",
                "software-update",
                vendor.lower() or "unknown-vendor",
                product_name.lower(),
                recommended_version.lower() or "current",
            )
        )
        insights.append(
            {
                "insight_key": insight_key[:255],
                "category": "software_update",
                "title": f"{product_name} requires update on {device_count} device{'s' if device_count != 1 else ''}",
                "summary": " ".join(summary_bits),
                "severity": max_severity,
                "priority_score": priority_score,
                "status": _insight_status_on_upsert(getattr(grouped_findings[0], "status", "open")),
                "affected_asset_count": device_count,
                "affected_finding_count": len(grouped_findings),
                "software_vendor": vendor or None,
                "software_name": product_name,
                "software_version": next(iter(version_samples), None),
                "recommended_version": recommended_version or None,
                "recommended_action_type": recommended_action_type,
                "recommended_action_payload": recommended_action_payload,
                "evidence": {
                    "finding_ids": [str(getattr(row, "id")) for row in grouped_findings][:100],
                    "cves": sorted(cves)[:20],
                    "matched_device_ids": sorted(matched_device_ids)[:200],
                    "sample_assets": sample_assets[:10],
                    "sample_machine_names": machine_names[:10],
                    "version_samples": sorted(version_samples)[:10],
                },
            }
        )
    insights.sort(key=lambda item: (-int(item["priority_score"]), str(item["title"])))
    return insights
