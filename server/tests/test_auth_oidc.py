import base64
import json
import os
import subprocess
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from baseliner_server.core.config import settings
from baseliner_server.core.tenancy import DEFAULT_TENANT_ID, DEFAULT_TENANT_NAME
from baseliner_server.db.models import MembershipRole, Tenant, TenantMembership

RSA_KID = "test-kid"
PRIVATE_KEY_PEM = """-----BEGIN PRIVATE KEY-----
MIIEvwIBADANBgkqhkiG9w0BAQEFAASCBKkwggSlAgEAAoIBAQCqXuVv5qz1I5nw
gohOxsj7jP4X+XuIG5ZOtoLb9/4eOX328+Qi4jioWGTxa2MZ1vr5KA7BkiOiC4Df
ZLatAQv6vKW27tWuSTQM2YU3Z74TJW2AyJM0d4yneJBKyHhRza0Byz/X5lZAAjSq
sfq5NSO113GfsgP3NypmIgWnFmx/5Hgp7mkorQk1kNtE9MRVa3OJfNhl/kvlfNuc
FyKNZE/wH5JN6u/HZU7NL4Ka2euUXuzyJq9CtAkVDDUSdOqW+i8LolvA8VZueZWm
upC440TetqoKY2KHIfPJ7vIFiYz1F1Ot6eF1F8n1+9Lhmd4cRBTvO4etzb6Hdmwk
MPIfWr5xAgMBAAECggEABOhhp9rvY8rkH/Zkpo9JohxuQ+LJDRNNXcRaaet/h5+c
mjDtoxcc7nWIZ99x7gBAP83oeelDq0L1UgoYzIxFi/Ij/GxuHZyIei/Ia3+KrUrE
WCO/ANGKTNc3Yd4bQDECcTUpiEa/eI3PtlSU7kGifxYfFOx3+oa9aw6DFux5kOgH
8wufHuaq3LviO/L2ph6fYcKkfKJmgbdoshOM9+OcGb2LNDuCaVTPGDoYncrOQiv/
P59a3DkybATlgg0sGxuFI1Y5xjtxYd3mLrOpmbS80iS3yQuZz626WcxpADp/9J3v
UhZa010hOvlMy8JsrDnCcyAA0rgFdQSh2GKjmEXOgQKBgQDrkUq0w8h4Dq8keTVk
fthg42aqj5sgxw6+T+7Vy4rls6NdAWGBh9v917GVb7NyN+DlhEvKcEvVn3W9OlR0
C40is6NGz11xbyiS9qcLyjKFc+m8n2LdJG7uIowCFDzLFpDRumeBV/tVsgU+58e7
co5lD1RS6zE07pi638xuWqtCMQKBgQC5Je1mHVuFsJ7DyRftH9j+Fkb2WwWIbmVh
SXrTHP9M3WQ7KQOWtpCzHPXNlqAnOSrMCT27tPTnCP65wQQeKW+xbMdrQpq+bWd6
2f+UIz3FNp9Okz2PvPidrWKozOhRpICmuvTRjJlhwji/zRwqm/SMeyyOhASsTlLS
B5gY26HwQQKBgQDbFWJsYdWUyttayZu9njbxTSyTnkGBJ4BvwPl4PvgsD3j0q68a
f9c66xqOx7cVmCCCdRrj6LKut8IRvikDUCbvyjAlUAAw2lfa7qiHT4LTGO2eboHM
9/BvaxPZbybnHlKLq5hN9BydI5a7XWclzzHdjXc4MuKtvuWujyuaypqSUQKBgQCL
So5s6Z9GWBdJoot+mRwuJGJkyxvBhZR9+cMO+tzTXigfHf8WLulz51DByBVbDPY2
pKkuA7jP7AN/ikfnzTK7n+PzvRsgMrzMPx+5uj2pliuJ+Noyvm+oaJ418lrBuWoU
hcjTsdxfILiDC/Op1sTHv49I9OdzHkXOv2ndIbeWQQKBgQCEpZ7tWwam08reja86
p0enW9VhcJUT9Xsa+PZP89E6Sjxn7DRiyU7TktoAFxe9930jBhmIcodqphr/NHai
7yzUGPKp/6VyVKBHRjo1QlJ/molWiK1VwqHm1MngavAO4MlT7vDEL0aBUPgNpXtH
g9/VevKE6FuIyE5L1p4/92c22A==
-----END PRIVATE KEY-----
"""
RSA_EXP_B64 = base64.urlsafe_b64encode(b"\x01\x00\x01").decode().rstrip("=")


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _load_modulus_b64() -> str:
    """Return the RSA modulus (n) for PRIVATE_KEY_PEM as base64url.

    The original implementation used the external `openssl` CLI, which is not
    guaranteed to exist on Windows CI/dev environments. Prefer an in-process
    parser and fall back to `openssl` only if available.
    """
    # First try parsing via cryptography (preferred; no external process).
    try:
        from cryptography.hazmat.primitives import serialization  # type: ignore

        key = serialization.load_pem_private_key(
            PRIVATE_KEY_PEM.encode("utf-8"),
            password=None,
        )
        pub = key.public_key().public_numbers()
        n = int(pub.n)
        return _b64url(n.to_bytes((n.bit_length() + 7) // 8, "big"))
    except Exception:
        pass

    # Fall back to `openssl rsa -modulus` if it's available on PATH.
    with tempfile.NamedTemporaryFile("w+", delete=False) as key_file:
        key_file.write(PRIVATE_KEY_PEM)
        key_file.flush()
        key_path = key_file.name
    try:
        try:
            result = subprocess.run(
                ["openssl", "rsa", "-in", key_path, "-noout", "-modulus"],
                capture_output=True,
                text=True,
                check=True,
            )
        except FileNotFoundError as e:
            raise RuntimeError(
                "Unable to derive RSA modulus: install the `cryptography` Python package "
                "or ensure `openssl` is available on PATH."
            ) from e

        mod_hex = result.stdout.strip().split("=", 1)[1]
        mod_int = int(mod_hex, 16)
        return _b64url(mod_int.to_bytes((mod_int.bit_length() + 7) // 8, "big"))
    finally:
        try:
            os.unlink(key_path)
        except Exception:
            pass


RSA_N_B64 = _load_modulus_b64()


def build_jwks(kid: str = RSA_KID) -> dict:
    return {
        "keys": [
            {
                "kty": "RSA",
                "kid": kid,
                "alg": "RS256",
                "use": "sig",
                "n": RSA_N_B64,
                "e": RSA_EXP_B64,
            }
        ]
    }


def _rs256_sign(signing_input: bytes) -> bytes:
    with tempfile.NamedTemporaryFile("w+", delete=False) as key_file:
        key_file.write(PRIVATE_KEY_PEM)
        key_file.flush()
        key_path = key_file.name

    with tempfile.NamedTemporaryFile(delete=False) as data_file:
        data_file.write(signing_input)
        data_file.flush()
        data_path = data_file.name

    sig_fd, sig_path = tempfile.mkstemp()
    os.close(sig_fd)

    try:
        subprocess.run(
            ["openssl", "dgst", "-sha256", "-sign", key_path, "-out", sig_path, data_path],
            check=True,
        )
        return Path(sig_path).read_bytes()
    finally:
        for path in [key_path, data_path, sig_path]:
            try:
                os.unlink(path)
            except Exception:
                pass


def make_token(
    *,
    issuer: str,
    audience: str,
    subject: str,
    email: str | None = None,
    kid: str = RSA_KID,
    extra_claims: dict | None = None,
) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "iss": issuer,
        "sub": subject,
        "aud": audience,
        "exp": int((now + timedelta(minutes=5)).timestamp()),
        "iat": int(now.timestamp()),
    }
    if email:
        payload["email"] = email
    if extra_claims:
        payload.update(extra_claims)

    header = {"alg": "RS256", "typ": "JWT", "kid": kid}
    header_b64 = _b64url(json.dumps(header, separators=(",", ":")).encode())
    payload_b64 = _b64url(json.dumps(payload, separators=(",", ":")).encode())
    signing_input = f"{header_b64}.{payload_b64}".encode()
    signature = _rs256_sign(signing_input)
    return f"{header_b64}.{payload_b64}.{_b64url(signature)}"


def configure_oidc(monkeypatch):
    issuer = "https://issuer.test"
    audience = "test-audience"
    jwks_url = f"{issuer}/.well-known/jwks.json"
    jwks = build_jwks()

    monkeypatch.setattr(settings, "oidc_enabled", True)
    monkeypatch.setattr(settings, "oidc_issuer", issuer)
    monkeypatch.setattr(settings, "oidc_audience", audience)
    monkeypatch.setattr(settings, "oidc_jwks_url", jwks_url)
    monkeypatch.setattr(settings, "oidc_discovery_url", None)
    monkeypatch.setattr(settings, "oidc_clock_skew_seconds", 60)

    import baseliner_server.core.oidc as oidc

    monkeypatch.setattr(oidc, "_http_fetcher", lambda url: jwks)
    import baseliner_server.api.deps as deps

    deps._OIDC_JWKS_CACHE.clear()
    return issuer, audience, jwks_url


def test_oidc_provisions_user(monkeypatch, user_client, db):
    issuer, audience, _ = configure_oidc(monkeypatch)

    token = make_token(
        issuer=issuer, audience=audience, subject="user-123", email="user@example.com"
    )

    resp = user_client.get(
        "/api/v1/auth/whoami",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert resp.status_code == 200
    body = resp.json()
    assert body["principal_type"] == "user"
    assert body["user"]["email"] == "user@example.com"
    # No memberships yet; selected_tenant_id should be null
    assert body["user"]["selected_tenant_id"] is None


def test_tenant_selection_required(monkeypatch, user_client, db):
    issuer, audience, _ = configure_oidc(monkeypatch)

    token = make_token(issuer=issuer, audience=audience, subject="member-1")

    # Provision user
    resp = user_client.get(
        "/api/v1/auth/whoami",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    user_id = uuid.UUID(resp.json()["user"]["user_id"])

    # Add memberships for two tenants
    other_tenant = Tenant(id=uuid.uuid4(), name="extra")
    db.add(other_tenant)
    db.flush()

    db.add_all(
        [
            TenantMembership(
                user_id=user_id,
                tenant_id=DEFAULT_TENANT_ID,
                role=MembershipRole.member,
            ),
            TenantMembership(
                user_id=user_id,
                tenant_id=other_tenant.id,
                role=MembershipRole.admin,
            ),
        ]
    )
    db.commit()

    # Missing tenant header
    resp = user_client.get(
        "/api/v1/auth/whoami",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 400
    detail = resp.json()["detail"]
    assert detail["required_header"] == settings.oidc_tenant_header
    assert len(detail["available_tenants"]) == 2
    names = {t["name"] for t in detail["available_tenants"]}
    assert names == {DEFAULT_TENANT_NAME, "extra"}

    # Tenant endpoint also requires selection
    resp_missing = user_client.get(
        "/api/v1/auth/tenant", headers={"Authorization": f"Bearer {token}"}
    )
    assert resp_missing.status_code == 400

    # Invalid tenant for user
    resp = user_client.get(
        "/api/v1/auth/whoami",
        headers={
            "Authorization": f"Bearer {token}",
            settings.oidc_tenant_header: str(uuid.uuid4()),
        },
    )
    assert resp.status_code == 403

    # Negative selection via query param
    resp = user_client.get(
        "/api/v1/auth/whoami",
        headers={"Authorization": f"Bearer {token}"},
        params={"select_tenant": str(uuid.uuid4())},
    )
    assert resp.status_code == 403

    # Valid tenant selection
    resp = user_client.get(
        "/api/v1/auth/whoami",
        headers={
            "Authorization": f"Bearer {token}",
            settings.oidc_tenant_header: str(other_tenant.id),
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["user"]["selected_tenant_id"] == str(other_tenant.id)

    # Query param override
    resp = user_client.get(
        "/api/v1/auth/whoami",
        headers={
            "Authorization": f"Bearer {token}",
            settings.oidc_tenant_header: str(other_tenant.id),
        },
        params={"select_tenant": str(DEFAULT_TENANT_ID)},
    )
    assert resp.status_code == 200
    assert resp.json()["user"]["selected_tenant_id"] == str(DEFAULT_TENANT_ID)

    # Tenant endpoint returns the selected tenant payload
    resp = user_client.get(
        "/api/v1/auth/tenant",
        headers={
            "Authorization": f"Bearer {token}",
            settings.oidc_tenant_header: str(other_tenant.id),
        },
    )
    assert resp.status_code == 200
    tenant_body = resp.json()
    assert tenant_body["tenant"]["id"] == str(other_tenant.id)
    assert tenant_body["tenant"]["name"] == "extra"


def test_auth_tenants_lists_memberships(monkeypatch, user_client, db):
    issuer, audience, _ = configure_oidc(monkeypatch)

    token = make_token(issuer=issuer, audience=audience, subject="member-list")

    # Provision user
    resp = user_client.get(
        "/api/v1/auth/whoami",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    user_id = uuid.UUID(resp.json()["user"]["user_id"])

    other_tenant = Tenant(id=uuid.uuid4(), name="northwind")
    db.add(other_tenant)
    db.flush()

    db.add_all(
        [
            TenantMembership(
                user_id=user_id,
                tenant_id=DEFAULT_TENANT_ID,
                role=MembershipRole.member,
            ),
            TenantMembership(
                user_id=user_id,
                tenant_id=other_tenant.id,
                role=MembershipRole.admin,
            ),
        ]
    )
    db.commit()

    resp = user_client.get(
        "/api/v1/auth/tenants",
        headers={
            "Authorization": f"Bearer {token}",
            settings.oidc_tenant_header: str(DEFAULT_TENANT_ID),
        },
    )
    assert resp.status_code == 200
    memberships = resp.json()["memberships"]
    tenant_ids = {m["tenant_id"] for m in memberships}
    assert tenant_ids == {str(DEFAULT_TENANT_ID), str(other_tenant.id)}
    assert {m["tenant_name"] for m in memberships} == {DEFAULT_TENANT_NAME, "northwind"}


def test_auth_tenant_switch_updates_whoami(monkeypatch, user_client, db):
    issuer, audience, _ = configure_oidc(monkeypatch)

    token = make_token(issuer=issuer, audience=audience, subject="member-switch")

    # Provision user
    resp = user_client.get(
        "/api/v1/auth/whoami",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    user_id = uuid.UUID(resp.json()["user"]["user_id"])

    other_tenant = Tenant(id=uuid.uuid4(), name="switch")
    db.add(other_tenant)
    db.flush()

    db.add_all(
        [
            TenantMembership(
                user_id=user_id,
                tenant_id=DEFAULT_TENANT_ID,
                role=MembershipRole.member,
            ),
            TenantMembership(
                user_id=user_id,
                tenant_id=other_tenant.id,
                role=MembershipRole.admin,
            ),
        ]
    )
    db.commit()

    resp = user_client.post(
        "/api/v1/auth/tenant",
        headers={
            "Authorization": f"Bearer {token}",
            settings.oidc_tenant_header: str(DEFAULT_TENANT_ID),
        },
        json={"tenant_id": str(other_tenant.id)},
    )
    assert resp.status_code == 200
    assert resp.json()["tenant"]["id"] == str(other_tenant.id)

    resp2 = user_client.get("/api/v1/auth/whoami")
    assert resp2.status_code == 200
    assert resp2.json()["user"]["selected_tenant_id"] == str(other_tenant.id)


def test_oidc_bearer_cannot_access_admin_tenants(monkeypatch, user_client):
    issuer, audience, _ = configure_oidc(monkeypatch)

    token = make_token(issuer=issuer, audience=audience, subject="admin-leak")

    resp = user_client.get(
        "/api/v1/admin/tenants",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 401


def test_jwks_rotation(monkeypatch, user_client):
    issuer, audience, _ = configure_oidc(monkeypatch)

    kid1 = "kid1"
    kid2 = "kid2"
    first = build_jwks(kid=kid1)
    rotated = {"keys": [*first["keys"], *build_jwks(kid=kid2)["keys"]]}

    fetch_calls = {"count": 0}

    def _fetch(_url: str):
        fetch_calls["count"] += 1
        return first if fetch_calls["count"] == 1 else rotated

    import baseliner_server.core.oidc as oidc

    monkeypatch.setattr(oidc, "_http_fetcher", _fetch)
    import baseliner_server.api.deps as deps

    deps._OIDC_JWKS_CACHE.clear()

    token = make_token(issuer=issuer, audience=audience, subject="rotate", kid=kid2)

    resp = user_client.get("/api/v1/auth/whoami", headers={"Authorization": f"Bearer {token}"})

    assert resp.status_code == 200
    assert fetch_calls["count"] == 2


def test_clock_skew_allows_future_nbf(monkeypatch, user_client):
    issuer, audience, _ = configure_oidc(monkeypatch)

    future_nbf = int((datetime.now(timezone.utc) + timedelta(seconds=30)).timestamp())
    token = make_token(
        issuer=issuer,
        audience=audience,
        subject="skew-user",
        extra_claims={"nbf": future_nbf},
    )

    resp = user_client.get("/api/v1/auth/whoami", headers={"Authorization": f"Bearer {token}"})

    assert resp.status_code == 200


def test_admin_key_still_supported(client):
    resp = client.get("/api/v1/admin/whoami")
    assert resp.status_code == 200
    body = resp.json()
    assert body["tenant_id"] == str(DEFAULT_TENANT_ID)

    resp2 = client.get("/api/v1/auth/whoami")
    assert resp2.status_code == 200
    assert resp2.json()["principal_type"] == "admin"
