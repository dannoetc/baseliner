from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from .models import Finding

SEC_HEADER_RE = re.compile(r"^### (SEC-\d{8}-\d{3})\s*$")
STATUS_RE = re.compile(r"^- Status:\s*`([^`]+)`")
FINGERPRINT_RE = re.compile(r"^- Fingerprint:\s*`([^`]+)`")


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _utc_iso() -> str:
    return _utc_now().isoformat().replace("+00:00", "Z")


def ensure_tracker_file(path: Path) -> None:
    if path.exists():
        return
    path.write_text(
        "\n".join(
            [
                "# SECURITY_BUGS",
                "",
                "## Open Security Issues",
                "",
                "## Resolved Security Issues",
                "",
            ]
        ),
        encoding="utf-8",
    )


def parse_tracker(path: Path) -> dict[str, dict[str, str]]:
    if not path.exists():
        return {}
    lines = path.read_text(encoding="utf-8").splitlines()
    idx = 0
    sections: dict[str, list[str]] = {}
    current_id: str | None = None
    current_lines: list[str] = []
    while idx < len(lines):
        line = lines[idx]
        header = SEC_HEADER_RE.match(line)
        if header:
            if current_id:
                sections[current_id] = current_lines
            current_id = header.group(1)
            current_lines = [line]
            idx += 1
            continue
        if current_id:
            current_lines.append(line)
        idx += 1
    if current_id:
        sections[current_id] = current_lines

    mapped: dict[str, dict[str, str]] = {}
    for sec_id, section_lines in sections.items():
        status = "reported"
        fingerprint = ""
        for line in section_lines:
            m_status = STATUS_RE.match(line.strip())
            if m_status:
                status = m_status.group(1).strip()
            m_fp = FINGERPRINT_RE.match(line.strip())
            if m_fp:
                fingerprint = m_fp.group(1).strip()
        if fingerprint:
            mapped[fingerprint] = {"sec_id": sec_id, "status": status}
    return mapped


def _next_sec_id(path: Path, now: datetime | None = None) -> str:
    now = now or _utc_now()
    day = now.strftime("%Y%m%d")
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    matches = re.findall(rf"SEC-{day}-(\d{{3}})", text)
    current = max((int(m) for m in matches), default=0)
    return f"SEC-{day}-{current + 1:03d}"


def _sla_due_for_severity(severity: str, now: datetime | None = None) -> str:
    now = now or _utc_now()
    delta_by_severity = {
        "S1": timedelta(days=1),
        "S2": timedelta(days=2),
        "S3": timedelta(days=5),
        "S4": timedelta(days=14),
    }
    return (now + delta_by_severity.get(severity, timedelta(days=7))).date().isoformat()


def append_findings(
    *,
    path: Path,
    findings: list[Finding],
    run_id: str,
) -> list[dict[str, Any]]:
    ensure_tracker_file(path)
    current = path.read_text(encoding="utf-8")
    insert_at = current.find("## Resolved Security Issues")
    if insert_at == -1:
        insert_at = len(current)

    created: list[dict[str, Any]] = []
    body_parts: list[str] = []
    now = _utc_now()
    day = now.strftime("%Y%m%d")
    existing = re.findall(rf"SEC-{day}-(\d{{3}})", current)
    next_seq = max((int(m) for m in existing), default=0) + 1
    for finding in findings:
        sec_id = f"SEC-{day}-{next_seq:03d}"
        next_seq += 1
        now_iso = now.isoformat().replace("+00:00", "Z")
        controls = ", ".join(finding.soc2_controls)
        evidence_path = f".artifacts/security/runs/{run_id}/evidence-index.json"
        section = "\n".join(
            [
                f"### {sec_id}",
                "",
                "- Status: `reported`",
                f"- Severity: `{finding.severity}`",
                "- CWE: `unknown`",
                f"- SOC2 Controls: `{controls}`",
                f"- First seen: `{now_iso}`",
                f"- Last updated: `{now_iso}`",
                "- Owner: `unassigned`",
                f"- SLA due: `{_sla_due_for_severity(finding.severity, now=now)}`",
                f"- Affected components: `{finding.component}`",
                f"- Fingerprint: `{finding.fingerprint}`",
                f"- Evidence run: `{evidence_path}`",
                "",
                "#### Summary",
                f"- {finding.description}",
                "",
                "#### Impact",
                "- Customer impact: `under_assessment`",
                "- Exploitability: `under_assessment`",
                "",
                "#### Reproduction",
                "1. Run `baseliner-security run --profile soc2-phase1`.",
                f"2. Inspect finding fingerprint `{finding.fingerprint}` in findings artifact.",
                "3. Confirm signal persists with repeat run.",
                "",
                "#### Resolution",
                "- Code changes: `pending`",
                "- Ops changes: `pending`",
                "- References: `pending`",
                "",
                "#### Verification",
                "- Automated: `pending`",
                "- Manual: `pending`",
                "- Result: `pending`",
                "",
                "#### Residual Risk",
                "- `pending`",
                "",
                "#### Follow-ups",
                "- `pending`",
                "",
            ]
        )
        body_parts.append(section)
        created.append({"sec_id": sec_id, "fingerprint": finding.fingerprint})

    if body_parts:
        prefix = current[:insert_at].rstrip() + "\n\n"
        suffix = current[insert_at:]
        updated = prefix + "\n".join(body_parts) + "\n" + suffix.lstrip("\n")
        path.write_text(updated, encoding="utf-8")

    return created


def find_section_text(path: Path, sec_id: str) -> str | None:
    if not path.exists():
        return None
    lines = path.read_text(encoding="utf-8").splitlines()
    collect = False
    section_lines: list[str] = []
    for line in lines:
        header = SEC_HEADER_RE.match(line)
        if header:
            if collect:
                break
            collect = header.group(1) == sec_id
        if collect:
            section_lines.append(line)
    if not section_lines:
        return None
    return "\n".join(section_lines)


def verify_close(path: Path, sec_id: str) -> tuple[bool, str]:
    section = find_section_text(path, sec_id)
    if not section:
        return False, f"{sec_id} not found in {path}"
    status_match = re.search(r"^- Status:\s*`([^`]+)`", section, re.MULTILINE)
    status = status_match.group(1).strip().lower() if status_match else ""
    if status != "resolved":
        return False, f"{sec_id} status is '{status or 'unknown'}', expected 'resolved'"
    has_evidence = re.search(r"\.artifacts/security/runs/[^`\s]+", section) is not None
    if not has_evidence:
        return False, f"{sec_id} has no evidence artifact reference"
    has_verification = "#### Verification" in section and "Result:" in section
    if not has_verification:
        return False, f"{sec_id} missing verification section details"
    return True, f"{sec_id} close verification passed"
