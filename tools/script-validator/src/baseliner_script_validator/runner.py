from __future__ import annotations

import json
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

from .contracts import validate_exit_code, validate_output_contract
from .models import ScriptCatalogEntry, ScriptCommandResult


def resolve_engine(engine: str = "auto") -> str:
    val = (engine or "auto").strip().lower()
    if val in {"powershell", "pwsh"}:
        return val
    if shutil.which("powershell"):
        return "powershell"
    if shutil.which("pwsh"):
        return "pwsh"
    raise RuntimeError("No PowerShell engine found on PATH (powershell or pwsh)")


def _try_parse_json(stdout: str) -> dict[str, Any] | None:
    text = (stdout or "").strip()
    if not text:
        return None
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        pass

    # tolerate accidental non-JSON prelude by scanning final object line.
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    for candidate in reversed(lines):
        if not candidate.startswith("{"):
            continue
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            continue
    return None


def run_script_contract(
    *,
    script: ScriptCatalogEntry,
    catalog_dir: Path,
    mode: str = "Detect",
    what_if_only: bool = True,
    timeout_seconds: int = 300,
    engine: str = "auto",
) -> ScriptCommandResult:
    ps = resolve_engine(engine)
    script_path = (catalog_dir / script.script_path).resolve()
    cmd = [
        ps,
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(script_path),
        "-Mode",
        mode,
    ]
    if what_if_only:
        cmd.append("-WhatIfOnly")

    started = time.perf_counter()
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_seconds, check=False)
    duration_ms = int((time.perf_counter() - started) * 1000)

    payload = _try_parse_json(proc.stdout)
    errors = []
    errors.extend(validate_exit_code(int(proc.returncode)))
    errors.extend(validate_output_contract(payload))

    return ScriptCommandResult(
        script_id=script.id,
        command=cmd,
        exit_code=int(proc.returncode),
        duration_ms=duration_ms,
        stdout=proc.stdout,
        stderr=proc.stderr,
        output_json=payload,
        contract_errors=errors,
    )
