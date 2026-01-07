import io
import zipfile
from datetime import datetime, timezone

from baseliner_server.core.tenancy import DEFAULT_TENANT_ID
from baseliner_server.db.models import EnrollToken
from fastapi.testclient import TestClient
from sqlalchemy import select


def test_agent_installer_requires_admin(user_client: TestClient):
    resp = user_client.post(
        f"/api/v1/admin/tenants/{DEFAULT_TENANT_ID}/agent-installer",
        json={},
        headers={"X-Admin-Key": "not-valid"},
    )
    assert resp.status_code in {401, 403}


def test_agent_installer_creates_zip_and_token(client: TestClient, db):
    resp = client.post(f"/api/v1/admin/tenants/{DEFAULT_TENANT_ID}/agent-installer", json={})
    assert resp.status_code == 200, resp.text
    assert resp.headers.get("content-type", "").startswith("application/zip")
    cd = resp.headers.get("content-disposition", "")
    assert "attachment" in cd

    bundle = io.BytesIO(resp.content)
    with zipfile.ZipFile(bundle) as zf:
        names = set(zf.namelist())
        assert {"agent.toml", "Install-BaselinerAgent.ps1", "install-tenant.ps1"}.issubset(names)
        agent_cfg = zf.read("agent.toml").decode("utf-8")
        assert "server_url" in agent_cfg
        assert f'tenant_id = "{DEFAULT_TENANT_ID}"' in agent_cfg
        assert "enroll_token" in agent_cfg

    db.expire_all()
    tok = db.scalar(select(EnrollToken).order_by(EnrollToken.created_at.desc()))
    assert tok is not None
    assert tok.tenant_id == DEFAULT_TENANT_ID
    assert tok.used_at is None
    assert tok.expires_at is not None
    expires_at = tok.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    assert expires_at > datetime.now(timezone.utc)
