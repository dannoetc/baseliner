import hashlib
import hmac
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from baseliner_server.api.deps import get_db, hash_admin_key
from baseliner_server.api.ops import get_readiness_session
from baseliner_server.core.config import settings
from baseliner_server.core.crypto import decrypt_secret
from baseliner_server.core.tenancy import DEFAULT_TENANT_ID, ensure_default_tenant
from baseliner_server.db.models import AdminKey, AdminScope, EnrollToken, Tenant
from baseliner_server.main import app
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _make_enroll_payload(token: str, *, device_key: str) -> dict:
    return {
        "enroll_token": token,
        "device_key": device_key,
        "hostname": device_key,
        "tags": {"k": "v"},
    }


def _new_tenant(db, name: str) -> Tenant:
    tenant = Tenant(id=uuid.uuid4(), name=name, created_at=utcnow(), is_active=True)
    db.add(tenant)
    db.flush()
    db.commit()
    return tenant


def _bulk_enroll_token(token_id: str, bulk_secret: str, device_key: str) -> str:
    signature = hmac.new(
        bulk_secret.encode("utf-8"), device_key.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    return f"{token_id}.{signature}"


def test_tenant_admin_issue_and_list_tokens(client, db):
    tenant = _new_tenant(db, "tenant-a")
    admin_key_raw = "tenant-admin-key"
    db.add(
        AdminKey(
            tenant_id=tenant.id,
            key_hash=hash_admin_key(admin_key_raw),
            scope=AdminScope.tenant_admin,
        )
    )
    db.commit()

    headers = {"X-Admin-Key": admin_key_raw, "X-Tenant-ID": str(DEFAULT_TENANT_ID)}
    created = client.post(
        "/api/v1/admin/enroll-tokens",
        headers=headers,
        json={"note": "tenant-admin"},
    )
    assert created.status_code == 200, created.text
    token_resp = created.json()
    assert token_resp["tenant_id"] == str(tenant.id)

    listed = client.get("/api/v1/admin/enroll-tokens", headers=headers, params={"status": "all"})
    assert listed.status_code == 200, listed.text
    items = listed.json()["items"]
    assert len(items) == 1
    assert items[0]["tenant_id"] == str(tenant.id)


def test_tenant_admin_cannot_mutate_other_tenant_tokens(client, db):
    ensure_default_tenant(db)
    tenant = _new_tenant(db, "tenant-b")
    admin_key_raw = "tenant-b-admin"
    db.add(
        AdminKey(
            tenant_id=tenant.id,
            key_hash=hash_admin_key(admin_key_raw),
            scope=AdminScope.tenant_admin,
        )
    )
    db.commit()

    # Superadmin creates a default-tenant token.
    tok_default = client.post("/api/v1/admin/enroll-tokens", json={})
    assert tok_default.status_code == 200
    default_token_id = tok_default.json()["token_id"]

    headers = {"X-Admin-Key": admin_key_raw, "X-Tenant-ID": str(DEFAULT_TENANT_ID)}
    listed = client.get("/api/v1/admin/enroll-tokens", headers=headers, params={"status": "all"})
    assert listed.status_code == 200
    assert listed.json()["total"] == 0

    revoke = client.post(
        f"/api/v1/admin/enroll-tokens/{default_token_id}/revoke",
        headers=headers,
        json={},
    )
    assert revoke.status_code == 404


def test_superadmin_issues_for_specific_tenant(client, db):
    tenant = _new_tenant(db, "tenant-c")
    headers = {
        "X-Admin-Key": settings.baseliner_admin_key,
        "X-Tenant-ID": str(tenant.id),
    }

    created = client.post("/api/v1/admin/enroll-tokens", headers=headers, json={"note": "scoped"})
    assert created.status_code == 200, created.text
    body = created.json()
    assert body["tenant_id"] == str(tenant.id)

    listed = client.get("/api/v1/admin/enroll-tokens", headers=headers, params={"status": "active"})
    assert listed.status_code == 200
    assert listed.json()["total"] == 1


def test_enroll_token_single_use_and_used_state(client, db):
    headers = {"X-Admin-Key": settings.baseliner_admin_key, "X-Tenant-ID": str(DEFAULT_TENANT_ID)}
    created = client.post("/api/v1/admin/enroll-tokens", headers=headers, json={})
    token = created.json()["token"]
    token_id = uuid.UUID(created.json()["token_id"])

    first = client.post(
        "/api/v1/enroll",
        json=_make_enroll_payload(token, device_key="RACE-DEV-01"),
        headers=headers,
    )
    assert first.status_code == 200, first.text

    db.expire_all()
    tok_row = db.scalar(select(EnrollToken).where(EnrollToken.id == token_id))
    assert tok_row and tok_row.used_at is not None

    second = client.post(
        "/api/v1/enroll",
        json=_make_enroll_payload(token, device_key="RACE-DEV-02"),
        headers=headers,
    )
    assert second.status_code == 409


def test_expired_token_rejected(client):
    expires_at = (utcnow() - timedelta(days=1)).isoformat()
    created = client.post("/api/v1/admin/enroll-tokens", json={"expires_at": expires_at})
    token = created.json()["token"]

    attempt = client.post(
        "/api/v1/enroll",
        json=_make_enroll_payload(token, device_key="EXPIRED1"),
        headers={"X-Tenant-ID": str(DEFAULT_TENANT_ID)},
    )
    assert attempt.status_code == 403


def test_inactive_tenant_blocks_enrollment(client, db):
    tenant = _new_tenant(db, "tenant-d")
    tenant.is_active = False
    db.add(tenant)
    db.commit()

    headers = {"X-Admin-Key": settings.baseliner_admin_key, "X-Tenant-ID": str(tenant.id)}
    created = client.post("/api/v1/admin/enroll-tokens", headers=headers, json={})
    assert created.status_code == 200
    token = created.json()["token"]

    attempt = client.post(
        "/api/v1/enroll",
        json=_make_enroll_payload(token, device_key="INACTIVE"),
        headers={"X-Tenant-ID": str(tenant.id)},
    )
    assert attempt.status_code == 403


def test_bulk_enroll_token_max_uses_concurrent(db_engine):
    previous_key = settings.bulk_secret_key
    settings.bulk_secret_key = Fernet.generate_key().decode("utf-8")
    SessionLocal = sessionmaker(bind=db_engine, autoflush=False, autocommit=False, future=True)

    seed_session = SessionLocal()
    try:
        ensure_default_tenant(seed_session)
        if not seed_session.scalar(select(AdminKey).where(AdminKey.tenant_id == DEFAULT_TENANT_ID)):
            seed_session.add(
                AdminKey(
                    tenant_id=DEFAULT_TENANT_ID,
                    key_hash=hash_admin_key(settings.baseliner_admin_key),
                    scope=AdminScope.superadmin,
                )
            )
            seed_session.commit()
    finally:
        seed_session.close()

    def _get_db_override():
        session = SessionLocal()
        try:
            ensure_default_tenant(session)
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = _get_db_override

    def _get_readiness_session_override():
        session = SessionLocal()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_readiness_session] = _get_readiness_session_override

    try:
        headers = {"X-Admin-Key": settings.baseliner_admin_key}
        with TestClient(app, headers=headers) as client:
            created = client.post(
                "/api/v1/admin/enroll-tokens", json={"kind": "bulk", "max_uses": 2}
            )
            assert created.status_code == 200, created.text
            token_body = created.json()
            bulk_secret = token_body["bulk_secret"]
            token_id = token_body["token_id"]
            assert bulk_secret
            session = SessionLocal()
            try:
                tok_row = session.scalar(
                    select(EnrollToken).where(EnrollToken.id == uuid.UUID(token_id))
                )
                assert tok_row is not None
                assert tok_row.bulk_secret_encrypted
                assert decrypt_secret(tok_row.bulk_secret_encrypted) == bulk_secret
            finally:
                session.close()

        barrier = threading.Barrier(10)

        def _attempt(idx: int):
            with TestClient(app, headers=headers) as thread_client:
                barrier.wait()
                return thread_client.post(
                    "/api/v1/enroll",
                    json=_make_enroll_payload(
                        _bulk_enroll_token(token_id, bulk_secret, f"CONCURRENT-{idx}"),
                        device_key=f"CONCURRENT-{idx}",
                    ),
                )

        with ThreadPoolExecutor(max_workers=10) as executor:
            responses = list(executor.map(_attempt, range(10)))

        success = [resp for resp in responses if resp.status_code == 200]
        failures = [resp for resp in responses if resp.status_code != 200]
        assert len(success) == 2
        assert all(resp.status_code == 409 for resp in failures)
        assert all(
            resp.json().get("detail") == "Enroll token usage limit reached" for resp in failures
        )

        verify_session = SessionLocal()
        try:
            tok_row = verify_session.scalar(
                select(EnrollToken).where(EnrollToken.id == uuid.UUID(token_id))
            )
            assert tok_row is not None
            assert tok_row.uses_count == 2
            assert tok_row.used_at is not None
        finally:
            verify_session.close()
    finally:
        settings.bulk_secret_key = previous_key
        app.dependency_overrides.clear()


def test_bulk_secret_encryption_at_rest(db_engine):
    previous_key = settings.bulk_secret_key
    settings.bulk_secret_key = Fernet.generate_key().decode("utf-8")
    SessionLocal = sessionmaker(bind=db_engine, autoflush=False, autocommit=False, future=True)

    def _get_db_override():
        session = SessionLocal()
        try:
            ensure_default_tenant(session)
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = _get_db_override

    def _get_readiness_session_override():
        session = SessionLocal()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_readiness_session] = _get_readiness_session_override

    try:
        headers = {"X-Admin-Key": settings.baseliner_admin_key}
        with TestClient(app, headers=headers) as client:
            created = client.post(
                "/api/v1/admin/enroll-tokens", json={"kind": "bulk", "max_uses": 2}
            )
            assert created.status_code == 200, created.text
            body = created.json()
            bulk_secret_plain = body["bulk_secret"]
            token_id = uuid.UUID(body["token_id"])

        session = SessionLocal()
        try:
            tok_row = session.scalar(select(EnrollToken).where(EnrollToken.id == token_id))
            assert tok_row is not None
            assert tok_row.bulk_secret_encrypted
            assert tok_row.bulk_secret_encrypted != bulk_secret_plain
            assert decrypt_secret(tok_row.bulk_secret_encrypted) == bulk_secret_plain
        finally:
            session.close()
    finally:
        settings.bulk_secret_key = previous_key
        app.dependency_overrides.clear()


def test_bulk_secret_rotation(db_engine):
    previous_key = settings.bulk_secret_key
    settings.bulk_secret_key = Fernet.generate_key().decode("utf-8")
    SessionLocal = sessionmaker(bind=db_engine, autoflush=False, autocommit=False, future=True)

    def _get_db_override():
        session = SessionLocal()
        try:
            ensure_default_tenant(session)
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = _get_db_override

    def _get_readiness_session_override():
        session = SessionLocal()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_readiness_session] = _get_readiness_session_override

    try:
        headers = {"X-Admin-Key": settings.baseliner_admin_key}
        with TestClient(app, headers=headers) as client:
            created = client.post(
                "/api/v1/admin/enroll-tokens", json={"kind": "bulk", "max_uses": 3}
            )
            assert created.status_code == 200, created.text
            body = created.json()
            token_id = body["token_id"]
            bulk_secret_a = body["bulk_secret"]

            rotated = client.post(f"/api/v1/admin/enroll-tokens/{token_id}/rotate-secret")
            assert rotated.status_code == 200, rotated.text
            bulk_secret_b = rotated.json()["bulk_secret"]

            assert bulk_secret_a != bulk_secret_b

            stale_token = _bulk_enroll_token(token_id, bulk_secret_a, "ROTATE-OLD")
            stale_resp = client.post(
                "/api/v1/enroll", json=_make_enroll_payload(stale_token, device_key="ROTATE-OLD")
            )
            assert stale_resp.status_code == 401

            fresh_token = _bulk_enroll_token(token_id, bulk_secret_b, "ROTATE-NEW")
            fresh_resp = client.post(
                "/api/v1/enroll", json=_make_enroll_payload(fresh_token, device_key="ROTATE-NEW")
            )
            assert fresh_resp.status_code == 200

        session = SessionLocal()
        try:
            tok_row = session.scalar(
                select(EnrollToken).where(EnrollToken.id == uuid.UUID(token_id))
            )
            assert tok_row is not None
            assert tok_row.bulk_secret_encrypted
            assert decrypt_secret(tok_row.bulk_secret_encrypted) == bulk_secret_b
        finally:
            session.close()
    finally:
        settings.bulk_secret_key = previous_key
        app.dependency_overrides.clear()
