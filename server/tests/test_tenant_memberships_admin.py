import uuid

from baseliner_server.core.config import settings
from baseliner_server.core.tenancy import DEFAULT_TENANT_ID
from baseliner_server.db.models import (
    AuditLog,
    MembershipRole,
    OIDCIdentity,
    Tenant,
    TenantMembership,
    User,
)
from sqlalchemy.orm import sessionmaker

from .test_auth_oidc import configure_oidc, make_token


def _create_user(db, email: str, *, issuer: str | None = None, subject: str | None = None) -> User:
    user = User(id=uuid.uuid4(), email=email, display_name=email)
    db.add(user)
    db.flush()
    if issuer and subject:
        db.add(
            OIDCIdentity(
                id=uuid.uuid4(),
                user_id=user.id,
                issuer=issuer,
                subject=subject,
                email=email,
            )
        )
    db.commit()
    return user


def test_admin_principal_can_manage_memberships(client, db, admin_headers):
    target_user = _create_user(db, "member1@example.com")

    resp = client.post(
        f"/api/v1/admin/tenants/{DEFAULT_TENANT_ID}/members",
        headers=admin_headers,
        json={"user_id": str(target_user.id), "role": "admin"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["member"]["role"] == "admin"

    resp_list = client.get(
        f"/api/v1/admin/tenants/{DEFAULT_TENANT_ID}/members", headers=admin_headers
    )
    assert resp_list.status_code == 200
    assert any(item["user_id"] == str(target_user.id) for item in resp_list.json()["items"])

    resp_update = client.post(
        f"/api/v1/admin/tenants/{DEFAULT_TENANT_ID}/members/{target_user.id}/role",
        headers=admin_headers,
        json={"role": "member"},
    )
    assert resp_update.status_code == 200
    assert resp_update.json()["member"]["role"] == "member"

    resp_delete = client.delete(
        f"/api/v1/admin/tenants/{DEFAULT_TENANT_ID}/members/{target_user.id}",
        headers=admin_headers,
    )
    assert resp_delete.status_code == 200
    assert resp_delete.json()["removed"] is True

    audit_rows = db.query(AuditLog).filter(AuditLog.action.like("tenant_membership.%")).all()
    actions = {row.action for row in audit_rows}
    assert actions == {
        "tenant_membership.created",
        "tenant_membership.updated",
        "tenant_membership.removed",
    }
    assert {row.actor_type for row in audit_rows} == {"admin"}


def test_owner_user_can_manage_memberships(monkeypatch, user_client, db):
    issuer, audience, _ = configure_oidc(monkeypatch)
    owner = _create_user(db, "owner@example.com", issuer=issuer, subject="owner-sub")
    db.add(
        TenantMembership(
            id=uuid.uuid4(),
            user_id=owner.id,
            tenant_id=DEFAULT_TENANT_ID,
            role=MembershipRole.owner,
        )
    )
    _create_user(db, "CaseMember@Example.com")
    db.commit()

    token = make_token(issuer=issuer, audience=audience, subject="owner-sub", email=owner.email)
    headers = {
        "Authorization": f"Bearer {token}",
        settings.oidc_tenant_header: str(DEFAULT_TENANT_ID),
    }

    resp = user_client.post(
        f"/api/v1/admin/tenants/{DEFAULT_TENANT_ID}/members",
        headers=headers,
        json={"email": "casemember@example.com", "role": "member"},
    )
    assert resp.status_code == 200
    assert resp.json()["member"]["role"] == "member"

    audit_row = db.query(AuditLog).filter_by(action="tenant_membership.created").one()
    assert audit_row.actor_type == "user"
    assert audit_row.actor_id == str(owner.id)


def test_member_cannot_mutate_memberships(monkeypatch, user_client, db):
    issuer, audience, _ = configure_oidc(monkeypatch)
    member = _create_user(db, "member@example.com", issuer=issuer, subject="member-sub")
    db.add(
        TenantMembership(
            id=uuid.uuid4(),
            user_id=member.id,
            tenant_id=DEFAULT_TENANT_ID,
            role=MembershipRole.member,
        )
    )
    other_user = _create_user(db, "other@example.com")
    db.commit()

    token = make_token(issuer=issuer, audience=audience, subject="member-sub", email=member.email)
    headers = {
        "Authorization": f"Bearer {token}",
        settings.oidc_tenant_header: str(DEFAULT_TENANT_ID),
    }

    resp = user_client.post(
        f"/api/v1/admin/tenants/{DEFAULT_TENANT_ID}/members",
        headers=headers,
        json={"user_id": str(other_user.id), "role": "admin"},
    )
    assert resp.status_code == 403


def test_missing_tenant_header_for_multi_tenant_user(monkeypatch, user_client, db):
    issuer, audience, _ = configure_oidc(monkeypatch)
    multi = _create_user(db, "multi@example.com", issuer=issuer, subject="multi-sub")
    other_tenant = Tenant(id=uuid.uuid4(), name="other")
    db.add(other_tenant)
    db.add_all(
        [
            TenantMembership(
                id=uuid.uuid4(),
                user_id=multi.id,
                tenant_id=DEFAULT_TENANT_ID,
                role=MembershipRole.admin,
            ),
            TenantMembership(
                id=uuid.uuid4(),
                user_id=multi.id,
                tenant_id=other_tenant.id,
                role=MembershipRole.owner,
            ),
        ]
    )
    db.commit()

    token = make_token(issuer=issuer, audience=audience, subject="multi-sub", email=multi.email)

    resp = user_client.get(
        f"/api/v1/admin/tenants/{DEFAULT_TENANT_ID}/members",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 400


def test_last_owner_protection(db_engine, client, admin_headers):
    SessionLocal = sessionmaker(bind=db_engine, autoflush=False, autocommit=False, future=True)
    with SessionLocal() as session:
        owner_user = _create_user(session, "ownerlock@example.com")
        owner_id = owner_user.id
        session.add(
            TenantMembership(
                id=uuid.uuid4(),
                user_id=owner_user.id,
                tenant_id=DEFAULT_TENANT_ID,
                role=MembershipRole.owner,
            )
        )
        session.commit()

    resp_delete = client.delete(
        f"/api/v1/admin/tenants/{DEFAULT_TENANT_ID}/members/{owner_id}",
        headers=admin_headers,
    )
    assert resp_delete.status_code == 409

    resp_demote = client.post(
        f"/api/v1/admin/tenants/{DEFAULT_TENANT_ID}/members/{owner_id}/role",
        headers=admin_headers,
        json={"role": "member"},
    )
    assert resp_demote.status_code == 409


def test_service_key_requires_explicit_scope_for_memberships(client, user_client):
    tenant_id = str(DEFAULT_TENANT_ID)

    # Create a service key WITHOUT the memberships scope.
    created = client.post(
        f"/api/v1/admin/tenants/{tenant_id}/service-keys",
        json={"name": "svc", "scopes": ["devices:read"]},
    )
    assert created.status_code == 200, created.text
    token = created.json()["token"]

    denied = user_client.get(
        f"/api/v1/admin/tenants/{tenant_id}/members",
        headers={"X-Api-Key": token},
    )
    assert denied.status_code == 403
    detail = denied.json().get("detail")
    assert isinstance(detail, dict)
    assert detail.get("required_scope") == "tenants:members:write"

    # Create a properly scoped key and ensure the list endpoint works.
    created2 = client.post(
        f"/api/v1/admin/tenants/{tenant_id}/service-keys",
        json={"name": "svc2", "scopes": ["tenants:members:write"]},
    )
    assert created2.status_code == 200, created2.text
    token2 = created2.json()["token"]

    allowed = user_client.get(
        f"/api/v1/admin/tenants/{tenant_id}/members",
        headers={"X-Api-Key": token2},
    )
    assert allowed.status_code == 200, allowed.text
