from __future__ import annotations

import json
import logging
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .agent_health import _latest_run_log
from .ui_snapshot import collect_ui_snapshot

UI_BROKER_PIPE_NAME = r"\\.\pipe\BaselinerAgent.Ui.v1"
UI_BROKER_PROTOCOL_VERSION = "v1"

_MAX_REQUEST_BYTES = 64 * 1024
_MAX_RESPONSE_BYTES = 256 * 1024
_PIPE_TIMEOUT_MS = 5000

_IS_WINDOWS = os.name == "nt"

try:  # pragma: no cover - import guarded for non-Windows test hosts
    import pywintypes  # type: ignore[import-not-found]
    import win32api  # type: ignore[import-not-found]
    import win32con  # type: ignore[import-not-found]
    import win32file  # type: ignore[import-not-found]
    import win32pipe  # type: ignore[import-not-found]
    import win32security  # type: ignore[import-not-found]
except Exception:  # pragma: no cover
    pywintypes = None  # type: ignore[assignment]
    win32api = None  # type: ignore[assignment]
    win32con = None  # type: ignore[assignment]
    win32file = None  # type: ignore[assignment]
    win32pipe = None  # type: ignore[assignment]
    win32security = None  # type: ignore[assignment]


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _file_meta(path: Path) -> dict[str, Any]:
    exists = path.exists() and path.is_file()
    mtime: str | None = None
    size = 0
    if exists:
        try:
            st = path.stat()
            size = int(st.st_size)
            mtime = datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).isoformat()
        except Exception:
            pass
    return {
        "path": str(path),
        "exists": bool(exists),
        "size": size,
        "mtime": mtime,
    }


def collect_ui_diagnostics(*, state_dir: str | Path, config_path: str | Path) -> dict[str, Any]:
    sd = Path(state_dir)
    logs = sd / "logs"
    latest_run = _latest_run_log(sd)
    return {
        "protocol_version": UI_BROKER_PROTOCOL_VERSION,
        "generated_at": _utcnow_iso(),
        "paths": {
            "state_dir": str(sd),
            "config": str(Path(config_path)),
            "logs_dir": str(logs),
        },
        "logs": {
            "service": _file_meta(logs / "service.log"),
            "run_loop": _file_meta(logs / "run-loop.log"),
            "agent": _file_meta(logs / "agent.log"),
            "broker": _file_meta(logs / "broker.log"),
            "tray": _file_meta(logs / "tray.log"),
            "latest_run": latest_run,
        },
    }


def _response_ok(request_id: str | None, result: dict[str, Any]) -> dict[str, Any]:
    return {
        "request_id": request_id,
        "ok": True,
        "result": result,
        "error": None,
    }


def _response_err(request_id: str | None, code: str, message: str) -> dict[str, Any]:
    return {
        "request_id": request_id,
        "ok": False,
        "result": None,
        "error": {"code": code, "message": message},
    }


def _redact_config_for_broker(cfg: Any) -> dict[str, Any]:
    return {
        "server_url": getattr(cfg, "server_url", None),
        "enroll_token": "***redacted***" if getattr(cfg, "enroll_token", None) else None,
        "bulk_token_id": getattr(cfg, "bulk_token_id", None),
        "bulk_secret": "***redacted***" if getattr(cfg, "bulk_secret", None) else None,
        "poll_interval_seconds": getattr(cfg, "poll_interval_seconds", None),
        "heartbeat_interval_seconds": getattr(cfg, "heartbeat_interval_seconds", 0),
        "drift_sweep_interval_seconds": getattr(cfg, "drift_sweep_interval_seconds", 86400),
        "command_poll_interval_seconds": getattr(cfg, "command_poll_interval_seconds", 10),
        "command_burst_repoll_limit": getattr(cfg, "command_burst_repoll_limit", 2),
        "command_burst_repoll_delay_seconds": getattr(
            cfg, "command_burst_repoll_delay_seconds", 1
        ),
        "jitter_seconds": getattr(cfg, "jitter_seconds", 0),
        "log_level": getattr(cfg, "log_level", None),
        "tags": getattr(cfg, "tags", {}) or {},
        "state_dir": getattr(cfg, "state_dir", None),
        "winget_path": getattr(cfg, "winget_path", None),
        "winget_diagnostics_verbose": getattr(cfg, "winget_diagnostics_verbose", False),
        "winget_bootstrap_mode": getattr(cfg, "winget_bootstrap_mode", "admin_approve"),
        "winget_bootstrap_url": getattr(cfg, "winget_bootstrap_url", None),
        "winget_bootstrap_sha256": getattr(cfg, "winget_bootstrap_sha256", None),
        "winget_bootstrap_local_path": getattr(cfg, "winget_bootstrap_local_path", None),
        "winget_bootstrap_allow_insecure": getattr(cfg, "winget_bootstrap_allow_insecure", False),
        "eventlog_enabled": getattr(cfg, "eventlog_enabled", True),
        "eventlog_level": getattr(cfg, "eventlog_level", "info"),
        "eventlog_heartbeat_enabled": getattr(cfg, "eventlog_heartbeat_enabled", False),
        "eventlog_min_run_summary_interval_seconds": getattr(
            cfg, "eventlog_min_run_summary_interval_seconds", 300
        ),
        "allow_run_library_script_commands": getattr(
            cfg, "allow_run_library_script_commands", False
        ),
        "allowed_server_urls": getattr(cfg, "allowed_server_urls", []),
        "queue_warn_depth": getattr(cfg, "queue_warn_depth", 100),
        "queue_warn_oldest_seconds": getattr(cfg, "queue_warn_oldest_seconds", 7200),
    }


def _coerce_int(
    value: Any,
    *,
    default: int,
    min_value: int,
    max_value: int,
) -> int:
    try:
        parsed = int(value)
    except Exception:
        return default
    if parsed < min_value:
        return min_value
    if parsed > max_value:
        return max_value
    return parsed


def _coerce_bool(value: Any, *, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    raw = str(value).strip().lower()
    if raw in {"1", "true", "yes", "on"}:
        return True
    if raw in {"0", "false", "no", "off"}:
        return False
    return default


def _create_support_bundle_result(
    *,
    state_dir: str | Path,
    config_path: str | Path,
    params: dict[str, Any],
) -> dict[str, Any]:
    from .config import load_config
    from .support_bundle import create_support_bundle, default_bundle_path
    from .winget import configure_winget_diagnostics

    cfg = load_config(Path(config_path).expanduser())
    configure_winget_diagnostics(getattr(cfg, "winget_diagnostics_verbose", False))

    out_path_raw = str(params.get("out_path") or "").strip()
    out_path = Path(out_path_raw).expanduser() if out_path_raw else default_bundle_path(state_dir)
    include_queue = _coerce_bool(params.get("include_queue"), default=True)
    since_hours = _coerce_int(
        params.get("since_hours"),
        default=24,
        min_value=0,
        max_value=24 * 30,
    )
    max_run_logs = _coerce_int(
        params.get("max_run_logs"),
        default=50,
        min_value=1,
        max_value=500,
    )

    bundle = create_support_bundle(
        state_dir=state_dir,
        out_path=str(out_path),
        since_hours=since_hours,
        max_run_logs=max_run_logs,
        include_queue=include_queue,
        include_config_redacted=_redact_config_for_broker(cfg),
        winget_path_hint=getattr(cfg, "winget_path", None),
        config_path=Path(config_path).expanduser(),
        extra_manifest={
            "ui_broker": {
                "protocol_version": UI_BROKER_PROTOCOL_VERSION,
                "request_source": "named_pipe",
            }
        },
    )
    return {
        "protocol_version": UI_BROKER_PROTOCOL_VERSION,
        "generated_at": _utcnow_iso(),
        "path": str(bundle),
        "file_name": bundle.name,
        "exists": bundle.exists(),
    }


def handle_ui_broker_request(
    request: dict[str, Any],
    *,
    state_dir: str | Path,
    config_path: str | Path,
) -> dict[str, Any]:
    if not isinstance(request, dict):
        return _response_err(None, "invalid_request", "request must be a JSON object")

    req_id_raw = request.get("request_id")
    request_id = str(req_id_raw).strip() if req_id_raw is not None else None
    method = str(request.get("method") or "").strip()
    params = request.get("params")
    if not isinstance(params, dict):
        params = {}

    if not method:
        return _response_err(request_id, "invalid_request", "method is required")

    if method == "Ping":
        return _response_ok(
            request_id,
            {
                "protocol_version": UI_BROKER_PROTOCOL_VERSION,
                "pipe_name": UI_BROKER_PIPE_NAME,
                "methods": ["Ping", "GetSnapshot", "GetDiagnostics", "CreateSupportBundle"],
                "ts": _utcnow_iso(),
            },
        )

    if method == "GetSnapshot":
        snapshot = collect_ui_snapshot(
            state_dir=state_dir,
            config_path=config_path,
        )
        return _response_ok(request_id, snapshot)

    if method == "GetDiagnostics":
        diagnostics = collect_ui_diagnostics(state_dir=state_dir, config_path=config_path)
        return _response_ok(request_id, diagnostics)

    if method == "CreateSupportBundle":
        result = _create_support_bundle_result(
            state_dir=state_dir,
            config_path=config_path,
            params=params,
        )
        return _response_ok(request_id, result)

    return _response_err(request_id, "unknown_method", f"unsupported method '{method}'")


def _require_windows_broker_deps() -> None:
    if (
        not _IS_WINDOWS
        or pywintypes is None
        or win32con is None
        or win32file is None
        or win32pipe is None
    ):
        raise RuntimeError("Windows named-pipe broker requires pywin32 on Windows")


def _build_pipe_security_attributes():
    if pywintypes is None or win32security is None:  # pragma: no cover
        return None
    # SYSTEM + Administrators full access; Interactive Users read/write for broker calls.
    sddl = "D:P(A;;GA;;;SY)(A;;GA;;;BA)(A;;GRGW;;;IU)"
    sd = win32security.ConvertStringSecurityDescriptorToSecurityDescriptor(
        sddl,
        win32security.SDDL_REVISION_1,
    )
    sa = pywintypes.SECURITY_ATTRIBUTES()
    sa.SECURITY_DESCRIPTOR = sd
    return sa


def _decode_request_line(raw: bytes) -> dict[str, Any]:
    line = raw.split(b"\n", 1)[0].strip()
    if not line:
        raise ValueError("empty request")
    payload = json.loads(line.decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("request root must be a JSON object")
    return payload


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


class UiBrokerServer:
    def __init__(
        self,
        *,
        state_dir: str | Path,
        config_path: str | Path,
        pipe_name: str = UI_BROKER_PIPE_NAME,
        logger: logging.Logger | None = None,
    ) -> None:
        self.state_dir = str(Path(state_dir))
        self.config_path = str(Path(config_path))
        self.pipe_name = pipe_name
        self.logger = logger or logging.getLogger("baseliner.ui_broker")
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._security_attributes = None
        if _IS_WINDOWS and pywintypes is not None and win32security is not None:
            try:
                self._security_attributes = _build_pipe_security_attributes()
            except Exception as exc:
                self.logger.warning("Failed to build pipe security descriptor: %s", exc)

    def start(self) -> bool:
        if self._thread is not None and self._thread.is_alive():
            return True
        if not _IS_WINDOWS:
            self.logger.info("UI broker disabled: non-Windows host")
            return False
        try:
            _require_windows_broker_deps()
        except Exception as exc:
            self.logger.warning("UI broker disabled: %s", exc)
            return False

        self._stop.clear()
        self._thread = threading.Thread(target=self._serve_loop, name="ui-broker", daemon=True)
        self._thread.start()
        self.logger.info("UI broker started pipe=%s", self.pipe_name)
        return True

    def stop(self, timeout_s: float = 5.0) -> None:
        self._stop.set()
        self._poke()
        t = self._thread
        if t is not None:
            t.join(timeout=timeout_s)
            self._thread = None
        self.logger.info("UI broker stopped")

    def _poke(self) -> None:
        if not _IS_WINDOWS:
            return
        try:
            request_ui_broker(method="Ping", pipe_name=self.pipe_name, timeout_ms=300)
        except Exception:
            pass

    def _client_allowed(self, handle) -> bool:
        if win32api is None or win32con is None or win32pipe is None or win32security is None:
            return True
        try:
            win32pipe.ImpersonateNamedPipeClient(handle)
            token = win32security.OpenThreadToken(
                win32api.GetCurrentThread(),
                win32con.TOKEN_QUERY,
                True,
            )
            try:
                sid_admin = win32security.CreateWellKnownSid(
                    win32security.WinBuiltinAdministratorsSid,
                    None,
                )
                sid_system = win32security.CreateWellKnownSid(
                    win32security.WinLocalSystemSid,
                    None,
                )
                sid_interactive = win32security.CreateWellKnownSid(
                    win32security.WinInteractiveSid,
                    None,
                )
                sid_users = win32security.CreateWellKnownSid(
                    win32security.WinBuiltinUsersSid,
                    None,
                )
                sid_authenticated = win32security.CreateWellKnownSid(
                    win32security.WinAuthenticatedUserSid,
                    None,
                )
                return bool(
                    win32security.CheckTokenMembership(token, sid_admin)
                    or win32security.CheckTokenMembership(token, sid_system)
                    or win32security.CheckTokenMembership(token, sid_interactive)
                    or win32security.CheckTokenMembership(token, sid_users)
                    or win32security.CheckTokenMembership(token, sid_authenticated)
                )
            finally:
                try:
                    token.Close()
                except Exception:
                    pass
        except Exception:
            # Pipe ACL is the primary guard. If token introspection fails
            # on a specific host build, allow and rely on ACL enforcement.
            return True
        finally:
            try:
                win32security.RevertToSelf()
            except Exception:
                pass

    def _create_pipe(self):
        assert win32pipe is not None
        mode = (
            win32pipe.PIPE_TYPE_MESSAGE
            | win32pipe.PIPE_READMODE_MESSAGE
            | win32pipe.PIPE_WAIT
            | int(getattr(win32pipe, "PIPE_REJECT_REMOTE_CLIENTS", 0))
        )
        return win32pipe.CreateNamedPipe(
            self.pipe_name,
            win32pipe.PIPE_ACCESS_DUPLEX,
            mode,
            win32pipe.PIPE_UNLIMITED_INSTANCES,
            _MAX_RESPONSE_BYTES,
            _MAX_REQUEST_BYTES,
            _PIPE_TIMEOUT_MS,
            self._security_attributes,
        )

    def _serve_loop(self) -> None:
        assert pywintypes is not None
        assert win32file is not None
        assert win32pipe is not None

        while not self._stop.is_set():
            pipe = None
            try:
                pipe = self._create_pipe()
                try:
                    win32pipe.ConnectNamedPipe(pipe, None)
                except pywintypes.error as exc:
                    if int(getattr(exc, "winerror", 0)) != 535:  # ERROR_PIPE_CONNECTED
                        raise

                if not self._client_allowed(pipe):
                    response = _response_err(None, "access_denied", "caller is not authorized")
                else:
                    _, raw = win32file.ReadFile(pipe, _MAX_REQUEST_BYTES, None)
                    request = _decode_request_line(bytes(raw))
                    response = handle_ui_broker_request(
                        request,
                        state_dir=self.state_dir,
                        config_path=self.config_path,
                    )

                encoded = (
                    json.dumps(response, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
                    + "\n"
                ).encode("utf-8")
                if len(encoded) > _MAX_RESPONSE_BYTES:
                    encoded = (
                        json.dumps(
                            _response_err(
                                str(response.get("request_id") or ""),
                                "response_too_large",
                                "response exceeds broker limit",
                            ),
                            sort_keys=True,
                            ensure_ascii=False,
                            separators=(",", ":"),
                        )
                        + "\n"
                    ).encode("utf-8")
                win32file.WriteFile(pipe, encoded)
                win32file.FlushFileBuffers(pipe)
            except Exception as exc:
                self.logger.warning("UI broker request failure: %s", exc)
            finally:
                if pipe is not None:
                    try:
                        win32pipe.DisconnectNamedPipe(pipe)
                    except Exception:
                        pass
                    try:
                        win32file.CloseHandle(pipe)
                    except Exception:
                        pass
