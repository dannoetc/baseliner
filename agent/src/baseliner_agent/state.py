from __future__ import annotations

import base64
import importlib.metadata
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import __version__ as PACKAGE_VERSION
from .security.dpapi import protect_bytes, unprotect_bytes


def default_state_dir() -> Path:
    programdata = os.environ.get("ProgramData") or r"C:\ProgramData"
    return Path(programdata) / "Baseliner"


def _ensure_dir(p: Path) -> None:
    p.mkdir(parents=True, exist_ok=True)


def _is_windows() -> bool:
    return os.name == "nt"


def _apply_restrictive_acl(path: Path, *, is_dir: bool) -> bool:
    """
    Restrict ACLs to SYSTEM + Administrators.

    Best-effort: never raises.
    """
    if not _is_windows() or not path.exists():
        return False
    try:
        if is_dir:
            grants = ["SYSTEM:(OI)(CI)(F)", "Administrators:(OI)(CI)(F)"]
        else:
            grants = ["SYSTEM:(F)", "Administrators:(F)"]
        cmd = ["icacls", str(path), "/inheritance:r", "/grant:r", *grants]
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=10,
            shell=False,
            check=False,
        )
        return res.returncode == 0
    except Exception:
        return False


def _token_acl_allowed_principals() -> set[str]:
    return {
        "nt authority\\system",
        "authority\\system",
        "builtin\\administrators",
        "administrators",
    }


def _token_acl_ignored_principals() -> set[str]:
    return {
        "mandatory label\\high mandatory level",
        "mandatory label\\system mandatory level",
    }


def _token_acl_principals(path: Path) -> set[str]:
    if not _is_windows() or not path.exists():
        return set()
    try:
        res = subprocess.run(
            ["icacls", str(path)],
            capture_output=True,
            text=True,
            timeout=10,
            shell=False,
            check=False,
        )
    except Exception:
        return set()
    if res.returncode != 0:
        return set()

    principals: set[str] = set()
    path_str = str(path).strip().lower()
    for line in (res.stdout or "").splitlines():
        marker = line.rfind(":(")
        if marker < 0:
            continue
        if "Successfully processed" in line or "Failed processing" in line:
            continue
        lhs = line[:marker].strip()
        if not lhs:
            continue
        # On the first line icacls can include "<path> <principal>:(...)"
        # Strip the exact path prefix if present, preserving principal names
        # that contain spaces (for example, "NT AUTHORITY\\SYSTEM").
        lhs_lower = lhs.lower()
        if lhs_lower.startswith(path_str):
            lhs = lhs[len(path_str) :].strip()
        principal = re.sub(r"\s+", " ", lhs.strip()).lower()
        if principal:
            principals.add(principal)
    return principals


def check_device_token_acl(state_dir: str | Path) -> dict[str, object]:
    """
    Inspect token-file ACL and return whether it is restricted to expected principals.
    """
    token_path = Path(state_dir) / "device_token.dpapi"
    if not _is_windows():
        return {"ok": True, "exists": token_path.exists(), "principals": [], "unexpected": []}
    if not token_path.exists():
        return {"ok": True, "exists": False, "principals": [], "unexpected": []}

    principals = _token_acl_principals(token_path)
    allowed = _token_acl_allowed_principals()
    ignored = _token_acl_ignored_principals()
    unexpected = sorted([p for p in principals if p not in allowed and p not in ignored])
    return {
        "ok": len(unexpected) == 0,
        "exists": True,
        "path": str(token_path),
        "principals": sorted(principals),
        "unexpected": unexpected,
    }


def normalize_version(v: str | None) -> str | None:
    if v is None:
        return None
    return v.removesuffix("-dev").strip()


def _is_frozen_runtime() -> bool:
    return bool(getattr(sys, "frozen", False) or getattr(sys, "_MEIPASS", None))


def get_installed_agent_version() -> str | None:
    # Frozen builds should trust the embedded package constant first. Importlib metadata
    # can resolve to an unrelated/stale host-side editable install on the same machine.
    normalized_package = normalize_version(PACKAGE_VERSION)
    if _is_frozen_runtime() and normalized_package:
        return normalized_package

    # Preferred for non-frozen installs (pip/editable).
    for dist_name in ("baseliner-agent", "baseliner_agent"):
        try:
            version = importlib.metadata.version(dist_name)
            normalized = normalize_version(version)
            if normalized:
                return normalized
        except Exception:
            continue
    # Frozen builds often do not include distribution metadata; fall back to package constant.
    return normalized_package or None


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _coerce_str_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _coerce_reason_list(value: Any, *, limit: int = 16) -> list[str]:
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value:
        text = str(item or "").strip()
        if not text or text in out:
            continue
        out.append(text)
        if len(out) >= limit:
            break
    return out


def _parse_state_text(text: str) -> dict:
    raw = (text or "").strip()
    if not raw:
        return {}
    data = json.loads(raw)
    return data if isinstance(data, dict) else {}


def _read_state_file(path: Path) -> dict:
    return _parse_state_text(path.read_text(encoding="utf-8-sig"))


def _quarantine_corrupt_state(path: Path) -> Path | None:
    try:
        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        bad_path = path.with_name(f"{path.name}.bad-{ts}")
        path.replace(bad_path)
        return bad_path
    except Exception:
        return None


def _maybe_backup_state(path: Path, backup_path: Path) -> None:
    if not path.exists():
        return
    try:
        _read_state_file(path)
    except Exception:
        return
    try:
        shutil.copyfile(path, backup_path)
    except Exception:
        return


def _emit_state_recovery_event(
    *,
    status: str,
    error: str | None,
    corrupt_path: Path | None,
    recovery_source: str | None,
) -> None:
    if os.name != "nt":
        return
    try:
        from . import windows_eventlog

        data = {
            "status": status,
            "error": error,
            "corrupt_path": str(corrupt_path) if corrupt_path else None,
            "recovery_source": recovery_source,
        }
        if status == "recovered":
            windows_eventlog.emit_warning(1600, "State file corrupted; recovered from backup", data)
        elif status == "reset":
            windows_eventlog.emit_error(1601, "State file corrupted; reset to defaults", data)
    except Exception:
        return


@dataclass
class AgentState:
    device_id: str | None = None
    device_key: str | None = None

    # Hash of the effective policy that was last *applied locally* (i.e., a run completed).
    last_applied_policy_hash: str | None = None

    # Hash of the effective policy that was last *reported successfully* to the server.
    last_reported_policy_hash: str | None = None

    # Hash representing the last observed local state derived from detect/validate evidence.
    # Used for drift-awareness and debugging.
    last_observed_state_hash: str | None = None
    last_full_sweep_at: str | None = None
    last_full_sweep_policy_hash: str | None = None
    last_quick_run_at: str | None = None
    drift_suspected: bool = True
    drift_reasons: list[str] = field(default_factory=list)
    force_full_sweep_pending: bool = False

    # ISO timestamp (UTC) of the last local run completion.
    last_run_at: str | None = None

    # --- Agent health fields (MVP+): all optional, safe to ignore ---
    last_success_at: str | None = None
    last_failed_at: str | None = None
    consecutive_failures: int = 0

    # Last time we successfully talked to the server (report POST or queue flush).
    last_http_ok_at: str | None = None

    # Heartbeat metadata (best-effort)
    last_heartbeat_at: str | None = None
    last_heartbeat_status: str | None = None
    last_policy_poll_at: str | None = None
    last_polled_policy_hash: str | None = None
    # Strong ETag (including quotes) from /api/v1/device/policy.
    # Used for conditional GET (If-None-Match) to avoid re-downloading the policy
    # when it is unchanged.
    last_polled_policy_etag: str | None = None

    # Most recent run status/exit (best-effort; useful for debugging)
    last_run_status: str | None = None  # "succeeded"/"failed" etc
    last_run_exit: int | None = None

    # Handy breadcrumb for field debugging
    last_server_url: str | None = None

    # --- Scheduler metadata (best-effort; written by run-loop) ---
    apply_interval_seconds: int | None = None
    heartbeat_interval_seconds: int | None = None
    next_apply_due_at: str | None = None
    next_heartbeat_due_at: str | None = None
    next_command_poll_due_at: str | None = None
    command_poll_interval_seconds: int | None = None
    jitter_seconds: int | None = None
    allow_run_library_script_commands: bool | None = None
    service_runtime_mode: str | None = None
    service_run_loop_thread_alive: bool | None = None
    service_last_loop_tick_at: str | None = None
    service_loop_exception_count_rolling: int = 0
    service_restart_backoff_seconds_current: int | None = None
    service_degraded_mode: bool | None = None

    # Last effective settings materialized from policy.agent_settings.
    policy_agent_settings: dict[str, object] = field(default_factory=dict)

    # Legacy field kept for backwards compatibility with older agent builds.
    # New code should prefer last_applied_policy_hash / last_reported_policy_hash.
    last_policy_hash: str | None = None

    # Per-resource state snapshots used for transition signaling across runs.
    # Keyed by canonical resource key (for example winget.package:<rid>:<package_id>).
    resource_state_index: dict[str, dict[str, object]] = field(default_factory=dict)

    # State file health metadata (best-effort).
    state_file_status: str | None = None  # ok/missing/recovered/reset
    state_file_last_recovery_at: str | None = None
    state_file_last_recovery_source: str | None = None
    state_file_last_error: str | None = None
    state_file_last_corrupt_path: str | None = None

    # Runtime subsystem diagnostics (best-effort).
    subsystem_status: dict[str, dict[str, object]] = field(default_factory=dict)

    agent_version: str = "0.18.0"

    @staticmethod
    def load(state_dir: str | Path) -> "AgentState":
        sd = Path(state_dir)
        path = sd / "state.json"
        if not path.exists():
            st = AgentState()
            installed = get_installed_agent_version()
            st.agent_version = installed or normalize_version(st.agent_version) or st.agent_version
            st.state_file_status = "missing"
            return st

        data: dict = {}
        state_file_status = "ok"
        state_file_error: str | None = None
        state_file_recovered_at: str | None = None
        state_file_recovery_source: str | None = None
        state_file_corrupt_path: Path | None = None

        try:
            data = _read_state_file(path)
        except Exception as e:
            state_file_error = str(e)
            state_file_corrupt_path = _quarantine_corrupt_state(path)
            backup_path = path.with_suffix(path.suffix + ".bak")
            try:
                data = _read_state_file(backup_path)
                state_file_status = "recovered"
                state_file_recovery_source = "backup"
            except Exception:
                data = {}
                state_file_status = "reset"
            state_file_recovered_at = _utcnow_iso()
            _emit_state_recovery_event(
                status=state_file_status,
                error=state_file_error,
                corrupt_path=state_file_corrupt_path,
                recovery_source=state_file_recovery_source,
            )

        st = AgentState()
        st.device_id = data.get("device_id")
        st.device_key = data.get("device_key")

        # New fields
        st.last_applied_policy_hash = data.get("last_applied_policy_hash")
        st.last_reported_policy_hash = data.get("last_reported_policy_hash")
        st.last_observed_state_hash = data.get("last_observed_state_hash")
        st.last_full_sweep_at = data.get("last_full_sweep_at")
        st.last_full_sweep_policy_hash = data.get("last_full_sweep_policy_hash")
        st.last_quick_run_at = data.get("last_quick_run_at")
        drift_suspected = data.get("drift_suspected")
        st.drift_suspected = bool(drift_suspected) if isinstance(drift_suspected, bool) else True
        st.drift_reasons = _coerce_reason_list(data.get("drift_reasons"))
        force_full_sweep_pending = data.get("force_full_sweep_pending")
        st.force_full_sweep_pending = (
            bool(force_full_sweep_pending) if isinstance(force_full_sweep_pending, bool) else False
        )
        st.last_run_at = data.get("last_run_at")

        # Health fields (all optional)
        st.last_success_at = data.get("last_success_at")
        st.last_failed_at = data.get("last_failed_at")
        try:
            st.consecutive_failures = int(data.get("consecutive_failures") or 0)
        except Exception:
            st.consecutive_failures = 0
        st.last_http_ok_at = data.get("last_http_ok_at")
        st.last_heartbeat_at = data.get("last_heartbeat_at")
        st.last_heartbeat_status = data.get("last_heartbeat_status")
        st.last_policy_poll_at = data.get("last_policy_poll_at")
        st.last_polled_policy_hash = data.get("last_polled_policy_hash")
        st.last_polled_policy_etag = data.get("last_polled_policy_etag")
        st.last_run_status = data.get("last_run_status")
        st.last_run_exit = data.get("last_run_exit")
        st.last_server_url = data.get("last_server_url")

        # State file health (stored for historical diagnostics)
        st.state_file_last_recovery_at = data.get("state_file_last_recovery_at")
        st.state_file_last_recovery_source = data.get("state_file_last_recovery_source")
        st.state_file_last_error = data.get("state_file_last_error")
        st.state_file_last_corrupt_path = data.get("state_file_last_corrupt_path")
        subsystem_status = data.get("subsystem_status")
        st.subsystem_status = (
            {str(k): v for k, v in subsystem_status.items() if isinstance(v, dict)}
            if isinstance(subsystem_status, dict)
            else {}
        )

        # Scheduler metadata (all optional)
        try:
            v = data.get("apply_interval_seconds")
            st.apply_interval_seconds = int(v) if v is not None else None
        except Exception:
            st.apply_interval_seconds = None
        try:
            v = data.get("heartbeat_interval_seconds")
            st.heartbeat_interval_seconds = int(v) if v is not None else None
        except Exception:
            st.heartbeat_interval_seconds = None
        st.next_apply_due_at = data.get("next_apply_due_at")
        st.next_heartbeat_due_at = data.get("next_heartbeat_due_at")
        st.next_command_poll_due_at = data.get("next_command_poll_due_at")
        try:
            v = data.get("command_poll_interval_seconds")
            st.command_poll_interval_seconds = int(v) if v is not None else None
        except Exception:
            st.command_poll_interval_seconds = None
        try:
            v = data.get("jitter_seconds")
            st.jitter_seconds = int(v) if v is not None else None
        except Exception:
            st.jitter_seconds = None
        allow_run_library = data.get("allow_run_library_script_commands")
        if isinstance(allow_run_library, bool):
            st.allow_run_library_script_commands = allow_run_library
        else:
            st.allow_run_library_script_commands = None
        runtime_mode = data.get("service_runtime_mode")
        st.service_runtime_mode = str(runtime_mode).strip() if runtime_mode is not None else None
        loop_alive = data.get("service_run_loop_thread_alive")
        st.service_run_loop_thread_alive = (
            bool(loop_alive) if isinstance(loop_alive, bool) else None
        )
        st.service_last_loop_tick_at = data.get("service_last_loop_tick_at")
        try:
            v = data.get("service_loop_exception_count_rolling")
            st.service_loop_exception_count_rolling = int(v) if v is not None else 0
        except Exception:
            st.service_loop_exception_count_rolling = 0
        try:
            v = data.get("service_restart_backoff_seconds_current")
            st.service_restart_backoff_seconds_current = int(v) if v is not None else None
        except Exception:
            st.service_restart_backoff_seconds_current = None
        degraded_mode = data.get("service_degraded_mode")
        st.service_degraded_mode = bool(degraded_mode) if isinstance(degraded_mode, bool) else None
        settings_map = data.get("policy_agent_settings")
        st.policy_agent_settings = settings_map if isinstance(settings_map, dict) else {}

        # Legacy field
        st.last_policy_hash = data.get("last_policy_hash")
        idx = data.get("resource_state_index")
        st.resource_state_index = idx if isinstance(idx, dict) else {}

        # Set current file health (do not discard historical fields)
        st.state_file_status = state_file_status
        if state_file_status in {"recovered", "reset"}:
            st.state_file_last_recovery_at = (
                state_file_recovered_at or st.state_file_last_recovery_at
            )
            st.state_file_last_recovery_source = (
                state_file_recovery_source or st.state_file_last_recovery_source
            )
            st.state_file_last_error = state_file_error or st.state_file_last_error
            if state_file_corrupt_path is not None:
                st.state_file_last_corrupt_path = str(state_file_corrupt_path)
            st.mark_drift(
                "state_file_recovered" if state_file_status == "recovered" else "state_file_reset"
            )

        # Backfill: older state.json only had last_policy_hash. Treat it as both applied+reported.
        if st.last_policy_hash and not st.last_applied_policy_hash:
            st.last_applied_policy_hash = st.last_policy_hash
        if st.last_policy_hash and not st.last_reported_policy_hash:
            st.last_reported_policy_hash = st.last_policy_hash
        if st.last_policy_hash and not st.last_full_sweep_policy_hash:
            st.last_full_sweep_policy_hash = st.last_policy_hash

        # Keep legacy alias in sync for older tooling.
        if not st.last_policy_hash:
            st.last_policy_hash = st.last_reported_policy_hash or st.last_applied_policy_hash

        installed = get_installed_agent_version()
        stored = normalize_version(data.get("agent_version"))

        st.agent_version = (
            installed or stored or normalize_version(st.agent_version) or st.agent_version
        )
        return st

    def mark_drift(self, reason: str) -> None:
        text = str(reason or "").strip()
        if not text:
            return
        self.drift_suspected = True
        reasons = list(self.drift_reasons or [])
        if text in reasons:
            reasons = [item for item in reasons if item != text]
        reasons.append(text)
        self.drift_reasons = reasons[-16:]

    def clear_drift(self) -> None:
        self.drift_suspected = False
        self.drift_reasons = []

    def record_subsystem_error(self, subsystem: str, error: Exception | str) -> None:
        name = str(subsystem or "").strip()
        if not name:
            return
        current = _coerce_str_dict(self.subsystem_status.get(name))
        count = 0
        try:
            count = int(current.get("failure_count") or 0)
        except Exception:
            count = 0
        self.subsystem_status[name] = {
            "status": "error",
            "last_error": str(error),
            "last_error_at": _utcnow_iso(),
            "last_ok_at": current.get("last_ok_at"),
            "failure_count": count + 1,
        }

    def clear_subsystem_error(self, subsystem: str) -> None:
        name = str(subsystem or "").strip()
        if not name:
            return
        current = _coerce_str_dict(self.subsystem_status.get(name))
        if not current:
            return
        self.subsystem_status[name] = {
            "status": "ok",
            "last_error": current.get("last_error"),
            "last_error_at": current.get("last_error_at"),
            "last_ok_at": _utcnow_iso(),
            "failure_count": int(current.get("failure_count") or 0),
        }

    def save(self, state_dir: str | Path) -> None:
        sd = Path(state_dir)
        _ensure_dir(sd)
        path = sd / "state.json"
        backup_path = path.with_suffix(path.suffix + ".bak")

        # Keep legacy alias in sync on write.
        self.last_policy_hash = (
            self.last_reported_policy_hash or self.last_applied_policy_hash or self.last_policy_hash
        )

        self.agent_version = (
            get_installed_agent_version()
            or normalize_version(self.agent_version)
            or self.agent_version
        )

        payload = asdict(self)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(
            json.dumps(payload, indent=2, sort_keys=True),
            encoding="utf-8-sig",
        )
        _maybe_backup_state(path, backup_path)
        tmp.replace(path)

    @staticmethod
    def _token_path(state_dir: str | Path) -> Path:
        return Path(state_dir) / "device_token.dpapi"

    def save_device_token(self, state_dir: str | Path, device_token: str) -> None:
        """
        Persist device token protected via DPAPI (LocalMachine scope),
        then base64-encode it to an ASCII file.
        """
        sd = Path(state_dir)
        _ensure_dir(sd)

        token_bytes = (device_token or "").encode("utf-8")
        protected = protect_bytes(token_bytes, local_machine=True)
        b64 = base64.b64encode(protected).decode("ascii")

        path = self._token_path(sd)
        path.write_text(b64, encoding="ascii")
        _apply_restrictive_acl(path, is_dir=False)

    def load_device_token(self, state_dir: str | Path) -> str:
        """
        Load DPAPI-protected token from disk and return as UTF-8 string.
        """
        path = self._token_path(state_dir)
        if not path.exists():
            raise RuntimeError(
                f"device is not enrolled (missing {path}). run: baseliner_agent enroll ..."
            )

        raw = path.read_text(encoding="ascii").strip()

        # Accept either base64 (preferred) or legacy raw bytes file.
        protected: bytes
        try:
            protected = base64.b64decode(raw, validate=True)
        except Exception:
            protected = path.read_bytes()

        plain = unprotect_bytes(protected)
        return plain.decode("utf-8", errors="strict")


def ensure_queue_dir(state_dir: str | Path) -> Path:
    """
    Ensure the on-disk queue directory exists for offline report spooling.

    reporting.py expects this helper.
    """
    sd = Path(state_dir)
    _ensure_dir(sd)

    # Backwards/forwards-friendly: if an older queue dir exists, keep using it.
    for name in ("queue", "queued_reports", "report_queue"):
        p = sd / name
        if p.exists() and p.is_dir():
            _apply_restrictive_acl(p, is_dir=True)
            return p

    q = sd / "queue"
    _ensure_dir(q)
    _apply_restrictive_acl(q, is_dir=True)
    return q
