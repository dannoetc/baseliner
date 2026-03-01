from __future__ import annotations

import os
import subprocess
from logging import Logger
from pathlib import Path

try:
    import win32api
    import win32con
    import win32process
    import win32profile
    import win32security
    import win32ts
except Exception:  # pragma: no cover - non-Windows hosts or missing pywin32 modules
    win32api = None  # type: ignore[assignment]
    win32con = None  # type: ignore[assignment]
    win32process = None  # type: ignore[assignment]
    win32profile = None  # type: ignore[assignment]
    win32security = None  # type: ignore[assignment]
    win32ts = None  # type: ignore[assignment]


def _normalize_session_id(value: object) -> int | None:
    if not isinstance(value, (int, str, bytes, bytearray)):
        return None
    try:
        sid = int(value)
    except Exception:
        return None
    if sid < 0 or sid == 0xFFFFFFFF:
        return None
    return sid


def _candidate_session_ids() -> list[int]:
    if win32ts is None:
        return []
    session_ids: list[int] = []
    seen: set[int] = set()

    try:
        sessions = win32ts.WTSEnumerateSessions(None, 1, 0)
    except Exception:
        sessions = []

    active_state = int(getattr(win32ts, "WTSActive", 0))
    for entry in sessions or []:
        sid_raw = None
        state_raw = None
        if isinstance(entry, dict):
            sid_raw = entry.get("SessionId")
            state_raw = entry.get("State")
        elif isinstance(entry, (list, tuple)) and len(entry) >= 3:
            sid_raw = entry[0]
            state_raw = entry[2]
        sid = _normalize_session_id(sid_raw)
        if sid is None:
            continue
        normalized_state = _normalize_session_id(state_raw)
        state_ok = normalized_state == active_state
        if state_ok and sid not in seen:
            seen.add(sid)
            session_ids.append(sid)

    try:
        console_sid = _normalize_session_id(win32ts.WTSGetActiveConsoleSessionId())
    except Exception:
        console_sid = None
    if console_sid is not None and console_sid not in seen:
        session_ids.append(console_sid)
    return session_ids


def _enable_process_privileges(privilege_names: list[str]) -> None:
    if win32security is None or win32api is None or win32con is None:
        return
    token = None
    try:
        token = win32security.OpenProcessToken(
            win32api.GetCurrentProcess(),
            win32con.TOKEN_ADJUST_PRIVILEGES | win32con.TOKEN_QUERY,
        )
        privileges: list[tuple[object, int]] = []
        for name in privilege_names:
            try:
                luid = win32security.LookupPrivilegeValue(None, name)
                privileges.append((luid, win32con.SE_PRIVILEGE_ENABLED))
            except Exception:
                continue
        if privileges:
            win32security.AdjustTokenPrivileges(token, False, privileges)
    except Exception:
        return
    finally:
        if token is not None:
            try:
                win32api.CloseHandle(token)
            except Exception:
                pass


def build_tray_launch_command(
    *,
    exe_path: str | Path,
    config_path: str | Path | None = None,
    state_dir: str | Path | None = None,
    pipe_name: str | None = None,
) -> str:
    exe = str(Path(exe_path))
    exe_name = Path(exe).name.lower()

    # Source/debug mode can run as python.exe; packaged mode is baseliner-agent.exe.
    if exe_name.startswith("python"):
        args: list[str] = [exe, "-m", "baseliner_agent"]
    else:
        args = [exe]

    if config_path:
        args.extend(["--config", str(Path(config_path))])
    if state_dir:
        args.extend(["--state-dir", str(Path(state_dir))])

    args.append("tray")

    if pipe_name:
        args.extend(["--pipe-name", str(pipe_name).strip()])

    return subprocess.list2cmdline(args)


def launch_tray_for_active_user_session(
    *,
    exe_path: str | Path,
    config_path: str | Path | None = None,
    state_dir: str | Path | None = None,
    pipe_name: str | None = None,
    logger: Logger | None = None,
) -> bool:
    if (
        os.name != "nt"
        or win32ts is None
        or win32security is None
        or win32process is None
        or win32profile is None
        or win32con is None
        or win32api is None
    ):
        return False

    command_line = build_tray_launch_command(
        exe_path=exe_path,
        config_path=config_path,
        state_dir=state_dir,
        pipe_name=pipe_name,
    )
    workdir = str(Path(exe_path).resolve().parent)
    creation_flags = int(
        win32con.CREATE_UNICODE_ENVIRONMENT
        | win32con.NORMAL_PRIORITY_CLASS
        | win32con.CREATE_NEW_PROCESS_GROUP
    )
    startup_info = win32process.STARTUPINFO()
    startup_info.lpDesktop = "winsta0\\default"

    _enable_process_privileges(
        [
            "SeIncreaseQuotaPrivilege",
            "SeAssignPrimaryTokenPrivilege",
            "SeTcbPrivilege",
        ]
    )

    session_ids = _candidate_session_ids()
    if logger:
        logger.info("Tray launch candidate sessions: %s", session_ids)

    for session_id in session_ids:
        user_token = None
        primary_token = None
        process_handle = None
        thread_handle = None
        try:
            user_token = win32ts.WTSQueryUserToken(session_id)
            primary_token = user_token
            try:
                env = win32profile.CreateEnvironmentBlock(primary_token, False)
            except Exception:
                env = None
            proc_info = win32process.CreateProcessAsUser(
                primary_token,
                None,
                command_line,
                None,
                None,
                False,
                creation_flags,
                env,
                workdir,
                startup_info,
            )
            process_handle, thread_handle = proc_info[0], proc_info[1]
            if logger:
                logger.info("Tray launch succeeded for session_id=%s", session_id)
            return True
        except Exception as exc:
            if logger:
                logger.warning("Tray launch failed for session_id=%s: %s", session_id, exc)
            continue
        finally:
            close_handles: list[object | None] = [thread_handle, process_handle]
            if primary_token is not None and primary_token is not user_token:
                close_handles.append(primary_token)
            close_handles.append(user_token)
            for handle in close_handles:
                if handle is None:
                    continue
                try:
                    win32api.CloseHandle(handle)
                except Exception:
                    pass
    if logger:
        logger.warning("Tray launch failed for all candidate sessions")
    return False
