from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from baseliner_agent.reporting import truncate
from baseliner_agent.winget import (
    WingetResolutionDiagnostics,
    resolve_winget_with_diagnostics,
    winget_resolution_actionable_message,
    winget_resolution_to_dict,
)


@dataclass
class WingetBootstrapConfig:
    mode: str = "admin_approve"
    url: str | None = None
    sha256: str | None = None
    local_path: str | None = None
    allow_insecure: bool = False


@dataclass
class WingetBootstrapPlan:
    source_url: str | None
    local_path: str | None
    expected_sha256: str | None
    allow_insecure: bool
    signature_required: bool
    download_command: str | None
    hash_command: str
    signature_command: str
    install_commands: list[str]
    validate_commands: list[str]
    dependencies: list[str]
    notes: list[str]


_BOOTSTRAP_CONFIG: WingetBootstrapConfig | None = None


def configure_winget_bootstrap(cfg: WingetBootstrapConfig | None) -> None:
    global _BOOTSTRAP_CONFIG
    _BOOTSTRAP_CONFIG = cfg


def _diag_verbose() -> bool:
    raw = (os.environ.get("BASELINER_WINGET_DIAGNOSTICS_VERBOSE") or "").strip().lower()
    return raw in {"1", "true", "yes", "y", "on"}


def _normalize_mode(mode: str | None) -> str:
    raw = (mode or "").strip().lower()
    if raw in {"never", "admin_approve", "always"}:
        return raw
    return "admin_approve"


def _get_config() -> WingetBootstrapConfig:
    if _BOOTSTRAP_CONFIG is not None:
        return _BOOTSTRAP_CONFIG
    return WingetBootstrapConfig()


def _default_bootstrap_dir() -> Path:
    programdata = os.environ.get("ProgramData") or r"C:\ProgramData"
    return Path(programdata) / "Baseliner" / "winget-bootstrap"


def _sanitize_filename(name: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", name or "")
    return safe or "DesktopAppInstaller.msixbundle"


def _run_powershell(command: str, *, timeout_s: int) -> tuple[int, str, str]:
    args = [
        "powershell.exe",
        "-NoProfile",
        "-NonInteractive",
        "-ExecutionPolicy",
        "Bypass",
        "-Command",
        command,
    ]
    try:
        cp = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            shell=False,
        )
        return int(cp.returncode), cp.stdout or "", cp.stderr or ""
    except subprocess.TimeoutExpired:
        return 124, "", f"timeout after {timeout_s}s"
    except FileNotFoundError as e:
        return 127, "", str(e)
    except OSError as e:
        return 1, "", f"oserror running powershell (winerror={getattr(e, 'winerror', None)}): {e}"


def _truncate_output(text: str, *, verbose: bool) -> str:
    max_len = 6000 if verbose else 2000
    return truncate(text, max_len=max_len)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def needs_winget_bootstrap(
    diag: WingetResolutionDiagnostics | None = None,
) -> tuple[bool, WingetResolutionDiagnostics]:
    if diag is None:
        diag = resolve_winget_with_diagnostics()
    return diag.resolved_path is None, diag


def plan_winget_bootstrap(
    cfg: WingetBootstrapConfig | None = None,
    *,
    local_path_override: str | None = None,
) -> WingetBootstrapPlan:
    cfg = cfg or _get_config()
    source_url = cfg.url
    local_path = local_path_override or cfg.local_path
    expected_sha256 = cfg.sha256
    allow_insecure = bool(cfg.allow_insecure)
    signature_required = not allow_insecure

    download_cmd = None
    if source_url:
        download_cmd = (
            f"Invoke-WebRequest -UseBasicParsing -Uri '{source_url}' -OutFile '<download_path>'"
        )

    hash_cmd = "Get-FileHash -Algorithm SHA256 -Path '<package_path>'"
    sig_cmd = "Get-AuthenticodeSignature -FilePath '<package_path>'"

    install_cmds = [
        "Add-AppxPackage -Path '<package_path>' -AllUsers",
    ]
    validate_cmds = [
        "winget --info",
    ]
    deps: list[str] = []
    notes: list[str] = [
        "If Add-AppxPackage fails, manual provisioning or msixbundle extraction may be required.",
    ]

    return WingetBootstrapPlan(
        source_url=source_url,
        local_path=local_path,
        expected_sha256=expected_sha256,
        allow_insecure=allow_insecure,
        signature_required=signature_required,
        download_command=download_cmd,
        hash_command=hash_cmd,
        signature_command=sig_cmd,
        install_commands=install_cmds,
        validate_commands=validate_cmds,
        dependencies=deps,
        notes=notes,
    )


def execute_winget_bootstrap(
    *,
    cfg: WingetBootstrapConfig | None = None,
    plan: WingetBootstrapPlan | None = None,
    allow_execute: bool = False,
) -> dict[str, Any]:
    cfg = cfg or _get_config()
    mode = _normalize_mode(cfg.mode)
    verbose = _diag_verbose()

    diag = resolve_winget_with_diagnostics()
    needed = diag.resolved_path is None
    if not needed:
        return {
            "mode": mode,
            "needed": False,
            "attempted": False,
            "success": True,
            "plan": asdict(plan or plan_winget_bootstrap(cfg)),
            "resolution": winget_resolution_to_dict(diag),
        }

    plan = plan or plan_winget_bootstrap(cfg)
    if not allow_execute or mode != "always":
        return {
            "mode": mode,
            "needed": True,
            "attempted": False,
            "success": False,
            "status": "pending_approval" if mode == "admin_approve" else "skipped",
            "plan": asdict(plan),
            "resolution": winget_resolution_to_dict(diag),
            "actionable_message": winget_resolution_actionable_message(diag),
        }

    source_url = plan.source_url
    local_path = plan.local_path
    expected_sha256 = (plan.expected_sha256 or "").lower()

    if not source_url and not local_path:
        return {
            "mode": mode,
            "needed": True,
            "attempted": True,
            "success": False,
            "error": "No bootstrap URL or local path configured.",
            "plan": asdict(plan),
        }

    if not expected_sha256 and not plan.allow_insecure:
        return {
            "mode": mode,
            "needed": True,
            "attempted": True,
            "success": False,
            "error": "SHA256 required for winget bootstrap unless allow_insecure=true.",
            "plan": asdict(plan),
        }

    work_dir = _default_bootstrap_dir()
    work_dir.mkdir(parents=True, exist_ok=True)

    if source_url:
        name = _sanitize_filename(Path(source_url).name)
        target_path = work_dir / name
        download_cmd = (
            f"Invoke-WebRequest -UseBasicParsing -Uri '{source_url}' -OutFile '{target_path}'"
        )
        d_code, d_out, d_err = _run_powershell(download_cmd, timeout_s=300)
        download = {
            "command": download_cmd,
            "exit_code": d_code,
            "stdout": _truncate_output(d_out, verbose=verbose),
            "stderr": _truncate_output(d_err, verbose=verbose),
        }
        if d_code != 0:
            return {
                "mode": mode,
                "needed": True,
                "attempted": True,
                "success": False,
                "plan": asdict(plan),
                "download": download,
                "error": "Failed to download DesktopAppInstaller package.",
            }
        package_path = target_path
    else:
        package_path = Path(local_path or "")
        download = None

    if not package_path.exists():
        return {
            "mode": mode,
            "needed": True,
            "attempted": True,
            "success": False,
            "plan": asdict(plan),
            "download": download,
            "error": f"Bootstrap package not found at {package_path}",
        }

    actual_sha256 = _sha256_file(package_path).lower()
    hash_ok = expected_sha256 == actual_sha256 if expected_sha256 else False
    if not hash_ok and not plan.allow_insecure:
        return {
            "mode": mode,
            "needed": True,
            "attempted": True,
            "success": False,
            "plan": asdict(plan),
            "download": download,
            "hash": {
                "expected": expected_sha256,
                "actual": actual_sha256,
            },
            "error": "SHA256 verification failed for bootstrap package.",
        }

    sig_cmd = (
        "Get-AuthenticodeSignature -FilePath "
        f"'{package_path}' | Select-Object Status,StatusMessage | ConvertTo-Json -Compress"
    )
    s_code, s_out, s_err = _run_powershell(sig_cmd, timeout_s=120)
    sig_payload: dict[str, Any] = {
        "command": sig_cmd,
        "exit_code": s_code,
        "stdout": _truncate_output(s_out, verbose=verbose),
        "stderr": _truncate_output(s_err, verbose=verbose),
        "status": None,
    }
    sig_ok = False
    if s_code == 0:
        try:
            parsed = json.loads(s_out)
            status = parsed.get("Status")
            sig_payload["status"] = status
            sig_ok = status == "Valid"
        except Exception:
            sig_ok = False
    if not sig_ok and not plan.allow_insecure:
        return {
            "mode": mode,
            "needed": True,
            "attempted": True,
            "success": False,
            "plan": asdict(plan),
            "download": download,
            "hash": {
                "expected": expected_sha256,
                "actual": actual_sha256,
            },
            "signature": sig_payload,
            "error": "Authenticode signature validation failed for bootstrap package.",
        }

    install_cmd = f"Add-AppxPackage -Path '{package_path}' -AllUsers"
    i_code, i_out, i_err = _run_powershell(install_cmd, timeout_s=600)
    install = {
        "command": install_cmd,
        "exit_code": i_code,
        "stdout": _truncate_output(i_out, verbose=verbose),
        "stderr": _truncate_output(i_err, verbose=verbose),
    }
    if i_code != 0:
        return {
            "mode": mode,
            "needed": True,
            "attempted": True,
            "success": False,
            "plan": asdict(plan),
            "download": download,
            "hash": {
                "expected": expected_sha256,
                "actual": actual_sha256,
            },
            "signature": sig_payload,
            "install": install,
            "error": "Add-AppxPackage failed; manual provisioning may be required.",
        }

    return {
        "mode": mode,
        "needed": True,
        "attempted": True,
        "success": True,
        "plan": asdict(plan),
        "download": download,
        "hash": {
            "expected": expected_sha256,
            "actual": actual_sha256,
        },
        "signature": sig_payload,
        "install": install,
    }
