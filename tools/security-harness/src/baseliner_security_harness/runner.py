from __future__ import annotations

import json
import uuid
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable

from .models import Finding, severity_sort_key
from .scanners import (
    run_security_regression_tests,
    scan_node_dependencies,
    scan_python_dependencies,
    scan_sast,
    scan_secrets,
)
from .tracking import parse_tracker

ScanFunc = Callable[[Path], tuple[list[Finding], dict[str, Any]]]

SCAN_REGISTRY: dict[str, ScanFunc] = {
    "secrets_scan": scan_secrets,
    "deps_scan_py": scan_python_dependencies,
    "deps_scan_node": scan_node_dependencies,
    "sast_scan": scan_sast,
    "security_regression_tests": run_security_regression_tests,
}

PROFILES: dict[str, list[str]] = {
    "soc2-phase1": [
        "secrets_scan",
        "deps_scan_py",
        "deps_scan_node",
        "sast_scan",
        "security_regression_tests",
    ]
}


def _utc_iso() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _default_run_id() -> str:
    ts = datetime.now(UTC).strftime("%Y%m%d%H%M%S")
    return f"{ts}-{str(uuid.uuid4())[:8]}"


def _apply_tracking_statuses(
    findings: list[Finding], tracker_map: dict[str, dict[str, str]]
) -> None:
    for finding in findings:
        prior = tracker_map.get(finding.fingerprint)
        if not prior:
            finding.status = "new"
            continue
        prior_status = str(prior.get("status") or "").strip().lower()
        if prior_status == "resolved":
            finding.status = "regressed"
        else:
            finding.status = "known"


def _dedupe_findings(findings: list[Finding]) -> list[Finding]:
    deduped: dict[str, Finding] = {}
    for finding in findings:
        existing = deduped.get(finding.fingerprint)
        if existing is None:
            deduped[finding.fingerprint] = finding
            continue
        if severity_sort_key(finding) < severity_sort_key(existing):
            deduped[finding.fingerprint] = finding
    return sorted(deduped.values(), key=severity_sort_key)


def _build_summary(
    *,
    run_id: str,
    profile: str,
    started_at: str,
    ended_at: str,
    findings: list[Finding],
    modules: list[dict[str, Any]],
) -> dict[str, Any]:
    by_status: dict[str, int] = {}
    by_severity: dict[str, int] = {}
    for finding in findings:
        by_status[finding.status] = by_status.get(finding.status, 0) + 1
        by_severity[finding.severity] = by_severity.get(finding.severity, 0) + 1
    blocking_count = sum(
        1
        for finding in findings
        if finding.status in {"new", "regressed"} and finding.severity in {"S1", "S2"}
    )
    secret_leak_count = sum(1 for finding in findings if finding.rule_id.startswith("secret."))
    return {
        "run_id": run_id,
        "profile": profile,
        "started_at": started_at,
        "ended_at": ended_at,
        "total_findings": len(findings),
        "by_status": by_status,
        "by_severity": by_severity,
        "blocking_new_or_regressed_s1_s2": blocking_count,
        "secret_leak_count": secret_leak_count,
        "modules": modules,
    }


def _build_summary_markdown(summary: dict[str, Any], findings: list[Finding]) -> str:
    lines = [
        f"# Security Run Summary: {summary['run_id']}",
        "",
        f"- Profile: `{summary['profile']}`",
        f"- Started: `{summary['started_at']}`",
        f"- Ended: `{summary['ended_at']}`",
        f"- Total findings: `{summary['total_findings']}`",
        f"- Blocking (`new|regressed` `S1|S2`): `{summary['blocking_new_or_regressed_s1_s2']}`",
        f"- Secret findings: `{summary['secret_leak_count']}`",
        "",
        "## Counts",
        "",
        f"- By status: `{summary['by_status']}`",
        f"- By severity: `{summary['by_severity']}`",
        "",
        "## Top Findings",
        "",
    ]
    top = findings[:20]
    if not top:
        lines.append("- No findings")
    for finding in top:
        lines.append(
            "- "
            f"`{finding.severity}` `{finding.status}` `{finding.tool}` `{finding.rule_id}` "
            f"`{finding.fingerprint[:12]}` {finding.description}"
        )
    lines.append("")
    return "\n".join(lines)


def run_profile(
    *,
    profile: str,
    repo_root: Path,
    output_root: Path,
    run_id: str | None = None,
    tracker_path: Path | None = None,
) -> dict[str, Any]:
    if profile not in PROFILES:
        raise ValueError(f"unknown profile '{profile}'")
    run_id = run_id or _default_run_id()
    tracker_path = tracker_path or (repo_root / "SECURITY_BUGS.md")

    started_at = _utc_iso()
    all_findings: list[Finding] = []
    module_results: list[dict[str, Any]] = []
    for module_name in PROFILES[profile]:
        scanner = SCAN_REGISTRY[module_name]
        findings, module_meta = scanner(repo_root)
        module_results.append(
            {
                "module": module_name,
                "finding_count": len(findings),
                "meta": module_meta,
            }
        )
        all_findings.extend(findings)

    findings = _dedupe_findings(all_findings)
    tracker_map = parse_tracker(tracker_path)
    _apply_tracking_statuses(findings, tracker_map)
    ended_at = _utc_iso()

    run_dir = output_root / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    findings_json = [asdict(item) for item in findings]
    summary = _build_summary(
        run_id=run_id,
        profile=profile,
        started_at=started_at,
        ended_at=ended_at,
        findings=findings,
        modules=module_results,
    )
    summary_md = _build_summary_markdown(summary, findings)
    evidence_index = {
        "run_id": run_id,
        "findings": str((run_dir / "findings.json").as_posix()),
        "summary_json": str((run_dir / "summary.json").as_posix()),
        "summary_md": str((run_dir / "summary.md").as_posix()),
        "generated_at": ended_at,
    }

    (run_dir / "findings.json").write_text(json.dumps(findings_json, indent=2), encoding="utf-8")
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    (run_dir / "summary.md").write_text(summary_md, encoding="utf-8")
    (run_dir / "evidence-index.json").write_text(
        json.dumps(evidence_index, indent=2), encoding="utf-8"
    )

    return {
        "run_id": run_id,
        "run_dir": str(run_dir),
        "summary": summary,
        "artifact_files": {
            "findings": str(run_dir / "findings.json"),
            "summary_json": str(run_dir / "summary.json"),
            "summary_md": str(run_dir / "summary.md"),
            "evidence_index": str(run_dir / "evidence-index.json"),
        },
    }
