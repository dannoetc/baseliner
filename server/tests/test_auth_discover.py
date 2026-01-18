from baseliner_server.db.models import Tenant, TenantMembership, TenantOIDCSettings, User


def _create_tenant_with_oidc(db, name: str, *, allowed_domains=None):
    tenant = Tenant(name=name, is_active=True)
    db.add(tenant)
    db.flush()
    settings = TenantOIDCSettings(
        tenant_id=tenant.id,
        enabled=True,
        issuer_url="https://issuer.example.com",
        client_id="baseliner-web",
        allowed_domains=allowed_domains or [],
    )
    db.add(settings)
    db.flush()
    return tenant


def test_auth_discover_returns_oidc_for_known_user(user_client, db):
    tenant = _create_tenant_with_oidc(db, "Mayflower")
    user = User(email="user@example.com")
    db.add(user)
    db.flush()
    db.add(TenantMembership(user_id=user.id, tenant_id=tenant.id))
    db.commit()

    resp = user_client.post("/api/v1/auth/discover", json={"identifier": "user@example.com"})

    assert resp.status_code == 200
    body = resp.json()
    assert body["mode"] == "oidc"
    assert body["tenant"]["id"] == str(tenant.id)
    assert body["tenant"]["name"] == tenant.name
    assert body["login_url"].startswith("/auth/login")


def test_auth_discover_returns_choose_tenant_for_multi_membership(user_client, db):
    tenant_a = _create_tenant_with_oidc(db, "Tenant A")
    tenant_b = _create_tenant_with_oidc(db, "Tenant B")
    user = User(email="multi@example.com")
    db.add(user)
    db.flush()
    db.add_all(
        [
            TenantMembership(user_id=user.id, tenant_id=tenant_a.id),
            TenantMembership(user_id=user.id, tenant_id=tenant_b.id),
        ]
    )
    db.commit()

    resp = user_client.post("/api/v1/auth/discover", json={"identifier": "multi@example.com"})

    assert resp.status_code == 200
    body = resp.json()
    assert body["mode"] == "choose_tenant"
    tenant_ids = {tenant["id"] for tenant in body["tenants"]}
    assert tenant_ids == {str(tenant_a.id), str(tenant_b.id)}


def test_auth_discover_uses_allowed_domains_for_jit(user_client, db):
    tenant = _create_tenant_with_oidc(db, "Domain Tenant", allowed_domains=["baselinerops.com"])
    db.commit()

    resp = user_client.post("/api/v1/auth/discover", json={"identifier": "jit@baselinerops.com"})

    assert resp.status_code == 200
    body = resp.json()
    assert body["mode"] == "oidc"
    assert body["tenant"]["id"] == str(tenant.id)


def test_auth_discover_returns_password_disabled_when_no_match(user_client, db):
    resp = user_client.post("/api/v1/auth/discover", json={"identifier": "missing@example.com"})

    assert resp.status_code == 200
    body = resp.json()
    assert body["mode"] == "password_disabled"
