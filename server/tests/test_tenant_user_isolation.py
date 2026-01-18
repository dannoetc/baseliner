import uuid
from datetime import datetime, timezone

from baseliner_server.api.deps import hash_admin_key
from baseliner_server.core.config import settings
from baseliner_server.core.session import encode_session
from baseliner_server.db.models import (
    AdminKey,
    AdminScope,
    MembershipRole,
    ScriptLibraryItem,
    ScriptLibraryScope,
    Tenant,
    TenantMembership,
    User,
)
from fastapi.testclient import TestClient


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _new_tenant(name: str) -> Tenant:
    return Tenant(id=uuid.uuid4(), name=name, created_at=_utcnow(), is_active=True)


def _session_token(user_id: uuid.UUID, tenant_id: uuid.UUID | None) -> str:
    payload = {"sub": str(user_id)}
    if tenant_id is not None:
        payload["tenant_id"] = str(tenant_id)
    return encode_session(
        payload,
        ttl_seconds=settings.oidc_session_ttl_seconds,
        secret=settings.session_secret_key,
    )


def test_tenant_admin_cannot_access_other_tenant_resources(user_client: TestClient, db):
    tenant_a = _new_tenant("tenant-a")
    tenant_b = _new_tenant("tenant-b")
    db.add_all([tenant_a, tenant_b])
    db.add(
        AdminKey(
            tenant_id=tenant_a.id,
            key_hash=hash_admin_key("tenant-a-admin"),
            scope=AdminScope.tenant_admin,
        )
    )
    db.flush()

    db.add(
        ScriptLibraryItem(
            id=uuid.uuid4(),
            scope=ScriptLibraryScope.tenant,
            tenant_id=tenant_b.id,
            name="tenant-b-script",
            description="tenant-b-script",
            language="powershell",
            body="Write-Output 'hi'",
            sha256="0" * 64,
            active=True,
            created_at=_utcnow(),
            updated_at=_utcnow(),
            created_by_actor_type="system",
            created_by_actor_id="system",
        )
    )
    db.commit()

    resp = user_client.get(
        "/api/v1/admin/script-library",
        headers={"X-Admin-Key": "tenant-a-admin", "X-Tenant-ID": str(tenant_b.id)},
    )
    assert resp.status_code == 200, resp.text
    payload = resp.json()
    assert payload["items"] == []


def test_multi_tenant_user_can_switch_tenants_explicitly(user_client: TestClient, db):
    tenant_a = _new_tenant("tenant-a")
    tenant_b = _new_tenant("tenant-b")
    db.add_all([tenant_a, tenant_b])

    user = User(email="multi@example.com", display_name="Multi")
    db.add(user)
    db.flush()

    db.add_all(
        [
            TenantMembership(
                user_id=user.id,
                tenant_id=tenant_a.id,
                role=MembershipRole.admin,
            ),
            TenantMembership(
                user_id=user.id,
                tenant_id=tenant_b.id,
                role=MembershipRole.admin,
            ),
        ]
    )
    db.commit()

    resp_a = user_client.get(
        f"/api/v1/admin/tenants/{tenant_a.id}/members",
        cookies={"baseliner_session": _session_token(user.id, tenant_a.id)},
    )
    assert resp_a.status_code == 200, resp_a.text

    resp_b = user_client.get(
        f"/api/v1/admin/tenants/{tenant_b.id}/members",
        cookies={"baseliner_session": _session_token(user.id, tenant_b.id)},
    )
    assert resp_b.status_code == 200, resp_b.text


def test_missing_tenant_scope_is_rejected_if_required(user_client: TestClient, db):
    tenant_a = _new_tenant("tenant-a")
    tenant_b = _new_tenant("tenant-b")
    db.add_all([tenant_a, tenant_b])

    user = User(email="missing-scope@example.com", display_name="Missing Scope")
    db.add(user)
    db.flush()

    db.add_all(
        [
            TenantMembership(
                user_id=user.id,
                tenant_id=tenant_a.id,
                role=MembershipRole.admin,
            ),
            TenantMembership(
                user_id=user.id,
                tenant_id=tenant_b.id,
                role=MembershipRole.admin,
            ),
        ]
    )
    db.commit()

    resp = user_client.get(
        f"/api/v1/admin/tenants/{tenant_a.id}/members",
        cookies={"baseliner_session": _session_token(user.id, None)},
    )
    assert resp.status_code == 403, resp.text
