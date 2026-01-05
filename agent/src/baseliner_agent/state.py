from __future__ import annotations

import base64
import importlib.metadata
import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path

from .security.dpapi import protect_bytes, unprotect_bytes


def default_state_dir() -> Path:
    programdata = os.environ.get("ProgramData") or r"C:\ProgramData"
    return Path(programdata) / "Baseliner"


def _ensure_dir(p: Path) -> None:
    p.mkdir(parents=True, exist_ok=True)


def get_installed_agent_version() -> str | None:
    try:
        return importlib.metadata.version("baseliner-agent")
    except Exception:
        return None


def normalize_version(v: str | None) -> str | None:
    if v is None:
        return None
    return v.removesuffix("-dev").strip()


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

    # Legacy field kept for backwards compatibility with older agent builds.
    # New code should prefer last_applied_policy_hash / last_reported_policy_hash.
    last_policy_hash: str | None = None

    agent_version: str = "0.2.3"

    @staticmethod
    def load(state_dir: str | Path) -> "AgentState":
        sd = Path(state_dir)
        path = sd / "state.json"
        if not path.exists():
            st = AgentState()
            installed = get_installed_agent_version()
            st.agent_version = installed or normalize_version(st.agent_version) or st.agent_version
            return st

        data = json.loads(path.read_text(encoding="utf-8-sig") or "{}")
        st = AgentState()
        st.device_id = data.get("device_id")
        st.device_key = data.get("device_key")

        # New fields
        st.last_applied_policy_hash = data.get("last_applied_policy_hash")
        st.last_reported_policy_hash = data.get("last_reported_policy_hash")
        st.last_observed_state_hash = data.get("last_observed_state_hash")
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

        # Legacy field
        st.last_policy_hash = data.get("last_policy_hash")

        # Backfill: older state.json only had last_policy_hash. Treat it as both applied+reported.
        if st.last_policy_hash and not st.last_applied_policy_hash:
            st.last_applied_policy_hash = st.last_policy_hash
        if st.last_policy_hash and not st.last_reported_policy_hash:
            st.last_reported_policy_hash = st.last_policy_hash

        # Keep legacy alias in sync for older tooling.
        if not st.last_policy_hash:
            st.last_policy_hash = st.last_reported_policy_hash or st.last_applied_policy_hash

        installed = get_installed_agent_version()
        stored = normalize_version(data.get("agent_version"))

        st.agent_version = (
            installed or stored or normalize_version(st.agent_version) or st.agent_version
        )
        return st

    def save(self, state_dir: str | Path) -> None:
        sd = Path(state_dir)
        _ensure_dir(sd)
        path = sd / "state.json"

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
        path.write_text(
            json.dumps(payload, indent=2, sort_keys=True),
            encoding="utf-8-sig",
        )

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
            return p

    q = sd / "queue"
    _ensure_dir(q)
    return q
