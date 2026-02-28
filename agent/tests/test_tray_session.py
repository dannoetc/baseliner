from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from baseliner_agent import tray_app as tray_app_module  # noqa: E402
from baseliner_agent import tray_session as tray_session_module  # noqa: E402


def test_build_tray_launch_command_for_packaged_exe(tmp_path: Path) -> None:
    exe = tmp_path / "baseliner-agent.exe"
    cmd = tray_session_module.build_tray_launch_command(
        exe_path=exe,
        config_path=tmp_path / "agent.toml",
        state_dir=tmp_path / "state",
        pipe_name=r"\\.\pipe\BaselinerAgent.Ui.v1",
    )

    assert "baseliner-agent.exe" in cmd
    assert " tray" in f" {cmd}"
    assert "--config" in cmd
    assert "--state-dir" in cmd
    assert "--pipe-name" in cmd


def test_build_tray_launch_command_for_python_exe(tmp_path: Path) -> None:
    exe = tmp_path / "python.exe"
    cmd = tray_session_module.build_tray_launch_command(exe_path=exe)
    assert "-m baseliner_agent" in cmd
    assert " tray" in f" {cmd}"


def test_acquire_single_instance_lock_detects_duplicate(monkeypatch) -> None:
    closed: list[object] = []

    class _FakeWin32Event:
        @staticmethod
        def CreateMutex(_a, _b, _name):
            return object()

    class _FakeWin32Api:
        @staticmethod
        def GetLastError():
            return 183

        @staticmethod
        def CloseHandle(handle):
            closed.append(handle)

    monkeypatch.setattr(tray_app_module, "win32event", _FakeWin32Event)
    monkeypatch.setattr(tray_app_module, "win32api", _FakeWin32Api)

    handle, already_running = tray_app_module._acquire_single_instance_lock()
    assert handle is None
    assert already_running is True
    assert len(closed) == 1


def test_candidate_session_ids_includes_active_and_console(monkeypatch) -> None:
    class _FakeWin32Ts:
        WTSActive = 0

        @staticmethod
        def WTSEnumerateSessions(_server, _level, _version):
            return [
                {"SessionId": 2, "State": 0},
                {"SessionId": 3, "State": 1},
            ]

        @staticmethod
        def WTSGetActiveConsoleSessionId():
            return 4

    monkeypatch.setattr(tray_session_module, "win32ts", _FakeWin32Ts)
    assert tray_session_module._candidate_session_ids() == [2, 4]


def test_tray_logs_dir_prefers_local_appdata(monkeypatch) -> None:
    monkeypatch.setenv("LOCALAPPDATA", r"C:\Users\Test\AppData\Local")
    monkeypatch.setenv("APPDATA", r"C:\Users\Test\AppData\Roaming")
    logs_dir = tray_app_module._tray_logs_dir()
    assert str(logs_dir) == r"C:\Users\Test\AppData\Local\Baseliner\logs"


def test_tray_logs_dir_falls_back_to_appdata(monkeypatch) -> None:
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    monkeypatch.setenv("APPDATA", r"C:\Users\Test\AppData\Roaming")
    logs_dir = tray_app_module._tray_logs_dir()
    assert str(logs_dir) == r"C:\Users\Test\AppData\Roaming\Baseliner\logs"


def test_snapshot_is_offline_when_http_stale() -> None:
    assert (
        tray_app_module._snapshot_is_offline(
            {
                "issues": ["http_stale"],
                "agent": {"service_state": "RUNNING"},
                "connection": {"last_http_ok_at": "2026-02-28T00:00:00+00:00"},
            }
        )
        is True
    )


def test_snapshot_is_not_offline_when_running_with_recent_http() -> None:
    assert (
        tray_app_module._snapshot_is_offline(
            {
                "issues": [],
                "agent": {"service_state": "RUNNING"},
                "connection": {"last_http_ok_at": "2026-02-28T00:00:00+00:00"},
            }
        )
        is False
    )


def test_logo_candidate_paths_include_frozen_internal_dir(monkeypatch, tmp_path: Path) -> None:
    exe = tmp_path / "baseliner-tray.exe"
    monkeypatch.setattr(tray_app_module.sys, "frozen", True, raising=False)
    monkeypatch.setattr(tray_app_module.sys, "executable", str(exe), raising=False)
    monkeypatch.setattr(tray_app_module.sys, "_MEIPASS", None, raising=False)

    candidates = tray_app_module._logo_candidate_paths()

    assert (tmp_path / "_internal" / "baseliner_assets" / "tray_logo.png") in candidates
    assert (tmp_path / "baseliner_assets" / "tray_logo.png") in candidates
