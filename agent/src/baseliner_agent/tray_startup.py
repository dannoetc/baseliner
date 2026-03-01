from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

_IS_WINDOWS = os.name == "nt"
_winreg: Any

try:
    import winreg as _winreg  # type: ignore[attr-defined]
except Exception:  # pragma: no cover - non-Windows hosts
    _winreg = None

winreg: Any = _winreg


RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
DEFAULT_VALUE_NAME = "BaselinerAgentTray"


def _read_startup_value(value_name: str) -> str | None:
    if not _IS_WINDOWS or winreg is None:
        return None
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, value_name)
        value_s = str(value).strip()
        return value_s or None
    except Exception:
        return None


def _write_startup_value(value_name: str, command: str) -> bool:
    if not _IS_WINDOWS or winreg is None:
        return False
    try:
        with winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER,
            RUN_KEY_PATH,
            0,
            winreg.KEY_SET_VALUE,
        ) as key:
            winreg.SetValueEx(key, value_name, 0, winreg.REG_SZ, command)
        return True
    except Exception:
        return False


def _delete_startup_value(value_name: str) -> bool:
    if not _IS_WINDOWS or winreg is None:
        return False
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            RUN_KEY_PATH,
            0,
            winreg.KEY_SET_VALUE,
        ) as key:
            winreg.DeleteValue(key, value_name)
        return True
    except FileNotFoundError:
        return True
    except Exception:
        return False


def is_tray_startup_enabled(*, value_name: str = DEFAULT_VALUE_NAME) -> bool:
    value = _read_startup_value(value_name)
    return bool(value and value.strip())


def enable_tray_startup(command: str, *, value_name: str = DEFAULT_VALUE_NAME) -> bool:
    command_s = str(command or "").strip()
    if not command_s:
        return False
    return _write_startup_value(value_name, command_s)


def disable_tray_startup(*, value_name: str = DEFAULT_VALUE_NAME) -> bool:
    return _delete_startup_value(value_name)


def build_tray_startup_command(*, config_path: str | Path, state_dir: str | Path) -> str:
    args: list[str]
    if getattr(sys, "frozen", False):
        args = [sys.executable]
    else:
        args = [sys.executable, "-m", "baseliner_agent"]
    args.extend(
        [
            "--config",
            str(Path(config_path)),
            "--state-dir",
            str(Path(state_dir)),
            "tray",
        ]
    )
    return subprocess.list2cmdline(args)
