from __future__ import annotations

from baseliner_server.services.defender_client import DefenderClient, DefenderClientCredentials


class _FakeResponse:
    def __init__(self, payload: dict[str, str]) -> None:
        self._payload = payload

    def json(self) -> dict[str, str]:
        return self._payload


def test_defender_client_requests_legacy_securitycenter_scope(monkeypatch) -> None:
    seen: dict[str, object] = {}

    def fake_request_with_retry(self, client, method, url, *, headers, params=None, data=None):
        seen["method"] = method
        seen["url"] = url
        seen["data"] = data
        return _FakeResponse({"access_token": "token"})

    monkeypatch.setattr(DefenderClient, "_request_with_retry", fake_request_with_retry)

    client = DefenderClient(
        creds=DefenderClientCredentials(
            tenant_id="tenant-id",
            client_id="client-id",
            client_secret="client-secret",
        )
    )

    token = client._access_token()

    assert token == "token"
    assert seen["method"] == "POST"
    assert seen["url"] == "https://login.microsoftonline.com/tenant-id/oauth2/v2.0/token"
    assert seen["data"] == {
        "client_id": "client-id",
        "client_secret": "client-secret",
        "scope": "https://api.securitycenter.microsoft.com/.default",
        "grant_type": "client_credentials",
    }
