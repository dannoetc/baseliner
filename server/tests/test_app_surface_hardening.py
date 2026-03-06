from __future__ import annotations

from baseliner_server.core.config import settings
from baseliner_server.main import create_app
from fastapi.testclient import TestClient


def test_production_docs_disabled_by_default(monkeypatch) -> None:
    monkeypatch.delenv("API_DOCS_ENABLED", raising=False)
    monkeypatch.setattr(settings, "env", "production")
    monkeypatch.setattr(settings, "run_embedded_workers", False)

    app = create_app()
    with TestClient(app) as client:
        assert client.get("/docs").status_code == 404
        assert client.get("/redoc").status_code == 404


def test_production_docs_can_be_reenabled_explicitly(monkeypatch) -> None:
    monkeypatch.setenv("API_DOCS_ENABLED", "true")
    monkeypatch.setattr(settings, "env", "production")
    monkeypatch.setattr(settings, "run_embedded_workers", False)

    app = create_app()
    with TestClient(app) as client:
        assert client.get("/docs").status_code == 200


def test_security_headers_present_on_https_responses(monkeypatch) -> None:
    monkeypatch.delenv("API_DOCS_ENABLED", raising=False)
    monkeypatch.setattr(settings, "env", "test")
    monkeypatch.setattr(settings, "run_embedded_workers", False)

    app = create_app()
    with TestClient(app, base_url="https://tenant.test") as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.headers["Content-Security-Policy"] == (
        "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    )
    assert response.headers["Permissions-Policy"].startswith("accelerometer=()")
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert response.headers["Strict-Transport-Security"] == "max-age=31536000; includeSubDomains"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"


def test_security_headers_present_on_proxied_http_responses(monkeypatch) -> None:
    monkeypatch.delenv("API_DOCS_ENABLED", raising=False)
    monkeypatch.setattr(settings, "env", "test")
    monkeypatch.setattr(settings, "run_embedded_workers", False)

    app = create_app()
    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.headers["Strict-Transport-Security"] == "max-age=31536000; includeSubDomains"
