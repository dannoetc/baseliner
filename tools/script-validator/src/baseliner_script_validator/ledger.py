from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .models import ScriptCommandResult


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def default_ledger_path(repo_root: Path) -> Path:
    return repo_root / ".artifacts" / "script-validation" / "ledger.json"


def load_ledger(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {
            "schema_version": "1",
            "updated_at": None,
            "scripts": {},
            "runs": [],
        }
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("ledger root must be object")
    if "scripts" not in data or not isinstance(data["scripts"], dict):
        data["scripts"] = {}
    if "runs" not in data or not isinstance(data["runs"], list):
        data["runs"] = []
    return data


def save_ledger(path: Path, ledger: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    ledger["updated_at"] = _utcnow()
    path.write_text(json.dumps(ledger, indent=2, sort_keys=True), encoding="utf-8")


def append_run(ledger: dict[str, Any], result: ScriptCommandResult, *, run_id: str) -> None:
    runs = ledger.setdefault("runs", [])
    runs.append(
        {
            "run_id": run_id,
            "script_id": result.script_id,
            "exit_code": result.exit_code,
            "duration_ms": result.duration_ms,
            "contract_errors": list(result.contract_errors),
            "ts": _utcnow(),
        }
    )
    if len(runs) > 2000:
        del runs[:-2000]

    scripts = ledger.setdefault("scripts", {})
    status = "failed" if result.contract_errors else "passed"
    existing = scripts.get(result.script_id, {})
    scripts[result.script_id] = {
        "last_run_id": run_id,
        "last_run_at": _utcnow(),
        "last_exit_code": result.exit_code,
        "last_contract_errors": list(result.contract_errors),
        "status": status,
        "validated_local": bool(existing.get("validated_local", False)),
        "notes": str(existing.get("notes", "")),
    }


def mark_validated(ledger: dict[str, Any], *, script_id: str, notes: str) -> None:
    scripts = ledger.setdefault("scripts", {})
    cur = scripts.get(script_id, {})
    cur["validated_local"] = True
    cur["status"] = "validated_local"
    cur["notes"] = notes
    cur["validated_at"] = _utcnow()
    scripts[script_id] = cur
