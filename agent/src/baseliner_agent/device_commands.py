from __future__ import annotations

import json
import uuid
from typing import Any, Callable

from .http_client import ApiClient
from .reporting import utcnow_iso
from .state import AgentState

# Keep in sync with server-side max_output_bytes/defaults.
_MAX_TEXT_BYTES = 64 * 1024


def _truncate_utf8(text: str, limit_bytes: int = _MAX_TEXT_BYTES) -> str:
    if text is None:
        return ""
    b = text.encode("utf-8", errors="replace")
    if len(b) <= limit_bytes:
        return text
    return b[:limit_bytes].decode("utf-8", errors="ignore")


def _collect_diagnostics(state: AgentState) -> dict[str, Any]:
    # NOTE: do NOT include device_token or other secrets.
    return {
        "device_id": state.device_id,
        "device_key": state.device_key,
        "agent_version": state.agent_version,
        "last_server_url": state.last_server_url,
        "last_run_at": state.last_run_at,
        "last_success_at": state.last_success_at,
        "last_failed_at": state.last_failed_at,
        "consecutive_failures": state.consecutive_failures,
        "last_http_ok_at": state.last_http_ok_at,
        "last_heartbeat_at": state.last_heartbeat_at,
        "last_heartbeat_status": state.last_heartbeat_status,
        "last_policy_poll_at": state.last_policy_poll_at,
        "last_polled_policy_hash": state.last_polled_policy_hash,
        "last_applied_policy_hash": state.last_applied_policy_hash,
        "last_reported_policy_hash": state.last_reported_policy_hash,
        "apply_interval_seconds": state.apply_interval_seconds,
        "heartbeat_interval_seconds": state.heartbeat_interval_seconds,
        "next_apply_due_at": state.next_apply_due_at,
        "next_heartbeat_due_at": state.next_heartbeat_due_at,
    }


def process_device_commands_once(
    *,
    server: str,
    state_dir: str,
    client: ApiClient | None = None,
    trigger_run_fn: Callable[[str, str], None] | None = None,
) -> bool:
    """Fetch at most one queued command, lease it, execute, and report completion.

    Returns True if a command was processed (success or failure), otherwise False.
    """
    state = AgentState.load(state_dir)
    token = state.load_device_token(state_dir)

    corr = f"cmd-{uuid.uuid4()}"
    client = client or ApiClient(server, device_token=token, correlation_id=corr)

    # 1) Fetch next command (204 if none)
    nxt = client.request_json(
        "GET",
        "/api/v1/device/commands/next",
        expected_statuses={200, 204},
        correlation_id=corr,
    )
    if nxt.status == 204 or not nxt.data:
        return False

    cmd = nxt.data
    cmd_id = cmd.get("id")
    if not cmd_id:
        return False

    # 2) Lease
    lease = client.request_json(
        "POST",
        f"/api/v1/device/commands/{cmd_id}/lease",
        payload={},
        expected_statuses={200, 404, 409},
        correlation_id=corr,
    )
    if lease.status != 200:
        return False

    started_at = utcnow_iso()
    status = "succeeded"
    output: str | None = None
    error: str | None = None

    # 3) Execute (MVP: trigger_run, one_off.collect_diagnostics)
    try:
        ctype = cmd.get("type")
        payload = cmd.get("payload") if isinstance(cmd.get("payload"), dict) else {}

        if ctype == "trigger_run":
            if trigger_run_fn is None:
                from .agent import run_once

                run_once(server=server, state_dir=state_dir, force=True)
            else:
                trigger_run_fn(server, state_dir)
            output = json.dumps({"message": "trigger_run executed"}, sort_keys=True)
        elif ctype == "one_off":
            op = payload.get("op") if isinstance(payload, dict) else None
            if op == "collect_diagnostics":
                diag = _collect_diagnostics(state)
                output = json.dumps(diag, sort_keys=True)
            else:
                raise RuntimeError(f"Unsupported one_off op: {op!r}")
        else:
            raise RuntimeError(f"Unsupported command type: {ctype!r}")
    except Exception as e:
        status = "failed"
        error = str(e)

    finished_at = utcnow_iso()

    # 4) Complete (best-effort; don't throw)
    try:
        body: dict[str, Any] = {
            "status": status,
            "started_at": started_at,
            "finished_at": finished_at,
        }
        if output:
            body["output"] = _truncate_utf8(output)
        if error:
            body["error"] = _truncate_utf8(error)

        client.request_json(
            "POST",
            f"/api/v1/device/commands/{cmd_id}/complete",
            payload=body,
            expected_statuses={200, 404, 409},
            correlation_id=corr,
        )
    except Exception:
        pass

    return True
