from __future__ import annotations

import re
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:  # pragma: no cover - non-Windows environments
    import winreg
except ImportError:  # pragma: no cover - non-Windows environments
    winreg = None  # type: ignore[assignment]

from .models import CommandResult


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def truncate(text: str | None, limit: int = 3000) -> str:
    if not text:
        return ""
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


def run_command(command: list[str], timeout_seconds: int) -> CommandResult:
    started = time.perf_counter()
    try:
        proc = subprocess.run(  # noqa: S603
            command,
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
        )
        code = int(proc.returncode)
        out = proc.stdout or ""
        err = proc.stderr or ""
    except subprocess.TimeoutExpired as exc:
        code = 124
        out = exc.stdout or ""
        err = (exc.stderr or "") + "\nCommand timed out."
    duration_ms = int((time.perf_counter() - started) * 1000)
    return CommandResult(
        command=command,
        exit_code=code,
        duration_ms=duration_ms,
        stdout=out,
        stderr=err,
    )


def install(
    *,
    package_id: str,
    source: str,
    expected_version: str | None,
    timeout_seconds: int,
) -> CommandResult:
    cmd = [
        "winget",
        "install",
        "--id",
        package_id,
        "--exact",
        "--accept-package-agreements",
        "--accept-source-agreements",
        "--disable-interactivity",
        "--silent",
        "--source",
        source,
    ]
    if expected_version:
        cmd.extend(["--version", expected_version, "--force"])
    return run_command(cmd, timeout_seconds=timeout_seconds)


def uninstall(*, package_id: str, source: str, timeout_seconds: int) -> CommandResult:
    cmd = [
        "winget",
        "uninstall",
        "--id",
        package_id,
        "--exact",
        "--silent",
        "--disable-interactivity",
        "--source",
        source,
    ]
    return run_command(cmd, timeout_seconds=timeout_seconds)


_UNINSTALL_TOKEN_STOPWORDS = {
    "com",
    "corp",
    "corporation",
    "inc",
    "ltd",
    "llc",
    "software",
    "suite",
    "x64",
    "x86",
    "bit",
}


def _tokenize_hint(value: str) -> list[str]:
    tokens = [tok for tok in re.split(r"[^a-z0-9]+", value.lower()) if tok]
    return [tok for tok in tokens if len(tok) >= 3 and tok not in _UNINSTALL_TOKEN_STOPWORDS]


def _match_display_name(display_name: str, tokens: list[str]) -> bool:
    haystack = display_name.lower()
    matches = [token for token in tokens if token in haystack]
    if len(tokens) <= 1:
        return len(matches) == len(tokens)
    return len(matches) >= 2


def _read_reg_value(handle: Any, name: str) -> str:
    try:
        value, _ = winreg.QueryValueEx(handle, name)  # type: ignore[union-attr]
        return str(value).strip()
    except OSError:
        return ""


def _iter_uninstall_entries() -> list[dict[str, str]]:
    if winreg is None:  # pragma: no cover - non-Windows environments
        return []

    entries: list[dict[str, str]] = []
    views = [winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY]  # type: ignore[union-attr]
    root = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
    for view in views:
        try:
            key = winreg.OpenKey(  # type: ignore[union-attr]
                winreg.HKEY_LOCAL_MACHINE,  # type: ignore[union-attr]
                root,
                0,
                winreg.KEY_READ | view,  # type: ignore[union-attr]
            )
        except OSError:
            continue
        with key:
            idx = 0
            while True:
                try:
                    sub_name = winreg.EnumKey(key, idx)  # type: ignore[union-attr]
                except OSError:
                    break
                idx += 1
                try:
                    sub = winreg.OpenKey(key, sub_name)  # type: ignore[union-attr]
                except OSError:
                    continue
                with sub:
                    display = _read_reg_value(sub, "DisplayName")
                    if not display:
                        continue
                    uninstall_cmd = _read_reg_value(sub, "UninstallString")
                    quiet_cmd = _read_reg_value(sub, "QuietUninstallString")
                    install_location = _read_reg_value(sub, "InstallLocation")
                    display_version = _read_reg_value(sub, "DisplayVersion")
                    publisher = _read_reg_value(sub, "Publisher")
                    display_icon = _read_reg_value(sub, "DisplayIcon")
                    if not uninstall_cmd and not quiet_cmd:
                        continue
                    entries.append(
                        {
                            "display_name": display,
                            "uninstall_string": uninstall_cmd,
                            "quiet_uninstall_string": quiet_cmd,
                            "install_location": install_location,
                            "display_version": display_version,
                            "publisher": publisher,
                            "display_icon": display_icon,
                        }
                    )
    return entries


def _extract_path_candidate(value: str) -> str | None:
    raw = (value or "").strip()
    if not raw:
        return None
    if raw.startswith('"'):
        end_quote = raw.find('"', 1)
        if end_quote > 1:
            return raw[1:end_quote].strip()
    before_comma = raw.split(",", 1)[0].strip()
    lower = before_comma.lower()
    for marker in (".exe", ".msi", ".bat", ".cmd", ".ps1"):
        idx = lower.find(marker)
        if idx != -1:
            return before_comma[: idx + len(marker)].strip().strip('"') or None
    first = before_comma.split(" ", 1)[0].strip()
    return first.strip('"') or None


def _is_command_token_path(path: str) -> bool:
    token = (path or "").strip().strip('"').lower()
    if not token:
        return False
    # Treat bare command tokens as non-path probes; they are often uninstall launchers.
    if "\\" in token or "/" in token or ":" in token:
        return False
    return token in {"msiexec.exe", "msiexec", "rundll32.exe", "cmd.exe", "powershell.exe"}


def _path_exists(path: str) -> bool:
    try:
        return Path(path).exists()
    except OSError:
        return False


def _count_executables(path: str, limit: int = 50) -> int:
    root = Path(path)
    if not root.exists() or not root.is_dir():
        return 0
    count = 0
    try:
        for child in root.iterdir():
            if child.is_file() and child.suffix.lower() == ".exe":
                count += 1
                if count >= limit:
                    break
    except OSError:
        return count
    return count


def collect_local_install_evidence(
    *,
    package_id: str,
    source: str,
    display_hint: str | None = None,
    detect_result: CommandResult | None = None,
) -> dict[str, Any]:
    detect_res = detect_result or detect(package_id=package_id, source=source, timeout_seconds=120)
    detected = detect_res.exit_code == 0 and is_detected(detect_res.stdout, package_id)
    detected_version = parse_detected_version(detect_res.stdout, package_id)

    tokens = _tokenize_hint(package_id)
    if display_hint:
        tokens.extend(_tokenize_hint(display_hint))
    tokens = sorted(set(tokens))

    matched: list[dict[str, Any]] = []
    for entry in _iter_uninstall_entries():
        display_name = str(entry.get("display_name") or "").strip()
        if not display_name:
            continue
        if tokens and not _match_display_name(display_name, tokens):
            continue
        install_location = str(entry.get("install_location") or "").strip()
        uninstall_path = _extract_path_candidate(str(entry.get("uninstall_string") or ""))
        quiet_uninstall_path = _extract_path_candidate(
            str(entry.get("quiet_uninstall_string") or "")
        )
        display_icon_path = _extract_path_candidate(str(entry.get("display_icon") or ""))

        probes: list[dict[str, Any]] = []
        if uninstall_path and not _is_command_token_path(uninstall_path):
            probes.append({"source": "uninstall_string", "path": uninstall_path})
        if quiet_uninstall_path and not _is_command_token_path(quiet_uninstall_path):
            probes.append({"source": "quiet_uninstall_string", "path": quiet_uninstall_path})
        if display_icon_path and not _is_command_token_path(display_icon_path):
            probes.append({"source": "display_icon", "path": display_icon_path})
        for probe in probes:
            probe["exists"] = _path_exists(str(probe["path"]))

        install_location_exists = bool(install_location) and _path_exists(install_location)
        exe_count = _count_executables(install_location) if install_location_exists else 0
        all_probe_paths_missing = bool(probes) and not any(bool(p.get("exists")) for p in probes)
        no_executable_signal = install_location_exists and exe_count == 0

        matched.append(
            {
                "display_name": display_name,
                "display_version": str(entry.get("display_version") or "").strip() or None,
                "publisher": str(entry.get("publisher") or "").strip() or None,
                "install_location": install_location or None,
                "install_location_exists": install_location_exists,
                "install_location_exe_count": exe_count,
                "install_location_has_exe": exe_count > 0,
                "probes": probes,
                "has_probe": bool(probes),
                "any_probe_exists": any(bool(p.get("exists")) for p in probes),
                "all_probe_paths_missing": all_probe_paths_missing,
                "no_executable_signal": no_executable_signal,
            }
        )

    orphaned = bool(matched) and all(
        bool(item.get("all_probe_paths_missing")) and not bool(item.get("install_location_has_exe"))
        for item in matched
    )
    status = "warn" if orphaned else "ok"

    return {
        "detected": detected,
        "detected_version": detected_version,
        "package_id": package_id,
        "source": source,
        "detect_exit_code": detect_res.exit_code,
        "detect_stdout_tail": truncate(detect_res.stdout, limit=1200),
        "detect_stderr_tail": truncate(detect_res.stderr, limit=1200),
        "local_install_footprint": {
            "status": status,
            "orphaned": orphaned,
            "matched_count": len(matched),
            "matches": matched,
        },
        "stale_registration_detected": orphaned and detected,
    }


def _build_registry_uninstall_command(entry: dict[str, str]) -> list[str] | None:
    quiet = entry.get("quiet_uninstall_string", "").strip()
    uninstall_cmd = quiet or entry.get("uninstall_string", "").strip()
    if not uninstall_cmd:
        return None
    if "msiexec" in uninstall_cmd.lower():
        guid = re.search(r"\{[0-9A-Fa-f-]{36}\}", uninstall_cmd)
        if guid:
            return ["msiexec.exe", "/x", guid.group(0), "/qn", "REBOOT=ReallySuppress"]
    if not quiet:
        lower = uninstall_cmd.lower()
        if "/quiet" not in lower and "/qn" not in lower and "/silent" not in lower:
            uninstall_cmd = f"{uninstall_cmd} /S"
    return ["cmd.exe", "/d", "/s", "/c", uninstall_cmd]


def uninstall_with_registry_fallback(
    *,
    package_id: str,
    source: str,
    timeout_seconds: int,
    display_hint: str | None = None,
) -> dict[str, Any]:
    primary = uninstall(package_id=package_id, source=source, timeout_seconds=timeout_seconds)
    detect_after_primary = detect(package_id=package_id, source=source, timeout_seconds=120)
    still_detected_after_primary = detect_after_primary.exit_code == 0 and is_detected(
        detect_after_primary.stdout, package_id
    )

    fallback_results: list[dict[str, Any]] = []
    matched_entries: list[str] = []

    if primary.exit_code != 0 and still_detected_after_primary:
        tokens = _tokenize_hint(package_id)
        if display_hint:
            tokens.extend(_tokenize_hint(display_hint))
        tokens = sorted(set(tokens))
        entries = _iter_uninstall_entries()
        for entry in entries:
            display_name = entry.get("display_name", "")
            if not _match_display_name(display_name, tokens):
                continue
            matched_entries.append(display_name)
            command = _build_registry_uninstall_command(entry)
            if not command:
                continue
            outcome = run_command(command, timeout_seconds=timeout_seconds)
            fallback_results.append(
                {
                    "display_name": display_name,
                    "command": outcome.command,
                    "exit_code": outcome.exit_code,
                    "duration_ms": outcome.duration_ms,
                    "stdout_tail": truncate(outcome.stdout),
                    "stderr_tail": truncate(outcome.stderr),
                }
            )

    final_detect = detect(package_id=package_id, source=source, timeout_seconds=120)
    final_detected = final_detect.exit_code == 0 and is_detected(final_detect.stdout, package_id)
    return {
        "primary": {
            "command": primary.command,
            "exit_code": primary.exit_code,
            "duration_ms": primary.duration_ms,
            "stdout_tail": truncate(primary.stdout),
            "stderr_tail": truncate(primary.stderr),
        },
        "matched_entries": matched_entries,
        "fallback_results": fallback_results,
        "post_detect": {
            "detected": final_detected,
            "exit_code": final_detect.exit_code,
            "stdout_tail": truncate(final_detect.stdout),
            "stderr_tail": truncate(final_detect.stderr),
        },
        "success": not final_detected,
    }


def detect(*, package_id: str, source: str, timeout_seconds: int) -> CommandResult:
    cmd = [
        "winget",
        "list",
        "--id",
        package_id,
        "--exact",
        "--source",
        source,
    ]
    return run_command(cmd, timeout_seconds=timeout_seconds)


def package_exists(*, package_id: str, timeout_seconds: int = 120) -> CommandResult:
    cmd = [
        "winget",
        "search",
        "--id",
        package_id,
        "--exact",
        "--accept-source-agreements",
    ]
    return run_command(cmd, timeout_seconds=timeout_seconds)


def parse_detected_version(stdout: str, package_id: str) -> str | None:
    package_token = package_id.strip().lower()
    for line in stdout.splitlines():
        parts = line.split()
        for idx, part in enumerate(parts):
            if part.strip().lower() == package_token and idx + 1 < len(parts):
                return parts[idx + 1].strip()
    return None


def is_detected(stdout: str, package_id: str) -> bool:
    package_token = package_id.strip().lower()
    for line in stdout.splitlines():
        if package_token in line.strip().lower():
            return True
    return False
