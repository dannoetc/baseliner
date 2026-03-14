from __future__ import annotations

import subprocess
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts" / "ops" / "review_task.py"


def run(*args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["python3", str(SCRIPT), *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=True,
    )


def test_init_creates_task_manifest(tmp_path: Path) -> None:
    task_file = tmp_path / "2026-03-13-server-delta.yaml"
    result = run(
        "init",
        "--task-file",
        str(task_file),
        "--component",
        "server",
        "--date",
        "2026-03-13",
        "--purpose",
        "Review fairness delta.",
        "--why-now",
        "Need review before completion.",
        "--base-packet",
        "ops/coordination/review-packets/2026-03-12-server.md",
        cwd=REPO_ROOT,
    )

    assert task_file.exists()
    data = yaml.safe_load(task_file.read_text(encoding="utf-8"))
    assert data["component"] == "server"
    assert data["artifacts"]["packet"].endswith("2026-03-13-server-delta.md")
    assert data["delta"]["base_packet"] == "ops/coordination/review-packets/2026-03-12-server.md"
    assert "wrote task manifest" in result.stdout


def test_render_packet_uses_task_manifest_and_delta(tmp_path: Path) -> None:
    task_file = tmp_path / "task.yaml"
    packet_file = tmp_path / "packet.md"
    task_file.write_text(
        yaml.safe_dump(
            {
                "schema_version": 1,
                "task_id": "review-20260313-server-fairness-delta",
                "kind": "implementation_delta",
                "status": "in_review",
                "component": "server",
                "review_mode": "launch-critical breadth-first",
                "owners": {
                    "prepared_by": "codex",
                    "reviewers": ["claude", "gemini"],
                },
                "dates": {"created": "2026-03-13", "updated": "2026-03-13"},
                "artifacts": {"packet": str(packet_file)},
                "summary": {
                    "purpose": "Review fairness delta.",
                    "primary_users": ["operators", "workers"],
                    "why_now": "Batch must clear delta review gate.",
                },
                "scope": {
                    "in_scope": ["fairness"],
                    "out_of_scope": ["unrelated dirty worktree"],
                    "adjacent_components": ["docs/status"],
                },
                "key_paths": {
                    "implementation": ["server/src/example.py"],
                    "tests": ["server/tests/test_example.py"],
                    "docs": ["docs/status/review-server-2026-03-12.md"],
                    "ops": ["shared worker behavior"],
                },
                "inputs": {
                    "bugs": ["BUG-20260313-001"],
                    "backlog": ["TODO.md: fairness validation"],
                    "docs": ["docs/status/active-session.md"],
                },
                "verification": {
                    "local": ["pytest -q server/tests/test_example.py"],
                    "live": ["DB Check smoke"],
                    "signoff_evidence": ["Claude and Gemini review the delta."],
                },
                "review_lenses": {
                    "resource_paths": ["queue fairness"],
                    "scale_questions": ["Can one tenant still monopolize a batch?"],
                    "legacy_paths": ["legacy auth fallback"],
                    "stub_paths": ["none"],
                },
                "known_risks": ["Live evidence still pending."],
                "delta": {
                    "base_packet": "ops/coordination/review-packets/2026-03-12-server.md",
                    "summary": ["Round-robin fairness across tenants."],
                    "files_touched": ["server/src/example.py"],
                    "tests_run": ["pytest -q server/tests/test_example.py"],
                    "live_checks": ["DB Check smoke"],
                    "review_questions": ["Are there starvation holes?"],
                },
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    run("render-packet", "--task-file", str(task_file), cwd=REPO_ROOT)

    packet = packet_file.read_text(encoding="utf-8")
    assert "Canonical task manifest" in packet
    assert "## Delta Context" in packet
    assert "Round-robin fairness across tenants." in packet
    assert "Are there starvation holes?" in packet


def test_render_packet_json_includes_ui_review_section(tmp_path: Path) -> None:
    task_file = tmp_path / "task-ui.yaml"
    packet_file = tmp_path / "packet-ui.json"
    task_file.write_text(
        yaml.safe_dump(
            {
                "schema_version": 1,
                "task_id": "review-20260313-ui-devices",
                "kind": "ui_review",
                "status": "draft",
                "component": "ui",
                "review_mode": "operator-workflow refinement",
                "owners": {
                    "prepared_by": "codex",
                    "reviewers": ["gemini"],
                },
                "dates": {"created": "2026-03-13", "updated": "2026-03-13"},
                "artifacts": {"packet_json": str(packet_file)},
                "summary": {
                    "purpose": "Refine device pages.",
                    "primary_users": ["operators"],
                    "why_now": "Current UI is hard to scan.",
                },
                "scope": {
                    "in_scope": ["DeviceList", "DeviceDetail"],
                    "out_of_scope": ["palette changes"],
                    "adjacent_components": ["command modal"],
                },
                "key_paths": {
                    "implementation": ["ui/src/pages/DevicesPage.tsx"],
                    "tests": ["ui/e2e/devices-list.visual.spec.ts"],
                    "docs": [],
                    "ops": [],
                },
                "inputs": {
                    "bugs": ["BUG-20260313-005"],
                    "backlog": ["TODO.md: slight refactor"],
                    "docs": [],
                },
                "verification": {
                    "local": ["npm run build"],
                    "live": [],
                    "signoff_evidence": ["pre/post Playwright screenshots"],
                },
                "review_lenses": {
                    "resource_paths": [],
                    "scale_questions": [],
                    "legacy_paths": [],
                    "stub_paths": [],
                },
                "known_risks": ["Policy results may currently reflect partial data wiring."],
                "ui_review": {
                    "targets": ["DeviceList", "DeviceDetail"],
                    "constraints": ["Keep current colors"],
                    "playwright": {
                        "pre_pass": ["ui/e2e/devices-list.visual.spec.ts"],
                        "post_pass": ["ui/e2e/devices-list.visual.spec.ts"],
                    },
                },
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    run(
        "render-packet",
        "--task-file",
        str(task_file),
        "--format",
        "json",
        cwd=REPO_ROOT,
    )

    packet = yaml.safe_load(packet_file.read_text(encoding="utf-8"))
    assert packet["packet_kind"] == "ui_review"
    assert packet["ui_review"]["targets"] == ["DeviceList", "DeviceDetail"]
    assert (
        packet["reviewer_instructions"]["output_template"]
        == "ops/coordination/review-results/UI_REVIEW_EXCHANGE_TEMPLATE.json"
    )
