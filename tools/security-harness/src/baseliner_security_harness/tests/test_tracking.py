from __future__ import annotations

from pathlib import Path

from baseliner_security_harness.models import Finding, compute_fingerprint
from baseliner_security_harness.tracking import append_findings, parse_tracker, verify_close


def test_compute_fingerprint_is_deterministic() -> None:
    first = compute_fingerprint(
        tool="tool-a",
        rule_id="rule-1",
        component="server",
        file="server/app.py",
        line=42,
        description="test finding",
    )
    second = compute_fingerprint(
        tool="tool-a",
        rule_id="rule-1",
        component="server",
        file="server/app.py",
        line=42,
        description="test finding",
    )
    assert first == second


def test_append_findings_creates_tracker_entries(tmp_path: Path) -> None:
    tracker = tmp_path / "SECURITY_BUGS.md"
    finding = Finding(
        tool="regex-secrets",
        rule_id="secret.assignment",
        severity="S2",
        component="server",
        file="server/.env",
        line=1,
        confidence="high",
        description="Potential plaintext secret assignment detected.",
        recommendation="Move secret to managed store",
        soc2_controls=["CC6.1", "CC7.2"],
    )
    finding.fingerprint = compute_fingerprint(
        tool=finding.tool,
        rule_id=finding.rule_id,
        component=finding.component,
        file=finding.file,
        line=finding.line,
        description=finding.description,
    )
    created = append_findings(path=tracker, findings=[finding], run_id="run-123")
    assert len(created) == 1
    parsed = parse_tracker(tracker)
    assert finding.fingerprint in parsed
    assert parsed[finding.fingerprint]["sec_id"].startswith("SEC-")


def test_verify_close_requires_resolved_status_and_evidence(tmp_path: Path) -> None:
    tracker = tmp_path / "SECURITY_BUGS.md"
    tracker.write_text(
        "\n".join(
            [
                "# SECURITY_BUGS",
                "",
                "## Open Security Issues",
                "",
                "### SEC-20260227-001",
                "",
                "- Status: `resolved`",
                "- Fingerprint: `abc123`",
                "",
                "#### Verification",
                "- Result: `pass`",
                "- Evidence: `.artifacts/security/runs/run-1/evidence-index.json`",
                "",
                "## Resolved Security Issues",
            ]
        ),
        encoding="utf-8",
    )
    ok, _ = verify_close(tracker, "SEC-20260227-001")
    assert ok is True

