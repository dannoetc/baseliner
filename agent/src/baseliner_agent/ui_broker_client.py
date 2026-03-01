from __future__ import annotations

import json
import os
import time
from typing import Any

UI_BROKER_PIPE_NAME = r"\\.\pipe\BaselinerAgent.Ui.v1"
UI_BROKER_PROTOCOL_VERSION = "v1"

_MAX_REQUEST_BYTES = 64 * 1024
_MAX_RESPONSE_BYTES = 256 * 1024
_PIPE_TIMEOUT_MS = 5000

_IS_WINDOWS = os.name == "nt"

try:  # pragma: no cover - import guarded for non-Windows test hosts
    import win32con  # type: ignore[import-not-found]
    import win32file  # type: ignore[import-not-found]
    import win32pipe  # type: ignore[import-not-found]
except Exception:  # pragma: no cover
    win32con = None  # type: ignore[assignment]
    win32file = None  # type: ignore[assignment]
    win32pipe = None  # type: ignore[assignment]


def _require_windows_broker_deps() -> None:
    if not _IS_WINDOWS or win32con is None or win32file is None or win32pipe is None:
        raise RuntimeError("Windows named-pipe broker requires pywin32 on Windows")


def request_ui_broker(
    *,
    method: str,
    params: dict[str, Any] | None = None,
    request_id: str | None = None,
    pipe_name: str = UI_BROKER_PIPE_NAME,
    timeout_ms: int = 2000,
) -> dict[str, Any]:
    _require_windows_broker_deps()
    assert win32con is not None
    assert win32file is not None
    assert win32pipe is not None

    req = {
        "request_id": request_id or f"req-{int(time.time() * 1000)}",
        "method": method,
        "params": params or {},
    }
    payload = (json.dumps(req, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
    if len(payload) > _MAX_REQUEST_BYTES:
        raise RuntimeError("request payload exceeds maximum size")

    wait_timeout = max(100, int(timeout_ms))
    try:
        win32pipe.WaitNamedPipe(pipe_name, wait_timeout)
    except Exception as exc:
        raise RuntimeError(f"broker unavailable at {pipe_name}: {exc}") from exc

    handle = None
    try:
        handle = win32file.CreateFile(
            pipe_name,
            win32con.GENERIC_READ | win32con.GENERIC_WRITE,
            0,
            None,
            win32con.OPEN_EXISTING,
            0,
            None,
        )
        win32pipe.SetNamedPipeHandleState(
            handle,
            win32pipe.PIPE_READMODE_MESSAGE,
            None,
            None,
        )
        win32file.WriteFile(handle, payload)
        _, raw = win32file.ReadFile(handle, _MAX_RESPONSE_BYTES, None)
        line = bytes(raw).split(b"\n", 1)[0].strip()
        if not line:
            raise RuntimeError("empty response from broker")
        parsed = json.loads(line.decode("utf-8"))
        if not isinstance(parsed, dict):
            raise RuntimeError("invalid broker response payload")
        return parsed
    except Exception as exc:
        raise RuntimeError(f"broker request failed: {exc}") from exc
    finally:
        if handle is not None:
            try:
                win32file.CloseHandle(handle)
            except Exception:
                pass


def get_snapshot_from_broker(
    *,
    pipe_name: str = UI_BROKER_PIPE_NAME,
    timeout_ms: int = 2000,
) -> dict[str, Any]:
    response = request_ui_broker(
        method="GetSnapshot",
        pipe_name=pipe_name,
        timeout_ms=timeout_ms,
    )
    if not bool(response.get("ok")):
        err = response.get("error") or {}
        raise RuntimeError(str(err.get("message") or "snapshot request failed"))
    result = response.get("result")
    if not isinstance(result, dict):
        raise RuntimeError("snapshot response missing result object")
    return result

