from pathlib import Path

from baseliner_agent.security import dpapi


class _DummyResponse:
    def __init__(self) -> None:
        self.data = {"device_id": "dev-1", "device_token": "tok-abc"}
        self.status = 200
        self.headers: dict[str, str] = {}
        self.request_id = None


def test_enroll_uses_tenant_header(monkeypatch, tmp_path: Path):
    import ctypes
    from importlib import reload

    monkeypatch.setattr(ctypes, "WinDLL", lambda *args, **kwargs: None)
    from baseliner_agent import agent
    from baseliner_agent.http_client import ApiClient

    reload(agent)

    calls: dict[str, object] = {}

    def _protect_bytes(data: bytes, *, local_machine: bool = True) -> bytes:
        return data

    def _unprotect_bytes(data: bytes) -> bytes:
        return data

    monkeypatch.setattr(dpapi, "protect_bytes", _protect_bytes)
    monkeypatch.setattr(dpapi, "unprotect_bytes", _unprotect_bytes)
    monkeypatch.setattr("baseliner_agent.state.protect_bytes", _protect_bytes)
    monkeypatch.setattr("baseliner_agent.state.unprotect_bytes", _unprotect_bytes)

    def _fake_init(
        self, base_url: str, device_token=None, timeout_s: int = 30, *, correlation_id=None
    ):
        calls["base_url"] = base_url
        calls["correlation_id"] = correlation_id

    def _fake_post(
        self, path, payload, correlation_id=None, extra_headers=None, retries=2, log_fn=None
    ):
        calls["path"] = path
        calls["payload"] = payload
        calls["headers"] = extra_headers
        return _DummyResponse()

    monkeypatch.setattr(ApiClient, "__init__", _fake_init, raising=False)
    monkeypatch.setattr(ApiClient, "post_json", _fake_post, raising=False)

    state_dir = tmp_path / "state"
    state_dir.mkdir()

    agent.enroll_device(
        server="http://example",
        enroll_token="token-123",
        device_key="dev-key",
        tags={},
        state_dir=str(state_dir),
        tenant_id="tenant-xyz",
    )

    assert calls["headers"] == {"X-Tenant-ID": "tenant-xyz"}
    assert calls["path"] == "/api/v1/enroll"
