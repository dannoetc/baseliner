from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Sequence

from .models import Finding
from .reporting import load_run_artifacts, render_triage
from .runner import PROFILES, run_profile
from .tracking import append_findings, verify_close


def _default_repo_root() -> Path:
    return Path.cwd()


def _default_output_root(repo_root: Path) -> Path:
    return repo_root / ".artifacts" / "security" / "runs"


def _finding_from_dict(raw: dict) -> Finding:
    return Finding(
        tool=str(raw.get("tool") or ""),
        rule_id=str(raw.get("rule_id") or ""),
        severity=str(raw.get("severity") or "S3"),
        component=str(raw.get("component") or "repo"),
        file=raw.get("file"),
        line=raw.get("line"),
        confidence=str(raw.get("confidence") or "medium"),
        description=str(raw.get("description") or ""),
        recommendation=str(raw.get("recommendation") or ""),
        soc2_controls=[str(item) for item in (raw.get("soc2_controls") or [])],
        status=str(raw.get("status") or "new"),
        fingerprint=str(raw.get("fingerprint") or ""),
        evidence=raw.get("evidence") or {},
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="baseliner-security")
    sub = parser.add_subparsers(dest="command", required=True)

    run_cmd = sub.add_parser("run", help="Execute security scan profile")
    run_cmd.add_argument("--profile", default="soc2-phase1", choices=sorted(PROFILES.keys()))
    run_cmd.add_argument("--run-id", help="Optional deterministic run id")
    run_cmd.add_argument("--repo-root", default=str(_default_repo_root()))
    run_cmd.add_argument("--output-root", help="Output root (defaults to .artifacts/security/runs)")
    run_cmd.add_argument("--tracker-path", default="SECURITY_BUGS.md")

    report_cmd = sub.add_parser("report", help="Render stored run report")
    report_cmd.add_argument("--run-id", required=True)
    report_cmd.add_argument("--repo-root", default=str(_default_repo_root()))
    report_cmd.add_argument(
        "--output-root", help="Output root (defaults to .artifacts/security/runs)"
    )
    report_cmd.add_argument("--format", choices=["markdown", "json"], default="markdown")

    triage_cmd = sub.add_parser("triage", help="Show triage-ready summary")
    triage_cmd.add_argument("--run-id", required=True)
    triage_cmd.add_argument("--repo-root", default=str(_default_repo_root()))
    triage_cmd.add_argument(
        "--output-root", help="Output root (defaults to .artifacts/security/runs)"
    )

    sync_cmd = sub.add_parser("sync-trackers", help="Create SECURITY_BUGS entries for new findings")
    sync_cmd.add_argument("--run-id", required=True)
    sync_cmd.add_argument("--repo-root", default=str(_default_repo_root()))
    sync_cmd.add_argument(
        "--output-root", help="Output root (defaults to .artifacts/security/runs)"
    )
    sync_cmd.add_argument("--tracker-path", default="SECURITY_BUGS.md")

    verify_cmd = sub.add_parser("verify-close", help="Verify a security issue closure record")
    verify_cmd.add_argument("--sec-id", required=True)
    verify_cmd.add_argument("--repo-root", default=str(_default_repo_root()))
    verify_cmd.add_argument("--tracker-path", default="SECURITY_BUGS.md")

    args = parser.parse_args(argv)
    repo_root = Path(args.repo_root).resolve()
    output_root = (
        Path(args.output_root).resolve()
        if getattr(args, "output_root", None)
        else _default_output_root(repo_root)
    )

    if args.command == "run":
        tracker_path = (repo_root / args.tracker_path).resolve()
        result = run_profile(
            profile=args.profile,
            run_id=args.run_id,
            repo_root=repo_root,
            output_root=output_root,
            tracker_path=tracker_path,
        )
        print(json.dumps(result, indent=2))
        return 0

    if args.command == "report":
        loaded = load_run_artifacts(output_root=output_root, run_id=args.run_id)
        if args.format == "json":
            print(
                json.dumps({"summary": loaded["summary"], "findings": loaded["findings"]}, indent=2)
            )
        else:
            print(loaded["summary_md"])
        return 0

    if args.command == "triage":
        loaded = load_run_artifacts(output_root=output_root, run_id=args.run_id)
        print(render_triage(loaded["summary"], loaded["findings"]))
        return 0

    if args.command == "sync-trackers":
        loaded = load_run_artifacts(output_root=output_root, run_id=args.run_id)
        tracker_path = (repo_root / args.tracker_path).resolve()
        candidates = [
            _finding_from_dict(item)
            for item in loaded["findings"]
            if str(item.get("status") or "").strip().lower() in {"new", "regressed"}
        ]
        created = append_findings(path=tracker_path, findings=candidates, run_id=args.run_id)
        payload = {
            "run_id": args.run_id,
            "tracker_path": str(tracker_path),
            "candidate_count": len(candidates),
            "created": created,
        }
        print(json.dumps(payload, indent=2))
        return 0

    if args.command == "verify-close":
        tracker_path = (repo_root / args.tracker_path).resolve()
        ok, message = verify_close(tracker_path, args.sec_id)
        payload = {"ok": ok, "message": message, "sec_id": args.sec_id}
        print(json.dumps(payload, indent=2))
        return 0 if ok else 2

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
