from __future__ import annotations

import subprocess
import time
from datetime import datetime, timezone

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
