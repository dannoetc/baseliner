from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from baseliner_agent import http_client as http_client_module  # noqa: E402


class _FakeResponse:
    def __init__(self, *, payload: object, status_code: int = 200) -> None:
        self._payload = payload
        self.status_code = status_code
        self.headers = {"x-request-id": "req-1"}
        self.content = b'{"ok":true}'

    def raise_for_status(self) -> None:
        return None

    def json(self) -> object:
        return self._payload


class _FakeSession:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []
        self.closed = False

    def request(self, method: str, url: str, **_: object) -> _FakeResponse:
        self.calls.append((method, url))
        return _FakeResponse(payload={"ok": True})

    def close(self) -> None:
        self.closed = True


class _FakeRequests:
    def __init__(self) -> None:
        self.sessions: list[_FakeSession] = []

    def Session(self) -> _FakeSession:
        session = _FakeSession()
        self.sessions.append(session)
        return session


def test_api_client_reuses_session_and_closes(monkeypatch) -> None:
    fake_requests = _FakeRequests()
    monkeypatch.setattr(http_client_module, "requests", fake_requests)

    client = http_client_module.ApiClient("https://example.test", device_token="tok")
    client.get_json("/health")
    client.post_json("/reports", {"ok": True})

    assert len(fake_requests.sessions) == 1
    assert fake_requests.sessions[0].calls == [
        ("GET", "https://example.test/health"),
        ("POST", "https://example.test/reports"),
    ]

    client.close()
    assert fake_requests.sessions[0].closed is True
