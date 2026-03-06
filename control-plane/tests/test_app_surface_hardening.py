from __future__ import annotations

from baseliner_control_plane.main import create_app
from fastapi.testclient import TestClient


def test_production_docs_disabled_by_default(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("CONTROL_API_DOCS_ENABLED", raising=False)
    monkeypatch.setenv("CONTROL_ENVIRONMENT", "production")
    monkeypatch.setenv("CONTROL_DATABASE_URL", f"sqlite:///{tmp_path / 'cp-hardening.db'}")

    app = create_app()
    with TestClient(app) as client:
        assert client.get("/docs").status_code == 404
        assert client.get("/redoc").status_code == 404


def test_production_docs_can_be_reenabled_explicitly(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("CONTROL_API_DOCS_ENABLED", "true")
    monkeypatch.setenv("CONTROL_ENVIRONMENT", "production")
    monkeypatch.setenv("CONTROL_DATABASE_URL", f"sqlite:///{tmp_path / 'cp-hardening-open.db'}")

    app = create_app()
    with TestClient(app) as client:
        assert client.get("/docs").status_code == 200


def test_security_headers_present_on_https_responses(cp_app, auth_headers) -> None:
    with TestClient(cp_app, headers=auth_headers, base_url="https://control.test") as client:
        response = client.get("/library/software/validation/queue")

    assert response.status_code == 200
    assert response.headers["Content-Security-Policy"] == (
        "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    )
    assert response.headers["Permissions-Policy"].startswith("accelerometer=()")
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert response.headers["Strict-Transport-Security"] == "max-age=31536000; includeSubDomains"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"


def test_security_headers_present_on_proxied_http_responses(cp_app, auth_headers) -> None:
    with TestClient(cp_app, headers=auth_headers) as client:
        response = client.get("/library/software/validation/queue")

    assert response.status_code == 200
    assert response.headers["Strict-Transport-Security"] == "max-age=31536000; includeSubDomains"
