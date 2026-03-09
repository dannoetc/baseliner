from __future__ import annotations

import ctypes
import json
import os
import re
import shutil
import subprocess
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Optional

from baseliner_agent.reporting import truncate


@dataclass
class WingetResult:
    exit_code: int
    stdout: str
    stderr: str


_WINGET_PATH: str | None = None
_WINGET_DIAGNOSTICS_VERBOSE: bool | None = None

_DEFAULT_MSSTORE_REGION = "US"

_WINGET_LIST_NO_MATCH = 0x8A150014
_WINGET_LIST_NO_MATCH_TEXT = "No installed package found matching input criteria."

# winget show: "No package found matching input criteria."
_WINGET_SHOW_NO_MATCH_RE = re.compile(
    r"(no package found matching input criteria|found no package matching input criteria|no package found)",
    re.IGNORECASE,
)

# Prefer these sources for preflight. We try winget first (fast/quiet), then msstore.
_PREFLIGHT_SOURCES: list[str] = ["winget", "msstore"]

# Exit code used when we kill a hanging winget process.
_WINGET_TIMEOUT_EXIT = 124

# Reasonable defaults. Handlers can pass custom timeouts per-resource.
_DEFAULT_SHOW_TIMEOUT_S = 60
_DEFAULT_LIST_TIMEOUT_S = 60
_DEFAULT_REMEDIATE_TIMEOUT_S = 900


def configure_winget(path: str | None) -> None:
    global _WINGET_PATH
    path = (path or "").strip()
    _WINGET_PATH = path or None


def configure_winget_diagnostics(verbose: bool | None) -> None:
    global _WINGET_DIAGNOSTICS_VERBOSE
    if verbose is None:
        _WINGET_DIAGNOSTICS_VERBOSE = None
        return
    _WINGET_DIAGNOSTICS_VERBOSE = bool(verbose)


def _diag_verbose() -> bool:
    if _WINGET_DIAGNOSTICS_VERBOSE is not None:
        return _WINGET_DIAGNOSTICS_VERBOSE
    raw = (os.environ.get("BASELINER_WINGET_DIAGNOSTICS_VERBOSE") or "").strip().lower()
    if raw in {"1", "true", "yes", "y", "on"}:
        return True
    if raw in {"0", "false", "no", "n", "off"}:
        return False
    return False


def _is_system_context() -> bool:
    u = (os.environ.get("USERNAME") or "").lower()
    dom = (os.environ.get("USERDOMAIN") or "").lower()
    prof = (os.environ.get("USERPROFILE") or "").lower()
    if u == "system":
        return True
    if dom in ("nt authority",) and u == "system":
        return True
    if "systemprofile" in prof:
        return True
    return False


def _looks_like_user_windowsapps_alias(p: Path) -> bool:
    s = str(p).lower().replace("/", "\\")
    return "\\appdata\\local\\microsoft\\windowsapps\\winget.exe" in s and "\\users\\" in s


def _parse_version_tuple(s: str) -> tuple[int, ...]:
    out: list[int] = []
    for part in s.split("."):
        try:
            out.append(int(part))
        except Exception:
            out.append(0)
    return tuple(out)


def _candidate_version_from_path(p: Path) -> tuple[int, ...]:
    parent = p.parent.name
    m = re.search(r"Microsoft\.DesktopAppInstaller_(\d+(?:\.\d+)+)_", parent)
    if not m:
        return (0,)
    return _parse_version_tuple(m.group(1))


def _resolve_winget_via_appx_powershell() -> Optional[str]:
    try:
        cmd = [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-Command",
            (
                "$p = Get-AppxPackage -AllUsers Microsoft.DesktopAppInstaller "
                "| Sort-Object Version -Descending | Select-Object -First 1; "
                "if ($p -and $p.InstallLocation) { "
                "  $w = Join-Path $p.InstallLocation 'winget.exe'; "
                "  if (Test-Path $w) { Write-Output $w } "
                "}"
            ),
        ]
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=30, shell=False)
        out = (p.stdout or "").strip()
        if out and Path(out).exists():
            return out
    except Exception:
        pass
    return None


@dataclass
class WingetResolutionAttempt:
    candidate_path: str
    source: str
    exists: bool
    skipped_reason: str | None = None
    exec_test_ran: bool = False
    exec_test_exit_code: int | None = None
    exec_test_stdout: str | None = None
    exec_test_stderr: str | None = None
    timing_ms: int | None = None


@dataclass
class WingetResolutionDiagnostics:
    resolved_path: str | None
    attempts: list[WingetResolutionAttempt]
    final_error: str | None
    system_context: bool
    configured_path: str | None
    scan_details: dict[str, Any] | None = None
    verbose: bool = False


def _truncate_diag(text: str | None, *, verbose: bool) -> str:
    if text is None:
        return ""
    max_len = 2000 if verbose else 600
    return truncate(text, max_len=max_len)


def _run_exec_test(path: str, *, timeout_s: int, verbose: bool) -> WingetResolutionAttempt:
    start = time.monotonic()
    exit_code: int | None = None
    stdout = ""
    stderr = ""
    try:
        cp = subprocess.run(
            [path, "--version"],
            capture_output=True,
            text=True,
            timeout=timeout_s,
            shell=False,
        )
        exit_code = int(cp.returncode)
        stdout = _clean_output(cp.stdout or "")
        stderr = _clean_output(cp.stderr or "")
    except subprocess.TimeoutExpired:
        exit_code = _WINGET_TIMEOUT_EXIT
        stderr = f"timeout after {timeout_s}s"
    except FileNotFoundError as e:
        exit_code = 127
        stderr = str(e)
    except OSError as e:
        exit_code = 1
        stderr = f"oserror running winget (winerror={getattr(e, 'winerror', None)}): {e}"
    elapsed = int((time.monotonic() - start) * 1000)
    return WingetResolutionAttempt(
        candidate_path=path,
        source="exec_test",
        exists=True,
        exec_test_ran=True,
        exec_test_exit_code=exit_code,
        exec_test_stdout=_truncate_diag(stdout, verbose=verbose),
        exec_test_stderr=_truncate_diag(stderr, verbose=verbose),
        timing_ms=elapsed,
    )


def resolve_winget_with_diagnostics() -> WingetResolutionDiagnostics:
    attempts: list[WingetResolutionAttempt] = []
    scan_details: dict[str, Any] | None = None
    verbose = _diag_verbose()
    configured_path = _WINGET_PATH
    system_context = _is_system_context()

    def _add_attempt(attempt: WingetResolutionAttempt) -> None:
        attempts.append(attempt)

    def _maybe_resolve(path: str, source: str) -> Optional[str]:
        exists = Path(path).exists()
        attempt = WingetResolutionAttempt(
            candidate_path=str(path),
            source=source,
            exists=exists,
        )
        if exists:
            test = _run_exec_test(path, timeout_s=5, verbose=verbose)
            attempt.exec_test_ran = True
            attempt.exec_test_exit_code = test.exec_test_exit_code
            attempt.exec_test_stdout = test.exec_test_stdout
            attempt.exec_test_stderr = test.exec_test_stderr
            attempt.timing_ms = test.timing_ms
            _add_attempt(attempt)
            if test.exec_test_exit_code == 0:
                return path
        else:
            attempt.skipped_reason = "path_missing"
            _add_attempt(attempt)
        return None

    if configured_path:
        cfg_path = Path(configured_path)
        if system_context and _looks_like_user_windowsapps_alias(cfg_path):
            _add_attempt(
                WingetResolutionAttempt(
                    candidate_path=str(cfg_path),
                    source="configured_path",
                    exists=cfg_path.exists(),
                    skipped_reason=("per-user WindowsApps alias is invalid under SYSTEM"),
                )
            )
        else:
            resolved = _maybe_resolve(str(cfg_path), "configured_path")
            if resolved:
                return WingetResolutionDiagnostics(
                    resolved_path=resolved,
                    attempts=attempts,
                    final_error=None,
                    system_context=system_context,
                    configured_path=configured_path,
                    scan_details=scan_details,
                    verbose=verbose,
                )
        final_error = _build_winget_resolution_error(attempts, system_context)
        return WingetResolutionDiagnostics(
            resolved_path=None,
            attempts=attempts,
            final_error=final_error,
            system_context=system_context,
            configured_path=configured_path,
            scan_details=scan_details,
            verbose=verbose,
        )

    found = shutil.which("winget")
    if found:
        resolved = _maybe_resolve(found, "which")
        if resolved:
            return WingetResolutionDiagnostics(
                resolved_path=resolved,
                attempts=attempts,
                final_error=None,
                system_context=system_context,
                configured_path=configured_path,
                scan_details=scan_details,
                verbose=verbose,
            )
    else:
        _add_attempt(
            WingetResolutionAttempt(
                candidate_path="winget",
                source="which",
                exists=False,
                skipped_reason="not_in_path",
            )
        )

    local_appdata = os.environ.get("LOCALAPPDATA")
    if local_appdata:
        alias_path = Path(local_appdata) / "Microsoft" / "WindowsApps" / "winget.exe"
        if system_context and _looks_like_user_windowsapps_alias(alias_path):
            _add_attempt(
                WingetResolutionAttempt(
                    candidate_path=str(alias_path),
                    source="localappdata_alias",
                    exists=alias_path.exists(),
                    skipped_reason=("per-user WindowsApps alias is invalid under SYSTEM"),
                )
            )
        else:
            resolved = _maybe_resolve(str(alias_path), "localappdata_alias")
            if resolved:
                return WingetResolutionDiagnostics(
                    resolved_path=resolved,
                    attempts=attempts,
                    final_error=None,
                    system_context=system_context,
                    configured_path=configured_path,
                    scan_details=scan_details,
                    verbose=verbose,
                )

    program_files = os.environ.get("ProgramFiles") or r"C:\Program Files"
    windowsapps = Path(program_files) / "WindowsApps"
    windowsapps_matches: list[Path] = []
    windowsapps_error: str | None = None
    try:
        if windowsapps.exists():
            patterns = [
                "Microsoft.DesktopAppInstaller_*_x64__8wekyb3d8bbwe/winget.exe",
                "Microsoft.DesktopAppInstaller_*_neutral__8wekyb3d8bbwe/winget.exe",
                "Microsoft.DesktopAppInstaller_*__8wekyb3d8bbwe/winget.exe",
            ]
            for pat in patterns:
                windowsapps_matches.extend(windowsapps.glob(pat))
            if verbose:
                scan_details = {
                    "windowsapps_root": str(windowsapps),
                    "patterns": patterns,
                    "matches": [str(p) for p in windowsapps_matches],
                }
            else:
                scan_details = {
                    "windowsapps_root": str(windowsapps),
                    "match_count": len(windowsapps_matches),
                }
    except Exception as e:
        windowsapps_error = str(e)
        scan_details = {
            "windowsapps_root": str(windowsapps),
            "error": truncate(str(e), max_len=500),
        }

    if windowsapps_matches:
        windowsapps_matches = [p for p in windowsapps_matches if p.exists()]
        windowsapps_matches.sort(key=_candidate_version_from_path, reverse=True)
        for candidate in windowsapps_matches:
            resolved = _maybe_resolve(str(candidate), "windowsapps_glob")
            if resolved:
                return WingetResolutionDiagnostics(
                    resolved_path=resolved,
                    attempts=attempts,
                    final_error=None,
                    system_context=system_context,
                    configured_path=configured_path,
                    scan_details=scan_details,
                    verbose=verbose,
                )
    else:
        _add_attempt(
            WingetResolutionAttempt(
                candidate_path=str(windowsapps),
                source="windowsapps_glob",
                exists=windowsapps.exists(),
                skipped_reason=windowsapps_error or "no_matching_packages",
            )
        )

    ps_path: str | None = None
    ps_stdout = ""
    ps_stderr = ""
    ps_exit = None
    ps_start = time.monotonic()
    try:
        cmd = [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-Command",
            (
                "$p = Get-AppxPackage -AllUsers Microsoft.DesktopAppInstaller "
                "| Sort-Object Version -Descending | Select-Object -First 1; "
                "if ($p -and $p.InstallLocation) { "
                "  $w = Join-Path $p.InstallLocation 'winget.exe'; "
                "  if (Test-Path $w) { Write-Output $w } "
                "}"
            ),
        ]
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=30, shell=False)
        ps_exit = int(p.returncode)
        ps_stdout = (p.stdout or "").strip()
        ps_stderr = (p.stderr or "").strip()
        if ps_stdout and Path(ps_stdout).exists():
            ps_path = ps_stdout
    except Exception as e:
        ps_exit = 1
        ps_stderr = str(e)

    ps_elapsed = int((time.monotonic() - ps_start) * 1000)
    if ps_path:
        attempt = WingetResolutionAttempt(
            candidate_path=ps_path,
            source="appx_powershell_probe",
            exists=True,
            exec_test_ran=True,
            exec_test_exit_code=ps_exit,
            exec_test_stdout=_truncate_diag(ps_stdout, verbose=verbose),
            exec_test_stderr=_truncate_diag(ps_stderr, verbose=verbose),
            timing_ms=ps_elapsed,
        )
        attempts.append(attempt)
        resolved = _maybe_resolve(ps_path, "appx_powershell_probe")
        if resolved:
            return WingetResolutionDiagnostics(
                resolved_path=resolved,
                attempts=attempts,
                final_error=None,
                system_context=system_context,
                configured_path=configured_path,
                scan_details=scan_details,
                verbose=verbose,
            )
    else:
        attempts.append(
            WingetResolutionAttempt(
                candidate_path=ps_stdout or "",
                source="appx_powershell_probe",
                exists=False,
                skipped_reason="no_appx_package_found",
                exec_test_ran=True,
                exec_test_exit_code=ps_exit,
                exec_test_stdout=_truncate_diag(ps_stdout, verbose=verbose),
                exec_test_stderr=_truncate_diag(ps_stderr, verbose=verbose),
                timing_ms=ps_elapsed,
            )
        )

    final_error = _build_winget_resolution_error(attempts, system_context)
    return WingetResolutionDiagnostics(
        resolved_path=None,
        attempts=attempts,
        final_error=final_error,
        system_context=system_context,
        configured_path=configured_path,
        scan_details=scan_details,
        verbose=verbose,
    )


def _build_winget_resolution_error(
    attempts: list[WingetResolutionAttempt], system_context: bool
) -> str:
    for attempt in attempts:
        if attempt.source == "configured_path" and attempt.skipped_reason == "path_missing":
            return "Configured winget_path does not exist"
        if (
            attempt.source == "configured_path"
            and attempt.skipped_reason
            and "WindowsApps alias" in attempt.skipped_reason
        ):
            return "Configured winget_path points to a per-user WindowsApps alias (invalid under SYSTEM)"

    for attempt in attempts:
        if attempt.source == "windowsapps_glob" and attempt.skipped_reason:
            if (
                "denied" in attempt.skipped_reason.lower()
                or "access" in attempt.skipped_reason.lower()
            ):
                return "Permission denied to WindowsApps; run as admin or adjust ACLs"

    if system_context:
        return (
            "DesktopAppInstaller missing or not provisioned for SYSTEM; "
            "install/provision Microsoft.DesktopAppInstaller and configure winget_path"
        )
    return "winget.exe not found in PATH or WindowsApps"


def winget_resolution_summary(diag: WingetResolutionDiagnostics) -> str:
    """
    Returns a one-line summary of winget resolution diagnostics.
    Format: "winget resolution: system_context=True; configured_path=/path; attempts=5"
    """
    parts = [
        f"system_context={diag.system_context}",
        f"configured_path={diag.configured_path or '(none)'}",
        f"attempts={len(diag.attempts)}",
        f"resolved={diag.resolved_path is not None}",
    ]
    return f"winget resolution: {'; '.join(parts)}"


def winget_resolution_actionable_message(diag: WingetResolutionDiagnostics) -> str:
    """
    Produces a concise, actionable error message for winget resolution failure.
    Handles special cases:
    - Configured path missing: explicitly names the path and says it doesn't exist.
    - Per-user WindowsApps alias under SYSTEM: suggests alternatives.
    - Generic failures: includes attempt summary and final_error if available.
    """
    if diag.resolved_path:
        return ""

    # Case 1: Configured path exists but is per-user WindowsApps under SYSTEM
    for attempt in diag.attempts:
        if attempt.source == "configured_path":
            if (
                attempt.skipped_reason
                and "WindowsApps alias" in attempt.skipped_reason
                and diag.system_context
            ):
                path = attempt.candidate_path
                return (
                    f"Configured winget_path '{path}' is a per-user WindowsApps alias, "
                    f"which is invalid under SYSTEM context. "
                    f"Point winget_path to real install in Program Files\\WindowsApps "
                    f"or provision DesktopAppInstaller."
                )
            # Case 2: Configured path missing
            if attempt.skipped_reason == "path_missing":
                path = attempt.candidate_path
                return f"Configured winget_path '{path}' does not exist."

    # Case 3: Generic fallback using final_error
    if diag.final_error:
        return diag.final_error

    return "winget resolution failed (no details available)"


def winget_resolution_to_dict(diag: WingetResolutionDiagnostics) -> dict[str, Any]:
    return {
        "resolved_path": diag.resolved_path,
        "final_error": diag.final_error,
        "system_context": diag.system_context,
        "configured_path": diag.configured_path,
        "verbose": diag.verbose,
        "attempts": [asdict(a) for a in diag.attempts],
        "scan_details": diag.scan_details,
    }


def resolve_winget() -> str:
    """
    Backward-compatible wrapper around resolve_winget_with_diagnostics().
    Returns the resolved winget.exe path if found, raises RuntimeError otherwise.
    Error messages are concise and actionable, suitable for agent logs.
    """
    diag = resolve_winget_with_diagnostics()
    if diag.resolved_path:
        return diag.resolved_path

    # Build error message: actionable message + final_error details
    msg = winget_resolution_actionable_message(diag)
    if diag.final_error and diag.final_error not in msg:
        msg = f"{msg} ({diag.final_error})"

    raise RuntimeError(msg)


# ----------------------------
# Output cleanup + msstore geo
# ----------------------------

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_SPINNER_LINE_RE = re.compile(r"^\s*[-\\|/]\s*$")
_PROGRESS_HINT_RE = re.compile(r"MB\s*/\s*MB|KB\s*/\s*MB|KB\s*/\s*KB", re.IGNORECASE)
_BLOCK_CHARS_RE = re.compile(r"[█▓▒░]+")
_GARBLED_BLOCK_RE = re.compile(r"(?:Γû[êÆ]){3,}", re.IGNORECASE)

_MSSTORE_GEO_ERROR_RE = re.compile(
    r"msstore.*requires.*2-letter geographic region", re.IGNORECASE | re.DOTALL
)
_WINGET_UNINSTALL_OVERRIDE_UNSUPPORTED_RE = re.compile(
    r"argument name was not recognized.*--override", re.IGNORECASE | re.DOTALL
)

_kernel32 = None
_GetUserGeoName = None
_SetUserGeoName = None

# Only load WinDLL on Windows; skip on other platforms for CI compatibility
if os.name == "nt":
    try:
        _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
        _GetUserGeoName = getattr(_kernel32, "GetUserGeoName", None)
        _SetUserGeoName = getattr(_kernel32, "SetUserGeoName", None)

        if _GetUserGeoName:
            _GetUserGeoName.argtypes = [ctypes.c_wchar_p, ctypes.c_int]
            _GetUserGeoName.restype = ctypes.c_int

        if _SetUserGeoName:
            _SetUserGeoName.argtypes = [ctypes.c_wchar_p]
            _SetUserGeoName.restype = ctypes.c_int  # BOOL
    except Exception:
        # If WinDLL fails to load, set all to None and continue
        pass
else:
    _GetUserGeoName = None
    _SetUserGeoName = None


def _decode(b: bytes) -> str:
    if not b:
        return ""
    try:
        return b.decode("utf-8", errors="replace")
    except Exception:
        try:
            return b.decode("utf-16-le", errors="replace")
        except Exception:
            return b.decode(errors="replace")


def _clean_output(text: str) -> str:
    if not text:
        return ""

    text = _ANSI_RE.sub("", text)

    out: list[str] = []
    for raw in text.splitlines():
        line = (raw or "").rstrip()

        if not line:
            out.append("")
            continue

        if _SPINNER_LINE_RE.match(line):
            continue

        if _PROGRESS_HINT_RE.search(line) and (
            _BLOCK_CHARS_RE.search(line) or _GARBLED_BLOCK_RE.search(line)
        ):
            continue

        if (_BLOCK_CHARS_RE.search(line) or _GARBLED_BLOCK_RE.search(line)) and len(line) > 40:
            continue

        out.append(line)

    collapsed: list[str] = []
    for ln in out:
        if ln == "" and collapsed and collapsed[-1] == "":
            continue
        collapsed.append(ln)

    return "\n".join(collapsed).strip()


def _get_user_geo_name() -> Optional[str]:
    try:
        if not _GetUserGeoName:
            return None
        buf = ctypes.create_unicode_buffer(16)
        n = _GetUserGeoName(buf, len(buf))
        if n and buf.value:
            v = buf.value.strip().upper()
            if len(v) == 2:
                return v
    except Exception:
        pass
    return None


def _set_user_geo_name(code2: str) -> bool:
    try:
        if not _SetUserGeoName:
            return False
        code2 = (code2 or "").strip().upper()
        if len(code2) != 2:
            return False
        return bool(_SetUserGeoName(code2))
    except Exception:
        return False


def _ensure_msstore_region() -> None:
    current = _get_user_geo_name()
    if current and len(current) == 2:
        return

    desired = (os.environ.get("BASELINER_MSSTORE_REGION") or "").strip().upper()
    if not desired:
        desired = _DEFAULT_MSSTORE_REGION

    _set_user_geo_name(desired)


def _ensure_winget_settings_best_effort() -> None:
    try:
        local_appdata = os.environ.get("LOCALAPPDATA")
        if not local_appdata:
            return

        settings_path = (
            Path(local_appdata)
            / "Packages"
            / "Microsoft.DesktopAppInstaller_8wekyb3d8bbwe"
            / "LocalState"
            / "settings.json"
        )
        settings_path.parent.mkdir(parents=True, exist_ok=True)

        settings: dict = {}
        if settings_path.exists():
            try:
                settings = json.loads(settings_path.read_text(encoding="utf-8"))
                if not isinstance(settings, dict):
                    settings = {}
            except Exception:
                settings = {}

        changed = False
        src = settings.get("source")
        if not isinstance(src, dict):
            src = {}
        if src.get("autoUpdateIntervalInMinutes") != 0:
            src["autoUpdateIntervalInMinutes"] = 0
            settings["source"] = src
            changed = True

        if changed:
            settings_path.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    except Exception:
        return


def _taskkill_tree_best_effort(pid: int) -> None:
    """Best-effort kill process tree on Windows.

    subprocess.run(timeout) does not reliably kill child processes on Windows.
    If winget spawns installers, they can linger and keep the remediation "hung".
    """
    try:
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            capture_output=True,
            text=False,
            timeout=15,
            shell=False,
        )
    except Exception:
        return


def _run(args: list[str], timeout_s: int = _DEFAULT_REMEDIATE_TIMEOUT_S) -> WingetResult:
    if args and args[0].lower() == "winget":
        diag = resolve_winget_with_diagnostics()
        if not diag.resolved_path:
            err = diag.final_error or "winget.exe not found"
            return WingetResult(exit_code=1, stdout="", stderr=err)
        args = [diag.resolved_path, *args[1:]]

    _ensure_winget_settings_best_effort()

    # Use Popen+communicate so we can reliably kill process trees on timeout.
    try:
        p = subprocess.Popen(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            shell=False,
        )
        try:
            out_b, err_b = p.communicate(timeout=timeout_s)
        except subprocess.TimeoutExpired as te:
            # Try hard to kill winget + any spawned installers.
            _taskkill_tree_best_effort(p.pid)
            try:
                p.kill()
            except Exception:
                pass
            try:
                out_b, err_b = p.communicate(timeout=5)
            except Exception:
                out_b = getattr(te, "stdout", None) or b""
                err_b = getattr(te, "stderr", None) or b""

            stdout = _clean_output(_decode(out_b or b""))
            stderr = _clean_output(_decode(err_b or b""))
            suffix = f"\n(timeout after {timeout_s}s; killed process tree pid={p.pid})"
            return WingetResult(
                exit_code=_WINGET_TIMEOUT_EXIT,
                stdout=stdout,
                stderr=(stderr + suffix).strip(),
            )

        stdout = _clean_output(_decode(out_b or b""))
        stderr = _clean_output(_decode(err_b or b""))
        return WingetResult(exit_code=p.returncode, stdout=stdout, stderr=stderr)
    except OSError as e:
        return WingetResult(
            exit_code=1,
            stdout="",
            stderr=f"oserror running winget (winerror={getattr(e, 'winerror', None)}): {e}",
        )


def _is_list_no_match(r: WingetResult) -> bool:
    if r.exit_code == _WINGET_LIST_NO_MATCH:
        return True
    if _WINGET_LIST_NO_MATCH_TEXT.lower() in (r.stdout or "").lower():
        return True
    return False


def _maybe_fix_msstore_geo_and_retry(
    result: WingetResult, retry_args: list[str], *, timeout_s: int
) -> WingetResult:
    combined = f"{result.stdout}\n{result.stderr}"
    if _MSSTORE_GEO_ERROR_RE.search(combined):
        _ensure_msstore_region()
        return _run(retry_args, timeout_s=timeout_s)
    return result


def parse_upgrade_output(text: str) -> list[dict[str, Any]]:
    cleaned = _clean_output(text)
    if not cleaned:
        return []

    lines = [line.strip() for line in cleaned.splitlines() if line.strip()]
    if not lines:
        return []

    header_index = -1
    for idx, line in enumerate(lines):
        if all(token in line for token in ("Name", "Id", "Version", "Available", "Source")):
            header_index = idx
            break
    if header_index < 0:
        return []

    header = lines[header_index]
    id_start = header.find("Id")
    version_start = header.find("Version")
    available_start = header.find("Available")
    source_start = header.find("Source")
    if (
        id_start < 1
        or version_start <= id_start
        or available_start <= version_start
        or source_start <= available_start
    ):
        return []

    def _slice(line: str, start: int, end: int | None = None) -> str:
        if start < 0 or start >= len(line):
            return ""
        stop = len(line) if end is None or end > len(line) else end
        if stop <= start:
            return ""
        return line[start:stop].strip()

    items: list[dict[str, Any]] = []
    for line in lines[header_index + 1 :]:
        if re.fullmatch(r"-{5,}", line):
            continue
        if re.fullmatch(r"\d+\s+upgrades available\.?", line, flags=re.IGNORECASE):
            break
        title = _slice(line, 0, id_start)
        update_key = _slice(line, id_start, version_start)
        current_version = _slice(line, version_start, available_start)
        available_version = _slice(line, available_start, source_start)
        source = _slice(line, source_start)
        if not all((title, update_key, current_version, available_version, source)):
            continue
        items.append(
            {
                "update_key": update_key,
                "title": title,
                "classification": "software",
                "kb_ids": [],
                "current_version": current_version,
                "available_version": available_version,
                "reboot_required": False,
                "status": "available",
                "raw": {
                    "source": source,
                    "line": line,
                },
            }
        )
    return items


def scan_available_upgrades(
    *, winget_path: str | None = None, timeout_s: int = _DEFAULT_LIST_TIMEOUT_S
) -> tuple[list[dict[str, Any]], WingetResult]:
    exe = winget_path or "winget"
    args = [
        exe,
        "upgrade",
        "--accept-source-agreements",
        "--disable-interactivity",
    ]
    result = _run(args, timeout_s=timeout_s)
    result = _maybe_fix_msstore_geo_and_retry(result, args, timeout_s=timeout_s)
    return parse_upgrade_output(result.stdout), result


def list_package(
    package_id: str,
    *,
    source: str | None = "winget",
    timeout_s: int = _DEFAULT_LIST_TIMEOUT_S,
) -> WingetResult:
    return list_package_in_scope(
        package_id,
        source=source,
        scope="machine",
        timeout_s=timeout_s,
    )


def list_package_in_scope(
    package_id: str,
    *,
    source: str | None = "winget",
    scope: str | None = "machine",
    timeout_s: int = _DEFAULT_LIST_TIMEOUT_S,
) -> WingetResult:
    """
    Detect installed packages.

    Default behavior pins to source=winget and scope=machine (quiet + matches our install).
    If source is None, omit --source (use winget default).
    """
    args = [
        "winget",
        "list",
        "--id",
        package_id,
        "--exact",
        "--accept-source-agreements",
        "--disable-interactivity",
    ]
    scope_norm = (scope or "").strip().lower()
    if scope_norm in {"machine", "user"}:
        args.extend(["--scope", scope_norm])
    if source:
        args.extend(["--source", source])

    r = _run(args, timeout_s=timeout_s)
    r = _maybe_fix_msstore_geo_and_retry(r, args, timeout_s=timeout_s)

    if _is_list_no_match(r):
        return WingetResult(exit_code=0, stdout=r.stdout, stderr=r.stderr)
    return r


def list_packages(
    *, source: str | None = "winget", timeout_s: int = _DEFAULT_LIST_TIMEOUT_S
) -> WingetResult:
    return list_packages_in_scope(source=source, scope="machine", timeout_s=timeout_s)


def list_packages_in_scope(
    *,
    source: str | None = "winget",
    scope: str | None = "machine",
    timeout_s: int = _DEFAULT_LIST_TIMEOUT_S,
) -> WingetResult:
    """List installed packages for a scope without filtering to a specific package id."""
    args = [
        "winget",
        "list",
        "--accept-source-agreements",
        "--disable-interactivity",
    ]
    scope_norm = (scope or "").strip().lower()
    if scope_norm in {"machine", "user"}:
        args.extend(["--scope", scope_norm])
    if source:
        args.extend(["--source", source])

    r = _run(args, timeout_s=timeout_s)
    return _maybe_fix_msstore_geo_and_retry(r, args, timeout_s=timeout_s)


def show_package(
    package_id: str,
    *,
    source: Optional[str] = "winget",
    timeout_s: int = _DEFAULT_SHOW_TIMEOUT_S,
) -> WingetResult:
    args = [
        "winget",
        "show",
        "--id",
        package_id,
        "--exact",
        "--accept-source-agreements",
        "--disable-interactivity",
    ]
    if source:
        args.extend(["--source", source])

    r = _run(args, timeout_s=timeout_s)
    r = _maybe_fix_msstore_geo_and_retry(r, args, timeout_s=timeout_s)
    return r


def package_id_exists_ex(
    package_id: str, *, timeout_s: int = _DEFAULT_SHOW_TIMEOUT_S
) -> tuple[bool, Optional[str], WingetResult]:
    last: WingetResult | None = None

    for src in _PREFLIGHT_SOURCES:
        r = show_package(package_id, source=src, timeout_s=timeout_s)
        last = r
        combined = f"{r.stdout}\n{r.stderr}".strip()

        if _WINGET_SHOW_NO_MATCH_RE.search(combined):
            continue

        if r.exit_code == 0:
            return (True, src, r)

        return (False, src, r)

    if last is None:
        last = WingetResult(exit_code=1, stdout="", stderr="preflight not executed")
    return (False, None, last)


def package_id_exists(package_id: str) -> tuple[bool, WingetResult]:
    exists, _src, r = package_id_exists_ex(package_id)
    return (exists, r)


def install_package(
    package_id: str,
    *,
    source: str | None = None,
    version: str | None = None,
    force: bool = False,
    timeout_s: int = _DEFAULT_REMEDIATE_TIMEOUT_S,
) -> WingetResult:
    args = [
        "winget",
        "install",
        "--id",
        package_id,
        "--exact",
        "--silent",
        "--disable-interactivity",
        "--scope",
        "machine",
        "--accept-package-agreements",
        "--accept-source-agreements",
    ]
    if version:
        args.extend(["--version", version])
    if force:
        args.append("--force")
    if source:
        args.extend(["--source", source])
    res = _run(args, timeout_s=timeout_s)
    return _maybe_fix_msstore_geo_and_retry(res, args, timeout_s=timeout_s)


def upgrade_package(
    package_id: str,
    *,
    source: str | None = None,
    timeout_s: int = _DEFAULT_REMEDIATE_TIMEOUT_S,
) -> WingetResult:
    args = [
        "winget",
        "upgrade",
        "--id",
        package_id,
        "--exact",
        "--silent",
        "--disable-interactivity",
        "--scope",
        "machine",
        "--accept-package-agreements",
        "--accept-source-agreements",
    ]
    if source:
        args.extend(["--source", source])
    res = _run(args, timeout_s=timeout_s)
    return _maybe_fix_msstore_geo_and_retry(res, args, timeout_s=timeout_s)


def uninstall_package(
    package_id: str,
    *,
    source: str | None = None,
    override: str | None = None,
    timeout_s: int = _DEFAULT_REMEDIATE_TIMEOUT_S,
) -> WingetResult:
    return uninstall_package_in_scope(
        package_id,
        source=source,
        override=override,
        scope="machine",
        timeout_s=timeout_s,
    )


def uninstall_package_in_scope(
    package_id: str,
    *,
    source: str | None = None,
    override: str | None = None,
    scope: str | None = "machine",
    timeout_s: int = _DEFAULT_REMEDIATE_TIMEOUT_S,
) -> WingetResult:
    base_args = [
        "winget",
        "uninstall",
        "--id",
        package_id,
        "--exact",
        "--silent",
        "--disable-interactivity",
        "--accept-source-agreements",
    ]
    scope_norm = (scope or "").strip().lower()
    if scope_norm in {"machine", "user"}:
        base_args.extend(["--scope", scope_norm])
    if source:
        base_args.extend(["--source", source])

    clean_override = str(override).strip() if override and str(override).strip() else None
    if clean_override:
        args_with_override = [*base_args, "--override", clean_override]
        first = _run(args_with_override, timeout_s=timeout_s)
        first = _maybe_fix_msstore_geo_and_retry(first, args_with_override, timeout_s=timeout_s)
        combined = f"{first.stdout}\n{first.stderr}"
        if _WINGET_UNINSTALL_OVERRIDE_UNSUPPORTED_RE.search(combined):
            fallback = _run(base_args, timeout_s=timeout_s)
            fallback = _maybe_fix_msstore_geo_and_retry(fallback, base_args, timeout_s=timeout_s)
            note = "winget uninstall override unsupported; retried without override."
            merged_stderr = note
            if fallback.stderr:
                merged_stderr = f"{merged_stderr}\n{fallback.stderr}"
            return WingetResult(
                exit_code=fallback.exit_code,
                stdout=fallback.stdout,
                stderr=merged_stderr,
            )
        return first

    res = _run(base_args, timeout_s=timeout_s)
    return _maybe_fix_msstore_geo_and_retry(res, base_args, timeout_s=timeout_s)


def _find_id_token_and_version(stdout: str, package_id: str) -> tuple[bool, Optional[str]]:
    parsed = parse_list_entry_output(stdout, package_id)
    if not parsed:
        return (False, None)
    return (True, parsed.get("version"))


def parse_list_entry_output(stdout: str, package_id: str) -> dict[str, str | None] | None:
    """
    Parse a matching `winget list` row and return name/id/version/raw_line.

    The parser is intentionally lightweight and token-based so it works with the
    plain table output across winget versions.
    """
    pid = (package_id or "").strip().lower()
    if not pid:
        return None

    id_re = re.compile(rf"(?<!\S){re.escape(pid)}(?!\S)", re.IGNORECASE)

    for ln in (stdout or "").splitlines():
        s = (ln or "").strip()
        if not s:
            continue
        lower = s.lower()
        if lower.startswith("name") or lower.startswith("id ") or set(s) <= {"-"}:
            continue

        if not id_re.search(s):
            continue

        toks = s.split()
        idx = None
        for i, t in enumerate(toks):
            if t.lower() == pid:
                idx = i
                break
        if idx is None:
            return {
                "name": None,
                "id": package_id,
                "version": None,
                "raw_line": s,
            }

        name = " ".join(toks[:idx]).strip() or None
        ver = toks[idx + 1] if idx + 1 < len(toks) else None
        return {
            "name": name,
            "id": toks[idx],
            "version": ver,
            "raw_line": s,
        }

    return None


def installed_from_list_output(stdout: str, package_id: str) -> bool:
    found, _ = _find_id_token_and_version(stdout, package_id)
    return found


def parse_version_from_list_output(stdout: str, package_id: str) -> Optional[str]:
    _, ver = _find_id_token_and_version(stdout, package_id)
    return ver
