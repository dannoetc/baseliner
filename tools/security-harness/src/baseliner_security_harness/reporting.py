from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def load_run_artifacts(*, output_root: Path, run_id: str) -> dict[str, Any]:
    run_dir = output_root / run_id
    summary_path = run_dir / "summary.json"
    findings_path = run_dir / "findings.json"
    summary_md_path = run_dir / "summary.md"
    if not summary_path.exists():
        raise FileNotFoundError(f"run summary not found: {summary_path}")
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    findings = (
        json.loads(findings_path.read_text(encoding="utf-8")) if findings_path.exists() else []
    )
    summary_md = summary_md_path.read_text(encoding="utf-8") if summary_md_path.exists() else ""
    return {
        "run_dir": str(run_dir),
        "summary": summary,
        "findings": findings,
        "summary_md": summary_md,
    }


def render_triage(summary: dict[str, Any], findings: list[dict[str, Any]]) -> str:
    lines = [
        f"run_id: {summary.get('run_id')}",
        f"total_findings: {summary.get('total_findings')}",
        f"blocking_new_or_regressed_s1_s2: {summary.get('blocking_new_or_regressed_s1_s2')}",
        f"secret_leak_count: {summary.get('secret_leak_count')}",
        "top_findings:",
    ]
    top = findings[:15]
    for finding in top:
        lines.append(
            "  - "
            f"{finding.get('severity')} {finding.get('status')} {finding.get('tool')} "
            f"{finding.get('rule_id')} {finding.get('fingerprint', '')[:12]} "
            f"{finding.get('description')}"
        )
    if not top:
        lines.append("  - none")
    return "\n".join(lines)
