from __future__ import annotations

import argparse
import json
import subprocess
from dataclasses import asdict, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence

from .api import ScriptLibraryClient, publish_script_entry
from .catalog import load_catalog
from .ledger import append_run, default_ledger_path, load_ledger, mark_validated, save_ledger
from .models import ScriptCatalogEntry
from .runner import resolve_engine, run_script_contract


def _utc_tag() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _resolve_script_path(catalog_path: Path, rel_or_abs: Path) -> Path:
    if rel_or_abs.is_absolute():
        return rel_or_abs
    candidates = [
        Path.cwd() / rel_or_abs,
        catalog_path.parent / rel_or_abs,
        catalog_path.parent.parent / rel_or_abs,
        catalog_path.parent.parent.parent / rel_or_abs,
        catalog_path.parent.parent.parent.parent / rel_or_abs,
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate.resolve()
    return candidates[0].resolve()


def _entry_by_id(entries: list[ScriptCatalogEntry], script_id: str) -> ScriptCatalogEntry:
    for entry in entries:
        if entry.id == script_id:
            return entry
    raise ValueError(f"script id not found in catalog: {script_id}")


def _lint_script_content(content: str) -> list[str]:
    checks = [
        '[ValidateSet("Detect","Apply")]',
        "$Mode",
        "$WhatIfOnly",
        "ConvertTo-Json",
        "script_id",
        "errors",
    ]
    missing = [token for token in checks if token not in content]
    return [f"missing token in script: {token}" for token in missing]


def _powershell_parse_errors(path: Path, engine: str) -> str | None:
    try:
        ps = resolve_engine(engine)
    except Exception as exc:
        return f"unable to resolve powershell engine: {exc}"
    escaped_path = str(path).replace("'", "''")
    cmd = [
        ps,
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-Command",
        (
            "$tokens=$null;$errs=$null;"
            f"[System.Management.Automation.Language.Parser]::ParseFile('{escaped_path}',[ref]$tokens,[ref]$errs) | Out-Null;"
            "if($errs.Count -gt 0){$errs | ForEach-Object { $_.Message }; exit 1}"
        ),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        msg = (proc.stdout or proc.stderr or "").strip()
        return msg or "PowerShell parser returned non-zero exit code"
    return None


def _write_run_artifact(repo_root: Path, run_data: dict) -> None:
    out_dir = repo_root / ".artifacts" / "script-validation" / "runs"
    out_dir.mkdir(parents=True, exist_ok=True)
    run_id = str(run_data.get("run_id") or _utc_tag())
    path = out_dir / f"{run_id}.json"
    path.write_text(json.dumps(run_data, indent=2, sort_keys=True), encoding="utf-8")


def _run_lint_catalog(args: argparse.Namespace) -> int:
    _, entries = load_catalog(args.catalog_path)
    print(json.dumps({"ok": True, "total_scripts": len(entries)}, indent=2))
    return 0


def _run_lint_scripts(args: argparse.Namespace) -> int:
    _, entries = load_catalog(args.catalog_path)
    catalog = Path(args.catalog_path).resolve()
    engine = args.engine
    results = []
    failed = 0

    for entry in entries:
        path = _resolve_script_path(catalog, entry.script_path)
        record = {"script_id": entry.id, "path": str(path), "ok": True, "errors": []}
        if not path.exists():
            record["ok"] = False
            record["errors"].append("script file missing")
            failed += 1
            results.append(record)
            continue
        text = path.read_text(encoding="utf-8")
        errors = _lint_script_content(text)
        parse_error = _powershell_parse_errors(path, engine=engine)
        if parse_error:
            errors.append(f"powershell parse failed: {parse_error}")
        if errors:
            record["ok"] = False
            record["errors"] = errors
            failed += 1
        results.append(record)

    print(json.dumps({"total": len(results), "failed": failed, "results": results}, indent=2))
    return 1 if failed else 0


def _run_validate_contract(args: argparse.Namespace) -> int:
    _, entries = load_catalog(args.catalog_path)
    catalog = Path(args.catalog_path).resolve()
    repo_root = Path.cwd()
    entry = _entry_by_id(entries, args.script_id)
    entry = replace(entry, script_path=_resolve_script_path(catalog, entry.script_path))

    result = run_script_contract(
        script=entry,
        catalog_dir=Path("."),
        mode=args.mode,
        what_if_only=not bool(args.no_what_if),
        timeout_seconds=int(args.timeout_seconds),
        engine=args.engine,
    )
    run_id = f"{_utc_tag()}-{entry.id.lower()}"
    run_data = {
        "run_id": run_id,
        "script_id": entry.id,
        "command": result.command,
        "exit_code": result.exit_code,
        "duration_ms": result.duration_ms,
        "contract_errors": result.contract_errors,
        "output_json": result.output_json,
        "stderr": result.stderr,
    }
    _write_run_artifact(repo_root, run_data)

    ledger_path = default_ledger_path(repo_root)
    ledger = load_ledger(ledger_path)
    append_run(ledger, result, run_id=run_id)
    save_ledger(ledger_path, ledger)

    print(json.dumps(run_data, indent=2))
    return 1 if result.contract_errors else 0


def _run_validate_catalog(args: argparse.Namespace) -> int:
    _, entries = load_catalog(args.catalog_path)
    if args.only_category:
        entries = [e for e in entries if e.category == str(args.only_category).strip().lower()]
    if args.only_risk:
        entries = [e for e in entries if e.risk_level == str(args.only_risk).strip().lower()]

    catalog = Path(args.catalog_path).resolve()
    repo_root = Path.cwd()
    ledger_path = default_ledger_path(repo_root)
    ledger = load_ledger(ledger_path)

    results = []
    failed = 0
    for entry in entries:
        resolved = replace(entry, script_path=_resolve_script_path(catalog, entry.script_path))
        result = run_script_contract(
            script=resolved,
            catalog_dir=Path("."),
            mode="Detect",
            what_if_only=True,
            timeout_seconds=int(args.timeout_seconds),
            engine=args.engine,
        )
        run_id = f"{_utc_tag()}-{entry.id.lower()}"
        append_run(ledger, result, run_id=run_id)
        run_data = {
            "run_id": run_id,
            "script_id": entry.id,
            "exit_code": result.exit_code,
            "duration_ms": result.duration_ms,
            "contract_errors": result.contract_errors,
            "output_json": result.output_json,
        }
        _write_run_artifact(repo_root, run_data)
        if result.contract_errors:
            failed += 1
        results.append(run_data)

    save_ledger(ledger_path, ledger)
    summary = {"total": len(results), "failed": failed, "results": results}
    latest = repo_root / ".artifacts" / "script-validation" / "latest-summary.json"
    latest.parent.mkdir(parents=True, exist_ok=True)
    latest.write_text(json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 1 if failed else 0


def _run_status(args: argparse.Namespace) -> int:
    _, entries = load_catalog(args.catalog_path)
    repo_root = Path.cwd()
    ledger_path = default_ledger_path(repo_root)
    ledger = load_ledger(ledger_path)
    scripts = ledger.get("scripts", {})

    rows = []
    validated = 0
    for entry in entries:
        item = scripts.get(entry.id, {})
        row = {
            "script_id": entry.id,
            "status": item.get("status", "pending"),
            "validated_local": bool(item.get("validated_local", False)),
            "last_run_at": item.get("last_run_at"),
        }
        if row["validated_local"]:
            validated += 1
        rows.append(row)
    print(json.dumps({"total": len(rows), "validated_local": validated, "scripts": rows}, indent=2))
    return 0


def _run_mark_validated(args: argparse.Namespace) -> int:
    _, entries = load_catalog(args.catalog_path)
    _entry_by_id(entries, args.script_id)
    repo_root = Path.cwd()
    ledger_path = default_ledger_path(repo_root)
    ledger = load_ledger(ledger_path)
    mark_validated(ledger, script_id=args.script_id, notes=args.notes or "")
    save_ledger(ledger_path, ledger)
    print(
        json.dumps(
            {
                "ok": True,
                "script_id": args.script_id,
                "status": "validated_local",
                "ledger": str(ledger_path),
            },
            indent=2,
        )
    )
    return 0


def _run_publish(args: argparse.Namespace) -> int:
    _, entries = load_catalog(args.catalog_path)
    selected: list[ScriptCatalogEntry]
    if args.script_id:
        selected = [_entry_by_id(entries, args.script_id)]
    elif args.all_validated:
        ledger = load_ledger(default_ledger_path(Path.cwd()))
        valid = {
            sid for sid, meta in ledger.get("scripts", {}).items() if meta.get("validated_local")
        }
        selected = [e for e in entries if e.id in valid]
    else:
        raise ValueError("either --script-id or --all-validated is required")

    client = ScriptLibraryClient(
        base_url=args.cp_base_url,
        admin_key=args.cp_admin_key,
        tenant_id=args.tenant_id,
    )

    catalog = Path(args.catalog_path).resolve()
    results = []
    failed = 0
    for entry in selected:
        path = _resolve_script_path(catalog, entry.script_path)
        body = path.read_text(encoding="utf-8")
        try:
            res = publish_script_entry(
                client=client,
                entry=entry,
                script_body=body,
                dry_run=bool(args.dry_run),
            )
            results.append(asdict(res))
        except Exception as exc:
            failed += 1
            results.append({"script_id": entry.id, "error": str(exc)})
    print(json.dumps({"total": len(selected), "failed": failed, "results": results}, indent=2))
    return 1 if failed else 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="baseliner-script-validator")
    sub = parser.add_subparsers(dest="command", required=True)

    lint_cat = sub.add_parser("lint-catalog", help="Validate script catalog schema")
    lint_cat.add_argument("--catalog-path", required=True, help="Path to catalog YAML")

    lint_scripts = sub.add_parser("lint-scripts", help="Lint scripts referenced by catalog")
    lint_scripts.add_argument("--catalog-path", required=True, help="Path to catalog YAML")
    lint_scripts.add_argument(
        "--engine",
        default="auto",
        choices=["auto", "powershell", "pwsh"],
        help="PowerShell engine for parser check",
    )

    v_contract = sub.add_parser("validate-contract", help="Run contract check for one script")
    v_contract.add_argument("--catalog-path", required=True, help="Path to catalog YAML")
    v_contract.add_argument("--script-id", required=True, help="Script ID")
    v_contract.add_argument("--mode", default="Detect", choices=["Detect", "Apply"])
    v_contract.add_argument("--no-what-if", action="store_true", help="Disable -WhatIfOnly")
    v_contract.add_argument("--timeout-seconds", type=int, default=300)
    v_contract.add_argument(
        "--engine",
        default="auto",
        choices=["auto", "powershell", "pwsh"],
        help="PowerShell engine for execution",
    )

    v_catalog = sub.add_parser("validate-catalog", help="Run contract check for catalog scripts")
    v_catalog.add_argument("--catalog-path", required=True, help="Path to catalog YAML")
    v_catalog.add_argument("--only-category", help="Filter category")
    v_catalog.add_argument("--only-risk", help="Filter risk level")
    v_catalog.add_argument("--timeout-seconds", type=int, default=300)
    v_catalog.add_argument(
        "--engine",
        default="auto",
        choices=["auto", "powershell", "pwsh"],
        help="PowerShell engine for execution",
    )

    status = sub.add_parser("status", help="Show local validation status")
    status.add_argument("--catalog-path", required=True, help="Path to catalog YAML")

    mark = sub.add_parser("mark-validated", help="Mark one script validated in local ledger")
    mark.add_argument("--catalog-path", required=True, help="Path to catalog YAML")
    mark.add_argument("--script-id", required=True)
    mark.add_argument("--notes", default="")

    publish = sub.add_parser("publish", help="Publish scripts to script library API")
    publish.add_argument("--catalog-path", required=True, help="Path to catalog YAML")
    publish.add_argument("--cp-base-url", required=True, help="Baseliner API base URL")
    publish.add_argument("--cp-admin-key", required=True, help="Admin key")
    publish.add_argument("--tenant-id", help="Optional tenant id header")
    publish.add_argument("--script-id", help="Publish one script id")
    publish.add_argument(
        "--all-validated", action="store_true", help="Publish all validated in ledger"
    )
    publish.add_argument("--dry-run", action="store_true")

    args = parser.parse_args(argv)

    if args.command == "lint-catalog":
        return _run_lint_catalog(args)
    if args.command == "lint-scripts":
        return _run_lint_scripts(args)
    if args.command == "validate-contract":
        return _run_validate_contract(args)
    if args.command == "validate-catalog":
        return _run_validate_catalog(args)
    if args.command == "status":
        return _run_status(args)
    if args.command == "mark-validated":
        return _run_mark_validated(args)
    if args.command == "publish":
        return _run_publish(args)
    return 0
