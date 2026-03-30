from __future__ import annotations

import sys
import types
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

dpapi_stub = types.ModuleType("baseliner_agent.security.dpapi")
dpapi_stub.protect_bytes = lambda b, local_machine=None: b  # type: ignore[attr-defined]
dpapi_stub.unprotect_bytes = lambda b: b  # type: ignore[attr-defined]
sys.modules.setdefault("baseliner_agent.security.dpapi", dpapi_stub)

from baseliner_agent import agent as agent_module  # noqa: E402
from baseliner_agent.http_client import ApiResponse  # noqa: E402


class _State:
    def __init__(self, policy_hash: str) -> None:
        self.device_id = "dev-1"
        self.device_key = "host-1"
        self.agent_version = "0.3.1"
        self.last_applied_policy_hash = policy_hash
        self.last_reported_policy_hash = policy_hash
        self.last_polled_policy_hash = policy_hash
        self.last_full_sweep_policy_hash = policy_hash
        self.last_full_sweep_at = datetime.now(timezone.utc).isoformat()
        self.last_quick_run_at = None
        self.last_observed_state_hash = "obs-1"
        self.drift_suspected = False
        self.drift_reasons: list[str] = []
        self.force_full_sweep_pending = False
        self.policy_agent_settings = {"drift_sweep_interval_seconds": 86400}
        self.last_polled_policy_etag: str | None = None
        self.last_policy_poll_at = None
        self.last_server_url = None
        self.last_http_ok_at = None
        self.last_run_at = None
        self.last_success_at = None
        self.last_failed_at = None
        self.last_run_status = None
        self.last_run_exit = None
        self.consecutive_failures = 0
        self.saved = False

    def load_device_token(self, _state_dir: str) -> str:
        return "tok"

    def save(self, _state_dir: str) -> None:
        self.saved = True

    def mark_drift(self, reason: str) -> None:
        self.drift_suspected = True
        if reason not in self.drift_reasons:
            self.drift_reasons.append(reason)

    def clear_drift(self) -> None:
        self.drift_suspected = False
        self.drift_reasons = []

    def record_subsystem_error(self, *_args, **_kwargs) -> None:
        return None

    def clear_subsystem_error(self, *_args, **_kwargs) -> None:
        return None


class _Client:
    def __init__(self, *, raise_post: bool = False) -> None:
        self.raise_post = raise_post
        self.posts: list[tuple[str, dict]] = []

    def request_json(self, method: str, path: str, **kwargs):  # noqa: ANN001
        assert method == "GET"
        assert path == "/api/v1/device/policy"
        return ApiResponse(data=None, status=304, headers={"etag": '"etag-1"'}, request_id="req-1")

    def post_json(self, path: str, payload: dict, **kwargs):  # noqa: ANN001
        self.posts.append((path, payload))
        if self.raise_post:
            raise RuntimeError("post failed")
        return ApiResponse(data={"run_id": "run-1"}, status=200, headers={}, request_id="req-2")


class _ClientPolicyFetchError(_Client):
    def request_json(self, method: str, path: str, **kwargs):  # noqa: ANN001
        raise RuntimeError("policy fetch failed")


class _Client304Then200:
    def __init__(self) -> None:
        self.req_calls = 0
        self.posts: list[tuple[str, dict]] = []

    def request_json(self, method: str, path: str, **kwargs):  # noqa: ANN001
        assert method == "GET"
        assert path == "/api/v1/device/policy"
        self.req_calls += 1
        if self.req_calls == 1:
            return ApiResponse(
                data=None,
                status=304,
                headers={"etag": '"hash-new"'},
                request_id="req-304",
            )
        return ApiResponse(
            data={
                "mode": "enforce",
                "policy_id": "policy-1",
                "policy_name": "Policy 1",
                "sources": [{"policy_id": "policy-1"}],
                "document": {"resources": []},
                "effective_policy_hash": "hash-new",
            },
            status=200,
            headers={"etag": '"hash-new"'},
            request_id="req-200",
        )

    def post_json(self, path: str, payload: dict, **kwargs):  # noqa: ANN001
        self.posts.append((path, payload))
        return ApiResponse(data={"run_id": "run-1"}, status=200, headers={}, request_id="req-post")


def test_run_once_fast_path_posts_to_device_reports(monkeypatch, tmp_path: Path) -> None:
    state = _State(policy_hash="hash-1")
    client = _Client()
    import baseliner_agent.local_logging as local_logging
    import baseliner_agent.state as state_module

    monkeypatch.setattr(agent_module.AgentState, "load", lambda sd: state)
    monkeypatch.setattr(agent_module, "ApiClient", lambda *args, **kwargs: client)
    monkeypatch.setattr(state_module, "_apply_restrictive_acl", lambda *args, **kwargs: False)
    monkeypatch.setattr(local_logging, "_apply_restrictive_acl", lambda *args, **kwargs: False)
    monkeypatch.setattr(
        agent_module, "prune_run_logs", lambda *args, **kwargs: {"removed_files": 0}
    )
    monkeypatch.setattr(agent_module, "log_event", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        agent_module, "new_run_log_path", lambda *args, **kwargs: tmp_path / "run.jsonl"
    )
    monkeypatch.setattr(
        agent_module, "write_health", lambda *args, **kwargs: tmp_path / "health.json"
    )
    monkeypatch.setattr(agent_module, "_flush_queue", lambda *args, **kwargs: None)

    agent_module.run_once(server="https://example.test", state_dir=str(tmp_path), force=False)

    assert len(client.posts) == 1
    path, payload = client.posts[0]
    assert path == "/api/v1/device/reports"
    assert payload["run_kind"] == "heartbeat"
    assert payload["items"] == []
    assert payload["summary"]["reason"] == "policy_not_modified_quick"
    assert payload["summary"]["policy_fresh"] is True
    assert payload["summary"]["validation_mode"] == "quick"
    assert "kind" not in payload
    assert state.saved is True


def test_run_once_fast_path_report_failure_is_contained(monkeypatch, tmp_path: Path) -> None:
    state = _State(policy_hash="hash-1")
    client = _Client(raise_post=True)
    queued: list[dict] = []
    import baseliner_agent.local_logging as local_logging
    import baseliner_agent.state as state_module

    monkeypatch.setattr(agent_module.AgentState, "load", lambda sd: state)
    monkeypatch.setattr(agent_module, "ApiClient", lambda *args, **kwargs: client)
    monkeypatch.setattr(state_module, "_apply_restrictive_acl", lambda *args, **kwargs: False)
    monkeypatch.setattr(local_logging, "_apply_restrictive_acl", lambda *args, **kwargs: False)
    monkeypatch.setattr(
        agent_module, "prune_run_logs", lambda *args, **kwargs: {"removed_files": 0}
    )
    monkeypatch.setattr(agent_module, "log_event", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        agent_module, "new_run_log_path", lambda *args, **kwargs: tmp_path / "run.jsonl"
    )
    monkeypatch.setattr(
        agent_module, "write_health", lambda *args, **kwargs: tmp_path / "health.json"
    )
    monkeypatch.setattr(agent_module, "_flush_queue", lambda *args, **kwargs: None)
    monkeypatch.setattr(agent_module, "prune_queue", lambda *args, **kwargs: {"removed_files": 0})

    def _queue_report_stub(sd: str, payload: dict) -> Path:
        queued.append(payload)
        return tmp_path / "queue" / "item.json"

    monkeypatch.setattr(
        agent_module,
        "queue_report",
        _queue_report_stub,
    )

    # Must not raise when the fast-path report post fails.
    agent_module.run_once(server="https://example.test", state_dir=str(tmp_path), force=False)

    assert len(client.posts) == 1
    assert queued


def test_run_once_fast_path_emits_queue_slo_signals(monkeypatch, tmp_path: Path) -> None:
    state = _State(policy_hash="hash-1")
    client = _Client()
    calls: list[tuple[str, str, Path]] = []
    import baseliner_agent.local_logging as local_logging
    import baseliner_agent.state as state_module

    monkeypatch.setattr(agent_module.AgentState, "load", lambda sd: state)
    monkeypatch.setattr(agent_module, "ApiClient", lambda *args, **kwargs: client)
    monkeypatch.setattr(state_module, "_apply_restrictive_acl", lambda *args, **kwargs: False)
    monkeypatch.setattr(local_logging, "_apply_restrictive_acl", lambda *args, **kwargs: False)
    monkeypatch.setattr(
        agent_module, "prune_run_logs", lambda *args, **kwargs: {"removed_files": 0}
    )
    monkeypatch.setattr(agent_module, "log_event", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        agent_module, "new_run_log_path", lambda *args, **kwargs: tmp_path / "run.jsonl"
    )
    monkeypatch.setattr(
        agent_module, "write_health", lambda *args, **kwargs: tmp_path / "health.json"
    )
    monkeypatch.setattr(agent_module, "_flush_queue", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        agent_module,
        "_emit_queue_slo_signals",
        lambda *, state_dir, run_log, local_run_id: calls.append(
            (state_dir, local_run_id, run_log)
        ),
    )

    agent_module.run_once(server="https://example.test", state_dir=str(tmp_path), force=False)

    assert len(calls) == 2
    assert all(call[0] == str(tmp_path) for call in calls)


def test_run_once_policy_fetch_failure_still_emits_queue_slo(monkeypatch, tmp_path: Path) -> None:
    state = _State(policy_hash="hash-1")
    client = _ClientPolicyFetchError()
    calls = {"n": 0}
    import baseliner_agent.local_logging as local_logging
    import baseliner_agent.state as state_module

    monkeypatch.setattr(agent_module.AgentState, "load", lambda sd: state)
    monkeypatch.setattr(agent_module, "ApiClient", lambda *args, **kwargs: client)
    monkeypatch.setattr(state_module, "_apply_restrictive_acl", lambda *args, **kwargs: False)
    monkeypatch.setattr(local_logging, "_apply_restrictive_acl", lambda *args, **kwargs: False)
    monkeypatch.setattr(
        agent_module, "prune_run_logs", lambda *args, **kwargs: {"removed_files": 0}
    )
    monkeypatch.setattr(agent_module, "log_event", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        agent_module, "new_run_log_path", lambda *args, **kwargs: tmp_path / "run.jsonl"
    )
    monkeypatch.setattr(
        agent_module, "write_health", lambda *args, **kwargs: tmp_path / "health.json"
    )
    monkeypatch.setattr(agent_module, "_flush_queue", lambda *args, **kwargs: None)
    monkeypatch.setattr(agent_module, "prune_queue", lambda *args, **kwargs: {"removed_files": 0})
    monkeypatch.setattr(
        agent_module, "queue_report", lambda *args, **kwargs: tmp_path / "queue" / "item.json"
    )
    monkeypatch.setattr(
        agent_module,
        "_emit_queue_slo_signals",
        lambda **kwargs: calls.__setitem__("n", calls["n"] + 1),
    )

    agent_module.run_once(server="https://example.test", state_dir=str(tmp_path), force=False)
    assert calls["n"] == 2


def test_run_once_304_with_stale_local_cache_refetches_policy(monkeypatch, tmp_path: Path) -> None:
    state = _State(policy_hash="hash-new")
    state.last_polled_policy_etag = '"hash-new"'
    state.last_polled_policy_hash = "hash-new"
    client = _Client304Then200()
    import baseliner_agent.local_logging as local_logging
    import baseliner_agent.state as state_module

    monkeypatch.setattr(agent_module.AgentState, "load", lambda sd: state)
    monkeypatch.setattr(agent_module, "ApiClient", lambda *args, **kwargs: client)
    monkeypatch.setattr(state_module, "_apply_restrictive_acl", lambda *args, **kwargs: False)
    monkeypatch.setattr(local_logging, "_apply_restrictive_acl", lambda *args, **kwargs: False)
    monkeypatch.setattr(
        agent_module, "prune_run_logs", lambda *args, **kwargs: {"removed_files": 0}
    )
    monkeypatch.setattr(agent_module, "log_event", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        agent_module, "new_run_log_path", lambda *args, **kwargs: tmp_path / "run.jsonl"
    )
    monkeypatch.setattr(
        agent_module, "write_health", lambda *args, **kwargs: tmp_path / "health.json"
    )
    monkeypatch.setattr(agent_module, "_flush_queue", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        agent_module,
        "_load_policy_cache",
        lambda *args, **kwargs: {
            "mode": "enforce",
            "policy_id": None,
            "policy_name": None,
            "sources": [],
            "document": {"resources": []},
            "effective_policy_hash": "hash-old",
        },
    )

    agent_module.run_once(server="https://example.test", state_dir=str(tmp_path), force=True)

    assert client.req_calls == 2
    assert len(client.posts) == 1
    _, payload = client.posts[0]
    assert payload["policy_snapshot"]["effective_policy_hash"] == "hash-new"


def test_run_once_304_with_drift_suspected_forces_full_sweep(monkeypatch, tmp_path: Path) -> None:
    state = _State(policy_hash="hash-new")
    state.drift_suspected = True
    state.drift_reasons = ["run_library_script_succeeded"]
    state.last_polled_policy_etag = '"hash-new"'
    state.last_polled_policy_hash = "hash-new"
    client = _Client304Then200()
    import baseliner_agent.local_logging as local_logging
    import baseliner_agent.state as state_module

    monkeypatch.setattr(agent_module.AgentState, "load", lambda sd: state)
    monkeypatch.setattr(agent_module, "ApiClient", lambda *args, **kwargs: client)
    monkeypatch.setattr(state_module, "_apply_restrictive_acl", lambda *args, **kwargs: False)
    monkeypatch.setattr(local_logging, "_apply_restrictive_acl", lambda *args, **kwargs: False)
    monkeypatch.setattr(
        agent_module, "prune_run_logs", lambda *args, **kwargs: {"removed_files": 0}
    )
    monkeypatch.setattr(agent_module, "log_event", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        agent_module, "new_run_log_path", lambda *args, **kwargs: tmp_path / "run.jsonl"
    )
    monkeypatch.setattr(
        agent_module, "write_health", lambda *args, **kwargs: tmp_path / "health.json"
    )
    monkeypatch.setattr(agent_module, "_flush_queue", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        agent_module,
        "_load_policy_cache",
        lambda *args, **kwargs: {
            "mode": "enforce",
            "policy_id": None,
            "policy_name": None,
            "sources": [],
            "document": {"resources": []},
            "effective_policy_hash": "hash-new",
        },
    )

    agent_module.run_once(server="https://example.test", state_dir=str(tmp_path), force=False)

    assert client.req_calls == 2
    assert len(client.posts) == 1
    _, payload = client.posts[0]
    assert payload["run_kind"] == "apply"
    assert payload["summary"]["validation_mode"] == "full"
    assert state.drift_suspected is False
