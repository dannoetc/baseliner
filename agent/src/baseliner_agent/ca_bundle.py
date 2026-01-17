from __future__ import annotations

import importlib
import importlib.util
import os
import shutil
import sys
from pathlib import Path


def _log(level: str, message: str) -> None:
    print(f"[{level.upper()}] {message}", file=sys.stderr)


def _certifi_where() -> Path | None:
    spec = importlib.util.find_spec("certifi")
    if spec is None:
        return None
    try:
        certifi = importlib.import_module("certifi")
    except Exception as exc:
        _log("warning", f"certifi import failed; leaving default TLS bundle: {exc}")
        return None
    where = getattr(certifi, "where", None)
    if not callable(where):
        return None
    return Path(where())


def _is_readable(path: Path) -> bool:
    return path.exists() and os.access(path, os.R_OK)


def _stable_ca_bundle_path() -> Path:
    if os.name == "nt":
        program_data = os.environ.get("PROGRAMDATA") or "C:\\ProgramData"
        return Path(program_data) / "BaselinerAgent" / "cacert.pem"

    primary = Path("/var/lib/baseliner-agent")
    try:
        primary.mkdir(parents=True, exist_ok=True)
        return primary / "cacert.pem"
    except Exception:
        cache_dir = Path(os.path.expanduser("~/.cache/baseliner-agent"))
        cache_dir.mkdir(parents=True, exist_ok=True)
        return cache_dir / "cacert.pem"


def _copy_bundle(src: Path, dest: Path) -> bool:
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)
        return True
    except Exception as exc:
        _log("warning", f"Failed to copy CA bundle to {dest}: {exc}")
        return False


def ensure_ca_bundle(*, exit_on_failure: bool = False) -> str | None:
    """
    Ensure a stable CA bundle path for requests/urllib3.

    PyInstaller uses a temporary _MEI* extraction dir; the certifi bundle there
    is ephemeral, so we copy it to a stable location and point SSL_CERT_FILE
    and REQUESTS_CA_BUNDLE at the stable copy.
    """
    certifi_path = _certifi_where()
    if certifi_path is None:
        _log("warning", "certifi is unavailable; leaving TLS defaults unchanged.")
        return None

    stable_path = _stable_ca_bundle_path()

    if not _is_readable(stable_path):
        _copy_bundle(certifi_path, stable_path)

    readable = _is_readable(stable_path)
    _log(
        "info",
        f"Resolved CA bundle path: {stable_path} (readable={readable}).",
    )

    if not readable:
        _log(
            "error",
            f"CA bundle path {stable_path} is not readable after copy attempt.",
        )
        if exit_on_failure:
            raise SystemExit(2)
        return None

    os.environ["SSL_CERT_FILE"] = str(stable_path)
    os.environ["REQUESTS_CA_BUNDLE"] = str(stable_path)
    return str(stable_path)
