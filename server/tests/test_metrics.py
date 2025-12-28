from datetime import timedelta

import pytest

from baseliner_server.api.deps import hash_token
from baseliner_server.core.tenancy import DEFAULT_TENANT_ID
from baseliner_server.core.time import utcnow
from baseliner_server.db.models import EnrollToken


def test_metrics_endpoint_serves_text(client):
    client.get("/healthz")
    resp = client.get("/metrics")
    assert resp.status_code == 200
    assert "text/plain" in resp.headers.get("content-type", "")
    assert "http_requests_total" in resp.text


def test_request_id_header_roundtrip(client):
    resp1 = client.get("/healthz")
    rid = resp1.headers.get("X-Request-ID")
    assert resp1.status_code == 200
    assert rid and len(rid) > 0

    custom = "test-request-id-123"
    resp2 = client.get("/healthz", headers={"X-Request-ID": custom})
    assert resp2.status_code == 200
    assert resp2.headers.get("X-Request-ID") == custom


def test_domain_metrics_enroll_fail_reason(client, db_engine):
    raw_token = "expiredtoken123"
    from sqlalchemy.orm import sessionmaker

    SessionLocal = sessionmaker(bind=db_engine, autoflush=False, autocommit=False, future=True)
    session = SessionLocal()
    try:
        from baseliner_server.core.tenancy import ensure_default_tenant

        ensure_default_tenant(session)

        token_hash = hash_token(raw_token)
        session.add(
            EnrollToken(
                tenant_id=DEFAULT_TENANT_ID,
                token_hash=token_hash,
                expires_at=utcnow() - timedelta(days=1),
            )
        )
        session.commit()
    finally:
        session.close()

    payload = {
        "enroll_token": raw_token,
        "device_key": "device-key-123",
        "hostname": "host",  # minimal extras
    }

    resp = client.post("/api/v1/enroll", json=payload)
    assert resp.status_code == 403

    metrics_resp = client.get("/metrics")
    assert metrics_resp.status_code == 200
    assert "enroll_attempts_total" in metrics_resp.text
    assert 'reason="expired"' in metrics_resp.text
    assert 'outcome="fail"' in metrics_resp.text
