#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_REVIEW_MODE = "launch-critical breadth-first"


def relpath(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(REPO_ROOT))
    except ValueError:
        return str(path)


def read_yaml(path: Path) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path} did not contain a YAML object")
    return data


def write_yaml(path: Path, data: dict[str, Any], force: bool) -> None:
    if path.exists() and not force:
        raise FileExistsError(f"{path} already exists; pass --force to overwrite")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        yaml.safe_dump(data, sort_keys=False, allow_unicode=False),
        encoding="utf-8",
    )


def bullet_lines(items: list[Any]) -> list[str]:
    if not items:
        return ["- none"]
    lines: list[str] = []
    for item in items:
        if isinstance(item, dict):
            key = item.get("id") or item.get("name") or item.get("path")
            note = item.get("summary") or item.get("note") or item.get("value")
            if key and note:
                lines.append(f"- `{key}`: {note}")
            elif key:
                lines.append(f"- `{key}`")
            else:
                lines.append(f"- {yaml.safe_dump(item, sort_keys=False).strip()}")
        else:
            lines.append(f"- {item}")
    return lines


def render_section(title: str, items: list[Any]) -> list[str]:
    return [f"### {title}", "", *bullet_lines(items), ""]


def render_packet(task: dict[str, Any], task_path: Path) -> str:
    owners = task.get("owners", {})
    dates = task.get("dates", {})
    summary = task.get("summary", {})
    scope = task.get("scope", {})
    key_paths = task.get("key_paths", {})
    inputs = task.get("inputs", {})
    verification = task.get("verification", {})
    lenses = task.get("review_lenses", {})
    delta = task.get("delta", {})
    artifacts = task.get("artifacts", {})

    reviewers = owners.get("reviewers", [])
    if isinstance(reviewers, list):
        reviewer_text = ", ".join(f"`{reviewer}`" for reviewer in reviewers) or "`unknown`"
    else:
        reviewer_text = f"`{reviewers}`"

    lines: list[str] = [
        "# Component Review Packet",
        "",
        f"- Date: `{dates.get('updated') or dates.get('created') or 'unknown'}`",
        f"- Prepared by: `{owners.get('prepared_by', 'unknown')}`",
        f"- Target reviewers: {reviewer_text}",
        f"- Component: `{task.get('component', 'unknown')}`",
        f"- Review mode: `{task.get('review_mode', DEFAULT_REVIEW_MODE)}`",
        f"- Canonical task manifest: `{relpath(task_path)}`",
        "",
        "## Summary",
        "",
        f"- Purpose: {summary.get('purpose', 'none')}",
        "",
        *render_section("Primary Users / Operators", summary.get("primary_users", [])),
        f"- Why this component matters now: {summary.get('why_now', 'none')}",
        "",
        "## Review Scope",
        "",
        *render_section("In Scope", scope.get("in_scope", [])),
        *render_section("Out Of Scope", scope.get("out_of_scope", [])),
        *render_section("Adjacent Components", scope.get("adjacent_components", [])),
        "## Key Paths",
        "",
        *render_section("Implementation", key_paths.get("implementation", [])),
        *render_section("Tests", key_paths.get("tests", [])),
        *render_section("Docs / Runbooks / Status", key_paths.get("docs", [])),
        *render_section("Deploy / Ops Touchpoints", key_paths.get("ops", [])),
        "## Current State Inputs",
        "",
        *render_section("Relevant Bugs", inputs.get("bugs", [])),
        *render_section("Relevant Backlog", inputs.get("backlog", [])),
        *render_section("Relevant Status / ADR / Docs", inputs.get("docs", [])),
        "## Verification Surface",
        "",
        *render_section("Local Tests / Builds", verification.get("local", [])),
        *render_section("MCP Or Live Checks", verification.get("live", [])),
        *render_section("Required Evidence For Signoff", verification.get("signoff_evidence", [])),
        "## Special Review Lenses",
        "",
        *render_section("Resource-Intensive Paths To Scrutinize", lenses.get("resource_paths", [])),
        *render_section("Performance / Scale Questions", lenses.get("scale_questions", [])),
        *render_section(
            "Legacy / Deprecated / Compatibility-Only Code To Challenge",
            lenses.get("legacy_paths", []),
        ),
        *render_section(
            "Stub / Synthetic / Non-GA Behavior To Verify Or Gate", lenses.get("stub_paths", [])
        ),
        "## Known Risks / Questions",
        "",
        *bullet_lines(task.get("known_risks", [])),
        "",
    ]

    if delta:
        lines.extend(
            [
                "## Delta Context",
                "",
                f"- Base packet: `{delta.get('base_packet') or artifacts.get('prior_packet') or 'none'}`",
                "",
                *render_section("Delta Summary", delta.get("summary", [])),
                *render_section("Files Touched", delta.get("files_touched", [])),
                *render_section("Tests Run", delta.get("tests_run", [])),
                *render_section("Live Checks", delta.get("live_checks", [])),
                *render_section("Explicit Review Questions", delta.get("review_questions", [])),
            ]
        )

    lines.extend(
        [
            "## Reviewer Instructions",
            "",
            "- Return normalized output using `ops/coordination/review-results/REVIEW_TEMPLATE.md`.",
            "- Do not restate repo context already present in this packet.",
            "- Prefer evidence-backed findings over speculation.",
            "- Explicitly distinguish:",
            "  - broken behavior",
            "  - wasteful or unscalable behavior",
            "  - legacy compatibility code that should be removed or better justified",
            "- Mark each item as one of:",
            "  - `bug`",
            "  - `improvement`",
            "  - `doc_gap`",
            "  - `test_gap`",
            "  - `risk`",
            "- Use severity `S1-S4` only where applicable.",
            "- Cap output:",
            "  - max `10` findings",
            "  - max `5` improvements",
            "  - max `5` doc gaps",
            "  - max `5` test gaps",
            "",
        ]
    )
    return "\n".join(lines)


def render_packet_json(task: dict[str, Any], task_path: Path) -> str:
    owners = task.get("owners", {})
    dates = task.get("dates", {})
    artifacts = task.get("artifacts", {})
    summary = task.get("summary", {})
    scope = task.get("scope", {})
    key_paths = task.get("key_paths", {})
    inputs = task.get("inputs", {})
    verification = task.get("verification", {})
    lenses = task.get("review_lenses", {})

    packet: dict[str, Any] = {
        "schema_version": 1,
        "packet_kind": "component_review",
        "task_id": task.get("task_id"),
        "kind": task.get("kind"),
        "status": task.get("status"),
        "component": task.get("component"),
        "review_mode": task.get("review_mode", DEFAULT_REVIEW_MODE),
        "task_manifest": relpath(task_path),
        "owners": owners,
        "dates": dates,
        "artifacts": artifacts,
        "summary": summary,
        "scope": scope,
        "key_paths": key_paths,
        "inputs": inputs,
        "verification": verification,
        "review_lenses": lenses,
        "known_risks": task.get("known_risks", []),
        "reviewer_instructions": {
            "output_template": "ops/coordination/review-results/UI_REVIEW_EXCHANGE_TEMPLATE.json",
            "format": "json",
            "principles": [
                "Ground every recommendation in the supplied screenshots, code paths, or user-reported operator pain.",
                "Prioritize information hierarchy, discoverability, truthful empty states, interaction clarity, and consistency over cosmetic churn.",
                "Preserve the current product color system unless the packet explicitly allows a color change.",
                "Prefer low-risk structural refactors over large visual rewrites.",
                "Do not rely on hover-only explanations for critical status meaning.",
            ],
        },
    }

    if task.get("delta"):
        packet["delta"] = task.get("delta", {})

    if task.get("ui_review"):
        packet["packet_kind"] = "ui_review"
        packet["ui_review"] = task.get("ui_review", {})

    return json.dumps(packet, indent=2, default=str)


def command_init(args: argparse.Namespace) -> int:
    task_path = Path(args.task_file)
    stem = task_path.stem
    packet_path = args.packet_path or f"ops/coordination/review-packets/{stem}.md"
    data: dict[str, Any] = {
        "schema_version": 1,
        "task_id": args.task_id or stem,
        "kind": args.kind,
        "status": args.status,
        "component": args.component,
        "review_mode": args.review_mode,
        "owners": {
            "prepared_by": args.prepared_by,
            "reviewers": args.reviewer or ["claude", "gemini"],
        },
        "dates": {
            "created": args.date,
            "updated": args.date,
        },
        "artifacts": {
            "packet": packet_path,
        },
        "summary": {
            "purpose": args.purpose or "Fill in the purpose for this batch.",
            "primary_users": args.primary_user or ["operators"],
            "why_now": args.why_now or "Explain why this review batch matters now.",
        },
        "scope": {
            "in_scope": ["fill in scope"],
            "out_of_scope": ["fill in exclusions"],
            "adjacent_components": [],
        },
        "key_paths": {
            "implementation": [],
            "tests": [],
            "docs": [],
            "ops": [],
        },
        "inputs": {
            "bugs": [],
            "backlog": [],
            "docs": [],
        },
        "verification": {
            "local": [],
            "live": [],
            "signoff_evidence": [],
        },
        "review_lenses": {
            "resource_paths": [],
            "scale_questions": [],
            "legacy_paths": [],
            "stub_paths": [],
        },
        "known_risks": [],
        "delta": {
            "base_packet": args.base_packet or "",
            "summary": [],
            "files_touched": [],
            "tests_run": [],
            "live_checks": [],
            "review_questions": [],
        },
    }
    write_yaml(task_path, data, force=args.force)
    print(f"wrote task manifest: {task_path}")
    print(f"suggested packet path: {packet_path}")
    return 0


def command_render_packet(args: argparse.Namespace) -> int:
    task_path = Path(args.task_file)
    task = read_yaml(task_path)
    packet = (
        render_packet_json(task, task_path)
        if args.format == "json"
        else render_packet(task, task_path)
    )
    if args.output:
        output_path = Path(args.output)
    else:
        artifacts = task.get("artifacts", {})
        default_artifact = "packet_json" if args.format == "json" else "packet"
        output_path = Path(artifacts.get(default_artifact, artifacts.get("packet", "")))
    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(packet + "\n", encoding="utf-8")
        print(f"wrote packet: {output_path}")
    else:
        sys.stdout.write(packet + "\n")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Create and render canonical component review task manifests."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser("init", help="create a new task manifest scaffold")
    init_parser.add_argument("--task-file", required=True)
    init_parser.add_argument("--component", required=True)
    init_parser.add_argument("--date", required=True)
    init_parser.add_argument("--purpose")
    init_parser.add_argument("--why-now")
    init_parser.add_argument("--prepared-by", default="codex")
    init_parser.add_argument("--reviewer", action="append")
    init_parser.add_argument("--primary-user", action="append")
    init_parser.add_argument("--task-id")
    init_parser.add_argument("--kind", default="implementation_delta")
    init_parser.add_argument("--status", default="draft")
    init_parser.add_argument("--review-mode", default=DEFAULT_REVIEW_MODE)
    init_parser.add_argument("--base-packet")
    init_parser.add_argument("--packet-path")
    init_parser.add_argument("--force", action="store_true")
    init_parser.set_defaults(func=command_init)

    render_parser = subparsers.add_parser(
        "render-packet", help="render a markdown reviewer packet from a task manifest"
    )
    render_parser.add_argument("--task-file", required=True)
    render_parser.add_argument("--output")
    render_parser.add_argument(
        "--format",
        choices=["markdown", "json"],
        default="markdown",
        help="packet output format",
    )
    render_parser.set_defaults(func=command_render_packet)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
